"""Persistencia de NeuroLife: volcados periódicos por lotes y estados guardados.

Reparto del trabajo entre hilos:
  · recoger(sim) se llama desde el hilo de la simulación cada pocos cientos de ticks. Solo copia
    datos de Python (nada de E/S), así que tarda microsegundos.
  · Las escrituras van a un único hilo escritor (ThreadPoolExecutor de un trabajador): conservan el
    orden y nunca bloquean ni la simulación ni Flask.

Lo que se guarda en la base de datos (nunca una consulta por impulso neuronal):
  · estadísticas muestreadas, eventos, nacimientos (criatura + genoma + genes), muertes con el
    resumen de su cerebro, experiencias de las criaturas muertas y agregados por generación;
  · instantáneas completas de un cerebro (neuronas y sinapsis) cuando se piden;
  · estados completos (.npz con el tejido + .json con el resto) en NEUROLIFE_ESTADOS, con su fila en
    estados_guardados (tamaño y sha256 para detectar ficheros dañados).
"""

import hashlib
import json
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from neuroscience.neuron import NOMBRES_REGION, NOMBRES_TIPO
from neuroscience.synapse import FIJA, HEBBIANA, MODULADA

PLASTICIDAD = {FIJA: "fija", HEBBIANA: "hebbiana", MODULADA: "modulada"}
VOLCADO_CADA_TICKS = 250
AUTOGUARDADOS_MAXIMOS = 4


def _limpio(texto):
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", texto).strip("-")[:40] or "estado"


class Persistencia:
    def __init__(self, repo, carpeta_estados):
        self.repo = repo
        self.carpeta = Path(carpeta_estados)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self._escritor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="neurolife-bd")
        self._reiniciar_mapas()
        self.ultimo_error = None
        self.volcados = 0

    def _reiniciar_mapas(self):
        self.ecosistema_id = None
        self._altas = set()          # códigos de criaturas ya enviadas a la base
        self._bajas = set()          # códigos de criaturas cuya muerte ya se guardó
        self._ultimo_tick_serie = -1
        self._especies = {}          # código de especie → id

    # ── Ecosistemas ────────────────────────────────────────────────────────────────────────
    def nuevo_ecosistema(self, sim, nombre, usuario_id=None, origen=None):
        """Da de alta el ecosistema y sus especies. Devuelve su id (espera a la base)."""
        self.esperar()
        self._reiniciar_mapas()
        fila = {"usuario_id": usuario_id, "nombre": nombre, "semilla": int(sim.config.semilla),
                "configuracion": sim.config.como_dict(), "tick_actual": int(sim.mundo.tick)}
        if origen:
            fila.update(origen_id=origen[0], origen_tick=int(origen[1]))
        self.ecosistema_id = self.repo.insertar("ecosistemas", fila)
        for e in sim.especies.values():
            self.registrar_especie(e, usuario_id, esperar=True)
        self.volcar(sim)
        self.esperar()
        return self.ecosistema_id

    def continuar_ecosistema(self, sim, ecosistema_id):
        """Tras reanudar desde un estado guardado: sigue escribiendo en el mismo ecosistema sin
        repetir lo que ya está en la base (criaturas dadas de alta, muertes y series)."""
        self.esperar()
        self._reiniciar_mapas()
        self.ecosistema_id = int(ecosistema_id)
        for f in self.repo.buscar("criaturas", {"ecosistema_id": self.ecosistema_id}, columnas=["codigo", "muerte_tick"]):
            self._altas.add(f["codigo"])
            if f["muerte_tick"] is not None:
                self._bajas.add(f["codigo"])
        ultima = self.repo.buscar("estadisticas", {"ecosistema_id": self.ecosistema_id}, columnas=["tick"],
                                  orden="tick", desc=True, limite=1)
        self._ultimo_tick_serie = max(ultima[0]["tick"] if ultima else -1, max((s["tick"] for s in sim.series), default=-1))
        for e in sim.especies.values():
            self.registrar_especie(e, esperar=True)
        return self.ecosistema_id

    def ultimo_estado(self):
        """El estado guardado más reciente (para reanudar al arrancar), o None."""
        filas = self.repo.buscar("estados_guardados", {}, orden="id", desc=True, limite=1)
        return filas[0] if filas else None

    def registrar_especie(self, especie, usuario_id=None, esperar=False):
        d = especie.como_dict()
        fila = {"usuario_id": usuario_id, "ecosistema_id": self.ecosistema_id, "codigo": d["identificador"],
                "nombre": d["nombre"], "dieta": d["dieta"], "color": d["color"], "forma": d["forma"],
                "genes_base": d["genes_base"], "mapa_base": d["mapa_base"], "descripcion": d["descripcion"]}

        def tarea():
            previa = self.repo.uno("especies", {"ecosistema_id": self.ecosistema_id, "codigo": fila["codigo"]})
            if previa:
                self.repo.actualizar("especies", {"id": previa["id"]}, fila)
                self._especies[fila["codigo"]] = previa["id"]
            else:
                self._especies[fila["codigo"]] = self.repo.insertar("especies", fila)
            return self._especies[fila["codigo"]]

        futuro = self._escritor.submit(self._proteger, tarea)
        return futuro.result() if esperar else futuro

    # ── Volcado periódico ──────────────────────────────────────────────────────────────────
    def recoger(self, sim):
        """Copia lo pendiente de guardar (en el hilo de la simulación). No hace E/S."""
        tpd = sim.config.ticks_por_dia
        genealogia = sim.evolucion.genealogia
        vivas = sim.criaturas
        muertas = {c.identificador: c for c in sim.muertas_recientes}

        altas = []
        for codigo, f in genealogia.items():
            if codigo in self._altas:
                continue
            c = vivas.get(codigo) or muertas.get(codigo)
            genoma = c.genoma.como_dict() if c else {
                "identificador": f["genoma_id"], "valores": f["genes"], "mapa_innato": None,
                "padres": [], "generacion": f["generacion"], "mutaciones": f["mutaciones"]}
            padres_genoma = [genealogia[p]["genoma_id"] for p in f["padres"] if p in genealogia]
            altas.append({"ficha": dict(f), "genoma": genoma, "padres_genoma": padres_genoma})
            self._altas.add(codigo)

        bajas = []
        for codigo, f in genealogia.items():
            if f["muerte"] is None or codigo in self._bajas:
                continue
            c = muertas.get(codigo)
            bajas.append({"ficha": dict(f), "estadisticas": dict(c.estadisticas) if c else None,
                          "cerebro": getattr(c, "resumen_cerebro_final", None) if c else None})
            self._bajas.add(codigo)

        progreso = [{"codigo": c.identificador, "edad": int(c.edad), **{k: c.estadisticas[k] for k in (
            "comidas", "bebidas", "crias", "distancia", "recompensa_total")}} for c in vivas.values()]

        series = [dict(s) for s in sim.series if s["tick"] > self._ultimo_tick_serie]
        if series:
            self._ultimo_tick_serie = series[-1]["tick"]

        eventos, sim.eventos_sin_guardar = sim.eventos_sin_guardar, []
        experiencias, sim.experiencias_sin_guardar = sim.experiencias_sin_guardar, []

        generaciones = defaultdict(lambda: {"nacidas": 0, "muertas": 0, "edades": [], "genes": defaultdict(list)})
        for f in genealogia.values():
            g = generaciones[f["generacion"]]
            g["nacidas"] += 1
            if f["muerte"] is not None:
                g["muertas"] += 1
                g["edades"].append(f["edad"] / tpd)
            for k, v in f["genes"].items():
                g["genes"][k].append(v)
        resumen_gen = [{"numero": int(n), "nacidas": g["nacidas"], "muertas": g["muertas"],
                        "vida_media": round(float(np.mean(g["edades"])), 4) if g["edades"] else None,
                        "genes_medios": {k: round(float(np.mean(v)), 4) for k, v in g["genes"].items()}}
                       for n, g in generaciones.items()]

        return {"tick": int(sim.mundo.tick), "altas": altas, "bajas": bajas, "progreso": progreso,
                "series": series, "eventos": eventos, "experiencias": experiencias,
                "generaciones": resumen_gen, "ecosistema_id": self.ecosistema_id}

    def volcar(self, sim):
        """Recoge ahora y escribe en segundo plano."""
        if self.ecosistema_id is None:
            return None
        lote = self.recoger(sim)
        return self._escritor.submit(self._proteger, self._escribir, lote)

    def _proteger(self, funcion, *args):
        try:
            resultado = funcion(*args)
            self.ultimo_error = None
            return resultado
        except Exception as e:          # la simulación sigue aunque la base falle
            self.ultimo_error = f"{type(e).__name__}: {e}"
            raise

    def _escribir(self, lote):
        repo, eco = self.repo, lote["ecosistema_id"]
        with repo.transaccion():
            self._escribir_altas(eco, lote["altas"])
            ids = self._ids_criaturas(eco, [b["ficha"]["id"] for b in lote["bajas"]] +
                                      [e["criatura"] for e in lote["experiencias"]])
            for b in lote["bajas"]:
                f, est = b["ficha"], b["estadisticas"] or {}
                cambios = {"muerte_tick": f["muerte"], "edad": f["edad"], "causa_muerte": f["causa"],
                           "comidas": f["comidas"], "crias": f["crias"]}
                if est:
                    cambios.update(bebidas=est["bebidas"], distancia=round(est["distancia"], 3),
                                   recompensa_total=round(est["recompensa_total"], 4))
                repo.actualizar("criaturas", {"ecosistema_id": eco, "codigo": f["id"]}, cambios)
                if b["cerebro"] and f["id"] in ids:
                    cer = b["cerebro"]
                    repo.insertar("cerebros", {
                        "criatura_id": ids[f["id"]], "tick": f["muerte"], "motivo": "muerte",
                        "num_neuronas": cer["neuronas"], "num_sinapsis": cer["sinapsis"],
                        "frecuencia_media": round(cer["frecuencia_media"], 4),
                        "cambio_sinaptico": round(cer["cambio_sinaptico"], 4),
                        "pesos_por_via": cer["pesos_por_via"]})
            for p in lote["progreso"]:
                repo.actualizar("criaturas", {"ecosistema_id": eco, "codigo": p["codigo"]}, {
                    "edad": p["edad"], "comidas": p["comidas"], "bebidas": p["bebidas"], "crias": p["crias"],
                    "distancia": round(p["distancia"], 3), "recompensa_total": round(p["recompensa_total"], 4)})
            repo.insertar_varios("experiencias", [
                {"criatura_id": ids[e["criatura"]], "tick": e["tick"], "tipo": e["tipo"], "texto": e["texto"],
                 "recompensa": e["recompensa"]} for e in lote["experiencias"] if e["criatura"] in ids])
            repo.insertar_varios("eventos", [
                {"ecosistema_id": eco, "tick": e["tick"], "dia": e["dia"], "tipo": e["tipo"], "texto": e["texto"],
                 "criatura_codigo": e["criatura"], "datos": e["datos"]} for e in lote["eventos"]])
            repo.insertar_varios("estadisticas", [
                {"ecosistema_id": eco, "tick": s["tick"], "dia": s["dia"], "poblacion": s["poblacion"],
                 "nacimientos": s["nacimientos"], "muertes": s["muertes"], "generacion_max": s["generacion_max"],
                 "recursos": s["recursos"], "temperatura": s["temperatura"],
                 "actividad_neuronal": s["actividad_neuronal"], "cambio_sinaptico": s["cambio_sinaptico"],
                 "diversidad": s["diversidad"], "datos": s} for s in lote["series"]])
            existentes = {g["numero"]: g["id"] for g in repo.buscar("generaciones", {"ecosistema_id": eco},
                                                                    columnas=["id", "numero"])}
            for g in lote["generaciones"]:
                if g["numero"] in existentes:
                    repo.actualizar("generaciones", {"id": existentes[g["numero"]]}, {
                        k: g[k] for k in ("nacidas", "muertas", "vida_media", "genes_medios")})
                else:
                    repo.insertar("generaciones", {"ecosistema_id": eco, **g})
            repo.actualizar("ecosistemas", {"id": eco}, {"tick_actual": lote["tick"]})
        self.volcados += 1
        return True

    def _escribir_altas(self, eco, altas):
        if not altas:
            return
        repo = self.repo
        codigos = [a["genoma"]["identificador"] for a in altas]
        ya = {g["codigo"]: g["id"] for g in repo.buscar("genomas", {"codigo": codigos}, columnas=["id", "codigo"])}
        for a in altas:
            g = a["genoma"]
            if g["identificador"] in ya:
                continue
            padres = a["padres_genoma"] + [None, None]
            gid = repo.insertar("genomas", {
                "codigo": g["identificador"], "generacion": g["generacion"], "madre_genoma": padres[0],
                "padre_genoma": padres[1], "mapa_innato": g["mapa_innato"], "mutaciones": g["mutaciones"]})
            repo.insertar_varios("genes", [{"genoma_id": gid, "nombre": k, "valor": float(v)}
                                           for k, v in g["valores"].items()])
            ya[g["identificador"]] = gid
        filas = []
        for a in altas:
            f = a["ficha"]
            madre, padre = (f["padres"] + [None, None])[:2]
            filas.append({"codigo": f["id"], "ecosistema_id": eco, "especie_id": self._especies.get(f["especie"]),
                          "genoma_id": ya.get(a["genoma"]["identificador"]), "nombre": f["nombre"],
                          "sexo": f["sexo"], "generacion": f["generacion"], "madre_codigo": madre,
                          "padre_codigo": padre, "origen": f["origen"], "nacimiento_tick": f["nacimiento"],
                          "edad": f["edad"], "comidas": f["comidas"], "crias": f["crias"]})
        repo.insertar_varios("criaturas", filas)

    def _ids_criaturas(self, eco, codigos):
        codigos = sorted(set(codigos))
        if not codigos:
            return {}
        return {f["codigo"]: f["id"] for f in self.repo.buscar(
            "criaturas", {"ecosistema_id": eco, "codigo": codigos}, columnas=["id", "codigo"])}

    def esperar(self):
        """Espera a que terminen las escrituras encoladas."""
        self._escritor.submit(lambda: None).result()

    def cerrar(self):
        self._escritor.shutdown(wait=True)

    # ── Instantánea completa de un cerebro ─────────────────────────────────────────────────
    def instantanea_cerebro(self, sim, criatura_id, motivo="manual"):
        """Copia todas las neuronas y sinapsis de un cerebro vivo (en el hilo de la simulación) y
        devuelve un futuro con el id de la fila de cerebros."""
        c = sim.criaturas[criatura_id]
        cerebro, t = c.cerebro, sim.tejido
        r = cerebro.registro
        n, s = t.n, t.s
        sl = slice(r.inicio, r.fin)
        rs = cerebro.rango_sinapsis()
        neuronas = [{"indice": i, "etiqueta": r.etiquetas[i], "tipo": NOMBRES_TIPO[int(n["tipo"][k])],
                     "region": NOMBRES_REGION[int(n["region"][k])], "signo": int(n["signo"][k]),
                     "umbral": round(float(n["umbral"][k]), 3), "tau_membrana": float(n["tau_membrana"][k]),
                     "potencial": round(float(n["v"][k]), 3), "frecuencia": round(float(n["tasa"][k]), 3),
                     "disparos": int(n["disparos_total"][k])}
                    for i, k in enumerate(range(sl.start, sl.stop))]
        pre, post = s["pre"][rs] - r.inicio, s["post"][rs] - r.inicio
        sinapsis = [{"origen": int(a), "destino": int(b), "peso": round(float(w), 4),
                     "peso_inicial": round(float(w0), 4), "retraso": float(d * t.dt),
                     "plasticidad": PLASTICIDAD[int(p)], "via": str(v), "cambio_acumulado": round(float(ca), 5)}
                    for a, b, w, w0, d, p, v, ca in zip(pre, post, s["peso"][rs], s["peso_inicial"][rs],
                                                         s["retraso"][rs], s["plasticidad"][rs], cerebro.vias,
                                                         s["cambio_acumulado"][rs])]
        cabecera = {"tick": int(sim.mundo.tick), "motivo": motivo, "num_neuronas": len(neuronas),
                    "num_sinapsis": len(sinapsis), "frecuencia_media": round(cerebro.frecuencia_media(), 4),
                    "cambio_sinaptico": round(cerebro.cambio_sinaptico_total(), 4),
                    "pesos_por_via": cerebro.pesos_por_via()}
        lote_previo = self.recoger(sim)     # la criatura tiene que existir ya en la base
        eco = self.ecosistema_id

        def tarea():
            self._escribir(lote_previo)
            ids = self._ids_criaturas(eco, [criatura_id])
            with self.repo.transaccion():
                cid = self.repo.insertar("cerebros", {"criatura_id": ids[criatura_id], **cabecera})
                self.repo.insertar_varios("neuronas", [{"cerebro_id": cid, **x} for x in neuronas])
                self.repo.insertar_varios("sinapsis", [{"cerebro_id": cid, **x} for x in sinapsis])
            return cid

        return self._escritor.submit(self._proteger, tarea)

    # ── Estados completos ──────────────────────────────────────────────────────────────────
    def guardar_estado(self, sim, nombre, automatico=False):
        """Exporta la simulación (en su hilo) y la escribe en disco y en la base. Devuelve un futuro."""
        npz, meta = sim.exportar()
        datos_json = json.dumps(meta, ensure_ascii=False).encode("utf-8")
        resumen = {"tick": int(sim.mundo.tick), "dia": int(sim.mundo.dia), "vivas": len(sim.criaturas),
                   "nacimientos": sim.contadores["nacimientos"], "muertes": sim.contadores["muertes"],
                   "generacion_max": max((c.generacion for c in sim.criaturas.values()), default=0),
                   "automatico": automatico}
        lote = self.recoger(sim)
        eco = self.ecosistema_id

        def tarea():
            self._escribir(lote)
            base = f"{eco}-{int(time.time())}-{_limpio(nombre)}"
            (self.carpeta / f"{base}.npz").write_bytes(npz)
            (self.carpeta / f"{base}.json").write_bytes(datos_json)
            huella = hashlib.sha256(npz + datos_json).hexdigest()
            eid = self.repo.insertar("estados_guardados", {
                "ecosistema_id": eco, "nombre": nombre, "tick": resumen["tick"], "archivo": base,
                "tamano": len(npz) + len(datos_json), "sha256": huella, "resumen": resumen})
            if automatico:
                self._podar_automaticos(eco)
            return eid

        return self._escritor.submit(self._proteger, tarea)

    def _podar_automaticos(self, eco):
        autos = [e for e in self.repo.buscar("estados_guardados", {"ecosistema_id": eco}, orden="id", desc=True)
                 if (e.get("resumen") or {}).get("automatico")]
        for e in autos[AUTOGUARDADOS_MAXIMOS:]:
            for ext in (".npz", ".json"):
                (self.carpeta / f"{e['archivo']}{ext}").unlink(missing_ok=True)
            self.repo.borrar("estados_guardados", {"id": e["id"]})

    def leer_estado(self, estado_id):
        """Devuelve (fila, bytes npz, meta) comprobando la huella."""
        fila = self.repo.uno("estados_guardados", {"id": int(estado_id)})
        if not fila:
            raise KeyError(f"no existe el estado {estado_id}")
        npz = (self.carpeta / f"{fila['archivo']}.npz").read_bytes()
        datos_json = (self.carpeta / f"{fila['archivo']}.json").read_bytes()
        if fila.get("sha256") and hashlib.sha256(npz + datos_json).hexdigest() != fila["sha256"]:
            raise ValueError("el fichero del estado no coincide con su huella (¿dañado?)")
        return fila, npz, json.loads(datos_json)

    def adoptar_restaurado(self, sim, fila_estado, nombre=None):
        """Tras restaurar un estado: abre una rama nueva del ecosistema que parte de ese tick."""
        origen = self.repo.uno("ecosistemas", {"id": fila_estado["ecosistema_id"]})
        nombre = nombre or f"{origen['nombre'] if origen else 'Ecosistema'} · desde el tick {fila_estado['tick']}"
        return self.nuevo_ecosistema(sim, nombre, origen and origen.get("usuario_id"),
                                     origen=(fila_estado["ecosistema_id"], fila_estado["tick"]))

    def borrar_estado(self, estado_id):
        fila = self.repo.uno("estados_guardados", {"id": int(estado_id)})
        if not fila:
            return False
        for ext in (".npz", ".json"):
            (self.carpeta / f"{fila['archivo']}{ext}").unlink(missing_ok=True)
        self.repo.borrar("estados_guardados", {"id": fila["id"]})
        return True

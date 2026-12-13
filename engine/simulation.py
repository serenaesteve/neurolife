"""Simulación: une el ecosistema, las criaturas y el tejido neuronal en un bucle por ticks.

Un tick:
  1. Cada criatura percibe (sensors.percibir) → corriente en sus neuronas sensoriales; la
     recompensa evaluada en el tick anterior → corriente en sus neuronas dopaminérgicas.
  2. El tejido neuronal avanza `pasos_por_tick` pasos de dt ms (todos los cerebros a la vez).
  3. Se leen los impulsos de cada grupo motor → músculos → acción primitiva.
  4. Se ejecutan las acciones (moverse, comer, beber, aparearse…), en orden aleatorio.
  5. Metabolismo, temperatura, daño, envejecimiento y evaluación de la recompensa.
  6. Muertes y nacimientos (el tejido se reconstruye sin perder el estado de los demás).
  7. El mundo avanza (clima, agua, plantas, feromonas) y se toman estadísticas.

Esta clase no sabe nada de la web ni de la base de datos: se puede ejecutar sin interfaz
(`python -m engine.simulation --ticks 20000`). services/runner.py la mueve en un hilo y
services/persistence.py guarda lo que produce.
"""

import argparse
import io
import json
import math
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import ConfigSimulacion  # noqa: E402
from neuroscience.brain import Cerebro, construir  # noqa: E402
from neuroscience.tejido import Tejido  # noqa: E402

from .anatomy import ACCIONES, INDICE_CANAL  # noqa: E402
from .creature import Criatura, Especie, especies_iniciales, plan_desde_genoma  # noqa: E402
from .ecosystem import Ecosistema  # noqa: E402
from .evolution import Evolucion  # noqa: E402
from .genetics import Genoma, diversidad  # noqa: E402
from .sensors import Contexto, percibir  # noqa: E402

REPARTO_INICIAL = {"lumis": 0.6, "brotos": 0.4}
EDAD_EXPERIENCIA = 600          # ticks a partir de los que una criatura cuenta como «experimentada»
CAMPOS_CRIATURA = ["identificador", "nombre", "sexo", "generacion", "hijos", "x", "y", "angulo", "nacimiento", "edad", "edad_inicial",
                   "salud", "energia", "hambre", "sed", "temperatura", "dolor", "choque", "viva", "causa_muerte", "muerte",
                   "refugiada", "accion", "velocidad_actual", "ultimo_apareamiento", "intento_apareamiento",
                   "olor_comida", "saliencia_comida", "_valor_previo", "_en_refugio_previo", "recompensa_pendiente",
                   "ultima_recompensa", "dano_tick", "fuente_dano", "historial_rendimiento", "estadisticas", "_tamano"]


class Simulacion:
    def __init__(self, config=None, especies=None):
        self.config = config or ConfigSimulacion()
        c = self.config
        self.rng = np.random.default_rng(c.semilla)
        self.mundo = Ecosistema(c, self.rng)
        self.tejido = Tejido(dt=c.dt_neuronal, semilla=c.semilla + 1)
        self.especies = {e.identificador: e for e in (especies or especies_iniciales())}
        self.especie_activa = {}
        self.criaturas = {}
        self.evolucion = Evolucion(self)
        self.nacimientos_pendientes = []
        self.eventos = deque(maxlen=400)       # para la interfaz
        self.eventos_sin_guardar = []          # para la base de datos
        self.experiencias_sin_guardar = []
        self.series = deque(maxlen=4000)       # estadísticas muestreadas
        self.contadores = {"nacimientos": 0, "muertes": 0, "inmigrantes": 0, "apareamientos": 0}
        self.edades_muerte = deque(maxlen=60)
        self.causas_muerte = {}
        self._muestra = self._muestra_vacia()
        self.tiempo_tick_ms = 0.0
        self._poblar()

    # ── Población ──────────────────────────────────────────────────────────────────────────
    def _poblar(self):
        c = self.config
        fundadoras = [e for e in self.especies.values() if e.identificador in REPARTO_INICIAL]
        if not fundadoras:   # especies personalizadas: se reparten a partes iguales las herbívoras
            fundadoras = [e for e in self.especies.values() if e.dieta != "carnívora"]
        for e in fundadoras:
            n = int(round(c.poblacion_inicial * REPARTO_INICIAL.get(e.identificador, 1.0 / len(fundadoras))))
            if n:
                self.especie_activa[e.identificador] = True
            centro = self.mundo._posicion_libre(margen=8.0)      # cada especie empieza en manada
            for _ in range(n):
                x, y = self.cerca_de(centro, 7.0) if centro else (None, None)
                self.anadir_criatura(e.identificador, x, y, origen="fundadora", edad=float(self.rng.uniform(0.0, 0.45)))
        for _ in range(c.depredadores_iniciales):
            self.introducir_depredador()

    def cerca_de(self, punto, radio):
        """Un sitio libre a menos de `radio` metros de `punto` (o None, None si no lo hay)."""
        for _ in range(40):
            ang, d = self.rng.uniform(0, 2 * np.pi), radio * np.sqrt(self.rng.uniform())
            x, y = punto[0] + d * np.cos(ang), punto[1] + d * np.sin(ang)
            if 1.0 <= x <= self.mundo.lado - 1.0 and 1.0 <= y <= self.mundo.lado - 1.0 and self.mundo.libre(x, y, 1.0):
                return float(x), float(y)
        return None, None

    def proporcion_especie(self, identificador):
        activas = [k for k, v in self.especie_activa.items() if v and self.especies[k].dieta != "carnívora"]
        if identificador == "lumis" and set(activas) == {"lumis", "brotos"}:
            return 0.6
        if identificador == "brotos" and set(activas) == {"lumis", "brotos"}:
            return 0.4
        return 1.0 / max(1, len(activas))

    def anadir_criatura(self, especie_id, x=None, y=None, genoma=None, padres=(), generacion=0, origen="fundadora",
                        edad=0.0):
        """`edad` en fracción de su esperanza de vida: las fundadoras y las inmigrantes llegan con años."""
        e = self.especies[especie_id]
        if genoma is None:
            genoma = Genoma.aleatorio(self.rng, e.genes_base, e.dispersion, e.mapa_base)
        if x is None or not self.mundo.libre(x, y, 1.0):
            x, y = self.mundo._posicion_libre(margen=4.0)
        c = Criatura(e, genoma, self.tejido, self.rng, x, y, self.mundo.tick, self.config, generacion, padres,
                     aprendizaje=self.config.aprendizaje)
        if edad:
            c.edad = c.edad_inicial = int(edad * c.duracion_vida(self.config))
        c.actualizar_tamano(self.config)
        self.criaturas[c.identificador] = c
        self.especie_activa[especie_id] = True
        self.evolucion.registrar_nacimiento(c, origen)
        if origen == "nacimiento":
            self.contadores["nacimientos"] += 1
            self._muestra["nacimientos"] += 1
        elif origen == "inmigración":
            self.contadores["inmigrantes"] += 1
        return c

    def introducir_depredador(self, x=None, y=None):
        return self.anadir_criatura("umbra", x, y, origen="introducida")

    # ── Bucle ──────────────────────────────────────────────────────────────────────────────
    @property
    def tick_actual(self):
        return self.mundo.tick

    def tick(self):
        inicio = time.perf_counter()
        cfg = self.config
        t = self.mundo.tick
        vivas = list(self.criaturas.values())
        if vivas:
            ctx = Contexto(self.mundo, vivas)
            for c in vivas:
                estimulos = percibir(c, ctx)
                c.ultimos_estimulos = estimulos
                c.cerebro.fijar_estimulos(estimulos)
                c.cerebro.fijar_recompensa(c.recompensa_pendiente)
            self.tejido.paso(cfg.pasos_por_tick)
            cuentas = self.tejido.leer_y_reiniciar_cuentas()
            eventos = {}
            for i in self.rng.permutation(len(vivas)):
                c = vivas[i]
                accion = c.decidir(c.cerebro.actividad_motora(cuentas))
                ev = {}
                if accion == "desplazarse":
                    c.desplazarse(self.mundo, cfg)
                else:
                    self._accion(c, accion, ctx, ev, t)
                eventos[c.identificador] = ev
            for c in vivas:
                contacto = c.ultimos_estimulos[INDICE_CANAL["tacto·criatura"]] > 0 and \
                    c.ultimos_estimulos[INDICE_CANAL["olfato·congénere"]] > 0.3
                c.metabolismo(self.mundo, cfg, contacto)
                c.evaluar(self.mundo, t, eventos.get(c.identificador, {}))
                edad_exp = c.vivido >= EDAD_EXPERIENCIA
                self._muestra["ticks_exp" if edad_exp else "ticks_jov"] += 1
                if eventos.get(c.identificador, {}).get("nutricion"):
                    self._muestra["comidas_exp" if edad_exp else "comidas_jov"] += 1
                if c.edad % 500 == 0:
                    c.historial_rendimiento.append((t, c.estadisticas["comidas"], c.estadisticas["bebidas"]))
            # Muertes
            for c in vivas:
                if c.salud <= 0:
                    self._morir(c, t)
        # Nacimientos
        while self.nacimientos_pendientes:
            madre, padre = self.nacimientos_pendientes.pop(0)
            self.evolucion.nacer(madre, padre, t)
        if t % 200 == 0:
            self.evolucion.inmigracion(t)
        self.mundo.avanzar()
        self._acumular_muestra()
        if self.mundo.tick % cfg.estadisticas_cada_ticks == 0:
            self._tomar_muestra()
        self.tiempo_tick_ms = 0.9 * self.tiempo_tick_ms + 0.1 * (time.perf_counter() - inicio) * 1000

    def _accion(self, c, accion, ctx, ev, t):
        c.accion = accion
        c.velocidad_actual = 0.0
        c.choque *= 0.5
        yo = ctx.indice[c.identificador]
        if accion == "comer":
            ev["hambre_antes"] = c.hambre
            nutricion, fuente = 0.0, None
            if c.especie.dieta in ("herbívora", "omnívora"):
                nutricion, fuente = self.mundo.recursos.comer_cerca(c.x, c.y, 0.9 + 0.5 * c.tamano_actual)
            if not nutricion and c.especie.dieta in ("carnívora", "omnívora"):
                presa = self._tocando(c, ctx, yo, lambda o: o.especie.identificador != c.especie.identificador
                                      and o.especie.dieta != "carnívora" and not o.refugiada)
                if presa:
                    presa.recibir_dano(0.1 * c.tamano_actual, "depredación")
                    presa.anotar(t, "ataque", f"Le ataca {c.nombre} ({c.especie.nombre})", -1.0)
                    nutricion, fuente = 0.2, "presa"
                    if presa.salud <= 0:
                        self.registrar_evento("depredación", f"{c.nombre} caza a {presa.nombre}", presa.identificador,
                                              {"depredador": c.identificador})
            if nutricion:
                c.hambre = max(0.0, c.hambre - nutricion)
                if fuente in ("baya", "fruta"):
                    c.sed = max(0.0, c.sed - 0.3 * nutricion)   # la fruta también lleva agua
                c.estadisticas["comidas"] += 1
                ev["nutricion"] = nutricion
                if c.hambre > 0.3 or c.estadisticas["comidas"] <= 3:
                    c.anotar(t, "comida", f"Come ({fuente}) con hambre {ev['hambre_antes']:.2f}", 0)
            else:
                c.accion = "comer·vacío"
        elif accion == "beber":
            if c.ultimos_estimulos[INDICE_CANAL["tacto·agua"]] > 0 and c.sed > 0.01:
                ev["sed_antes"] = c.sed
                tomado = min(0.12, c.sed)
                c.sed -= tomado
                ev["agua"] = tomado
                c.estadisticas["bebidas"] += 1
                if ev["sed_antes"] > 0.4:
                    c.anotar(t, "agua", f"Bebe con sed {ev['sed_antes']:.2f}", 0)
            else:
                c.accion = "beber·vacío"
        elif accion == "descansar":
            ev["descanso"] = True
            c.estadisticas["descanso"] += 1
        elif accion == "aparearse":
            c.intento_apareamiento = t
            pareja = self._tocando(c, ctx, yo, lambda o: o.especie.identificador == c.especie.identificador
                                   and o.sexo != c.sexo)
            if pareja and self.evolucion.intentar_apareamiento(c, pareja, t):
                ev["apareamiento"] = True
                self.contadores["apareamientos"] += 1
        elif accion == "interactuar":
            otro = self._tocando(c, ctx, yo, lambda o: o.especie.identificador == c.especie.identificador)
            if otro:
                otro.dolor *= 0.7         # acicalamiento: alivia el dolor
                if c.hambre < otro.hambre - 0.15 and c.hambre < 0.6:
                    c.hambre += 0.05      # compartir alimento (regurgitación, como en los murciélagos vampiro)
                    otro.hambre -= 0.05
                    c.estadisticas["compartido"] += 1
                    otro.estadisticas["recibido"] += 1
                    c.anotar(t, "cooperación", f"Comparte comida con {otro.nombre}", 0)
                    otro.anotar(t, "cooperación", f"Recibe comida de {c.nombre}", 0)
            else:
                c.accion = "interactuar·vacío"

    def _tocando(self, c, ctx, yo, condicion):
        if ctx.pos.shape[0] < 2:
            return None
        d = np.hypot(ctx.pos[:, 0] - c.x, ctx.pos[:, 1] - c.y)
        d[yo] = np.inf
        alcance = 0.5 + 0.45 * (ctx.tamano + c.tamano_actual)
        for k in np.argsort(d):
            if d[k] > alcance[k]:
                break
            otro = ctx.criaturas[k]
            if otro.viva and condicion(otro):
                return otro
        return None

    def _morir(self, c, t, causa=None):
        c.morir(t, causa)
        self.evolucion.registrar_muerte(c)
        self.contadores["muertes"] += 1
        self._muestra["muertes"] += 1
        self.edades_muerte.append(c.edad / self.config.ticks_por_dia)
        self.causas_muerte[c.causa_muerte] = self.causas_muerte.get(c.causa_muerte, 0) + 1
        self.registrar_evento("muerte", f"Muere {c.nombre} ({c.causa_muerte})", c.identificador,
                              {"causa": c.causa_muerte, "edad": c.edad, "generacion": c.generacion,
                               "comidas": c.estadisticas["comidas"], "crias": c.estadisticas["crias"]})
        self.experiencias_sin_guardar.extend(
            {"criatura": c.identificador, **e} for e in c.experiencias)
        c.resumen_cerebro_final = {
            "neuronas": c.cerebro.num_neuronas, "sinapsis": c.cerebro.num_sinapsis,
            "frecuencia_media": c.cerebro.frecuencia_media(), "cambio_sinaptico": c.cerebro.cambio_sinaptico_total(),
            "pesos_por_via": c.cerebro.pesos_por_via(),
        }
        self.muertas_recientes.append(c)
        c.cerebro.destruir()
        del self.criaturas[c.identificador]

    @property
    def muertas_recientes(self):
        if not hasattr(self, "_muertas"):
            self._muertas = deque(maxlen=50)
        return self._muertas

    def ejecutar(self, ticks, al_tick=None):
        for _ in range(ticks):
            self.tick()
            if al_tick:
                al_tick(self)

    # ── Eventos ────────────────────────────────────────────────────────────────────────────
    def registrar_evento(self, tipo, texto, criatura=None, datos=None):
        self.num_eventos = getattr(self, "num_eventos", 0) + 1
        e = {"n": self.num_eventos, "tick": self.mundo.tick, "dia": self.mundo.dia, "tipo": tipo, "texto": texto, "criatura": criatura,
             "datos": datos or {}}
        self.eventos.append(e)
        self.eventos_sin_guardar.append(e)
        return e

    # ── Estadísticas ───────────────────────────────────────────────────────────────────────
    def _muestra_vacia(self):
        return {"nacimientos": 0, "muertes": 0, "ticks": 0, "comidas_jov": 0, "ticks_jov": 0, "comidas_exp": 0,
                "ticks_exp": 0, "frecuencia": 0.0, "cambio_inicio": None}

    def _acumular_muestra(self):
        m = self._muestra
        m["ticks"] += 1
        if self.tejido.num_neuronas:
            m["frecuencia"] += float(self.tejido.n["tasa"].mean())

    def _tomar_muestra(self):
        m = self._muestra
        vivas = list(self.criaturas.values())
        cambio_total = float(self.tejido.s["cambio_acumulado"].sum()) + self.tejido.cambio_retirado
        cambio_previo = getattr(self, "_cambio_previo", cambio_total)
        self._cambio_previo = cambio_total
        recursos = self.mundo.recursos
        por_especie = {}
        for c in vivas:
            por_especie[c.especie.identificador] = por_especie.get(c.especie.identificador, 0) + 1
        motoras = self.tejido.n["tipo"] == 1
        fila = {
            "tick": self.mundo.tick, "dia": self.mundo.dia, "hora": round(self.mundo.hora, 3),
            "estacion": self.mundo.estacion,
            "poblacion": len(vivas), "por_especie": por_especie,
            "nacimientos": m["nacimientos"], "muertes": m["muertes"],
            "nacimientos_total": self.contadores["nacimientos"], "muertes_total": self.contadores["muertes"],
            "generacion_max": max((c.generacion for c in vivas), default=0),
            "generacion_media": round(float(np.mean([c.generacion for c in vivas])) if vivas else 0.0, 3),
            "esperanza_vida": round(float(np.mean(self.edades_muerte)), 3) if self.edades_muerte else None,
            "recursos": recursos.total_disponible(), "consumo": recursos.consumidas,
            "temperatura": round(self.mundo.temperatura, 2), "lluvia": self.mundo.lluvia,
            "sequia": self.mundo.en_sequia, "nivel_agua": round(self.mundo.nivel_agua, 3),
            "actividad_neuronal": round(m["frecuencia"] / max(1, m["ticks"]), 3),
            "frecuencia_motora": round(float(self.tejido.n["tasa"][motoras].mean()) if motoras.any() else 0.0, 3),
            "cambio_sinaptico": round(cambio_total - cambio_previo, 4),
            "dopamina": round(float(self.tejido.b["dopamina"].mean()) if self.tejido.b["dopamina"].size else 0.0, 4),
            "diversidad": round(diversidad([c.genoma for c in vivas]), 4),
            "mutaciones": self.evolucion.mutaciones_recientes,
            "hambre_media": round(float(np.mean([c.hambre for c in vivas])) if vivas else 0.0, 3),
            "sed_media": round(float(np.mean([c.sed for c in vivas])) if vivas else 0.0, 3),
            "salud_media": round(float(np.mean([c.salud for c in vivas])) if vivas else 0.0, 3),
            "forrajeo_jovenes": round(1000 * m["comidas_jov"] / m["ticks_jov"], 3) if m["ticks_jov"] else None,
            "forrajeo_experimentadas": round(1000 * m["comidas_exp"] / m["ticks_exp"], 3) if m["ticks_exp"] else None,
            "tiempo_tick_ms": round(self.tiempo_tick_ms, 2),
        }
        recursos.consumidas = 0
        self.evolucion.mutaciones_recientes = 0
        self._muestra = self._muestra_vacia()
        self.series.append(fila)
        self.evolucion.actualizar_vivas()
        return fila

    def resumen(self):
        """Cifras del panel principal."""
        vivas = list(self.criaturas.values())
        ultima = self.series[-1] if self.series else {}
        return {
            "tick": self.mundo.tick, "clima": self.mundo.estado_clima(), "vivas": len(vivas),
            "por_especie": {e: sum(1 for c in vivas if c.especie.identificador == e) for e in self.especies},
            "nacimientos": self.contadores["nacimientos"], "muertes": self.contadores["muertes"],
            "inmigrantes": self.contadores["inmigrantes"], "apareamientos": self.contadores["apareamientos"],
            "generacion_max": max((c.generacion for c in vivas), default=0),
            "generacion_media": round(float(np.mean([c.generacion for c in vivas])), 2) if vivas else 0,
            "esperanza_vida": round(float(np.mean(self.edades_muerte)), 2) if self.edades_muerte else None,
            "recursos": self.mundo.recursos.total_disponible(),
            "actividad_neuronal": round(float(self.tejido.n["tasa"].mean()), 2) if self.tejido.num_neuronas else 0,
            "diversidad": round(diversidad([c.genoma for c in vivas]), 4),
            "neuronas": int(self.tejido.num_neuronas), "sinapsis": int(self.tejido.num_sinapsis),
            "causas_muerte": dict(self.causas_muerte), "tiempo_tick_ms": round(self.tiempo_tick_ms, 2),
            "forrajeo_jovenes": ultima.get("forrajeo_jovenes"),
            "forrajeo_experimentadas": ultima.get("forrajeo_experimentadas"),
            "aprendizaje": self.config.aprendizaje, "evolucion": self.config.evolucion,
        }

    # ── Laboratorio ────────────────────────────────────────────────────────────────────────
    def fijar_aprendizaje(self, activo):
        self.config.aprendizaje = bool(activo)
        self.tejido.b["aprendizaje"][:] = 1.0 if activo else 0.0

    def fijar_multiplicador_aprendizaje(self, mult):
        """Escala la tasa de aprendizaje de todos los cerebros vivos (y de los que nazcan)."""
        anterior = self.config.multiplicador_aprendizaje or 1.0
        self.config.multiplicador_aprendizaje = float(mult)
        self.tejido.b["eta"] *= mult / anterior
        self.tejido.b["eta_hebbiana"] *= mult / anterior

    def fijar_ruido(self, mult):
        anterior = self.config.multiplicador_ruido or 1.0
        self.config.multiplicador_ruido = float(mult)
        self.tejido.n["ruido"] *= mult / anterior
        self.tejido._recalcular_indices()

    def estimular_neurona(self, criatura_id, indice_local, corriente):
        c = self.criaturas[criatura_id]
        self.tejido.n["corriente_usuario"][c.cerebro.registro.inicio + int(indice_local)] = float(corriente)

    def matar(self, criatura_id, causa="retirada"):
        c = self.criaturas.get(criatura_id)
        if c:
            self._morir(c, self.mundo.tick, causa)

    # ── Guardado ───────────────────────────────────────────────────────────────────────────
    def exportar(self):
        """Estado completo: (bytes .npz con los arrays del tejido, dict JSON con todo lo demás)."""
        arrays, meta_tejido = self.tejido.exportar()
        criaturas = []
        for c in self.criaturas.values():
            d = {k: getattr(c, k) for k in CAMPOS_CRIATURA}
            d.update(especie=c.especie.identificador, genoma=c.genoma.como_dict(), padres=list(c.padres),
                     musculos=c.musculos.tolist(), experiencias=list(c.experiencias),
                     ultimos_estimulos=c.ultimos_estimulos.tolist(), semilla_cerebro=c.cerebro.plan.semilla,
                     aprendizaje_cerebro=c.cerebro.aprendizaje)
            criaturas.append(d)
        meta = {
            "version": 1,
            "config": self.config.como_dict(),
            "rng": self.rng.bit_generator.state,
            "rng_tejido": self.tejido.rng.bit_generator.state,
            "tejido": meta_tejido,
            "mundo": self.mundo.exportar(),
            "especies": [e.como_dict() for e in self.especies.values()],
            "especie_activa": self.especie_activa,
            "criaturas": criaturas,
            "genealogia": self.evolucion.genealogia,
            "contadores": self.contadores,
            "edades_muerte": list(self.edades_muerte),
            "causas_muerte": self.causas_muerte,
            "series": list(self.series)[-1500:],
            "eventos": list(self.eventos),
            "muestra": self._muestra,
            "cambio_previo": getattr(self, "_cambio_previo", 0.0),
        }
        buffer = io.BytesIO()
        np.savez_compressed(buffer, **arrays)
        return buffer.getvalue(), json.loads(json.dumps(meta, default=_json_numpy))

    @classmethod
    def restaurar(cls, datos_npz, meta):
        """Reconstruye una simulación desde exportar(): mismo estado, mismos números aleatorios."""
        config = ConfigSimulacion.desde_dict(meta["config"])
        especies = [Especie.desde_dict(e) for e in meta["especies"]]
        sim = cls.__new__(cls)
        sim.config = config
        sim.rng = np.random.default_rng(config.semilla)
        sim.mundo = Ecosistema(config, np.random.default_rng(config.semilla))
        sim.mundo.rng = sim.rng
        sim.mundo.recursos.rng = sim.rng
        sim.mundo.importar(meta["mundo"])
        sim.rng.bit_generator.state = meta["rng"]
        sim.tejido = Tejido(dt=config.dt_neuronal)
        arrays = np.load(io.BytesIO(datos_npz))
        sim.tejido.importar({k: arrays[k] for k in arrays.files}, meta["tejido"])
        sim.tejido.rng.bit_generator.state = meta["rng_tejido"]
        sim.especies = {e.identificador: e for e in especies}
        sim.especie_activa = meta["especie_activa"]
        sim.criaturas = {}
        sim.evolucion = Evolucion(sim)
        sim.evolucion.genealogia = meta["genealogia"]
        sim.nacimientos_pendientes = []
        sim.eventos = deque(meta["eventos"], maxlen=400)
        sim.num_eventos = max((e.get("n", 0) for e in sim.eventos), default=0)
        sim.eventos_sin_guardar = []
        sim.experiencias_sin_guardar = []
        sim.series = deque(meta["series"], maxlen=4000)
        sim.contadores = meta["contadores"]
        sim.edades_muerte = deque(meta["edades_muerte"], maxlen=60)
        sim.causas_muerte = meta["causas_muerte"]
        sim._muestra = meta["muestra"]
        sim._cambio_previo = meta["cambio_previo"]
        sim.tiempo_tick_ms = 0.0
        for d in meta["criaturas"]:
            c = Criatura.__new__(Criatura)
            for k in CAMPOS_CRIATURA:
                setattr(c, k, d.get(k, 0) if k == "edad_inicial" else d[k])
            c.especie = sim.especies[d["especie"]]
            c.genoma = Genoma.desde_dict(d["genoma"])
            c.padres = tuple(d["padres"])
            c.musculos = np.array(d["musculos"])
            c.ultimos_estimulos = np.array(d["ultimos_estimulos"])
            c.experiencias = deque(d["experiencias"], maxlen=80)
            c.historial_rendimiento = [tuple(x) for x in d["historial_rendimiento"]]
            c.cerebro = Cerebro.restaurar(sim.tejido, plan_desde_genoma(c.genoma, d["semilla_cerebro"], config),
                                          c.identificador)
            sim.criaturas[c.identificador] = c
        return sim

    # ── Datos para la interfaz ─────────────────────────────────────────────────────────────
    def estado_mundo(self):
        return {
            "tick": self.mundo.tick, "clima": self.mundo.estado_clima(),
            "criaturas": [c.resumen(self.config) for c in self.criaturas.values()],
            "recursos": self.mundo.recursos.estado(),
        }


def _json_numpy(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(f"no serializable: {type(o)}")


def _main():
    p = argparse.ArgumentParser(description="NeuroLife sin interfaz gráfica")
    p.add_argument("--ticks", type=int, default=6000)
    p.add_argument("--semilla", type=int, default=42)
    p.add_argument("--sin-aprendizaje", action="store_true")
    p.add_argument("--sin-evolucion", action="store_true")
    p.add_argument("--poblacion", type=int, default=16)
    p.add_argument("--depredadores", type=int, default=0)
    p.add_argument("--cada", type=int, default=500, help="ticks entre líneas de informe")
    a = p.parse_args()
    cfg = ConfigSimulacion(semilla=a.semilla, aprendizaje=not a.sin_aprendizaje, evolucion=not a.sin_evolucion,
                           poblacion_inicial=a.poblacion, depredadores_iniciales=a.depredadores)
    sim = Simulacion(cfg)
    inicio = time.time()
    for i in range(1, a.ticks + 1):
        sim.tick()
        if i % a.cada == 0:
            r = sim.resumen()
            print(f"tick {i:6d} · día {r['clima']['dia']:3d} {r['clima']['estacion']:9s} · vivas {r['vivas']:3d} · "
                  f"nac {r['nacimientos']:4d} · muertes {r['muertes']:4d} · gen máx {r['generacion_max']:3d} · "
                  f"recursos {r['recursos']:5.0f} · {r['actividad_neuronal']:5.1f} Hz · "
                  f"{sim.tiempo_tick_ms:5.1f} ms/tick", flush=True)
    print(f"{a.ticks} ticks en {time.time() - inicio:.1f} s. Causas de muerte: {sim.causas_muerte}")


if __name__ == "__main__":
    _main()

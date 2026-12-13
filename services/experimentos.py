"""Experimentos del laboratorio: comparaciones sin interfaz, guardadas y repetibles.

Un experimento es una lista de condiciones (cada una, unos ajustes de ConfigSimulacion) que se
ejecutan con las MISMAS semillas, en procesos aparte para no frenar el mundo en directo. Como el
motor es determinista, repetir un experimento con la misma configuración da los mismos números;
cambiar las semillas permite comprobar que un resultado no depende de una sola réplica.

Las medidas salen de experiments/aprendizaje.py (vida media, supervivientes, consumos por ventana
de tiempo, cambio sináptico). No se estima ni se rellena nada.
"""

import threading
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import numpy as np

from experiments.aprendizaje import VENTANA, ejecutar_condicion

AJUSTES_PERMITIDOS = {
    "aprendizaje": bool, "evolucion": bool, "reproduccion": bool, "inmigracion": bool, "sequia": bool,
    "temperatura_ajuste": float, "regeneracion_recursos": float, "lluvia_probabilidad": float,
    "tasa_mutacion": float, "velocidad_reproduccion": float, "multiplicador_aprendizaje": float,
    "multiplicador_ruido": float, "poblacion_inicial": int, "depredadores_iniciales": int,
    "num_arbustos": int, "num_arboles": int,
}
LIMITES = {"replicas": (1, 12), "ticks": (500, 20000)}


def limpiar_ajustes(ajustes):
    """Solo se aceptan ajustes conocidos, con su tipo."""
    salida = {}
    for k, v in (ajustes or {}).items():
        if k not in AJUSTES_PERMITIDOS:
            raise ValueError(f"ajuste desconocido: {k}")
        tipo = AJUSTES_PERMITIDOS[k]
        salida[k] = (v in (True, "true", "1", 1, "on")) if tipo is bool else tipo(v)
    if "poblacion_inicial" in salida and not 2 <= salida["poblacion_inicial"] <= 30:
        raise ValueError("población inicial entre 2 y 30")
    return salida


def validar(definicion):
    d = dict(definicion)
    nombre = str(d.get("nombre", "")).strip()[:120]
    if not nombre:
        raise ValueError("el experimento necesita un nombre")
    condiciones = d.get("condiciones") or []
    if not 1 <= len(condiciones) <= 4:
        raise ValueError("entre 1 y 4 condiciones")
    conds = []
    for i, c in enumerate(condiciones):
        conds.append({"nombre": str(c.get("nombre") or f"Condición {i + 1}")[:60],
                      "ajustes": limpiar_ajustes(c.get("ajustes"))})
    replicas = int(d.get("replicas", 3))
    ticks = int(d.get("ticks", 3000))
    for clave, valor in (("replicas", replicas), ("ticks", ticks)):
        lo, hi = LIMITES[clave]
        if not lo <= valor <= hi:
            raise ValueError(f"{clave} entre {lo} y {hi}")
    return {"nombre": nombre, "descripcion": str(d.get("descripcion", ""))[:1000], "condiciones": conds,
            "replicas": replicas, "ticks": ticks, "semilla_base": int(d.get("semilla_base", 100))}


def _tarea(args):
    semilla, ajustes, ticks = args
    ajustes = dict(ajustes)
    aprendizaje = ajustes.pop("aprendizaje", True)
    return ejecutar_condicion(semilla, aprendizaje, ticks, ajustes)


def resumir(definicion, por_condicion):
    """Medias, desviaciones y comparación réplica a réplica con la primera condición."""
    salida = {"condiciones": [], "ventana_ticks": VENTANA}
    referencia = None
    for cond, resultados in zip(definicion["condiciones"], por_condicion):
        resultados = sorted(resultados, key=lambda r: r["semilla"])
        fila = {"nombre": cond["nombre"], "ajustes": cond["ajustes"], "replicas": resultados}
        for clave in ("vida_media", "supervivientes", "comidas", "bebidas"):
            v = np.array([r[clave] for r in resultados], dtype=float)
            fila[clave] = {"media": round(float(v.mean()), 3), "desviacion": round(float(v.std()), 3)}
        for clave in ("tasa_consumo", "tasa_comida", "tasa_bebida"):
            m = np.array([[np.nan if x is None else x for x in r[clave]] for r in resultados], dtype=float)
            fila[clave] = [None if np.all(np.isnan(col)) else round(float(np.nanmean(col)), 3) for col in m.T]
        if referencia is None:
            referencia = resultados
        else:
            fila["frente_a_primera"] = {
                clave: {"gana": int(sum(a[clave] > b[clave] for a, b in zip(resultados, referencia))),
                        "empata": int(sum(a[clave] == b[clave] for a, b in zip(resultados, referencia))),
                        "de": len(resultados)}
                for clave in ("vida_media", "comidas", "bebidas")}
        salida["condiciones"].append(fila)
    return salida


class Laboratorio:
    """Cola de experimentos. Uno a la vez, repartido en procesos."""

    def __init__(self, repo, procesos=4, al_cambiar=None):
        self.repo = repo
        self.procesos = max(1, int(procesos))
        self.al_cambiar = al_cambiar          # callback(id, estado, progreso) para la interfaz
        self._cerrojo = threading.Lock()
        self._en_curso = None
        self.progreso = {}

    def crear(self, definicion, usuario_id=None, ecosistema_id=None):
        d = validar(definicion)
        return self.repo.insertar("experimentos", {
            "usuario_id": usuario_id, "ecosistema_id": ecosistema_id, "nombre": d["nombre"],
            "descripcion": d["descripcion"], "tipo": "comparativo", "configuracion": d,
            "semilla": d["semilla_base"], "estado": "pendiente"})

    def repetir(self, experimento_id, semilla_base=None, usuario_id=None):
        """Crea una copia (mismas condiciones; mismas semillas salvo que se indiquen otras)."""
        e = self.repo.uno("experimentos", {"id": int(experimento_id)})
        if not e:
            raise KeyError("no existe el experimento")
        d = dict(e["configuracion"])
        if semilla_base is not None:
            d["semilla_base"] = int(semilla_base)
        d["nombre"] = f"{e['nombre']} · repetición"[:120]
        return self.crear(d, usuario_id, e.get("ecosistema_id"))

    def lanzar(self, experimento_id):
        with self._cerrojo:
            if self._en_curso is not None:
                raise RuntimeError("ya hay un experimento en marcha; espera a que termine")
            e = self.repo.uno("experimentos", {"id": int(experimento_id)})
            if not e:
                raise KeyError("no existe el experimento")
            self._en_curso = e["id"]
        self.repo.actualizar("experimentos", {"id": e["id"]}, {"estado": "en curso"})
        threading.Thread(target=self._ejecutar, args=(e,), daemon=True, name="neurolife-experimento").start()
        return e["id"]

    def _ejecutar(self, e):
        d = e["configuracion"]
        eid = e["id"]
        semillas = [d["semilla_base"] + i for i in range(d["replicas"])]
        tareas = [(s, c["ajustes"], d["ticks"]) for c in d["condiciones"] for s in semillas]
        total, hechas = len(tareas), 0
        inicio = time.time()
        self._avisar(eid, "en curso", 0, total)
        try:
            with ProcessPoolExecutor(max_workers=min(self.procesos, total)) as pool:
                resultados = []
                for r in pool.map(_tarea, tareas):
                    resultados.append(r)
                    hechas += 1
                    self._avisar(eid, "en curso", hechas, total)
            n = len(semillas)
            por_condicion = [resultados[i * n:(i + 1) * n] for i in range(len(d["condiciones"]))]
            resumen = resumir(d, por_condicion)
            resumen["segundos"] = round(time.time() - inicio, 1)
            self.repo.actualizar("experimentos", {"id": eid}, {
                "estado": "terminado", "resultados": resumen,
                "terminado": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
            self._avisar(eid, "terminado", total, total)
        except Exception as ex:
            self.repo.actualizar("experimentos", {"id": eid}, {
                "estado": "error", "resultados": {"error": f"{type(ex).__name__}: {ex}"}})
            self._avisar(eid, "error", hechas, total)
        finally:
            with self._cerrojo:
                self._en_curso = None

    def _avisar(self, eid, estado, hechas, total):
        self.progreso = {"id": eid, "estado": estado, "hechas": hechas, "total": total}
        if self.al_cambiar:
            try:
                self.al_cambiar(dict(self.progreso))
            except Exception:
                pass

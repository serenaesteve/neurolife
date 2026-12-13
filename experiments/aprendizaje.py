"""Fase 3 · Experimento comparativo: ¿aprenden de verdad las criaturas?

Mismo mundo, mismos genomas, mismos cerebros iniciales y mismas semillas; lo único que cambia
es si la plasticidad sináptica está activa. Sin reproducción ni inmigración: cada criatura vive
con el cerebro con el que nació y solo puede mejorar aprendiendo.

Medidas por réplica:
  · vida media (ticks) y supervivientes al final
  · consumos (comer + beber con éxito) por cada 1000 ticks-criatura, por ventanas de tiempo:
    si el aprendizaje sirve, con él la tasa debería subir con la experiencia y separarse de la
    condición sin aprendizaje
  · cambio sináptico total

    python -m experiments.aprendizaje --replicas 6 --ticks 6000
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from config import ConfigSimulacion  # noqa: E402

VENTANA = 1000


def ejecutar_condicion(semilla, aprendizaje, ticks=6000, ajustes=None):
    """Una réplica. Devuelve un diccionario con las medidas (todas calculadas, ninguna estimada)."""
    from engine.simulation import Simulacion

    datos = {"semilla": semilla, "poblacion_inicial": 16, "reproduccion": False, "inmigracion": False,
             "aprendizaje": aprendizaje, **(ajustes or {})}
    cfg = ConfigSimulacion.desde_dict(datos)
    sim = Simulacion(cfg)
    nacidas = {c.identificador: c for c in sim.criaturas.values()}
    previo = {k: (0, 0) for k in nacidas}
    ventanas = max(1, ticks // VENTANA)
    consumos = np.zeros(ventanas)
    comidas_v = np.zeros(ventanas)
    bebidas_v = np.zeros(ventanas)
    ticks_vivos = np.zeros(ventanas)
    inicio = time.time()
    for t in range(ticks):
        if not sim.criaturas:
            break
        sim.tick()
        v = min(t // VENTANA, ventanas - 1)
        ticks_vivos[v] += len(sim.criaturas)
        for c in sim.criaturas.values():
            com, beb = c.estadisticas["comidas"], c.estadisticas["bebidas"]
            pc, pb = previo[c.identificador]
            comidas_v[v] += com - pc
            bebidas_v[v] += beb - pb
            previo[c.identificador] = (com, beb)
    consumos = comidas_v + bebidas_v
    vidas = [c.vivido for c in nacidas.values()]
    cambio = float(sum(c.cerebro.cambio_sinaptico_total() for c in sim.criaturas.values())) if sim.criaturas else None
    return {
        "semilla": semilla, "aprendizaje": aprendizaje, "ticks": ticks,
        "vida_media": float(np.mean(vidas)), "supervivientes": len(sim.criaturas),
        "tasa_consumo": [float(1000 * c / tv) if tv else None for c, tv in zip(consumos, ticks_vivos)],
        "tasa_comida": [float(1000 * c / tv) if tv else None for c, tv in zip(comidas_v, ticks_vivos)],
        "tasa_bebida": [float(1000 * c / tv) if tv else None for c, tv in zip(bebidas_v, ticks_vivos)],
        "comidas": int(comidas_v.sum()), "bebidas": int(bebidas_v.sum()),
        "causas_muerte": sim.causas_muerte, "cambio_sinaptico_supervivientes": cambio,
        "segundos": round(time.time() - inicio, 1),
    }


def comparar(replicas, ticks, ajustes=None, procesos=8, semilla_base=100):
    tareas = [(semilla_base + i, ap, ticks, ajustes) for i in range(replicas) for ap in (True, False)]
    with ProcessPoolExecutor(max_workers=procesos) as pool:
        resultados = list(pool.map(_tarea, tareas))
    return resultados


def _tarea(args):
    return ejecutar_condicion(*args)


def resumir(resultados):
    con = [r for r in resultados if r["aprendizaje"]]
    sin = [r for r in resultados if not r["aprendizaje"]]
    con.sort(key=lambda r: r["semilla"])
    sin.sort(key=lambda r: r["semilla"])

    def media(lista, clave):
        v = [r[clave] for r in lista]
        return float(np.mean(v)), float(np.std(v))

    resumen = {"replicas": len(con)}
    for clave in ("vida_media", "supervivientes", "comidas", "bebidas"):
        resumen[clave] = {"con": media(con, clave), "sin": media(sin, clave),
                          "gana_con": int(sum(a[clave] > b[clave] for a, b in zip(con, sin))),
                          "empates": int(sum(a[clave] == b[clave] for a, b in zip(con, sin)))}
    for clave in ("tasa_consumo", "tasa_comida", "tasa_bebida"):
        filas = {}
        for nombre, lista in (("con", con), ("sin", sin)):
            matriz = np.array([[np.nan if x is None else x for x in r[clave]] for r in lista], dtype=float)
            filas[nombre] = [None if np.all(np.isnan(col)) else round(float(np.nanmean(col)), 3) for col in matriz.T]
        resumen[clave] = filas
    return resumen


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--replicas", type=int, default=6)
    p.add_argument("--ticks", type=int, default=6000)
    p.add_argument("--procesos", type=int, default=8)
    p.add_argument("--semilla-base", type=int, default=100)
    p.add_argument("--salida", default=str(RAIZ / "experiments" / "resultados" / "aprendizaje.json"))
    a = p.parse_args()
    inicio = time.time()
    resultados = comparar(a.replicas, a.ticks, procesos=a.procesos, semilla_base=a.semilla_base)
    resumen = resumir(resultados)
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    Path(a.salida).write_text(json.dumps({"resumen": resumen, "replicas": resultados}, indent=1, ensure_ascii=False))
    print(json.dumps(resumen, indent=1, ensure_ascii=False))
    print(f"{len(resultados)} simulaciones en {time.time() - inicio:.0f} s → {a.salida}")


if __name__ == "__main__":
    main()

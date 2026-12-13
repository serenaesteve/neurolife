"""Fase 3 · Medidas de conducta por edad: qué cambia con la experiencia.

Para cada criatura y tick se anota el contexto (qué percibe) y lo que hace. Por ventanas de edad
se calcula, con y sin aprendizaje (mismas semillas):

  orientación     cuando la comida se ve solo a un lado, fracción de giros hacia ella
  comer·contacto  P(intentar comer | toca comida)
  beber·contacto  P(intentar beber | toca agua y tiene sed > 0,3)
  intentos vacíos P(comer o beber sin nada que comer o beber delante)
  consumo         comidas + bebidas con éxito por 1000 ticks

    python -m experiments.conducta --replicas 6 --ticks 6000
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
from engine.anatomy import INDICE_CANAL as C  # noqa: E402

VENTANA_EDAD = 1000
MEDIDAS = ("orientacion", "comer_contacto", "beber_contacto", "intentos_vacios", "consumo")


def medir(semilla, aprendizaje, ticks=6000, ajustes=None):
    from engine.simulation import Simulacion

    cfg = ConfigSimulacion.desde_dict({"semilla": semilla, "reproduccion": False, "inmigracion": False,
                                       "aprendizaje": aprendizaje, **(ajustes or {})})
    sim = Simulacion(cfg)
    nv = ticks // VENTANA_EDAD + 1
    acum = {m: np.zeros((nv, 2)) for m in MEDIDAS}   # [aciertos, casos] por ventana de edad
    previo = {}
    for _ in range(ticks):
        if not sim.criaturas:
            break
        antes = {c.identificador: (c.angulo, c.ultimos_estimulos.copy(), c.sed,
                                   c.estadisticas["comidas"] + c.estadisticas["bebidas"])
                 for c in sim.criaturas.values()}
        sim.tick()
        for c in sim.criaturas.values():
            if c.identificador not in antes:
                continue
            a0, e, sed, consumo0 = antes[c.identificador]
            v = min(c.vivido // VENTANA_EDAD, nv - 1)
            acc = c.accion
            # orientación
            if acc in ("explorar", "girar", "chocar"):
                giro = (c.angulo - a0 + np.pi) % (2 * np.pi) - np.pi
                for lado, signo in (("izq", 1), ("der", -1)):
                    otro = "der" if lado == "izq" else "izq"
                    if (e[C[f"vista·comida·{lado}"]] > 0.05 and e[C["vista·comida·centro"]] < 0.02
                            and e[C[f"vista·comida·{otro}"]] < 0.02 and abs(giro) > 0.02):
                        acum["orientacion"][v] += (signo * giro > 0, 1)
            toca_comida = e[C["tacto·comida"]] > 0
            toca_agua = e[C["tacto·agua"]] > 0
            if toca_comida:
                acum["comer_contacto"][v] += (acc.startswith("comer"), 1)
            if toca_agua and sed > 0.3:
                acum["beber_contacto"][v] += (acc.startswith("beber"), 1)
            if not toca_comida and not toca_agua:
                acum["intentos_vacios"][v] += (acc in ("comer·vacío", "beber·vacío"), 1)
            consumo = c.estadisticas["comidas"] + c.estadisticas["bebidas"]
            acum["consumo"][v] += (consumo - consumo0, 1)
    resultado = {m: [None if n == 0 else round(float(a / n) * (1000 if m == "consumo" else 1), 4) for a, n in acum[m]]
                 for m in MEDIDAS}
    resultado["casos"] = {m: [int(n) for _, n in acum[m]] for m in MEDIDAS}
    return {"semilla": semilla, "aprendizaje": aprendizaje, **resultado}


def _tarea(a):
    return medir(*a)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--replicas", type=int, default=6)
    p.add_argument("--ticks", type=int, default=6000)
    p.add_argument("--semilla-base", type=int, default=300)
    p.add_argument("--salida", default=str(RAIZ / "experiments" / "resultados" / "conducta.json"))
    a = p.parse_args()
    inicio = time.time()
    tareas = [(a.semilla_base + i, ap, a.ticks) for i in range(a.replicas) for ap in (True, False)]
    with ProcessPoolExecutor(max_workers=8) as pool:
        res = list(pool.map(_tarea, tareas))
    resumen = {}
    for m in MEDIDAS:
        for ap in (True, False):
            filas = [r[m] for r in res if r["aprendizaje"] == ap]
            matriz = np.array([[np.nan if x is None else x for x in f] for f in filas], dtype=float)
            resumen.setdefault(m, {})["con" if ap else "sin"] = [
                None if np.all(np.isnan(col)) else round(float(np.nanmean(col)), 4) for col in matriz.T]
    Path(a.salida).parent.mkdir(parents=True, exist_ok=True)
    Path(a.salida).write_text(json.dumps({"resumen": resumen, "replicas": res}, indent=1, ensure_ascii=False))
    for m in MEDIDAS:
        print(f"{m:16s} con: {resumen[m]['con']}\n{'':16s} sin: {resumen[m]['sin']}")
    print(f"{len(res)} simulaciones en {time.time() - inicio:.0f} s → {a.salida}")


if __name__ == "__main__":
    main()

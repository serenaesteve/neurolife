"""Fase 2 · Banco operante: un solo cerebro, una tarea, con y sin aprendizaje.

Antes de soltar a las criaturas en el mundo, conviene comprobar en condiciones controladas que
la regla R-STDP (STDP + dopamina) puede cambiar una conducta. El banco aísla un cerebro real de
criatura (el mismo plan, las mismas regiones y los mismos parámetros que en el mundo) y le
plantea una tarea de condicionamiento operante:

  · En cada ensayo se le enciende la vista de comida a un lado (izquierda o derecha, al azar)
    y una señal de hambre moderada.
  · Se lee la actividad de sus músculos de giro durante 5 ventanas de 20 ms.
  · Girar hacia el lado de la comida da recompensa (+0,5); girar hacia el otro, castigo (−0,3).
    La recompensa entra por la vía de la dopamina, nunca tocando los pesos directamente.
  · Entre ensayos, 100 ms sin estímulo.

Medida: fracción de ventanas con giro hacia la comida, por bloques de ensayos. Con las mismas
semillas, la condición sin aprendizaje usa el mismo cerebro inicial y los mismos lados.

    python -m experiments.banco_operante --replicas 8 --ensayos 300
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

VENTANAS_POR_ENSAYO = 5
BLOQUES = 5


def ensayar(semilla, aprendizaje, ensayos):
    from engine.anatomy import CANALES, INDICE_ACCION as A, INDICE_CANAL as C
    from engine.creature import especies_iniciales, plan_desde_genoma
    from engine.genetics import Genoma
    from neuroscience.brain import Cerebro
    from neuroscience.tejido import Tejido

    rng = np.random.default_rng(semilla)
    especie = especies_iniciales()[0]
    genoma = Genoma.aleatorio(rng, especie.genes_base, especie.dispersion, especie.mapa_base)
    plan = plan_desde_genoma(genoma, semilla)
    tejido = Tejido(dt=1.0, semilla=semilla)
    cerebro = Cerebro(tejido, plan, aprendizaje=aprendizaje)
    por_accion = plan.neuronas_por_accion
    lados = np.random.default_rng(semilla + 10_000).integers(2, size=ensayos)   # igual en las dos condiciones

    musculos = np.zeros(len(A))
    aciertos = []
    for lado in lados:
        estimulo = np.zeros(len(CANALES))
        estimulo[C["hambre"]] = 0.5
        estimulo[C["vista·comida·izq" if lado == 0 else "vista·comida·der"]] = 0.6
        recompensa, bien = 0.0, 0
        for _ in range(VENTANAS_POR_ENSAYO):
            cerebro.fijar_estimulos(estimulo)
            cerebro.fijar_recompensa(recompensa)
            tejido.paso(20)
            actividad = cerebro.actividad_motora(tejido.leer_y_reiniciar_cuentas())
            musculos = 0.5 * musculos + 0.5 * np.minimum(1.0, actividad / (1.5 * por_accion))
            giro = musculos[A["girar·izq"]] - musculos[A["girar·der"]]
            hacia = giro > 0 if lado == 0 else giro < 0
            recompensa = (0.5 if hacia else -0.3) if abs(giro) > 0.05 else 0.0
            bien += int(hacia)
        aciertos.append(bien / VENTANAS_POR_ENSAYO)
        reposo = np.zeros(len(CANALES))
        reposo[C["hambre"]] = 0.5
        cerebro.fijar_estimulos(reposo)
        cerebro.fijar_recompensa(0.0)
        tejido.paso(100)
        tejido.leer_y_reiniciar_cuentas()
    q = max(1, ensayos // BLOQUES)
    return {"semilla": semilla, "aprendizaje": aprendizaje,
            "bloques": [round(float(np.mean(aciertos[i:i + q])), 4) for i in range(0, q * BLOQUES, q)],
            "cambio_sinaptico": round(cerebro.cambio_sinaptico_total(), 3)}


def _tarea(args):
    return ensayar(*args)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--replicas", type=int, default=8)
    p.add_argument("--ensayos", type=int, default=300)
    p.add_argument("--semilla-base", type=int, default=1)
    p.add_argument("--salida", default=str(RAIZ / "experiments" / "resultados" / "banco_operante.json"))
    a = p.parse_args()
    semillas = [a.semilla_base + i for i in range(a.replicas)]
    tareas = [(s, ap, a.ensayos) for s in semillas for ap in (True, False)]
    inicio = time.time()
    with ProcessPoolExecutor() as ex:
        resultados = list(ex.map(_tarea, tareas))
    con = np.array([r["bloques"] for r in resultados if r["aprendizaje"]])
    sin = np.array([r["bloques"] for r in resultados if not r["aprendizaje"]])
    dif = con - sin
    resumen = {
        "con_aprendizaje": con.mean(0).round(4).tolist(),
        "sin_aprendizaje": sin.mean(0).round(4).tolist(),
        "diferencia_media": dif.mean(0).round(4).tolist(),
        "diferencia_error": (dif.std(0, ddof=1) / np.sqrt(len(dif))).round(4).tolist() if len(dif) > 1 else None,
        "replicas_a_favor": [int((dif[:, b] > 0).sum()) for b in range(dif.shape[1])],
    }
    salida = {"replicas": a.replicas, "ensayos": a.ensayos, "bloques": BLOQUES, "resumen": resumen,
              "detalle": resultados, "segundos": round(time.time() - inicio, 1)}
    Path(a.salida).write_text(json.dumps(salida, ensure_ascii=False, indent=1))
    print(f"aciertos por bloque (con):  {resumen['con_aprendizaje']}")
    print(f"aciertos por bloque (sin):  {resumen['sin_aprendizaje']}")
    print(f"diferencia ± error:         {resumen['diferencia_media']} ± {resumen['diferencia_error']}")
    print(f"réplicas a favor:           {resumen['replicas_a_favor']} de {a.replicas}")
    print(f"guardado en {a.salida} ({salida['segundos']} s)")


if __name__ == "__main__":
    main()

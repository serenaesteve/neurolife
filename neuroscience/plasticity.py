"""Aplicación de la plasticidad sináptica y homeostasis.

Tres reglas conviven:

* **Hebbiana (STDP pura):** Δw = η_h · ΔSTDP, en el momento. La usan las sinapsis de la región de
  memoria y las que llegan a ella: asocian lo que ocurre a la vez, sin necesidad de recompensa.
* **Modulada (R-STDP):** el cambio STDP no se aplica, se acumula en una traza de elegibilidad
  e que decae con τ_e. El peso cambia según Δw = η · (D − D̄) · e · dt. Solo lo que contribuyó a
  una acción poco antes de una recompensa (o castigo) se refuerza (o debilita). Resuelve el
  problema de la recompensa diferida (Izhikevich, 2007; Frémaux y Gerstner, 2016).
* **Normalización sináptica (homeostasis):** si la suma de pesos plásticos excitadores que
  recibe una neurona supera su presupuesto, se escalan todos a la baja (competencia
  heterosináptica, Turrigiano 2008). Evita que una neurona acapare toda la red.

Si el aprendizaje está desactivado en un cerebro, sus trazas se siguen calculando (para que la
visualización sea real) pero ningún peso cambia.
"""

import numpy as np

from .synapse import HEBBIANA, MODULADA


def aplicar_stdp(s, b, indices, delta):
    """Reparte los cambios STDP de un paso según el tipo de plasticidad de cada sinapsis."""
    if indices.size == 0:
        return
    tipo = s["plasticidad"][indices]
    hebb = tipo == HEBBIANA
    if hebb.any():
        k = indices[hebb]
        cerebro = s["red"][k]
        cambio = b["eta_hebbiana"][cerebro] * b["aprendizaje"][cerebro] * delta[hebb] * b["madurez"][cerebro]
        _sumar_peso(s, k, cambio)
    mod = tipo == MODULADA
    if mod.any():
        s["elegibilidad"][indices[mod]] += delta[mod]


def aplicar_modulacion(s, b, indices_modulados, cerebro, modulacion, dt):
    """Aplica Δw = η·(D−D̄)·e·dt a todas las sinapsis moduladas.

    cerebro: índice de red de cada sinapsis de indices_modulados (precalculado por el tejido).
    """
    if indices_modulados.size == 0:
        return
    factor = b["eta"][cerebro] * b["aprendizaje"][cerebro] * modulacion[cerebro] * dt
    activos = factor != 0.0
    if not activos.any():
        return
    k = indices_modulados[activos]
    _sumar_peso(s, k, factor[activos] * s["elegibilidad"][k])


def _sumar_peso(s, k, cambio):
    nuevo = np.clip(s["peso"][k] + cambio, 0.0, s["peso_max"][k])
    s["cambio_acumulado"][k] += np.abs(nuevo - s["peso"][k])
    s["peso"][k] = nuevo


def normalizar(s, n, indices_plasticos, num_neuronas):
    """Escala las entradas plásticas excitadoras de cada neurona que supere su presupuesto."""
    if indices_plasticos.size == 0:
        return
    k = indices_plasticos[n["signo"][s["pre"][indices_plasticos]] > 0]
    if k.size == 0:
        return
    post = s["post"][k]
    suma = np.bincount(post, weights=s["peso"][k], minlength=num_neuronas)
    presupuesto = n["presupuesto_sinaptico"]
    exceso = suma > presupuesto
    if not exceso.any():
        return
    escala = np.ones(num_neuronas)
    escala[exceso] = presupuesto[exceso] / suma[exceso]
    s["peso"][k] *= escala[post]

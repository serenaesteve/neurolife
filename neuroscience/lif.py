"""Modelo Leaky Integrate-and-Fire (LIF), vectorizado con NumPy.

Ecuación de membrana (integrada con Euler explícito, paso dt):

    τ_m · dv/dt = −(v − v_reposo) + R·(I_ext + I_lenta)  (fuga + corriente externa y NMDA)
    v ← v + Σ_sinapsis signo·w                          (saltos por impulsos que llegan)
    v ← v + σ·√dt·ξ,  ξ ~ N(0,1)                         (ruido de membrana)

Si v ≥ umbral + a, la neurona dispara: v ← v_reinicio, entra en refractario durante t_ref y su
adaptación a sube en Δa (con lo que un estímulo sostenido acaba provocando menos impulsos:
habituación). Durante el refractario la membrana queda fijada en v_reinicio e ignora entradas.
La adaptación decae exponencialmente con τ_a.
"""

import math

import numpy as np

V_MINIMO = -90.0   # suelo físico: el potencial de inversión del cloro/potasio limita la hiperpolarización


def preparar_constantes(n, dt):
    """Precalcula los factores que dependen de dt (se recalculan al reconstruir el tejido)."""
    n["factor_fuga"] = dt / n["tau_membrana"]
    n["decaimiento_adaptacion"] = np.exp(-dt / n["tau_adaptacion"])


def integrar(n, entrada_sinaptica, dt, rng):
    """Avanza todas las neuronas un paso y devuelve la máscara booleana de las que disparan.

    n: diccionario de vectores de estado (ver Tejido).
    entrada_sinaptica: saltos de potencial (mV) que llegan en este paso por sinapsis.
    """
    v = n["v"]
    refractaria = n["cuenta_refractaria"] > 0
    corriente = n["corriente_ext"] + n["corriente_usuario"] + n["corriente_base"] + n["corriente_lenta"]

    # Fuga hacia el reposo + corriente externa (Euler)
    v += n["factor_fuga"] * (n["v_reposo"] - v + n["resistencia"] * corriente)
    # Impulsos que llegan por las sinapsis (modelo de sinapsis de corriente instantánea)
    v += entrada_sinaptica
    # Ruido de membrana
    if n["hay_ruido"]:
        v += n["ruido"] * math.sqrt(dt) * rng.standard_normal(v.shape[0])
    np.maximum(v, V_MINIMO, out=v)

    # Periodo refractario: la membrana queda fijada y la cuenta atrás baja
    if refractaria.any():
        v[refractaria] = n["v_reinicio"][refractaria]
        n["cuenta_refractaria"][refractaria] -= 1

    # Disparo
    disparo = (v >= n["umbral"] + n["adaptacion"]) & ~refractaria
    if disparo.any():
        v[disparo] = n["v_reinicio"][disparo]
        n["cuenta_refractaria"][disparo] = n["refractario"][disparo]
        n["adaptacion"][disparo] += n["adaptacion_incremento"][disparo]

    # Recuperación de la adaptación
    n["adaptacion"] *= n["decaimiento_adaptacion"]
    return disparo


def tiempo_hasta_disparo(corriente, p, dt=None):
    """Tiempo analítico (ms) desde v_reinicio hasta el umbral con corriente constante, sin ruido.

    Sirve para validar la integración numérica en las pruebas. Devuelve inf si la corriente no
    basta para alcanzar el umbral (v_reposo + R·I ≤ umbral).
    """
    v_inf = p.v_reposo + p.resistencia * corriente
    if v_inf <= p.umbral:
        return math.inf
    return p.tau_membrana * math.log((v_inf - p.v_reinicio) / (v_inf - p.umbral))


def frecuencia_teorica(corriente, p):
    """Frecuencia (Hz) del LIF con corriente constante: 1 / (t_ref + t_disparo)."""
    t = tiempo_hasta_disparo(corriente, p)
    return 0.0 if math.isinf(t) else 1000.0 / (p.refractario + t)

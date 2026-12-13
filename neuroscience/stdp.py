"""Plasticidad dependiente del instante de los impulsos (STDP), versión con trazas.

Cada neurona lleva dos trazas que decaen exponencialmente:

    x_pre  (τ+): sube 1 cada vez que la neurona dispara; recuerda «hace poco disparé» como origen
    y_post (τ−): igual, pero usada cuando la neurona actúa como destino

Cuando dispara la neurona destino j, cada sinapsis i→j se refuerza en A+ · x_pre[i]
(el origen disparó antes: causa probable → potenciación a largo plazo, LTP).
Cuando dispara la neurona origen i, cada sinapsis i→j se debilita en A− · y_post[j]
(el destino disparó antes: no fue causa → depresión a largo plazo, LTD).

Con impulsos aislados esto reproduce la ventana clásica de Bi y Poo (1998):

    Δw(Δt) = +A+ · exp(−Δt/τ+)   si Δt = t_post − t_pre > 0
    Δw(Δt) = −A− · exp( Δt/τ−)   si Δt < 0
"""

import math

import numpy as np


def decaer_trazas(n, decaimiento_mas, decaimiento_menos):
    n["x_pre"] *= decaimiento_mas
    n["y_post"] *= decaimiento_menos


def sumar_impulsos_a_trazas(n, cuales):
    n["x_pre"][cuales] += 1.0
    n["y_post"][cuales] += 1.0


def calcular_cambios(s, n, entrantes, salientes):
    """Cambios STDP de este paso.

    entrantes: sinapsis plásticas cuya neurona destino acaba de disparar (→ LTP).
    salientes: sinapsis plásticas cuya neurona origen acaba de disparar (→ LTD).
    Las trazas deben haberse decaído ya y todavía no incluir los impulsos de este paso.
    Devuelve (índices únicos, cambio total de cada uno).
    """
    if entrantes.size == 0 and salientes.size == 0:
        return entrantes, np.zeros(0)
    ltp = s["a_mas"][entrantes] * n["x_pre"][s["pre"][entrantes]]
    ltd = -s["a_menos"][salientes] * n["y_post"][s["post"][salientes]]
    indices = np.concatenate([entrantes, salientes])
    delta = np.concatenate([ltp, ltd])
    if entrantes.size and salientes.size:
        # Si origen y destino disparan en el mismo paso, la sinapsis aparece dos veces
        indices, inversa = np.unique(indices, return_inverse=True)
        delta = np.bincount(inversa, weights=delta)
    return indices, delta


def ventana(delta_t, a_mas=1.0, a_menos=1.05, tau_mas=20.0, tau_menos=20.0):
    """Ventana teórica de STDP para un par de impulsos separados delta_t = t_post − t_pre (ms)."""
    if delta_t > 0:
        return a_mas * math.exp(-delta_t / tau_mas)
    if delta_t < 0:
        return -a_menos * math.exp(delta_t / tau_menos)
    return 0.0

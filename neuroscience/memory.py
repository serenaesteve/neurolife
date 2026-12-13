"""Memoria: qué mecanismos la implementan y cómo medirla.

NeuroLife no guarda «recuerdos» en una tabla. La memoria de una criatura es el estado de su red:

* **Corto plazo — actividad persistente.** La región de memoria es un grupo de neuronas
  excitadoras lentas (τ_m largo) conectadas entre sí, con buena parte de su entrada por una
  corriente lenta de tipo NMDA (τ = 100 ms). Un estímulo breve la enciende y la propia
  recurrencia mantiene la actividad entre 0,1 y 0,5 s después de que el estímulo desaparece;
  las inhibidoras locales y la adaptación acaban apagándola (Wang, 2001, versión mínima).
* **Largo plazo — pesos sinápticos.** Lo aprendido por STDP y R-STDP queda en los pesos y
  dura toda la vida de la criatura.
* **Asociativa.** Las sinapsis hebbianas hacia y dentro de la memoria refuerzan las parejas de
  estímulos que aparecen juntos: tras la asociación, uno solo reactiva parte del patrón del otro.
* **Estímulo-recompensa.** Las sinapsis plásticas de neuronas sensoriales a neuronas de
  recompensa (ver neuromodulation.py).
* **Habituación.** Las neuronas sensoriales tienen adaptación del umbral con recuperación lenta:
  un estímulo que se repite o se mantiene provoca cada vez menos impulsos, y uno nuevo no.
* **Reconocimiento de situaciones repetidas.** Medido como similitud entre el patrón actual de la
  región de memoria y su patrón medio reciente (familiaridad, ver `familiaridad`).
"""

import numpy as np

from .neuron import ParametrosLIF

# Parámetros por defecto de cada población relacionada con la memoria
PARAMETROS_MEMORIA = ParametrosLIF(tau_membrana=40.0, ruido=1.2, corriente_base=2.0,
                                   adaptacion_incremento=0.15, tau_adaptacion=1500.0, fraccion_lenta=0.8)
PESO_RECURRENTE = 5.0        # mV entre neuronas de memoria: basta para sostenerse unos cientos de ms
PESO_INHIBICION_MEMORIA = 3.0
PARAMETROS_MEMORIA_INHIBIDORA = ParametrosLIF(tau_membrana=10.0, ruido=1.0, corriente_base=6.0)


def parametros_sensoriales(habituacion):
    """Neuronas sensoriales rápidas, con adaptación lenta (habituación) regulada por el genoma."""
    return ParametrosLIF(tau_membrana=10.0, ruido=1.0, adaptacion_incremento=habituacion,
                         tau_adaptacion=1500.0)


def tasa_media(impulsos, dt, desde=None, hasta=None):
    """Frecuencia media (Hz) de una matriz de impulsos (pasos × neuronas) en una ventana."""
    trozo = impulsos[desde:hasta]
    if trozo.size == 0:
        return 0.0
    return float(trozo.mean() * 1000.0 / dt)


def duracion_persistencia(impulsos, dt, fin_estimulo, ventana=20, umbral_hz=5.0):
    """Cuánto tiempo (ms) sigue activa la población tras retirar el estímulo.

    Recorre ventanas de `ventana` pasos desde fin_estimulo y devuelve el tiempo hasta la primera
    ventana cuya frecuencia media cae por debajo de umbral_hz.
    """
    total = impulsos.shape[0]
    t = fin_estimulo
    while t + ventana <= total:
        if tasa_media(impulsos, dt, t, t + ventana) < umbral_hz:
            return (t - fin_estimulo) * dt
        t += ventana
    return (total - fin_estimulo) * dt


def familiaridad(patron_actual, patron_medio):
    """Similitud coseno (0-1) entre la actividad actual y la habitual: 1 = situación conocida."""
    a = np.asarray(patron_actual, dtype=float)
    b = np.asarray(patron_medio, dtype=float)
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))

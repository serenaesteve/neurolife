"""Neuromodulación dopaminérgica.

Cada cerebro tiene un pequeño grupo de neuronas de recompensa (análogas al área tegmental
ventral). Disparan de forma tónica a baja frecuencia. El cuerpo convierte lo que le pasa en una
corriente para ellas:

    recompensa > 0 (comer con hambre, beber con sed, refugiarse ante un peligro…) → ráfaga
    recompensa < 0 (daño, dolor)                                                   → pausa

La dopamina D de ese cerebro es la concentración que dejan sus impulsos: cada impulso libera una
cantidad fija y D decae con τ_D. Lo que modula el aprendizaje no es D, sino su desviación respecto
a una línea base lenta (D − D̄): una recompensa constante y esperada deja de enseñar, y una pausa
por debajo de lo habitual enseña en sentido contrario (Schultz, 1998; Izhikevich, 2007).

Además, las propias neuronas de recompensa reciben sinapsis plásticas desde las sensoriales: si
un estímulo precede a menudo a la recompensa, acaba provocando dopamina por sí solo
(asociación estímulo-recompensa, condicionamiento de segundo orden).
"""

import numpy as np

CORRIENTE_TONICA = 13.0      # mV: bajo el umbral; con el ruido da un disparo de fondo de pocos Hz
GANANCIA_RECOMPENSA = 24.0   # mV por unidad de recompensa


def corriente_para_recompensa(recompensa):
    """Corriente que reciben las neuronas de recompensa para una señal de recompensa dada."""
    return CORRIENTE_TONICA + GANANCIA_RECOMPENSA * np.clip(recompensa, -1.0, 2.0)


def actualizar(b, impulsos_dopaminergicos, decaimiento_d, decaimiento_base, liberacion):
    """Actualiza la dopamina de cada cerebro y devuelve la señal moduladora D − D̄.

    b: vectores por cerebro («dopamina», «dopamina_base»).
    impulsos_dopaminergicos: impulsos de neuronas de recompensa en este paso, por cerebro.
    """
    d = b["dopamina"]
    d *= decaimiento_d
    d += liberacion * impulsos_dopaminergicos
    b["dopamina_base"] += (d - b["dopamina_base"]) * (1.0 - decaimiento_base)
    return d - b["dopamina_base"]

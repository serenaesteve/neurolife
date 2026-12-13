"""Motor neuronal bioinspirado de NeuroLife: redes de impulsos LIF con STDP y dopamina.

No depende de nada del ecosistema: se puede usar y probar por separado.
"""

from .brain import Cerebro, PlanCerebro
from .neuron import EspecNeurona, Neurona, ParametrosLIF
from .synapse import EspecSinapsis, Sinapsis
from .tejido import Tejido

__all__ = ["Cerebro", "EspecNeurona", "EspecSinapsis", "Neurona", "ParametrosLIF", "PlanCerebro", "Sinapsis",
           "Tejido"]

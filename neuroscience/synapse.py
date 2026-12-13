"""Sinapsis: conexiones dirigidas entre neuronas con peso, retraso y tipo de plasticidad.

Como las neuronas, las sinapsis viven en vectores del `Tejido` (formato disperso: una entrada
por conexión existente, nunca una matriz densa N×N). `Sinapsis` es una vista de una de ellas.

El signo de la conexión lo decide la neurona de origen (principio de Dale): una neurona
excitadora solo excita y una inhibidora solo inhibe. El peso guardado es siempre ≥ 0 y el
efecto en la neurona destino es signo(origen) · peso, en mV.
"""

from dataclasses import dataclass

# Tipo de plasticidad de cada sinapsis
FIJA = 0          # no cambia durante la vida (p. ej. inhibición local)
HEBBIANA = 1      # STDP sin supervisión: cambia según el orden de los impulsos
MODULADA = 2      # STDP con trazas de elegibilidad + dopamina (R-STDP)

NOMBRES_PLASTICIDAD = {FIJA: "fija", HEBBIANA: "hebbiana (STDP)", MODULADA: "modulada por dopamina (R-STDP)"}


@dataclass
class EspecSinapsis:
    origen: int            # índice local de la neurona de origen dentro de su red
    destino: int           # índice local de la neurona destino
    peso: float            # fuerza inicial (mV de salto en el destino)
    retraso: float = 1.0   # retraso de transmisión (ms)
    plasticidad: int = FIJA
    peso_max: float = 10.0


class Sinapsis:
    """Vista de una sinapsis del tejido."""

    def __init__(self, tejido, indice_global):
        self._t = tejido
        self._k = indice_global

    @property
    def origen(self):
        return int(self._t.s["pre"][self._k])

    @property
    def destino(self):
        return int(self._t.s["post"][self._k])

    @property
    def peso(self):
        return float(self._t.s["peso"][self._k])

    @peso.setter
    def peso(self, valor):
        self._t.s["peso"][self._k] = max(0.0, min(valor, self._t.s["peso_max"][self._k]))

    @property
    def peso_efectivo(self):
        """Peso con signo: positivo si excita, negativo si inhibe."""
        return float(self._t.n["signo"][self.origen] * self._t.s["peso"][self._k])

    @property
    def retraso(self):
        return float(self._t.s["retraso"][self._k] * self._t.dt)

    @property
    def tipo(self):
        return "inhibidora" if self._t.n["signo"][self.origen] < 0 else "excitadora"

    @property
    def plasticidad(self):
        return int(self._t.s["plasticidad"][self._k])

    @property
    def elegibilidad(self):
        return float(self._t.s["elegibilidad"][self._k])

    @property
    def cambio_acumulado(self):
        return float(self._t.s["cambio_acumulado"][self._k])

    def historial_modificaciones(self):
        """Lista de (paso, peso) muestreados periódicamente durante la vida de la sinapsis."""
        return self._t.historial_peso(self._k)

    def __repr__(self):
        return f"<Sinapsis {self.origen}→{self.destino} w={self.peso_efectivo:+.2f}mV {NOMBRES_PLASTICIDAD[self.plasticidad]}>"

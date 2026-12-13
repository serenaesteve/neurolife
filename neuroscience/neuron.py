"""Neuronas: tipos, regiones y parámetros del modelo Leaky Integrate-and-Fire.

El estado de las neuronas no vive en objetos sueltos, sino en vectores de NumPy dentro del
`Tejido` (ver tejido.py): así se simulan miles de neuronas por paso sin bucles de Python.
Esta clase `Neurona` es solo una *vista* de lectura y escritura sobre una posición de esos
vectores, útil para inspeccionar, probar y enseñar datos en la interfaz.

Unidades: milivoltios (mV) para potenciales, milisegundos (ms) para tiempos. La corriente de
entrada se expresa como «mV equivalentes» (R·I), que es la convención habitual del modelo LIF
adimensional: una corriente constante I lleva el potencial de equilibrio a v_reposo + I.
"""

from dataclasses import dataclass, field, asdict

# ── Clase funcional de cada neurona ────────────────────────────────────────────────────────
SENSORIAL = 0      # recibe estímulos del cuerpo y del entorno
MOTORA = 1         # su actividad mueve los «músculos» de la criatura
INTERNEURONA = 2   # integra información entre regiones
MEMORIA = 3        # grupo recurrente con actividad persistente
NECESIDAD = 4      # representa necesidades vitales (hambre, sed, cansancio, peligro…)
RECOMPENSA = 5     # neuronas dopaminérgicas: su disparo libera dopamina

NOMBRES_TIPO = {
    SENSORIAL: "sensorial",
    MOTORA: "motora",
    INTERNEURONA: "interneurona",
    MEMORIA: "memoria",
    NECESIDAD: "necesidad",
    RECOMPENSA: "recompensa",
}

# ── Regiones funcionales (abstracción bioinspirada, no anatómica) ──────────────────────────
REGION_SENSORIAL = 0
REGION_MOTORA = 1
REGION_MEMORIA = 2
REGION_SUPERVIVENCIA = 3
REGION_INTEGRACION = 4
REGION_RECOMPENSA = 5

NOMBRES_REGION = {
    REGION_SENSORIAL: "sensorial",
    REGION_MOTORA: "motora",
    REGION_MEMORIA: "memoria",
    REGION_SUPERVIVENCIA: "supervivencia",
    REGION_INTEGRACION: "integración",
    REGION_RECOMPENSA: "recompensa",
}

EXCITADORA = 1.0
INHIBIDORA = -1.0


@dataclass
class ParametrosLIF:
    """Parámetros de una neurona LIF. Los valores por defecto son típicos de una neurona cortical
    simplificada (Gerstner y Kistler, «Spiking Neuron Models», 2002)."""

    v_reposo: float = -65.0        # potencial de reposo (mV)
    v_reinicio: float = -70.0      # potencial tras un impulso (mV)
    umbral: float = -50.0          # umbral de disparo (mV)
    tau_membrana: float = 20.0     # constante de tiempo de la membrana (ms): cuánto «gotea»
    refractario: float = 2.0       # periodo refractario absoluto (ms)
    resistencia: float = 1.0       # escala la corriente externa (mV por unidad de corriente)
    ruido: float = 0.0             # desviación del ruido de membrana (mV/√ms): canales iónicos
    adaptacion_incremento: float = 0.0   # subida del umbral efectivo por impulso (mV)
    tau_adaptacion: float = 500.0        # recuperación de la adaptación (ms): habituación
    corriente_base: float = 0.0          # corriente tónica (mV): excitabilidad de reposo
    fraccion_lenta: float = 0.0          # parte de la entrada excitadora por receptores NMDA (lenta)
    tasa_objetivo: float = float("nan")  # Hz; con valor, plasticidad intrínseca homeostática

    def como_dict(self):
        return asdict(self)


@dataclass
class EspecNeurona:
    """Lo que hace falta para crear una neurona dentro de un tejido."""

    tipo: int
    region: int
    signo: float = EXCITADORA
    parametros: ParametrosLIF = field(default_factory=ParametrosLIF)
    etiqueta: str = ""             # p. ej. «vista·comida·izq» o «motor·avanzar·1»
    grupo_motor: int = -1          # índice de la acción motora a la que pertenece (o -1)


class Neurona:
    """Vista de una neurona concreta dentro de un tejido (lectura en vivo de sus vectores)."""

    def __init__(self, tejido, indice_global, identificador, etiqueta):
        self._t = tejido
        self._i = indice_global
        self.identificador = identificador
        self.etiqueta = etiqueta

    # Atributos del enunciado: potencial, reposo, umbral, refractario, corriente, estado,
    # conexiones e historial de impulsos.
    @property
    def potencial(self):
        return float(self._t.n["v"][self._i])

    @potencial.setter
    def potencial(self, valor):
        self._t.n["v"][self._i] = valor

    @property
    def potencial_reposo(self):
        return float(self._t.n["v_reposo"][self._i])

    @property
    def umbral(self):
        return float(self._t.n["umbral"][self._i])

    @property
    def umbral_efectivo(self):
        """Umbral más la adaptación acumulada (habituación)."""
        return float(self._t.n["umbral"][self._i] + self._t.n["adaptacion"][self._i])

    @property
    def periodo_refractario(self):
        return float(self._t.n["refractario"][self._i] * self._t.dt)

    @property
    def en_refractario(self):
        return bool(self._t.n["cuenta_refractaria"][self._i] > 0)

    @property
    def corriente_entrada(self):
        n = self._t.n
        return float(n["corriente_ext"][self._i] + n["corriente_usuario"][self._i] + n["corriente_base"][self._i])

    @property
    def activa(self):
        """¿Ha disparado en el último paso?"""
        return bool(self._t.disparo[self._i])

    @property
    def tipo(self):
        return int(self._t.n["tipo"][self._i])

    @property
    def region(self):
        return int(self._t.n["region"][self._i])

    @property
    def es_inhibidora(self):
        return self._t.n["signo"][self._i] < 0

    @property
    def frecuencia(self):
        """Frecuencia de disparo estimada (Hz), media móvil exponencial."""
        return float(self._t.n["tasa"][self._i])

    def historial_impulsos(self):
        """Instantes (ms) de los últimos impulsos, del más antiguo al más reciente."""
        return self._t.historial_impulsos(self._i)

    def conexiones_salida(self):
        return self._t.sinapsis_de(self._i, salida=True)

    def conexiones_entrada(self):
        return self._t.sinapsis_de(self._i, salida=False)

    def estimular(self, corriente):
        """Aplica una corriente sostenida (mV) hasta que se vuelva a llamar con 0."""
        self._t.n["corriente_usuario"][self._i] = corriente

    def __repr__(self):
        return f"<Neurona {self.identificador} v={self.potencial:.1f}mV {NOMBRES_TIPO[self.tipo]}>"

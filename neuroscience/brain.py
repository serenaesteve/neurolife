"""Cerebro de una criatura: arquitectura por regiones construida a partir de un plan genético.

Regiones (abstracción bioinspirada):

    sensorial      una neurona por canal sensorial (vista, olfato, tacto, sensaciones internas)
    supervivencia  neuronas de necesidad (hambre, sed, cansancio, peligro, temperatura) que
                   reciben las sensaciones internas y empujan la actividad del resto de la red
    integración    interneuronas excitadoras e inhibidoras con conexiones recurrentes
    memoria        grupo recurrente lento con inhibición local (actividad persistente)
    recompensa     neuronas dopaminérgicas (ver neuromodulation.py)
    motora         grupos de neuronas por acción primitiva + inhibidoras de competencia

Ninguna regla dice «si tienes hambre, busca comida». El cerebro solo recibe corrientes en sus
neuronas sensoriales y en las de recompensa, y devuelve cuántos impulsos ha emitido cada grupo
motor. Qué acción sale depende de los pesos, que vienen del genoma (innato) y cambian con la
experiencia (aprendizaje).
"""

from dataclasses import dataclass, field

import numpy as np

from . import memory
from .neuromodulation import corriente_para_recompensa
from .neuron import (EXCITADORA, INHIBIDORA, INTERNEURONA, MEMORIA, MOTORA, NECESIDAD, RECOMPENSA,
                     REGION_INTEGRACION, REGION_MEMORIA, REGION_MOTORA, REGION_RECOMPENSA,
                     REGION_SENSORIAL, REGION_SUPERVIVENCIA, SENSORIAL, EspecNeurona, ParametrosLIF)
from .synapse import FIJA, HEBBIANA, MODULADA, EspecSinapsis

# Vías entre poblaciones: (origen, destino, plasticidad, probabilidad, peso medio, peso máximo).
# Las vías tónicas hacia las motoras (necesidad, integración y memoria) nacen débiles: si
# dominan, la decisión queda fijada por el cableado aleatorio y lo que llega de los sentidos
# no puede inclinarla, con lo que no hay nada que reforzar (medido en experiments/banco_operante.py).
VIAS = {
    "sensorial→motora": ("sens", "motor", MODULADA, 1.0, 0.7, 7.0),
    "sensorial→integración": ("sens", "integ", HEBBIANA, 0.25, 2.0, 6.0),
    "sensorial→memoria": ("sens", "mem", HEBBIANA, 0.2, 2.0, 6.0),
    "sensorial→recompensa": ("sens", "da", MODULADA, 1.0, 0.1, 1.5),
    "necesidad→integración": ("nec", "integ", HEBBIANA, 0.4, 2.0, 6.0),
    "necesidad→motora": ("nec", "motor", MODULADA, 1.0, 0.4, 7.0),
    "integración→motora": ("integ_exc", "motor", MODULADA, 0.6, 0.48, 7.0),
    "integración→integración": ("integ_exc", "integ", FIJA, 0.15, 1.5, 6.0),
    "inhibición de integración": ("integ_inh", "integ_exc", FIJA, 0.5, 3.0, 6.0),
    "integración→memoria": ("integ_exc", "mem", HEBBIANA, 0.2, 2.0, 6.0),
    "memoria→memoria": ("mem_exc", "mem_exc", HEBBIANA, 0.55, 5.0, 8.0),
    "memoria→inhibición": ("mem_exc", "mem_inh", FIJA, 0.8, 3.0, 6.0),
    "inhibición de memoria": ("mem_inh", "mem_exc", FIJA, 0.8, 3.0, 6.0),
    "memoria→integración": ("mem_exc", "integ", HEBBIANA, 0.2, 1.5, 5.0),
    "memoria→motora": ("mem_exc", "motor", MODULADA, 0.5, 0.32, 6.0),
    "motora→inhibición motora": ("motor", "motor_inh", FIJA, 0.8, 4.0, 8.0),
    "inhibición motora": ("motor_inh", "motor", FIJA, 0.8, 2.5, 8.0),
}

PESO_INNATO = 4.0                 # mV que añade un 1.0 del mapa innato sensorial→motor
PESO_INTEROCEPTIVO = 9.0          # mV de las conexiones fijas sensación interna → necesidad
CORRIENTE_SENSORIAL_MINIMA = 13.0  # mV: un estímulo apenas perceptible queda justo bajo el umbral
GANANCIA_SENSORIAL = 30.0          # mV por unidad de estímulo


@dataclass
class PlanCerebro:
    """Todo lo que define un cerebro al nacer. Lo genera el genoma (engine/genetics.py)."""

    canales_sensoriales: list
    acciones_motoras: list
    necesidades: dict                     # nombre de necesidad → canales sensoriales que la alimentan
    neuronas_por_accion: int = 3
    neuronas_por_necesidad: int = 1
    num_integracion: int = 16
    fraccion_inhibidora: float = 0.25
    num_memoria: int = 10
    num_memoria_inhibidora: int = 2
    num_recompensa: int = 4
    num_inhibicion_motora: int = 4
    umbral: float = -50.0
    tau_membrana: float = 20.0
    ruido: float = 2.0
    excitabilidad_motora: float = 7.0     # corriente tónica de las motoras (exploración espontánea)
    habituacion: float = 0.08
    eta: float = 0.8                        # aprendizaje modulado
    eta_hebbiana: float = 0.3               # aprendizaje hebbiano
    tau_elegibilidad: float = 600.0
    amplitud_stdp: float = 0.01
    tasa_motora_objetivo: float = 15.0      # Hz que mantienen las motoras por plasticidad intrínseca
    asimetria_modulada: float = 0.3         # A− / A+ en las sinapsis moduladas por dopamina
    densidades: dict = field(default_factory=dict)   # vía → multiplicador de probabilidad
    pesos: dict = field(default_factory=dict)        # vía → multiplicador de peso
    mapa_innato: object = None                       # matriz canales × acciones con valores 0-1
    semilla: int = 0

    @property
    def num_neuronas(self):
        n_integ = self.num_integracion
        return (len(self.canales_sensoriales) + len(self.necesidades) * self.neuronas_por_necesidad + n_integ
                + self.num_memoria + self.num_memoria_inhibidora + self.num_recompensa
                + len(self.acciones_motoras) * self.neuronas_por_accion + self.num_inhibicion_motora)


def construir(plan):
    """Traduce un plan a especificaciones de neuronas y sinapsis.

    Devuelve (neuronas, sinapsis, parámetros de red, poblaciones) donde poblaciones asigna a cada
    nombre de población el vector de índices locales de sus neuronas.
    """
    rng = np.random.default_rng(plan.semilla)
    neuronas = []
    poblaciones = {}

    def poblacion(nombre, cantidad, tipo, region, signo, parametros, etiquetas, grupo=None):
        inicio = len(neuronas)
        for i in range(cantidad):
            neuronas.append(EspecNeurona(tipo, region, signo, parametros, etiquetas[i],
                                         grupo[i] if grupo is not None else -1))
        poblaciones[nombre] = np.arange(inicio, inicio + cantidad)

    base = dict(umbral=plan.umbral, tau_membrana=plan.tau_membrana, ruido=plan.ruido)
    sens_p = memory.parametros_sensoriales(plan.habituacion)
    sens_p.umbral = plan.umbral
    poblacion("sens", len(plan.canales_sensoriales), SENSORIAL, REGION_SENSORIAL, EXCITADORA, sens_p,
              [f"sens·{c}" for c in plan.canales_sensoriales])

    nombres_nec = list(plan.necesidades)
    k = plan.neuronas_por_necesidad
    poblacion("nec", len(nombres_nec) * k, NECESIDAD, REGION_SUPERVIVENCIA, EXCITADORA,
              ParametrosLIF(corriente_base=6.0, **{**base, "tau_membrana": 30.0}),
              [f"necesidad·{m}" for m in nombres_nec for _ in range(k)])

    n_inh = max(1, int(round(plan.num_integracion * plan.fraccion_inhibidora)))
    n_exc = max(1, plan.num_integracion - n_inh)
    poblacion("integ_exc", n_exc, INTERNEURONA, REGION_INTEGRACION, EXCITADORA,
              ParametrosLIF(corriente_base=8.0, **base), [f"integración·e{i}" for i in range(n_exc)])
    poblacion("integ_inh", n_inh, INTERNEURONA, REGION_INTEGRACION, INHIBIDORA,
              ParametrosLIF(corriente_base=8.0, **{**base, "tau_membrana": 10.0}),
              [f"integración·i{i}" for i in range(n_inh)])
    mem_p = ParametrosLIF(**{**memory.PARAMETROS_MEMORIA.como_dict(), "umbral": plan.umbral})
    poblacion("mem_exc", plan.num_memoria, MEMORIA, REGION_MEMORIA, EXCITADORA, mem_p,
              [f"memoria·e{i}" for i in range(plan.num_memoria)])
    poblacion("mem_inh", plan.num_memoria_inhibidora, MEMORIA, REGION_MEMORIA, INHIBIDORA,
              memory.PARAMETROS_MEMORIA_INHIBIDORA, [f"memoria·i{i}" for i in range(plan.num_memoria_inhibidora)])
    poblacion("da", plan.num_recompensa, RECOMPENSA, REGION_RECOMPENSA, EXCITADORA,
              ParametrosLIF(tau_membrana=20.0, ruido=1.5), [f"dopamina·{i}" for i in range(plan.num_recompensa)])
    acciones = plan.acciones_motoras
    m = plan.neuronas_por_accion
    poblacion("motor", len(acciones) * m, MOTORA, REGION_MOTORA, EXCITADORA,
              ParametrosLIF(corriente_base=plan.excitabilidad_motora, tasa_objetivo=plan.tasa_motora_objetivo, **base),
              [f"motora·{a}·{j}" for a in acciones for j in range(m)],
              grupo=[g for g in range(len(acciones)) for _ in range(m)])
    poblacion("motor_inh", plan.num_inhibicion_motora, INTERNEURONA, REGION_MOTORA, INHIBIDORA,
              ParametrosLIF(corriente_base=4.0, **{**base, "tau_membrana": 10.0}),
              [f"motora·inhibidora{i}" for i in range(plan.num_inhibicion_motora)])
    poblaciones["integ"] = np.concatenate([poblaciones["integ_exc"], poblaciones["integ_inh"]])
    poblaciones["mem"] = np.concatenate([poblaciones["mem_exc"], poblaciones["mem_inh"]])

    sinapsis = []
    vias_por_sinapsis = []

    def conectar(nombre, origen, destino, plasticidad, prob, peso_medio, peso_max, pesos_extra=None):
        prob = min(1.0, prob * plan.densidades.get(nombre, 1.0))
        peso_medio *= plan.pesos.get(nombre, 1.0)
        for a, i in enumerate(poblaciones[origen]):
            for c, j in enumerate(poblaciones[destino]):
                if i == j or rng.random() >= prob:
                    continue
                w = peso_medio * rng.uniform(0.5, 1.5)
                if pesos_extra is not None:
                    w += pesos_extra(a, c)
                sinapsis.append(EspecSinapsis(int(i), int(j), float(w), float(rng.integers(1, 5)),
                                              plasticidad, peso_max))
                vias_por_sinapsis.append(nombre)

    mapa = plan.mapa_innato
    if mapa is not None:
        mapa = np.clip(np.asarray(mapa, dtype=float), 0.0, 1.0)
    for nombre, (origen, destino, plasticidad, prob, peso, peso_max) in VIAS.items():
        extra = None
        if nombre == "sensorial→motora" and mapa is not None:
            extra = lambda a, c, mapa=mapa: PESO_INNATO * mapa[a, c // m]  # noqa: E731
        conectar(nombre, origen, destino, plasticidad, prob, peso, peso_max, extra)

    # Sensaciones internas → neuronas de necesidad (cableado fijo: es anatomía, no conducta)
    indice_canal = {c: i for i, c in enumerate(plan.canales_sensoriales)}
    for g, (necesidad, canales) in enumerate(plan.necesidades.items()):
        for canal in canales:
            for r in range(k):
                sinapsis.append(EspecSinapsis(int(poblaciones["sens"][indice_canal[canal]]),
                                              int(poblaciones["nec"][g * k + r]), PESO_INTEROCEPTIVO, 1.0, FIJA,
                                              PESO_INTEROCEPTIVO))
                vias_por_sinapsis.append("interoceptiva→necesidad")

    parametros_red = {
        "eta": plan.eta,
        "eta_hebbiana": plan.eta_hebbiana,
        "tau_elegibilidad": plan.tau_elegibilidad,
        "amplitud_stdp": plan.amplitud_stdp,
        "presupuesto_relativo": 1.3,
        # En las sinapsis moduladas domina la potenciación (con dopamina, la ventana STDP del
        # estriado se desplaza hacia LTP: Shen et al., 2008). Con A− ≥ A+ la elegibilidad queda
        # anticorrelacionada con la actividad que produjo la recompensa y la red desaprende.
        "asimetria_modulada": plan.asimetria_modulada,
    }
    return neuronas, sinapsis, parametros_red, poblaciones, vias_por_sinapsis


class Cerebro:
    """Un cerebro vivo dentro de un tejido compartido."""

    def __init__(self, tejido, plan, identificador=None, aprendizaje=True):
        self.tejido = tejido
        self.plan = plan
        neuronas, sinapsis, params, poblaciones, vias = construir(plan)
        params["aprendizaje"] = 1.0 if aprendizaje else 0.0
        self.identificador = tejido.anadir_red(neuronas, sinapsis, params, identificador)
        self.poblaciones = poblaciones
        self.vias = np.array(vias)
        self.num_acciones = len(plan.acciones_motoras)
        self._ultima_recompensa = 0.0
        self.ultimos_estimulos = np.zeros(len(plan.canales_sensoriales))
        self.ultima_actividad_motora = np.zeros(self.num_acciones)

    @classmethod
    def restaurar(cls, tejido, plan, identificador):
        """Vista de un cerebro que ya está en el tejido (al cargar un estado guardado). La
        construcción es determinista con la semilla del plan, así que poblaciones y vías coinciden."""
        c = cls.__new__(cls)
        c.tejido, c.plan, c.identificador = tejido, plan, identificador
        _, sinapsis, _, c.poblaciones, vias = construir(plan)
        if len(sinapsis) != tejido.registro(identificador).num_sinapsis:
            raise ValueError(f"el plan de {identificador} no coincide con el tejido guardado")
        c.vias = np.array(vias)
        c.num_acciones = len(plan.acciones_motoras)
        c._ultima_recompensa = 0.0
        c.ultimos_estimulos = np.zeros(len(plan.canales_sensoriales))
        c.ultima_actividad_motora = np.zeros(c.num_acciones)
        return c

    # ── Datos de posición en el tejido ─────────────────────────────────────────────────────
    @property
    def registro(self):
        return self.tejido.registro(self.identificador)

    @property
    def num_neuronas(self):
        return self.registro.num_neuronas

    @property
    def num_sinapsis(self):
        return self.registro.num_sinapsis

    def indices_globales(self, poblacion):
        return self.registro.inicio + self.poblaciones[poblacion]

    def rango_sinapsis(self):
        r = self.registro
        return slice(r.inicio_sinapsis, r.inicio_sinapsis + r.num_sinapsis)

    # ── Entradas ───────────────────────────────────────────────────────────────────────────
    def fijar_estimulos(self, valores):
        """Convierte estímulos normalizados (0-1, uno por canal) en corriente sensorial."""
        valores = np.clip(np.asarray(valores, dtype=float), 0.0, 1.0)
        self.ultimos_estimulos = valores
        corriente = np.where(valores > 0.02, CORRIENTE_SENSORIAL_MINIMA + GANANCIA_SENSORIAL * valores, 0.0)
        self.tejido.n["corriente_ext"][self.indices_globales("sens")] = corriente

    def fijar_recompensa(self, recompensa):
        """Señal de recompensa del cuerpo → corriente de las neuronas dopaminérgicas."""
        self._ultima_recompensa = float(recompensa)
        self.tejido.n["corriente_ext"][self.indices_globales("da")] = corriente_para_recompensa(recompensa)

    @property
    def aprendizaje(self):
        return bool(self.tejido.b["aprendizaje"][self.registro.ranura] > 0)

    @aprendizaje.setter
    def aprendizaje(self, activo):
        self.tejido.b["aprendizaje"][self.registro.ranura] = 1.0 if activo else 0.0

    # ── Salidas ────────────────────────────────────────────────────────────────────────────
    def actividad_motora(self, cuentas_globales):
        """Impulsos de cada grupo motor en la ventana leída del tejido."""
        c = cuentas_globales[self.indices_globales("motor")]
        actividad = c.reshape(self.num_acciones, self.plan.neuronas_por_accion).sum(axis=1)
        self.ultima_actividad_motora = actividad
        return actividad

    @property
    def dopamina(self):
        r = self.registro.ranura
        return float(self.tejido.b["dopamina"][r]), float(self.tejido.b["dopamina_base"][r])

    def actividad_regiones(self):
        """Frecuencia media (Hz) de cada población."""
        tasa = self.tejido.n["tasa"]
        return {p: float(tasa[self.indices_globales(p)].mean()) for p in
                ("sens", "nec", "integ", "mem", "da", "motor")}

    def frecuencia_media(self):
        r = self.registro
        return float(self.tejido.n["tasa"][r.inicio:r.fin].mean())

    def cambio_sinaptico_total(self):
        return float(self.tejido.s["cambio_acumulado"][self.rango_sinapsis()].sum())

    def pesos_por_via(self):
        """Peso medio actual e inicial de cada vía (resumen de lo aprendido)."""
        s = self.tejido.s
        rango = self.rango_sinapsis()
        peso, inicial = s["peso"][rango], s["peso_inicial"][rango]
        resumen = {}
        for via in np.unique(self.vias):
            m = self.vias == via
            resumen[str(via)] = {"actual": float(peso[m].mean()), "inicial": float(inicial[m].mean()),
                                 "sinapsis": int(m.sum())}
        return resumen

    def matriz_sensorimotora(self):
        """Peso medio de cada canal sensorial a cada acción (canales × acciones)."""
        s = self.tejido.s
        r = self.registro
        rango = self.rango_sinapsis()
        sel = self.vias == "sensorial→motora"
        pre = s["pre"][rango][sel] - r.inicio
        post = s["post"][rango][sel] - r.inicio
        peso = s["peso"][rango][sel]
        canal = np.searchsorted(self.poblaciones["sens"], pre)
        accion = (post - self.poblaciones["motor"][0]) // self.plan.neuronas_por_accion
        matriz = np.zeros((len(self.plan.canales_sensoriales), self.num_acciones))
        cuenta = np.zeros_like(matriz)
        np.add.at(matriz, (canal, accion), peso)
        np.add.at(cuenta, (canal, accion), 1)
        return np.divide(matriz, cuenta, out=np.zeros_like(matriz), where=cuenta > 0)

    def destruir(self):
        self.tejido.quitar_red(self.identificador)

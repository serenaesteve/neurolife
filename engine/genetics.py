"""Genoma digital: genes del cuerpo, los sentidos, el ciclo de vida y el cerebro.

Cada gen tiene un rango biológicamente razonable. El genoma también lleva un **mapa innato**
(canales sensoriales × acciones motoras, valores 0-1): sesgos de partida de las conexiones
sensorial→motora. En la generación 0 es casi plano y aleatorio; la evolución puede ir
convirtiéndolo en instintos si a los portadores les va mejor (efecto Baldwin).

Lo que se hereda es solo el genoma. Los pesos aprendidos durante la vida no pasan a las crías
(salvo que se active, a propósito, la opción experimental de herencia lamarckiana).
"""

import uuid
from dataclasses import dataclass

import numpy as np

from .anatomy import ACCIONES, CANALES


@dataclass(frozen=True)
class Gen:
    nombre: str
    minimo: float
    maximo: float
    defecto: float
    categoria: str
    descripcion: str
    entero: bool = False

    def limitar(self, valor):
        valor = float(np.clip(valor, self.minimo, self.maximo))
        return float(round(valor)) if self.entero else valor

    def normalizar(self, valor):
        return (valor - self.minimo) / (self.maximo - self.minimo)


GENES = [
    Gen("tamano", 0.6, 1.6, 1.0, "cuerpo", "Tamaño corporal (m)"),
    Gen("velocidad", 1.5, 5.0, 3.0, "cuerpo", "Velocidad máxima (m/s)"),
    Gen("resistencia", 0.5, 1.6, 1.0, "cuerpo", "Resistencia al daño y salud máxima"),
    Gen("metabolismo", 0.6, 1.5, 1.0, "cuerpo", "Gasto de energía y ritmo del hambre"),
    Gen("aislamiento", 0.4, 1.6, 1.0, "cuerpo", "Lo despacio que cambia su temperatura"),
    Gen("rango_vision", 6.0, 24.0, 14.0, "sentidos", "Distancia de visión (m)"),
    Gen("angulo_vision", 60.0, 220.0, 130.0, "sentidos", "Campo de visión (grados)"),
    Gen("olfato", 0.4, 2.0, 1.0, "sentidos", "Sensibilidad olfativa"),
    Gen("esperanza_vida", 4.0, 14.0, 8.0, "ciclo", "Esperanza de vida (días del mundo)"),
    Gen("madurez", 0.12, 0.35, 0.2, "ciclo", "Fracción de la vida hasta la madurez"),
    Gen("fertilidad", 0.5, 1.6, 1.0, "ciclo", "Frecuencia con la que puede reproducirse"),
    Gen("tono", 0.0, 360.0, 265.0, "aspecto", "Tono del color (grados)"),
    Gen("neuronas_integracion", 8, 40, 16, "cerebro", "Interneuronas de integración", True),
    Gen("neuronas_memoria", 4, 24, 10, "cerebro", "Neuronas de la región de memoria", True),
    Gen("umbral", -54.0, -46.0, -50.0, "cerebro", "Umbral de activación (mV)"),
    Gen("tau_membrana", 12.0, 30.0, 20.0, "cerebro", "Constante de tiempo de membrana (ms)"),
    Gen("ruido", 1.0, 3.5, 2.0, "cerebro", "Ruido de membrana (exploración espontánea)"),
    Gen("excitabilidad_motora", 3.0, 12.0, 7.0, "cerebro", "Corriente tónica de las motoras"),
    Gen("habituacion", 0.0, 0.5, 0.08, "cerebro", "Adaptación sensorial (habituación)"),
    Gen("tasa_aprendizaje", 0.005, 0.06, 0.02, "cerebro", "Velocidad de aprendizaje con dopamina (η)"),
    Gen("tasa_hebbiana", 0.05, 1.0, 0.3, "cerebro", "Velocidad de aprendizaje hebbiano"),
    Gen("tau_elegibilidad", 200.0, 1200.0, 600.0, "cerebro", "Duración de la traza de elegibilidad (ms)"),
    Gen("densidad_integracion", 0.4, 2.0, 1.0, "cerebro", "Densidad de conexiones hacia y desde la integración"),
    Gen("densidad_memoria", 0.4, 2.0, 1.0, "cerebro", "Densidad de conexiones de la memoria"),
    Gen("peso_sensorimotor", 0.4, 2.0, 1.0, "cerebro", "Fuerza inicial sensorial→motora"),
    Gen("peso_necesidad", 0.4, 2.0, 1.0, "cerebro", "Fuerza inicial necesidad→motora"),
]
GEN = {g.nombre: g for g in GENES}
FORMA_MAPA = (len(CANALES), len(ACCIONES))


class Genoma:
    def __init__(self, valores, mapa_innato, padres=(), generacion=0, mutaciones=None, identificador=None):
        self.identificador = identificador or uuid.uuid4().hex[:12]
        self.valores = {g.nombre: g.limitar(valores.get(g.nombre, g.defecto)) for g in GENES}
        self.mapa_innato = np.clip(np.asarray(mapa_innato, dtype=float).reshape(FORMA_MAPA), 0.0, 1.0)
        self.padres = tuple(padres)
        self.generacion = generacion
        self.mutaciones = list(mutaciones or [])   # [(gen, antes, después)]

    def __getitem__(self, nombre):
        return self.valores[nombre]

    # ── Creación ───────────────────────────────────────────────────────────────────────────
    @classmethod
    def aleatorio(cls, rng, base=None, dispersion=0.12, mapa_base=None, dispersion_mapa=0.12):
        """Genoma de un individuo fundador: valores alrededor de la base de su especie."""
        base = base or {}
        valores = {}
        for g in GENES:
            centro = base.get(g.nombre, g.defecto)
            valores[g.nombre] = g.limitar(centro + rng.normal(0, dispersion * (g.maximo - g.minimo)))
        if mapa_base is None:
            mapa = rng.uniform(0.0, 0.25, FORMA_MAPA)
        else:
            mapa = np.asarray(mapa_base, dtype=float) + rng.normal(0, dispersion_mapa, FORMA_MAPA)
        return cls(valores, mapa)

    @classmethod
    def cruzar(cls, madre, padre, rng):
        """Recombinación: cada gen viene de uno de los dos progenitores (a veces, una mezcla).
        Las filas del mapa innato (un canal sensorial) se heredan enteras de uno u otro."""
        valores = {}
        for g in GENES:
            a, b = madre.valores[g.nombre], padre.valores[g.nombre]
            if g.nombre == "tono":
                valores[g.nombre] = a if rng.random() < 0.5 else b
            elif rng.random() < 0.25:
                valores[g.nombre] = (a + b) / 2
            else:
                valores[g.nombre] = a if rng.random() < 0.5 else b
        filas = rng.random(FORMA_MAPA[0]) < 0.5
        mapa = np.where(filas[:, None], madre.mapa_innato, padre.mapa_innato)
        generacion = max(madre.generacion, padre.generacion) + 1
        return cls(valores, mapa, (madre.identificador, padre.identificador), generacion)

    def mutar(self, rng, tasa):
        """Mutaciones puntuales: cada gen cambia con probabilidad `tasa`. Devuelve la lista."""
        cambios = []
        for g in GENES:
            if rng.random() >= tasa:
                continue
            antes = self.valores[g.nombre]
            if g.entero:
                despues = g.limitar(antes + rng.choice([-2, -1, 1, 2]))
            elif g.nombre == "tono":
                despues = (antes + rng.normal(0, 25)) % 360
            else:
                despues = g.limitar(antes + rng.normal(0, 0.1 * (g.maximo - g.minimo)))
            if despues != antes:
                self.valores[g.nombre] = despues
                cambios.append((g.nombre, antes, despues))
        # Mutaciones del cableado innato (estructura inicial del cerebro)
        mascara = rng.random(FORMA_MAPA) < tasa * 0.5
        if mascara.any():
            delta = rng.normal(0, 0.15, FORMA_MAPA) * mascara
            self.mapa_innato = np.clip(self.mapa_innato + delta, 0.0, 1.0)
            cambios.append(("mapa_innato", int(mascara.sum()), float(np.abs(delta).sum())))
        self.mutaciones.extend(cambios)
        return cambios

    # ── Utilidades ─────────────────────────────────────────────────────────────────────────
    def vector_normalizado(self):
        partes = [GEN[k].normalizar(v) for k, v in self.valores.items() if k != "tono"]
        return np.concatenate([np.array(partes), self.mapa_innato.ravel()])

    def como_dict(self):
        return {
            "identificador": self.identificador,
            "valores": self.valores,
            "mapa_innato": np.round(self.mapa_innato, 4).tolist(),
            "padres": list(self.padres),
            "generacion": self.generacion,
            "mutaciones": [list(m) for m in self.mutaciones],
        }

    @classmethod
    def desde_dict(cls, d):
        return cls(d["valores"], d["mapa_innato"], d.get("padres", ()), d.get("generacion", 0),
                   [tuple(m) for m in d.get("mutaciones", [])], d.get("identificador"))


def diversidad(genomas):
    """Diversidad genética: desviación típica media de los genes normalizados (0 = clones)."""
    if len(genomas) < 2:
        return 0.0
    matriz = np.stack([g.vector_normalizado() for g in genomas])
    n_genes = len(GENES) - 1
    genes = matriz[:, :n_genes].std(axis=0).mean()
    mapa = matriz[:, n_genes:].std(axis=0).mean()
    return float(0.7 * genes + 0.3 * mapa)

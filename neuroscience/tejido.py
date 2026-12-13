"""Tejido neuronal: almacén vectorizado de una o varias redes de impulsos independientes.

Todas las neuronas de todos los cerebros comparten los mismos vectores de NumPy, colocados uno
detrás de otro. Ninguna sinapsis cruza de un cerebro a otro, así que cada red es independiente,
pero el paso de simulación se hace con unas pocas operaciones sobre vectores grandes en lugar de
cientos de operaciones pequeñas (una por criatura). Al nacer o morir una criatura, el tejido se
reconstruye conservando el estado de las demás redes.

Representación dispersa de las sinapsis: vectores pre[], post[], peso[]… con una entrada por
conexión existente. Los impulsos viajan por un búfer circular de retrasos de forma (D, N): un
impulso emitido en el paso t por una sinapsis con retraso d llega en el paso t+d.
"""

import itertools
from dataclasses import dataclass

import numpy as np

from . import lif, neuromodulation, plasticity, stdp
from .neuron import RECOMPENSA, Neurona
from .synapse import FIJA, MODULADA, Sinapsis

# Campos por neurona: nombre → (tipo, valor por defecto)
CAMPOS_NEURONA = {
    "v": (np.float64, -65.0),
    "v_reposo": (np.float64, -65.0),
    "v_reinicio": (np.float64, -70.0),
    "umbral": (np.float64, -50.0),
    "tau_membrana": (np.float64, 20.0),
    "resistencia": (np.float64, 1.0),
    "ruido": (np.float64, 0.0),
    "adaptacion": (np.float64, 0.0),
    "adaptacion_incremento": (np.float64, 0.0),
    "tau_adaptacion": (np.float64, 500.0),
    "corriente_base": (np.float64, 0.0),
    "corriente_ext": (np.float64, 0.0),
    "corriente_usuario": (np.float64, 0.0),
    "refractario": (np.int32, 2),
    "cuenta_refractaria": (np.int32, 0),
    "signo": (np.float64, 1.0),
    "tipo": (np.int8, 0),
    "region": (np.int8, 0),
    "red": (np.int32, 0),
    "grupo_motor": (np.int16, -1),
    "x_pre": (np.float64, 0.0),
    "y_post": (np.float64, 0.0),
    "tasa": (np.float64, 0.0),
    "disparos_total": (np.int64, 0),
    "ultimo_disparo": (np.int64, -1),
    "cuenta_ventana": (np.int32, 0),
    "presupuesto_sinaptico": (np.float64, np.inf),
    "tasa_objetivo": (np.float64, np.nan),   # Hz; si no es NaN, el umbral se ajusta para mantenerla
    "umbral_inicial": (np.float64, -50.0),
    "fraccion_lenta": (np.float64, 0.0),     # parte de la entrada excitadora que llega por NMDA
    "corriente_lenta": (np.float64, 0.0),    # corriente sináptica lenta acumulada (mV)
}

CAMPOS_SINAPSIS = {
    "pre": (np.int32, 0),
    "post": (np.int32, 0),
    "peso": (np.float64, 0.0),
    "peso_max": (np.float64, 10.0),
    "peso_inicial": (np.float64, 0.0),
    "retraso": (np.int32, 1),
    "plasticidad": (np.int8, FIJA),
    "elegibilidad": (np.float64, 0.0),
    "cambio_acumulado": (np.float64, 0.0),
    "a_mas": (np.float64, 0.01),
    "a_menos": (np.float64, 0.0105),
    "red": (np.int32, 0),
}

CAMPOS_RED = {
    "dopamina": (np.float64, 0.0),
    "dopamina_base": (np.float64, 0.0),
    "eta": (np.float64, 1.0),              # tasa de aprendizaje modulado
    "eta_hebbiana": (np.float64, 1.0),     # tasa de aprendizaje hebbiano
    "aprendizaje": (np.float64, 1.0),      # 1 = activo, 0 = pesos congelados
    "tau_elegibilidad": (np.float64, 500.0),
    "nacimiento": (np.int64, 0),           # paso en que nació la red (periodo de maduración)
}

IMPULSOS_POR_NEURONA = 24     # tamaño del historial de impulsos de cada neurona
MUESTRAS_PESO = 64            # muestras del historial de pesos (se diezma al llenarse)
PASOS_GRABACION = 1000        # pasos de potencial que se graban de las redes observadas
MADURACION_MS = 3000.0        # la plasticidad crece de 0 a 1 durante los primeros 3 s de vida neuronal
RANGO_HOMEOSTATICO = 15.0     # mV que puede moverse el umbral por plasticidad intrínseca
GANANCIA_HOMEOSTATICA = 0.0002   # mV de umbral por Hz de error y ms (≈ 5 s para corregir 10 Hz → 10 mV)
PASOS_MODULACION = 10         # cada cuántos pasos se aplica la plasticidad modulada por dopamina


def _indice_csr(claves, valores, num):
    """Agrupa `valores` (índices de sinapsis) por `claves` (neurona). Devuelve (orden, punteros)."""
    orden = np.argsort(claves, kind="stable")
    punteros = np.zeros(num + 1, dtype=np.int64)
    if claves.size:
        np.cumsum(np.bincount(claves, minlength=num), out=punteros[1:])
    return np.asarray(valores, dtype=np.int64)[orden], punteros


def _expandir(csr, neuronas):
    """Índices de todas las sinapsis de un conjunto de neuronas, sin bucles de Python."""
    valores, punteros = csr
    inicio = punteros[neuronas]
    cuenta = punteros[neuronas + 1] - inicio
    total = int(cuenta.sum())
    if total == 0:
        return np.zeros(0, dtype=np.int64)
    desplazamiento = np.repeat(inicio - (np.cumsum(cuenta) - cuenta), cuenta) + np.arange(total)
    return valores[desplazamiento]


@dataclass
class RegistroRed:
    """Dónde está cada red dentro de los vectores del tejido."""

    identificador: str
    ranura: int          # posición en los vectores por red
    inicio: int          # primera neurona
    num_neuronas: int
    inicio_sinapsis: int
    num_sinapsis: int
    etiquetas: list
    nacimiento_paso: int

    @property
    def fin(self):
        return self.inicio + self.num_neuronas


class Grabacion:
    """Potencial de membrana e impulsos de todas las neuronas de una red en los últimos pasos."""

    def __init__(self, num_neuronas, pasos=PASOS_GRABACION):
        self.potencial = np.full((pasos, num_neuronas), np.nan, dtype=np.float32)
        self.impulsos = np.zeros((pasos, num_neuronas), dtype=bool)
        self.pasos = np.full(pasos, -1, dtype=np.int64)
        self.puntero = 0

    def anotar(self, paso, v, disparo):
        p = self.puntero
        self.potencial[p] = v
        self.impulsos[p] = disparo
        self.pasos[p] = paso
        self.puntero = (p + 1) % self.pasos.shape[0]

    def ordenada(self):
        """(pasos, potencial, impulsos) en orden cronológico, sin huecos."""
        orden = np.roll(np.arange(self.pasos.shape[0]), -self.puntero)
        validos = orden[self.pasos[orden] >= 0]
        return self.pasos[validos], self.potencial[validos], self.impulsos[validos]


class Tejido:
    def __init__(self, dt=1.0, retraso_maximo=8, tau_mas=20.0, tau_menos=20.0, tau_dopamina=200.0,
                 tau_linea_base=1000.0, liberacion_dopamina=0.25, pasos_normalizacion=50, tau_lenta=100.0,
                 elegibilidad_centrada=True, semilla=None):
        self.dt = float(dt)
        self.cambio_retirado = 0.0
        self.retraso_maximo = int(retraso_maximo)
        self.tau_mas, self.tau_menos = tau_mas, tau_menos
        self.decaimiento_mas = np.exp(-dt / tau_mas)
        self.decaimiento_menos = np.exp(-dt / tau_menos)
        self.decaimiento_dopamina = np.exp(-dt / tau_dopamina)
        self.decaimiento_linea_base = np.exp(-dt / tau_linea_base)
        self.liberacion_dopamina = liberacion_dopamina
        self.pasos_normalizacion = pasos_normalizacion
        self.decaimiento_tasa = np.exp(-dt / 200.0)
        self.tau_lenta = tau_lenta
        self.decaimiento_lento = np.exp(-dt / tau_lenta)
        self.rng = np.random.default_rng(semilla)
        self.elegibilidad_centrada = elegibilidad_centrada

        self.paso_actual = 0
        self.n = {k: np.zeros(0, dtype=t) for k, (t, _) in CAMPOS_NEURONA.items()}
        self.s = {k: np.zeros(0, dtype=t) for k, (t, _) in CAMPOS_SINAPSIS.items()}
        self.b = {k: np.zeros(0, dtype=t) for k, (t, _) in CAMPOS_RED.items()}
        self.historial_impulsos_m = np.zeros((0, IMPULSOS_POR_NEURONA), dtype=np.int64)
        self.puntero_impulsos = np.zeros(0, dtype=np.int32)
        self.historial_pesos_m = np.zeros((0, MUESTRAS_PESO), dtype=np.float32)
        self.tiempos_peso = []
        self.cada_muestra_peso = 200
        self.buffer = np.zeros((self.retraso_maximo + 1, 0))
        self.disparo = np.zeros(0, dtype=bool)
        self.redes = {}          # identificador → RegistroRed (en orden de inserción)
        self.grabaciones = {}    # identificador → Grabacion
        self._contador = itertools.count(1)
        self._recalcular_indices()

    # ── Construcción ───────────────────────────────────────────────────────────────────────
    @property
    def num_neuronas(self):
        return self.n["v"].shape[0]

    @property
    def num_sinapsis(self):
        return self.s["pre"].shape[0]

    def anadir_red(self, especs_neuronas, especs_sinapsis, parametros_red=None, identificador=None):
        """Añade una red independiente. Devuelve su identificador.

        especs_neuronas: lista de EspecNeurona; especs_sinapsis: lista de EspecSinapsis con índices
        locales; parametros_red: valores para CAMPOS_RED (eta, aprendizaje, tau_elegibilidad…).
        """
        identificador = identificador or f"red{next(self._contador)}"
        if identificador in self.redes:
            raise ValueError(f"ya existe una red «{identificador}»")
        inicio = self.num_neuronas
        ranura = len(self.redes)
        m = len(especs_neuronas)

        nuevas = {k: np.full(m, d, dtype=t) for k, (t, d) in CAMPOS_NEURONA.items()}
        for i, e in enumerate(especs_neuronas):
            p = e.parametros
            nuevas["v"][i] = p.v_reposo
            nuevas["v_reposo"][i] = p.v_reposo
            nuevas["v_reinicio"][i] = p.v_reinicio
            nuevas["umbral"][i] = p.umbral
            nuevas["tau_membrana"][i] = p.tau_membrana
            nuevas["resistencia"][i] = p.resistencia
            nuevas["ruido"][i] = p.ruido
            nuevas["adaptacion_incremento"][i] = p.adaptacion_incremento
            nuevas["tau_adaptacion"][i] = p.tau_adaptacion
            nuevas["corriente_base"][i] = p.corriente_base
            nuevas["fraccion_lenta"][i] = p.fraccion_lenta
            nuevas["tasa_objetivo"][i] = p.tasa_objetivo
            nuevas["umbral_inicial"][i] = p.umbral
            nuevas["refractario"][i] = max(1, int(round(p.refractario / self.dt)))
            nuevas["signo"][i] = e.signo
            nuevas["tipo"][i] = e.tipo
            nuevas["region"][i] = e.region
            nuevas["grupo_motor"][i] = e.grupo_motor
        nuevas["red"][:] = ranura

        k = len(especs_sinapsis)
        sin = {c: np.full(k, d, dtype=t) for c, (t, d) in CAMPOS_SINAPSIS.items()}
        for j, e in enumerate(especs_sinapsis):
            if not (0 <= e.origen < m and 0 <= e.destino < m):
                raise ValueError(f"sinapsis {e.origen}→{e.destino} fuera de la red ({m} neuronas)")
            sin["pre"][j] = inicio + e.origen
            sin["post"][j] = inicio + e.destino
            sin["peso"][j] = min(max(e.peso, 0.0), e.peso_max)
            sin["peso_inicial"][j] = sin["peso"][j]
            sin["peso_max"][j] = e.peso_max
            sin["retraso"][j] = min(self.retraso_maximo, max(1, int(round(e.retraso / self.dt))))
            sin["plasticidad"][j] = e.plasticidad
        sin["red"][:] = ranura
        params = dict(parametros_red or {})
        amp = params.pop("amplitud_stdp", 0.01)
        sin["a_mas"][:] = amp
        asimetria = params.pop("asimetria_stdp", 1.05)
        asimetria_mod = params.pop("asimetria_modulada", asimetria)
        sin["a_menos"][:] = np.where(sin["plasticidad"] == MODULADA, amp * asimetria_mod, amp * asimetria)
        presupuesto = params.pop("presupuesto_sinaptico", None)
        if presupuesto is not None:
            nuevas["presupuesto_sinaptico"][:] = presupuesto
        relativo = params.pop("presupuesto_relativo", None)
        if relativo is not None and k:
            # Punto de equilibrio homeostático: cada neurona tolera hasta `relativo` veces la suma
            # de entradas plásticas excitadoras con la que nace (escalado sináptico, Turrigiano 2008)
            exc = (sin["plasticidad"] != FIJA) & (nuevas["signo"][sin["pre"] - inicio] > 0)
            suma = np.bincount(sin["post"][exc] - inicio, weights=sin["peso"][exc], minlength=m)
            nuevas["presupuesto_sinaptico"][:] = np.where(suma > 0, relativo * suma, np.inf)

        red = {c: np.array([CAMPOS_RED[c][1]], dtype=CAMPOS_RED[c][0]) for c in CAMPOS_RED}
        red["nacimiento"][0] = self.paso_actual
        for c, valor in params.items():
            if c not in CAMPOS_RED:
                raise KeyError(f"parámetro de red desconocido: {c}")
            red[c][0] = valor

        inicio_s = self.num_sinapsis
        for c in CAMPOS_NEURONA:
            self.n[c] = np.concatenate([self.n[c], nuevas[c]])
        for c in self.s:
            self.s[c] = np.concatenate([self.s[c], sin[c]])
        self.b.pop("madurez", None)
        for c in CAMPOS_RED:
            self.b[c] = np.concatenate([self.b[c], red[c]])
        self.historial_impulsos_m = np.vstack([self.historial_impulsos_m,
                                               np.full((m, IMPULSOS_POR_NEURONA), -1, dtype=np.int64)])
        self.puntero_impulsos = np.concatenate([self.puntero_impulsos, np.zeros(m, dtype=np.int32)])
        self.historial_pesos_m = np.vstack([self.historial_pesos_m,
                                            np.full((k, MUESTRAS_PESO), np.nan, dtype=np.float32)])
        self.buffer = np.hstack([self.buffer, np.zeros((self.buffer.shape[0], m))])
        self.disparo = np.concatenate([self.disparo, np.zeros(m, dtype=bool)])
        etiquetas = [e.etiqueta for e in especs_neuronas]
        self.redes[identificador] = RegistroRed(identificador, ranura, inicio, m, inicio_s, k, etiquetas,
                                                self.paso_actual)
        self._recalcular_indices()
        return identificador

    def quitar_red(self, identificador):
        """Elimina una red (al morir su criatura) y recoloca el resto sin perder su estado."""
        reg = self.redes.pop(identificador)
        self.grabaciones.pop(identificador, None)
        conservar_n = np.ones(self.num_neuronas, dtype=bool)
        conservar_n[reg.inicio:reg.fin] = False
        conservar_s = self.s["red"] != reg.ranura
        # lo que cambiaron sus sinapsis no se pierde de la cuenta global al retirarlas
        self.cambio_retirado += float(self.s["cambio_acumulado"][~conservar_s].sum())
        nuevo_indice = np.cumsum(conservar_n) - 1
        nueva_ranura = np.arange(len(self.b["eta"])) - (np.arange(len(self.b["eta"])) > reg.ranura)

        for c in CAMPOS_NEURONA:
            self.n[c] = self.n[c][conservar_n]
        for c in self.s:
            self.s[c] = self.s[c][conservar_s]
        self.s["pre"] = nuevo_indice[self.s["pre"]].astype(np.int32)
        self.s["post"] = nuevo_indice[self.s["post"]].astype(np.int32)
        conservar_b = np.ones(len(self.b["eta"]), dtype=bool)
        conservar_b[reg.ranura] = False
        self.b.pop("madurez", None)
        for c in CAMPOS_RED:
            self.b[c] = self.b[c][conservar_b]
        self.n["red"] = nueva_ranura[self.n["red"]].astype(np.int32)
        self.s["red"] = nueva_ranura[self.s["red"]].astype(np.int32)
        self.historial_impulsos_m = self.historial_impulsos_m[conservar_n]
        self.puntero_impulsos = self.puntero_impulsos[conservar_n]
        self.historial_pesos_m = self.historial_pesos_m[conservar_s]
        self.buffer = self.buffer[:, conservar_n]
        self.disparo = self.disparo[conservar_n]

        # Recolocar los registros de las redes que quedan
        inicio, inicio_s = 0, 0
        for ranura, r in enumerate(self.redes.values()):
            r.ranura, r.inicio, r.inicio_sinapsis = ranura, inicio, inicio_s
            inicio += r.num_neuronas
            inicio_s += r.num_sinapsis
        self._recalcular_indices()

    def _recalcular_indices(self):
        lif.preparar_constantes(self.n, self.dt)
        self.n["hay_ruido"] = bool((self.n["ruido"] > 0).any()) if self.num_neuronas else False
        self.hay_lentas = bool((self.n["fraccion_lenta"] > 0).any()) if self.num_neuronas else False
        plast = self.s["plasticidad"]
        self.indices_plasticos = np.flatnonzero(plast != FIJA)
        self.indices_modulados = np.flatnonzero(plast == MODULADA)
        self.red_modulados = self.s["red"][self.indices_modulados]
        self.decaimiento_elegibilidad = np.exp(-self.dt / self.b["tau_elegibilidad"][self.red_modulados]) \
            if self.indices_modulados.size else np.zeros(0)
        self.es_dopaminergica = self.n["tipo"] == RECOMPENSA
        self.num_redes = len(self.b["eta"])
        # Índices dispersos por neurona (formato CSR): con ellos, cada paso solo toca las sinapsis
        # de las neuronas que han disparado, en lugar de recorrerlas todas.
        num = self.num_neuronas
        self.csr_salida = _indice_csr(self.s["pre"], np.arange(self.num_sinapsis), num)
        self.csr_plastica_salida = _indice_csr(self.s["pre"][self.indices_plasticos], self.indices_plasticos, num)
        self.csr_plastica_entrada = _indice_csr(self.s["post"][self.indices_plasticos], self.indices_plasticos, num)
        self._modulacion_acumulada = np.zeros(self.num_redes)
        self._pasos_acumulados = 0
        if "madurez" not in self.b or self.b["madurez"].shape[0] != self.num_redes:
            self.b["madurez"] = np.clip((self.paso_actual - self.b["nacimiento"]) * self.dt / MADURACION_MS, 0.0, 1.0)
        self._indices_homeostaticos = np.flatnonzero(~np.isnan(self.n["tasa_objetivo"]))
        self._pre_modulados = self.s["pre"][self.indices_modulados]
        self._post_modulados = self.s["post"][self.indices_modulados]

    # ── Simulación ─────────────────────────────────────────────────────────────────────────
    def paso(self, num_pasos=1):
        """Avanza num_pasos pasos de dt ms. La señal moduladora del último paso queda en
        self.ultima_modulacion (una por red)."""
        n, s, b = self.n, self.s, self.b
        num_n = self.num_neuronas
        filas_buffer = self.buffer.shape[0]
        modulacion = np.zeros(self.num_redes)
        for _ in range(num_pasos):
            t = self.paso_actual
            fila = t % filas_buffer
            entrada = self.buffer[fila].copy()
            self.buffer[fila] = 0.0

            if self.hay_lentas:
                # Componente NMDA: parte de la entrada excitadora se convierte en una corriente que
                # decae despacio (τ_lenta). Escalada para que el empuje total sea el mismo.
                lenta = n["fraccion_lenta"] * np.maximum(entrada, 0.0)
                entrada -= lenta
                n["corriente_lenta"] *= self.decaimiento_lento
                n["corriente_lenta"] += lenta * (n["tau_membrana"] / self.tau_lenta)
            disparo = lif.integrar(n, entrada, self.dt, self.rng)
            self.disparo = disparo
            cuales = np.flatnonzero(disparo)

            # Contabilidad de impulsos
            n["tasa"] *= self.decaimiento_tasa
            stdp.decaer_trazas(n, self.decaimiento_mas, self.decaimiento_menos)
            if cuales.size:
                n["tasa"][cuales] += (1000.0 / self.dt) * (1.0 - self.decaimiento_tasa)
                n["disparos_total"][cuales] += 1
                n["cuenta_ventana"][cuales] += 1
                n["ultimo_disparo"][cuales] = t
                p = self.puntero_impulsos[cuales]
                self.historial_impulsos_m[cuales, p] = t
                self.puntero_impulsos[cuales] = (p + 1) % IMPULSOS_POR_NEURONA

                # Transmisión: cada sinapsis cuyo origen ha disparado deja su efecto en el búfer
                activas = _expandir(self.csr_salida, cuales)
                if activas.size:
                    llegada = (t + s["retraso"][activas]) % filas_buffer
                    efecto = n["signo"][s["pre"][activas]] * s["peso"][activas]
                    plano = np.bincount(llegada * num_n + s["post"][activas], weights=efecto,
                                        minlength=filas_buffer * num_n)
                    self.buffer += plano.reshape(filas_buffer, num_n)

                # STDP: LTP en las sinapsis que llegan a neuronas que disparan, LTD en las que salen
                indices, delta = stdp.calcular_cambios(s, n, _expandir(self.csr_plastica_entrada, cuales),
                                                       _expandir(self.csr_plastica_salida, cuales))
                plasticity.aplicar_stdp(s, b, indices, delta)
                stdp.sumar_impulsos_a_trazas(n, cuales)

            # Dopamina y R-STDP (el cambio de peso se aplica cada PASOS_MODULACION pasos con la
            # señal acumulada: Σ(D−D̄)·dt · e, una aproximación fiel porque e cambia despacio)
            impulsos_da = np.bincount(n["red"][cuales[self.es_dopaminergica[cuales]]], minlength=self.num_redes)
            modulacion = neuromodulation.actualizar(b, impulsos_da, self.decaimiento_dopamina,
                                                    self.decaimiento_linea_base, self.liberacion_dopamina)
            self._modulacion_acumulada += modulacion
            self._pasos_acumulados += 1
            if self._pasos_acumulados >= PASOS_MODULACION:
                self._homeostasis_intrinseca(self._pasos_acumulados)
                self._actualizar_elegibilidad(self._pasos_acumulados)
                # Periodo de maduración: al nacer, la dopamina y su línea base aún no se han
                # asentado; sin esto, los primeros segundos producen una potenciación espuria.
                madurez = np.clip((t - b["nacimiento"]) * self.dt / MADURACION_MS, 0.0, 1.0)
                b["madurez"] = madurez
                self._modulacion_acumulada *= madurez
                plasticity.aplicar_modulacion(s, b, self.indices_modulados, self.red_modulados,
                                              self._modulacion_acumulada, self.dt)
                self._modulacion_acumulada[:] = 0.0
                self._pasos_acumulados = 0

            if self.pasos_normalizacion and t % self.pasos_normalizacion == 0:
                plasticity.normalizar(s, n, self.indices_plasticos, num_n)
            if t % self.cada_muestra_peso == 0:
                self._muestrear_pesos(t)
            for ident, g in self.grabaciones.items():
                r = self.redes[ident]
                g.anotar(t, n["v"][r.inicio:r.fin], disparo[r.inicio:r.fin])
            self.paso_actual += 1
        self.ultima_modulacion = modulacion
        return self.disparo

    def _homeostasis_intrinseca(self, pasos):
        """Plasticidad intrínseca: las neuronas con frecuencia objetivo mueven su umbral despacio
        (τ ≈ 5 s) para acercarse a ella (Desai et al., 1999; Turrigiano, 2008). Corrige sesgos
        de excitabilidad sin borrar lo que las distingue de un momento a otro."""
        k = self._indices_homeostaticos
        if k.size == 0:
            return
        n = self.n
        error = n["tasa"][k] - n["tasa_objetivo"][k]
        n["umbral"][k] += GANANCIA_HOMEOSTATICA * error * self.dt * pasos
        n["umbral"][k] = np.clip(n["umbral"][k], n["umbral_inicial"][k] - RANGO_HOMEOSTATICO,
                                 n["umbral_inicial"][k] + RANGO_HOMEOSTATICO)

    def _actualizar_elegibilidad(self, pasos):
        """Decaimiento de la elegibilidad y resta de lo que se esperaría por azar.

        Con `elegibilidad_centrada`, a la STDP acumulada se le resta su valor esperado si origen y
        destino dispararan de forma independiente a sus frecuencias medias:
            E[LTP] = A+ · (r_pre·τ+) · r_post · dt        E[LTD] = A− · (r_post·τ−) · r_pre · dt
        La traza queda con media cero y solo crece cuando la neurona destino dispara más de lo
        habitual justo después de la de origen (regla tipo R-max: Florian 2007, Frémaux et al. 2010).
        Sin esto, con frecuencias altas la LTP y la LTD crecen juntas y se anulan.
        """
        k = self.indices_modulados
        if k.size == 0:
            return
        e = self.s["elegibilidad"]
        e[k] *= self.decaimiento_elegibilidad ** pasos
        if self.elegibilidad_centrada:
            tasa = self.n["tasa"]
            r_pre = tasa[self._pre_modulados] / 1000.0     # impulsos por ms
            r_post = tasa[self._post_modulados] / 1000.0
            esperado = (self.s["a_mas"][k] * r_pre * self.tau_mas * r_post
                        - self.s["a_menos"][k] * r_post * self.tau_menos * r_pre) * self.dt * pasos
            e[k] -= esperado

    def _muestrear_pesos(self, t):
        if len(self.tiempos_peso) == MUESTRAS_PESO:
            # Diezmado: se queda una de cada dos muestras y se espacia el muestreo, para que el
            # historial cubra toda la vida de las sinapsis con memoria acotada.
            conservar = self.historial_pesos_m[:, 1::2]
            self.historial_pesos_m = np.full_like(self.historial_pesos_m, np.nan)
            self.historial_pesos_m[:, :conservar.shape[1]] = conservar
            self.tiempos_peso = self.tiempos_peso[1::2]
            self.cada_muestra_peso *= 2
        self.historial_pesos_m[:, len(self.tiempos_peso)] = self.s["peso"]
        self.tiempos_peso.append(t)

    # ── Entradas y lecturas ────────────────────────────────────────────────────────────────
    def registro(self, identificador):
        return self.redes[identificador]

    def fijar_corrientes(self, identificador, indices_locales, corrientes):
        r = self.redes[identificador]
        self.n["corriente_ext"][r.inicio + np.asarray(indices_locales)] = corrientes

    def leer_y_reiniciar_cuentas(self):
        cuentas = self.n["cuenta_ventana"].copy()
        self.n["cuenta_ventana"][:] = 0
        return cuentas

    def neurona(self, identificador, indice_local):
        r = self.redes[identificador]
        return Neurona(self, r.inicio + indice_local, f"{identificador}·n{indice_local}", r.etiquetas[indice_local])

    def sinapsis_de(self, indice_global, salida=True):
        campo = "pre" if salida else "post"
        return [Sinapsis(self, int(k)) for k in np.flatnonzero(self.s[campo] == indice_global)]

    def historial_impulsos(self, indice_global):
        fila = self.historial_impulsos_m[indice_global]
        p = self.puntero_impulsos[indice_global]
        orden = np.concatenate([fila[p:], fila[:p]])
        return [float(x * self.dt) for x in orden if x >= 0]

    def historial_peso(self, indice_sinapsis):
        fila = self.historial_pesos_m[indice_sinapsis, :len(self.tiempos_peso)]
        return [(int(t), float(w)) for t, w in zip(self.tiempos_peso, fila) if not np.isnan(w)]

    def observar(self, identificador, activar=True):
        """Empieza (o deja) de grabar el potencial de todas las neuronas de una red."""
        if activar and identificador not in self.grabaciones:
            self.grabaciones[identificador] = Grabacion(self.redes[identificador].num_neuronas)
        elif not activar:
            self.grabaciones.pop(identificador, None)
        return self.grabaciones.get(identificador)

    # ── Serialización ──────────────────────────────────────────────────────────────────────
    def exportar(self):
        """Estado completo como diccionario de arrays y metadatos (para np.savez)."""
        datos = {f"n.{k}": self.n[k] for k in CAMPOS_NEURONA}
        datos.update({f"s.{k}": v for k, v in self.s.items()})
        datos.update({f"b.{k}": self.b[k] for k in CAMPOS_RED})
        datos["historial_impulsos"] = self.historial_impulsos_m
        datos["puntero_impulsos"] = self.puntero_impulsos
        datos["historial_pesos"] = self.historial_pesos_m
        datos["buffer"] = self.buffer
        # estado a medio ciclo: sin esto, la continuación tras restaurar se desvía un poco
        datos["disparo"] = self.disparo
        datos["modulacion_acumulada"] = self._modulacion_acumulada
        datos["madurez"] = self.b["madurez"]
        if getattr(self, "ultima_modulacion", None) is not None:
            datos["ultima_modulacion"] = self.ultima_modulacion
        meta = {
            "paso_actual": self.paso_actual,
            "tiempos_peso": self.tiempos_peso,
            "cada_muestra_peso": self.cada_muestra_peso,
            "cambio_retirado": self.cambio_retirado,
            "pasos_acumulados": self._pasos_acumulados,
            "redes": [vars(r) for r in self.redes.values()],
        }
        return datos, meta

    def importar(self, datos, meta):
        for k in CAMPOS_NEURONA:
            self.n[k] = np.array(datos[f"n.{k}"])
        for k in self.s:
            self.s[k] = np.array(datos[f"s.{k}"])
        for k in CAMPOS_RED:
            self.b[k] = np.array(datos[f"b.{k}"])
        self.historial_impulsos_m = np.array(datos["historial_impulsos"])
        self.puntero_impulsos = np.array(datos["puntero_impulsos"])
        self.historial_pesos_m = np.array(datos["historial_pesos"])
        self.buffer = np.array(datos["buffer"])
        self.disparo = np.zeros(self.num_neuronas, dtype=bool)
        self.paso_actual = int(meta["paso_actual"])
        self.tiempos_peso = list(meta["tiempos_peso"])
        self.cada_muestra_peso = int(meta["cada_muestra_peso"])
        self.cambio_retirado = float(meta.get("cambio_retirado", 0.0))
        self.redes = {r["identificador"]: RegistroRed(**r) for r in meta["redes"]}
        self.grabaciones = {}
        numeros = [int(k[3:]) for k in self.redes if k.startswith("red") and k[3:].isdigit()]
        self._contador = itertools.count(max(numeros, default=0) + 1)
        self._recalcular_indices()
        if "disparo" in datos:
            self.disparo = np.array(datos["disparo"])
            self._modulacion_acumulada = np.array(datos["modulacion_acumulada"])
            self.b["madurez"] = np.array(datos["madurez"])
            self._pasos_acumulados = int(meta.get("pasos_acumulados", 0))
        if "ultima_modulacion" in datos:
            self.ultima_modulacion = np.array(datos["ultima_modulacion"])

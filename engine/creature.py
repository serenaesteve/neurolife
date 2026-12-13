"""Criaturas: cuerpo, ciclo de vida, músculos y señal de recompensa.

Separación de responsabilidades:
  · El **cerebro** (neuroscience/) decide: recibe estímulos y devuelve impulsos motores.
  · El **cuerpo** (este módulo) ejecuta: convierte los impulsos de cada grupo motor en
    activación muscular, aplica la acción primitiva que gane y paga su coste metabólico.
  · El **cuerpo** también evalúa lo que le pasa y lo traduce en la señal de recompensa que
    reciben las neuronas dopaminérgicas (el «sistema de valores» innato). Esa señal no dice qué
    hacer; solo indica si lo que acaba de ocurrir ha sido bueno o malo para el organismo.

Selección de acción: cada grupo motor tiene una activación muscular que integra sus impulsos
(media móvil). Las acciones que ocupan el turno (comer, beber, descansar, aparearse,
interactuar) se ejecutan si su activación supera un umbral y es la mayor de ellas. Si ninguna
lo supera, la criatura se desplaza: avanza según «avanzar» y gira según la diferencia
entre «girar·izq» y «girar·der». No hay ninguna regla del tipo «si tiene hambre, come».
"""

import math
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field

import numpy as np

from neuroscience.brain import Cerebro, PlanCerebro

from .anatomy import ACCIONES, ACCIONES_DISCRETAS, CANALES, ETAPAS, INDICE_ACCION, INDICE_CANAL, NECESIDADES

RETENCION_MUSCULAR = 0.5
UMBRAL_ACCION = 0.42
GIRO_MAXIMO = 0.45            # rad por tick
IMPULSOS_POR_NEURONA = 1.5    # impulsos por neurona motora y tick que activan del todo un músculo
CANAL_DEPREDADOR = INDICE_CANAL["olfato·depredador"]
CANAL = INDICE_CANAL
GANANCIA_APETITIVA = 8.0

SILABAS = ["lu", "mi", "na", "pi", "ro", "sa", "ti", "vo", "ke", "la", "mo", "ri", "bu", "ze", "fi", "no",
           "ya", "chi", "ola", "en", "ru", "bi", "ka", "ni"]


@dataclass
class Especie:
    identificador: str
    nombre: str
    dieta: str = "herbívora"             # herbívora · carnívora · omnívora
    color: str = "#b9a6f0"
    forma: dict = field(default_factory=lambda: {"cuerpo": "gota", "orejas": 0.5, "cola": 0.5, "antenas": 0.0,
                                                  "patas": 4, "manchas": 0.3})
    genes_base: dict = field(default_factory=dict)
    mapa_base: object = None
    dispersion: float = 0.12
    descripcion: str = ""
    creada_por_usuario: bool = False

    def como_dict(self):
        d = asdict(self)
        d["mapa_base"] = None if self.mapa_base is None else np.asarray(self.mapa_base).tolist()
        return d

    @classmethod
    def desde_dict(cls, d):
        d = dict(d)
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


REFLEJOS_CONSUMATORIOS = {("tacto·comida", "comer"): 0.6, ("tacto·agua", "beber"): 0.6,
                           ("cansancio", "descansar"): 0.25,
                           # agregación: volverse hacia el congénere que se ve (como en un banco de peces)
                           ("vista·congénere·izq", "girar·izq"): 0.4, ("vista·congénere·der", "girar·der"): 0.4,
                           # cortejo: al tocar a otra criatura, impulso de aparearse
                           ("tacto·criatura", "aparearse"): 0.5}


def mapa_reflejos(reflejos=REFLEJOS_CONSUMATORIOS, fondo=0.1):
    """Mapa innato de partida: fondo bajo uniforme + reflejos de contacto → consumo.

    Son sesgos de peso sináptico al nacer (como el reflejo de succión de un recién nacido), no
    reglas: mutan, la evolución puede perderlos o reforzarlos y el aprendizaje los modifica.
    Una especie con reflejos = {} empieza con el cerebro sin sesgos (ver «Tabula»)."""
    mapa = np.full((len(CANALES), len(ACCIONES)), fondo)
    for (canal, accion), valor in reflejos.items():
        mapa[INDICE_CANAL[canal], INDICE_ACCION[accion]] = valor
    return mapa


def especies_iniciales():
    """Las especies con las que arranca un ecosistema nuevo."""
    return [
        Especie("lumis", "Lumis", "herbívora", "#b9a6f0",
                {"cuerpo": "gota", "orejas": 0.7, "cola": 0.4, "antenas": 0.0, "patas": 4, "manchas": 0.2},
                {"tamano": 1.0, "velocidad": 3.0, "rango_vision": 14.0, "tono": 262.0},
                mapa_reflejos().tolist(),
                descripcion="Herbívoros redondos y curiosos. Comen bayas y frutas caídas."),
        Especie("brotos", "Brotos", "herbívora", "#9fd8c4",
                {"cuerpo": "redondo", "orejas": 0.2, "cola": 0.8, "antenas": 0.8, "patas": 4, "manchas": 0.5},
                {"tamano": 0.8, "velocidad": 3.8, "rango_vision": 11.0, "olfato": 1.4, "tono": 160.0,
                 "metabolismo": 1.15, "esperanza_vida": 7.0},
                mapa_reflejos().tolist(),
                descripcion="Pequeños, rápidos y de buen olfato; gastan más energía."),
        Especie("umbra", "Umbra", "carnívora", "#6d5a8e",
                {"cuerpo": "alargado", "orejas": 0.9, "cola": 1.0, "antenas": 0.0, "patas": 4, "manchas": 0.0},
                {"tamano": 1.4, "velocidad": 4.2, "rango_vision": 18.0, "tono": 280.0, "metabolismo": 0.9,
                 "esperanza_vida": 10.0, "resistencia": 1.3},
                mapa_reflejos().tolist(),
                descripcion="Depredadores. Solo se alimentan de criaturas de otras especies."),
        Especie("tabula", "Tabula", "herbívora", "#f3c6d8",
                {"cuerpo": "gota", "orejas": 0.3, "cola": 0.3, "antenas": 0.4, "patas": 4, "manchas": 0.6},
                {"tamano": 1.0, "velocidad": 3.0, "tono": 330.0},
                mapa_reflejos({}, 0.1).tolist(),
                descripcion="Especie de control sin reflejos innatos: todo lo que hagan bien lo tienen "
                            "que aprender o evolucionar. No aparece al crear el mundo; se añade desde el laboratorio."),
    ]


def plan_desde_genoma(genoma, semilla=0, config=None):
    """Traduce el genoma a la arquitectura inicial del cerebro."""
    g = genoma
    extra = getattr(config, "neuronas_extra", 0) if config else 0
    mult_aprendizaje = getattr(config, "multiplicador_aprendizaje", 1.0) if config else 1.0
    mult_ruido = getattr(config, "multiplicador_ruido", 1.0) if config else 1.0
    di, dm = g["densidad_integracion"], g["densidad_memoria"]
    return PlanCerebro(
        canales_sensoriales=list(CANALES),
        acciones_motoras=list(ACCIONES),
        necesidades=dict(NECESIDADES),
        neuronas_por_necesidad=2,
        neuronas_por_accion=3,
        num_integracion=int(g["neuronas_integracion"]) + int(extra),
        num_memoria=int(g["neuronas_memoria"]),
        umbral=g["umbral"],
        tau_membrana=g["tau_membrana"],
        ruido=g["ruido"] * mult_ruido,
        excitabilidad_motora=g["excitabilidad_motora"],
        habituacion=g["habituacion"],
        eta=g["tasa_aprendizaje"] * mult_aprendizaje,
        eta_hebbiana=g["tasa_hebbiana"] * mult_aprendizaje,
        tau_elegibilidad=g["tau_elegibilidad"],
        densidades={"sensorial→integración": di, "necesidad→integración": di, "integración→motora": di,
                    "integración→integración": di, "integración→memoria": dm, "memoria→integración": dm,
                    "sensorial→memoria": dm, "memoria→motora": dm},
        pesos={"sensorial→motora": g["peso_sensorimotor"], "necesidad→motora": g["peso_necesidad"]},
        mapa_innato=genoma.mapa_innato,
        semilla=int(semilla),
    )


def nombre_aleatorio(rng):
    n = rng.integers(2, 4)
    return "".join(rng.choice(SILABAS) for _ in range(n)).capitalize()


class Criatura:
    def __init__(self, especie, genoma, tejido, rng, x, y, tick, config, generacion=0, padres=(), nombre=None,
                 sexo=None, identificador=None, aprendizaje=True):
        self.identificador = identificador or uuid.uuid4().hex[:10]
        self.especie = especie
        self.genoma = genoma
        self.nombre = nombre or nombre_aleatorio(rng)
        self.sexo = sexo or ("hembra" if rng.random() < 0.5 else "macho")
        self.generacion = generacion
        self.padres = tuple(padres)
        self.hijos = []
        self.x, self.y = float(x), float(y)
        self.angulo = float(rng.uniform(-math.pi, math.pi))
        self.nacimiento = tick
        self.edad = 0
        self.edad_inicial = 0           # las fundadoras y las inmigrantes llegan con edad, no con experiencia
        self.salud = 1.0
        self.energia = 0.8
        self.hambre = 0.25
        self.sed = 0.25
        self.temperatura = 37.5
        self.dolor = 0.0
        self.choque = 0.0
        self.viva = True
        self.causa_muerte = None
        self.muerte = None
        self.refugiada = False
        self.musculos = np.zeros(len(ACCIONES))
        self.accion = "nacer"
        self.velocidad_actual = 0.0
        self.ultimo_apareamiento = -10 ** 9
        self.intento_apareamiento = -10 ** 9
        self.olor_comida = 0.0
        self.saliencia_comida = 0.0
        self._valor_previo = None
        self._en_refugio_previo = False
        self.recompensa_pendiente = 0.0
        self.ultima_recompensa = 0.0
        self.ultimos_estimulos = np.zeros(len(CANALES))
        self.dano_tick = 0.0
        self.fuente_dano = {}
        self.experiencias = deque(maxlen=80)
        self.historial_rendimiento = []     # [(tick, comidas acumuladas, bebidas acumuladas)]
        self._tamano = genoma["tamano"] * 0.5
        self.estadisticas = {"comidas": 0, "bebidas": 0, "distancia": 0.0, "danos": 0.0, "crias": 0,
                             "apareamientos": 0, "compartido": 0, "recibido": 0, "recompensa_total": 0.0,
                             "descanso": 0, "choques": 0}
        semilla = int(rng.integers(0, 2 ** 31 - 1))
        self.cerebro = Cerebro(tejido, plan_desde_genoma(genoma, semilla, config), identificador=self.identificador,
                               aprendizaje=aprendizaje)
        self.anotar(tick, "nacimiento", f"Nace en la generación {generacion}", 0.0)

    # ── Ciclo de vida ──────────────────────────────────────────────────────────────────────
    @property
    def vivido(self):
        """Ticks pasados en este mundo (la experiencia de su cerebro), sin contar la edad de llegada."""
        return self.edad - self.edad_inicial

    def duracion_vida(self, config):
        return self.genoma["esperanza_vida"] * config.ticks_por_dia

    def etapa(self, config):
        f = self.edad / self.duracion_vida(config)
        madurez = self.genoma["madurez"]
        if f < madurez * 0.5:
            return ETAPAS[0]
        if f < madurez:
            return ETAPAS[1]
        if f < 0.8:
            return ETAPAS[2]
        return ETAPAS[3]

    @property
    def tamano_actual(self):
        return self._tamano

    def actualizar_tamano(self, config):
        f = min(1.0, self.edad / max(1.0, self.duracion_vida(config) * self.genoma["madurez"]))
        self._tamano = self.genoma["tamano"] * (0.5 + 0.5 * f)

    def fuentes_de_comida(self, ctx, yo):
        """Qué cuenta como comida para esta criatura (según su dieta)."""
        partes_pos, partes_cant = [], []
        if self.especie.dieta in ("herbívora", "omnívora"):
            partes_pos.append(ctx.vegetal_pos)
            partes_cant.append(ctx.vegetal_cant)
        if self.especie.dieta in ("carnívora", "omnívora"):
            presas = (ctx.especie != self.especie.identificador) & ~ctx.carnivoro & ~ctx.refugiado
            presas[yo] = False
            partes_pos.append(ctx.pos[presas])
            partes_cant.append(np.full(int(presas.sum()), 1.5))
        if not partes_pos:
            return np.zeros((0, 2)), np.zeros(0)
        return np.vstack(partes_pos), np.concatenate(partes_cant)

    # ── Cerebro → músculos → acción ────────────────────────────────────────────────────────
    def decidir(self, actividad_motora):
        """Actualiza los músculos con los impulsos motores y devuelve la acción primitiva."""
        entrada = np.minimum(1.0, actividad_motora / (IMPULSOS_POR_NEURONA * self.cerebro.plan.neuronas_por_accion))
        self.musculos = RETENCION_MUSCULAR * self.musculos + (1 - RETENCION_MUSCULAR) * entrada
        discretas = [(self.musculos[INDICE_ACCION[a]], a) for a in ACCIONES_DISCRETAS]
        valor, accion = max(discretas)
        if valor >= UMBRAL_ACCION:
            return accion
        return "desplazarse"

    def desplazarse(self, mundo, config):
        m = self.musculos
        giro = (m[INDICE_ACCION["girar·izq"]] - m[INDICE_ACCION["girar·der"]]) * GIRO_MAXIMO
        self.angulo = (self.angulo + giro + math.pi) % (2 * math.pi) - math.pi
        fuerza = m[INDICE_ACCION["avanzar"]]
        factor = (0.25 if self.energia <= 0.02 else 1.0) * (0.6 if self.etapa(config) == "anciana" else 1.0)
        distancia = fuerza * self.genoma["velocidad"] * config.segundos_por_tick * factor
        self.velocidad_actual = distancia / config.segundos_por_tick
        self.choque *= 0.5
        if distancia < 1e-3:
            self.accion = "quieta" if abs(giro) < 0.02 else "girar"
            return
        nx = self.x + math.cos(self.angulo) * distancia
        ny = self.y + math.sin(self.angulo) * distancia
        i, j = mundo._celda(nx, ny)
        fuera = not (0.5 <= nx <= mundo.lado - 0.5 and 0.5 <= ny <= mundo.lado - 0.5)
        if fuera or mundo.bloqueo[i, j] or mundo.agua_profunda[i, j] or self._choca_refugio(mundo, nx, ny):
            self.choque = 1.0
            self.estadisticas["choques"] += 1
            self.accion = "chocar"
            self.velocidad_actual = 0.0
            return
        self.x, self.y = nx, ny
        self.estadisticas["distancia"] += distancia
        self.accion = "explorar" if abs(giro) < 0.1 else "girar"

    def _choca_refugio(self, mundo, x, y):
        """Los depredadores grandes no caben en las madrigueras."""
        return self.especie.dieta == "carnívora" and mundo.en_refugio(x, y)

    # ── Fisiología ─────────────────────────────────────────────────────────────────────────
    def recibir_dano(self, cantidad, fuente):
        cantidad = cantidad / self.genoma["resistencia"]
        self.salud -= cantidad
        self.dano_tick += cantidad
        self.fuente_dano[fuente] = self.fuente_dano.get(fuente, 0.0) + cantidad

    def metabolismo(self, mundo, config, contacto_congenere):
        g = self.genoma
        activo = self.velocidad_actual / max(g["velocidad"], 0.1)
        descansando = self.accion == "descansar"
        tam = self._tamano
        self.hambre += 0.00030 * g["metabolismo"] * tam ** 0.75 * (1.0 + 0.6 * activo) * (0.6 if descansando else 1.0)
        t_amb = mundo.temperatura_en(self.x, self.y)
        self.sed += 0.00030 * (1.0 + max(0.0, (t_amb - 22.0) / 12.0)) * math.sqrt(g["metabolismo"])
        if descansando:
            ganancia = 0.004 * (1.5 if (self.refugiada or mundo.luz < 0.3) else 1.0)
            self.energia += ganancia
        else:
            self.energia -= 0.00012 * g["metabolismo"] + 0.0008 * activo * tam
        # Temperatura corporal: tiende a un equilibrio que depende del ambiente y el aislamiento
        equilibrio = 37.5 + max(-14.0, min(9.0, (t_amb - 18.0) * 0.28 / g["aislamiento"]))
        equilibrio += 1.2 * activo + (1.5 if contacto_congenere else 0.0) - (2.0 if mundo.es_agua(self.x, self.y) else 0.0)
        self.temperatura += (equilibrio - self.temperatura) * 0.012 / (g["aislamiento"] * tam)
        # Daños por carencias y temperatura
        if self.hambre >= 1.0:
            self.recibir_dano(0.0012, "inanición")
        if self.sed >= 1.0:
            self.recibir_dano(0.0018, "deshidratación")
        if self.temperatura < 33.0:
            self.recibir_dano(0.0012 * (33.0 - self.temperatura), "frío")
        if self.temperatura > 41.5:
            self.recibir_dano(0.0015 * (self.temperatura - 41.5), "calor")
        etapa = self.etapa(config)
        if self.edad > self.duracion_vida(config):
            self.recibir_dano(0.0025, "vejez")
        elif etapa == "anciana":
            self.recibir_dano(0.0002, "vejez")
        # Curación cuando las necesidades están cubiertas
        if self.hambre < 0.75 and self.sed < 0.75 and self.dano_tick == 0 and etapa != "anciana":
            self.salud += 0.0006 * g["resistencia"]
        self.hambre = max(0.0, min(1.0, self.hambre))
        self.sed = max(0.0, min(1.0, self.sed))
        self.energia = max(0.0, min(1.0, self.energia))
        self.salud = float(min(self.salud, 1.0))
        self.dolor = self.dolor * 0.96 + self.dano_tick * 20.0
        self.edad += 1
        self.actualizar_tamano(config)

    # ── Recompensa (sistema de valores innato) ─────────────────────────────────────────────
    def evaluar(self, mundo, tick, eventos):
        """Convierte lo ocurrido en este tick en la señal de recompensa del próximo.

        eventos: dict con lo que ha pasado (nutrición, agua, apareamiento…), rellenado al
        ejecutar la acción. Los coeficientes están documentados en docs/CIENTIFICO.md.
        """
        r = 0.0
        if eventos.get("nutricion"):
            r += 2.5 * (eventos["nutricion"] / 0.3) * (0.25 + eventos["hambre_antes"])
        if eventos.get("agua"):
            r += 7.0 * eventos["agua"] * (0.25 + eventos["sed_antes"])
        if eventos.get("apareamiento"):
            r += 1.5
        if eventos.get("descanso"):
            r += 0.4 * (1.0 - self.energia) if self.energia < 0.6 else 0.0
        if self.dano_tick > 0:
            r -= 30.0 * self.dano_tick
        if self.choque >= 1.0:
            r -= 0.15
        refugio = mundo.en_refugio(self.x, self.y)
        if refugio and not self._en_refugio_previo and (self.dolor > 0.2 or self.temperatura < 35.5
                                                       or self.ultimos_estimulos[CANAL_DEPREDADOR] > 0.3):
            r += 0.8
            self.anotar(tick, "refugio", "Encuentra refugio ante un peligro", 0.8)
        self._en_refugio_previo = refugio
        self.refugiada = refugio
        # Señal apetitiva basada en potencial: r += k·(V_t − V_{t−1}), con V el «valor» innato de
        # lo que se percibe ahora (comida a la vista u olida con hambre, agua o humedad con sed,
        # olor a depredador). Premia orientarse y acercarse, no una acción concreta, y no cambia
        # qué conducta es la mejor (Ng, Harada y Russell, 1999).
        valor = self.valor_apetitivo(mundo)
        if self._valor_previo is not None:
            r += max(-0.6, min(0.6, GANANCIA_APETITIVA * (valor - self._valor_previo)))
        self._valor_previo = valor
        r = max(-1.0, min(2.0, float(r)))
        self.recompensa_pendiente = r
        self.ultima_recompensa = r
        self.estadisticas["recompensa_total"] += r
        if self.dano_tick > 0.004:
            fuente = max(self.fuente_dano, key=self.fuente_dano.get) if self.fuente_dano else "daño"
            self.anotar(tick, "daño", f"Recibe daño ({fuente})", r)
            mundo.depositar_alarma(self.x, self.y, 1.0)
        self.dano_tick = 0.0
        return r

    def valor_apetitivo(self, mundo):
        e = self.ultimos_estimulos
        comida = self.saliencia_comida + 0.4 * self.olor_comida
        agua = 0.6 * e[CANAL["vista·agua·centro"]] + 0.3 * max(e[CANAL["vista·agua·izq"]], e[CANAL["vista·agua·der"]]) \
            + 0.5 * mundo.humedad_en(self.x, self.y)
        return self.hambre * comida + self.sed * agua - 0.8 * e[CANAL_DEPREDADOR]

    # ── Varios ─────────────────────────────────────────────────────────────────────────────
    def anotar(self, tick, tipo, texto, recompensa):
        self.experiencias.append({"tick": int(tick), "tipo": tipo, "texto": texto, "recompensa": round(float(recompensa), 3)})

    def puede_aparearse(self, tick, config):
        espera = 0.45 * config.ticks_por_dia / (self.genoma["fertilidad"] * config.velocidad_reproduccion)
        return (self.viva and self.etapa(config) == "adulta" and self.energia > 0.25 and self.hambre < 0.8
                and self.sed < 0.85 and self.salud > 0.4 and tick - self.ultimo_apareamiento > espera)

    def morir(self, tick, causa=None):
        self.viva = False
        self.muerte = tick
        if causa is None:
            causa = max(self.fuente_dano, key=self.fuente_dano.get) if self.fuente_dano else "desconocida"
        self.causa_muerte = causa
        self.accion = "muerta"
        self.anotar(tick, "muerte", f"Muere ({causa}) con {self.edad} ticks de edad", 0.0)

    def resumen(self, config):
        """Datos ligeros para el mundo 3D."""
        return {
            "id": self.identificador, "x": round(self.x, 2), "y": round(self.y, 2), "a": round(self.angulo, 3),
            "e": self.especie.identificador, "t": round(self._tamano, 2), "ac": self.accion,
            "s": round(self.salud, 2), "h": round(self.hambre, 2), "d": round(self.sed, 2),
            "en": round(self.energia, 2), "v": round(self.velocidad_actual, 2), "sx": self.sexo[0],
            "tono": round(self.genoma["tono"]), "et": self.etapa(config), "r": round(self.ultima_recompensa, 2),
        }

    def ficha(self, config, tick):
        """Todo lo que muestra el inspector."""
        cerebro = self.cerebro
        d, d_base = cerebro.dopamina
        return {
            "id": self.identificador, "nombre": self.nombre, "especie": self.especie.nombre,
            "especie_id": self.especie.identificador, "dieta": self.especie.dieta, "color": self.especie.color,
            "forma": self.especie.forma, "sexo": self.sexo, "generacion": self.generacion,
            "edad": self.edad, "edad_dias": round(self.edad / config.ticks_por_dia, 2),
            "esperanza_dias": round(self.genoma["esperanza_vida"], 2), "etapa": self.etapa(config),
            "viva": self.viva, "causa_muerte": self.causa_muerte,
            "salud": round(self.salud, 3), "energia": round(self.energia, 3), "hambre": round(self.hambre, 3),
            "sed": round(self.sed, 3), "temperatura": round(self.temperatura, 2), "dolor": round(self.dolor, 3),
            "tamano": round(self._tamano, 2), "accion": self.accion, "refugiada": self.refugiada,
            "puede_aparearse": self.puede_aparearse(tick, config),
            "x": round(self.x, 2), "y": round(self.y, 2),
            "genes": {k: round(v, 4) for k, v in self.genoma.valores.items()},
            "genoma_id": self.genoma.identificador, "mutaciones": [list(m) for m in self.genoma.mutaciones],
            "padres": list(self.padres), "hijos": list(self.hijos),
            "experiencias": list(self.experiencias)[-40:],
            "estadisticas": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in self.estadisticas.items()},
            "estimulos": [{"canal": c, "valor": round(float(v), 3)} for c, v in zip(CANALES, self.ultimos_estimulos)],
            "musculos": [{"accion": a, "activacion": round(float(m), 3),
                          "impulsos": int(cerebro.ultima_actividad_motora[i])} for i, (a, m) in
                         enumerate(zip(ACCIONES, self.musculos))],
            "cerebro": {"neuronas": cerebro.num_neuronas, "sinapsis": cerebro.num_sinapsis,
                        "frecuencia_media": round(cerebro.frecuencia_media(), 2),
                        "dopamina": round(d, 3), "dopamina_base": round(d_base, 3),
                        "regiones": {k: round(v, 2) for k, v in cerebro.actividad_regiones().items()},
                        "cambio_sinaptico": round(cerebro.cambio_sinaptico_total(), 3),
                        "aprendizaje": cerebro.aprendizaje},
            "recompensa": round(self.ultima_recompensa, 3),
            "rendimiento": self.historial_rendimiento[-60:],
        }

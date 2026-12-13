"""Ecosistema: terreno, agua, obstáculos, refugios, clima y señales químicas.

El mundo es un cuadrado de `tamano_mundo` metros con un mapa de alturas generado a partir de la
semilla: colinas, montañas en los bordes, cuencas que se llenan de agua (lagos) y un río tallado.
Todo lo que las criaturas pueden percibir se consulta en rejillas de 1 m (agua, bloqueos,
distancia al agua) o en listas de objetos (plantas, frutas, refugios).

El clima evoluciona solo: ciclo de día y noche, cuatro estaciones, temperatura que depende de la
hora, la estación, la lluvia y la altitud, episodios de lluvia (cadena de Markov) y sequías que
bajan el nivel del agua y frenan el crecimiento de las plantas.
"""

import math

import numpy as np

from .resources import Recursos

ESTACIONES = ["primavera", "verano", "otoño", "invierno"]
DESVIO_ESTACION = {"primavera": 0.0, "verano": 8.0, "otoño": -1.0, "invierno": -9.0}
LLUVIA_POR_ESTACION = {"primavera": 1 / 500, "verano": 1 / 1600, "otoño": 1 / 450, "invierno": 1 / 700}
NIVEL_AGUA_BASE = 2.0
ALTURA_INFRANQUEABLE = 20.0
PROFUNDIDAD_VADEABLE = 0.9


def _ruido_valor(rng, tam, celdas):
    """Ruido de valor suavizado (interpolación bilineal con suavizado) de tam×tam."""
    reticula = rng.random((celdas + 1, celdas + 1))
    coords = np.linspace(0, celdas, tam, endpoint=False)
    i = coords.astype(int)
    f = coords - i
    f = f * f * (3 - 2 * f)
    a = reticula[i][:, i]
    b = reticula[i][:, i + 1]
    c = reticula[i + 1][:, i]
    d = reticula[i + 1][:, i + 1]
    fx, fy = f[None, :], f[:, None]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


class Ecosistema:
    def __init__(self, config, rng):
        self.config = config
        self.rng = rng
        self.lado = float(config.tamano_mundo)
        self.res = 1.0
        self.celdas = int(self.lado / self.res)
        self._generar_terreno()
        self.tick = 0
        self.lluvia = False
        self.lluvia_restante = 0
        self.sequia_natural = 0          # ticks que quedan de sequía natural
        self.nivel_agua = NIVEL_AGUA_BASE
        self.humedad = 0.6
        self.feromonas = np.zeros((self.celdas // 2, self.celdas // 2))
        self._actualizar_agua()
        self._colocar_objetos()
        self.recursos = Recursos(self, config, rng)
        self.actualizar_clima()

    # ── Generación ─────────────────────────────────────────────────────────────────────────
    def _generar_terreno(self):
        n, rng = self.celdas, self.rng
        h = 3.0 + 4.0 * _ruido_valor(rng, n, 6) + 2.0 * _ruido_valor(rng, n, 14)
        ys, xs = np.mgrid[0:n, 0:n] * self.res
        # Montañas cerca de los bordes
        self.montanas = []
        for _ in range(3):
            lado = rng.integers(4)
            t = rng.uniform(0.15, 0.85) * self.lado
            borde = rng.uniform(0.04, 0.14) * self.lado
            cx, cy = [(t, borde), (t, self.lado - borde), (borde, t), (self.lado - borde, t)][lado]
            alto, sigma = rng.uniform(18, 28), rng.uniform(11, 17)
            h += alto * np.exp(-((xs - cx) ** 2 + (ys - cy) ** 2) / (2 * sigma ** 2))
            self.montanas.append((float(cx), float(cy), float(alto), float(sigma)))
        # Cuencas de lagos
        self.lagos = []
        for k in range(3):
            for _ in range(30):
                cx, cy = rng.uniform(0.22, 0.78, 2) * self.lado
                if all(math.dist((cx, cy), lago[:2]) > 0.3 * self.lado for lago in self.lagos):
                    break
            sigma = rng.uniform(7.5, 10.5)
            h -= 7.5 * np.exp(-((xs - cx) ** 2 + (ys - cy) ** 2) / (2 * sigma ** 2))
            self.lagos.append((float(cx), float(cy), float(sigma)))
        # Río serpenteante desde un borde hasta el primer lago
        lx, ly = self.lagos[0][:2]
        inicio = np.array([rng.uniform(0.2, 0.8) * self.lado, 0.0])
        fin = np.array([lx, ly])
        t = np.linspace(0, 1, 400)
        recta = inicio[None, :] + (fin - inicio)[None, :] * t[:, None]
        normal = np.array([-(fin - inicio)[1], (fin - inicio)[0]]) / (np.linalg.norm(fin - inicio) + 1e-9)
        curva = recta + normal[None, :] * (9 * np.sin(t * 7.0 + rng.uniform(0, 6)))[:, None]
        self.rio = curva
        puntos = np.stack([xs.ravel(), ys.ravel()], axis=1)
        dist = np.full(puntos.shape[0], np.inf)
        for p in curva[::4]:
            dist = np.minimum(dist, np.hypot(puntos[:, 0] - p[0], puntos[:, 1] - p[1]))
        dist = dist.reshape(n, n)
        h = np.where(dist < 6, np.minimum(h, 0.4 + dist * 0.5), h)
        h -= 2.5 * np.exp(-(dist / 1.8) ** 2)
        self.altura = h
        self.infranqueable = h > ALTURA_INFRANQUEABLE

    def _celda(self, x, y):
        i = np.clip((np.asarray(y) / self.res).astype(int), 0, self.celdas - 1)
        j = np.clip((np.asarray(x) / self.res).astype(int), 0, self.celdas - 1)
        return i, j

    def libre(self, x, y, margen=1.5):
        if not (margen <= x <= self.lado - margen and margen <= y <= self.lado - margen):
            return False
        i, j = self._celda_escalar(x, y)
        return not (self.agua[i, j] or self.bloqueo[i, j])

    def _posicion_libre(self, intentos=400, separacion=None, ocupados=(), margen=3.0):
        for _ in range(intentos):
            x, y = self.rng.uniform(margen, self.lado - margen, 2)
            if not self.libre(x, y, margen):
                continue
            if separacion and any(math.dist((x, y), o) < separacion for o in ocupados):
                continue
            return float(x), float(y)
        return None

    def _colocar_objetos(self):
        self.bloqueo = self.infranqueable.copy()
        c = self.config
        self.rocas, self.arboles, self.refugios = [], [], []
        ocupados = []
        for _ in range(c.num_rocas):
            p = self._posicion_libre(separacion=3, ocupados=ocupados)
            if p:
                r = float(self.rng.uniform(0.7, 2.0))
                self.rocas.append({"x": p[0], "y": p[1], "radio": r})
                ocupados.append(p)
        for _ in range(c.num_arboles):
            p = self._posicion_libre(separacion=4, ocupados=ocupados)
            if p:
                self.arboles.append({"x": p[0], "y": p[1], "radio": 0.6, "copa": float(self.rng.uniform(2.2, 3.6))})
                ocupados.append(p)
        for _ in range(c.num_refugios):
            p = self._posicion_libre(separacion=12, ocupados=ocupados, margen=8)
            if p:
                self.refugios.append({"x": p[0], "y": p[1], "radio": 3.0})
                ocupados.append(p)
        self.obstaculos_usuario = []
        self._rasterizar_bloqueos()

    def _rasterizar_bloqueos(self):
        b = self.infranqueable.copy()
        ys, xs = np.mgrid[0:self.celdas, 0:self.celdas] * self.res + self.res / 2
        for o in self.rocas + self.arboles + self.obstaculos_usuario:
            r = o["radio"]
            i0, i1 = int(max(0, o["y"] - r - 1)), int(min(self.celdas, o["y"] + r + 2))
            j0, j1 = int(max(0, o["x"] - r - 1)), int(min(self.celdas, o["x"] + r + 2))
            sub = (xs[i0:i1, j0:j1] - o["x"]) ** 2 + (ys[i0:i1, j0:j1] - o["y"]) ** 2 <= r * r
            b[i0:i1, j0:j1] |= sub
        self.bloqueo = b

    def anadir_obstaculo(self, x, y, radio=1.5):
        """Laboratorio: una roca nueva donde diga el usuario."""
        self.obstaculos_usuario.append({"x": float(x), "y": float(y), "radio": float(radio)})
        self._rasterizar_bloqueos()

    # ── Agua ───────────────────────────────────────────────────────────────────────────────
    def _actualizar_agua(self):
        self.agua = self.altura < self.nivel_agua
        self.agua_profunda = self.altura < self.nivel_agua - PROFUNDIDAD_VADEABLE
        # Distancia aproximada al agua por dilataciones sucesivas (hasta 40 m)
        dist = np.where(self.agua, 0.0, np.inf)
        frente = self.agua.copy()
        visto = self.agua.copy()
        for k in range(1, 41):
            d = frente.copy()
            d[1:] |= frente[:-1]
            d[:-1] |= frente[1:]
            d[:, 1:] |= frente[:, :-1]
            d[:, :-1] |= frente[:, 1:]
            nuevos = d & ~visto
            if not nuevos.any():
                break
            dist[nuevos] = k * self.res
            visto |= nuevos
            frente = nuevos
        self.distancia_agua = dist

    def _celda_escalar(self, x, y):
        n = self.celdas - 1
        i = int(y / self.res)
        j = int(x / self.res)
        return (0 if i < 0 else n if i > n else i), (0 if j < 0 else n if j > n else j)

    def es_agua(self, x, y):
        i, j = self._celda_escalar(x, y)
        return bool(self.agua[i, j])

    def humedad_en(self, x, y):
        i, j = self._celda_escalar(x, y)
        return math.exp(-self.distancia_agua[i, j] / 8.0)

    def en_refugio(self, x, y):
        for r in self.refugios:
            if (x - r["x"]) ** 2 + (y - r["y"]) ** 2 <= r["radio"] ** 2:
                return True
        return False

    def altura_en(self, x, y):
        i, j = self._celda_escalar(x, y)
        return float(self.altura[i, j])

    # ── Feromonas de alarma ────────────────────────────────────────────────────────────────
    def depositar_alarma(self, x, y, cantidad):
        i = int(np.clip(y / 2, 0, self.feromonas.shape[0] - 1))
        j = int(np.clip(x / 2, 0, self.feromonas.shape[1] - 1))
        self.feromonas[i, j] += cantidad

    def alarma_en(self, x, y):
        i = int(np.clip(y / 2, 0, self.feromonas.shape[0] - 1))
        j = int(np.clip(x / 2, 0, self.feromonas.shape[1] - 1))
        return float(self.feromonas[i, j])

    # ── Clima ──────────────────────────────────────────────────────────────────────────────
    @property
    def dia(self):
        return self.tick // self.config.ticks_por_dia

    @property
    def hora(self):
        """Fracción del día (0 = medianoche, 0,5 = mediodía)."""
        return (self.tick % self.config.ticks_por_dia) / self.config.ticks_por_dia

    @property
    def estacion(self):
        return ESTACIONES[(self.dia // self.config.dias_por_estacion) % 4]

    @property
    def en_sequia(self):
        return self.config.sequia or self.sequia_natural > 0

    def actualizar_clima(self):
        elevacion_sol = math.sin(2 * math.pi * (self.hora - 0.25))
        self.luz = float(np.clip(0.18 + elevacion_sol * 1.1, 0.18, 1.0))
        diario = 5.0 * math.sin(2 * math.pi * (self.hora - 0.33))
        self.temperatura = (14.0 + DESVIO_ESTACION[self.estacion] + diario - (3.0 if self.lluvia else 0.0)
                            + (2.5 if self.en_sequia else 0.0) + self.config.temperatura_ajuste)

    def temperatura_en(self, x, y):
        t = self.temperatura - 0.22 * max(0.0, self.altura_en(x, y) - 5.0)
        if self.en_refugio(x, y):
            t = 0.5 * t + 0.5 * 17.0
        return t

    def avanzar(self):
        """Un tick del mundo: clima, agua, plantas y feromonas."""
        self.tick += 1
        c = self.config
        # Lluvia (cadena de Markov)
        if self.lluvia:
            self.lluvia_restante -= 1
            if self.lluvia_restante <= 0:
                self.lluvia = False
        elif not self.en_sequia and self.rng.random() < LLUVIA_POR_ESTACION[self.estacion] * c.lluvia_probabilidad:
            self.lluvia = True
            self.lluvia_restante = int(self.rng.integers(150, 500))
        # Sequías naturales: más probables en verano
        if self.sequia_natural > 0:
            self.sequia_natural -= 1
        elif self.tick % c.ticks_por_dia == 0 and self.estacion == "verano" and self.rng.random() < 0.25:
            self.sequia_natural = int(self.rng.integers(2, 4) * c.ticks_por_dia)
        # Humedad del suelo y nivel del agua
        objetivo_humedad = 1.0 if self.lluvia else (0.15 if self.en_sequia else 0.55)
        self.humedad += (objetivo_humedad - self.humedad) * 0.002
        evaporacion = 0.00012 * max(0.0, self.temperatura - 5.0) / 10.0
        if self.lluvia:
            self.nivel_agua += 0.0009
        else:
            self.nivel_agua -= evaporacion * (2.5 if self.en_sequia else 1.0)
        self.nivel_agua += (NIVEL_AGUA_BASE - self.nivel_agua) * (0.0 if self.en_sequia else 0.0004)
        self.nivel_agua = float(np.clip(self.nivel_agua, 0.3, 2.9))
        if self.tick % 20 == 0:
            self._actualizar_agua()
        self.actualizar_clima()
        self.recursos.avanzar()
        # Las feromonas se evaporan y se difunden
        self.feromonas *= 0.993
        if self.tick % 10 == 0:
            f = self.feromonas
            difusion = 0.6 * f
            difusion[1:] += 0.1 * f[:-1]
            difusion[:-1] += 0.1 * f[1:]
            difusion[:, 1:] += 0.1 * f[:, :-1]
            difusion[:, :-1] += 0.1 * f[:, 1:]
            self.feromonas = difusion

    # ── Exportación para la interfaz ───────────────────────────────────────────────────────
    def descripcion_estatica(self, paso=2):
        """Terreno y objetos fijos, para construir la escena 3D una vez."""
        return {
            "lado": self.lado,
            "resolucion": self.res * paso,
            "alturas": np.round(self.altura[::paso, ::paso], 2).tolist(),
            "rocas": self.rocas + self.obstaculos_usuario,
            "arboles": self.arboles,
            "refugios": self.refugios,
            "rio": np.round(self.rio[::8], 1).tolist(),
        }

    def estado_clima(self):
        return {
            "tick": self.tick,
            "dia": self.dia,
            "hora": round(self.hora, 4),
            "estacion": self.estacion,
            "temperatura": round(self.temperatura, 2),
            "luz": round(self.luz, 3),
            "lluvia": self.lluvia,
            "sequia": self.en_sequia,
            "humedad": round(self.humedad, 3),
            "nivel_agua": round(self.nivel_agua, 3),
            "celdas_agua": int(self.agua.sum()),
        }

    def exportar(self):
        return {
            "tick": self.tick, "lluvia": self.lluvia, "lluvia_restante": self.lluvia_restante,
            "sequia_natural": self.sequia_natural, "nivel_agua": self.nivel_agua, "humedad": self.humedad,
            "obstaculos_usuario": self.obstaculos_usuario, "recursos": self.recursos.exportar(),
        }

    def importar(self, d):
        self.tick = d["tick"]
        self.lluvia, self.lluvia_restante = d["lluvia"], d["lluvia_restante"]
        self.sequia_natural, self.nivel_agua, self.humedad = d["sequia_natural"], d["nivel_agua"], d["humedad"]
        self.obstaculos_usuario = d.get("obstaculos_usuario", [])
        self._rasterizar_bloqueos()
        self._actualizar_agua()
        self.recursos.importar(d["recursos"])
        self.actualizar_clima()

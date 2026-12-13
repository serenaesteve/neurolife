"""Recursos: arbustos con bayas y frutas que caen de los árboles.

Los arbustos producen bayas hasta un máximo; el ritmo depende de la estación, la humedad del
suelo, la cercanía al agua, la temperatura y el multiplicador del laboratorio. Los árboles dejan
caer frutas al suelo (sobre todo en otoño) que se pudren si nadie se las come. La comida es
limitada: lo que se come tarda en volver.
"""

import numpy as np

CRECIMIENTO_ESTACION = {"primavera": 1.25, "verano": 0.85, "otoño": 1.0, "invierno": 0.25}
CAIDA_ESTACION = {"primavera": 0.4, "verano": 0.8, "otoño": 2.2, "invierno": 0.1}
NUTRICION_BAYA = 0.28
NUTRICION_FRUTA = 0.34
VIDA_FRUTA = 1600          # ticks hasta pudrirse
MAX_FRUTAS = 160


class Recursos:
    def __init__(self, mundo, config, rng):
        self.mundo, self.config, self.rng = mundo, config, rng
        posiciones = []
        for _ in range(config.num_arbustos):
            p = mundo._posicion_libre(separacion=2.5, ocupados=posiciones)
            if p:
                posiciones.append(p)
        self.arbusto_pos = np.array(posiciones, dtype=float).reshape(-1, 2)
        n = len(posiciones)
        self.arbusto_max = rng.integers(3, 6, n).astype(float)
        self.arbusto_bayas = np.floor(self.arbusto_max * rng.uniform(0.3, 1.0, n))
        cerca_agua = np.array([mundo.humedad_en(x, y) for x, y in self.arbusto_pos]) if n else np.zeros(0)
        self.arbusto_fertilidad = 0.7 + 0.6 * cerca_agua
        self.fruta_pos = np.zeros((0, 2))
        self.fruta_edad = np.zeros(0)
        self.consumidas = 0          # unidades comidas desde el último muestreo de estadísticas
        self.producidas = 0.0

    # ── Dinámica ───────────────────────────────────────────────────────────────────────────
    def factor_crecimiento(self):
        m = self.mundo
        f = CRECIMIENTO_ESTACION[m.estacion] * (0.4 + m.humedad) * self.config.regeneracion_recursos
        if m.en_sequia:
            f *= 0.25
        if m.temperatura < 2 or m.temperatura > 34:
            f *= 0.3
        return f

    def avanzar(self):
        f = self.factor_crecimiento()
        if self.arbusto_pos.shape[0]:
            crece = (1.0 / 260.0) * f * self.arbusto_fertilidad * (self.arbusto_bayas < self.arbusto_max)
            antes = self.arbusto_bayas.sum()
            self.arbusto_bayas = np.minimum(self.arbusto_max, self.arbusto_bayas + crece)
            self.producidas += self.arbusto_bayas.sum() - antes
        # Frutas que caen de los árboles
        m = self.mundo
        prob = (1.0 / 700.0) * CAIDA_ESTACION[m.estacion] * self.config.regeneracion_recursos * (0.3 if m.en_sequia else 1.0)
        for a in m.arboles:
            if self.fruta_pos.shape[0] < MAX_FRUTAS and self.rng.random() < prob:
                ang = self.rng.uniform(0, 2 * np.pi)
                d = self.rng.uniform(1.2, a["copa"] + 0.8)
                x, y = a["x"] + d * np.cos(ang), a["y"] + d * np.sin(ang)
                if m.libre(x, y, 1.0):
                    self.fruta_pos = np.vstack([self.fruta_pos, [x, y]])
                    self.fruta_edad = np.append(self.fruta_edad, 0.0)
                    self.producidas += 1
        if self.fruta_edad.size:
            self.fruta_edad += 1
            viva = self.fruta_edad < VIDA_FRUTA
            if not viva.all():
                self.fruta_pos, self.fruta_edad = self.fruta_pos[viva], self.fruta_edad[viva]

    # ── Consultas ──────────────────────────────────────────────────────────────────────────
    def fuentes_vegetales(self):
        """Posiciones y cantidad de toda la comida vegetal disponible ahora mismo."""
        con_bayas = self.arbusto_bayas >= 1.0
        pos = np.vstack([self.arbusto_pos[con_bayas], self.fruta_pos])
        cantidad = np.concatenate([np.floor(self.arbusto_bayas[con_bayas]), np.ones(self.fruta_pos.shape[0])])
        return pos, cantidad

    def comer_cerca(self, x, y, alcance):
        """Intenta comer una unidad de lo más cercano al alcance. Devuelve la nutrición obtenida."""
        mejor, tipo, indice = alcance, None, -1
        if self.arbusto_pos.shape[0]:
            d = np.hypot(self.arbusto_pos[:, 0] - x, self.arbusto_pos[:, 1] - y)
            d[self.arbusto_bayas < 1.0] = np.inf
            k = int(np.argmin(d))
            if d[k] <= mejor:
                mejor, tipo, indice = d[k], "baya", k
        if self.fruta_pos.shape[0]:
            d = np.hypot(self.fruta_pos[:, 0] - x, self.fruta_pos[:, 1] - y)
            k = int(np.argmin(d))
            if d[k] <= mejor:
                mejor, tipo, indice = d[k], "fruta", k
        if tipo == "baya":
            self.arbusto_bayas[indice] -= 1.0
            self.consumidas += 1
            return NUTRICION_BAYA, tipo
        if tipo == "fruta":
            self.fruta_pos = np.delete(self.fruta_pos, indice, axis=0)
            self.fruta_edad = np.delete(self.fruta_edad, indice)
            self.consumidas += 1
            return NUTRICION_FRUTA, tipo
        return 0.0, None

    def total_disponible(self):
        return float(np.floor(self.arbusto_bayas).sum() + self.fruta_pos.shape[0])

    # ── Laboratorio ────────────────────────────────────────────────────────────────────────
    def anadir_comida(self, x, y, cantidad=8, radio=5.0):
        anadidas = 0
        for _ in range(cantidad * 4):
            if anadidas >= cantidad or self.fruta_pos.shape[0] >= MAX_FRUTAS + 80:
                break
            ang, d = self.rng.uniform(0, 2 * np.pi), self.rng.uniform(0, radio)
            px, py = x + d * np.cos(ang), y + d * np.sin(ang)
            if self.mundo.libre(px, py, 1.0):
                self.fruta_pos = np.vstack([self.fruta_pos, [px, py]])
                self.fruta_edad = np.append(self.fruta_edad, 0.0)
                anadidas += 1
        return anadidas

    def eliminar_recursos(self, x=None, y=None, radio=None, fraccion=1.0):
        """Quita bayas y frutas (en un radio o en todo el mundo). Devuelve cuántas unidades."""
        if radio is None:
            sel_a = np.ones(self.arbusto_pos.shape[0], dtype=bool)
            sel_f = np.ones(self.fruta_pos.shape[0], dtype=bool)
        else:
            sel_a = np.hypot(self.arbusto_pos[:, 0] - x, self.arbusto_pos[:, 1] - y) <= radio
            sel_f = np.hypot(self.fruta_pos[:, 0] - x, self.fruta_pos[:, 1] - y) <= radio
        quitadas = float(np.floor(self.arbusto_bayas[sel_a] * fraccion).sum())
        self.arbusto_bayas[sel_a] *= (1.0 - fraccion)
        sel_f &= self.rng.random(sel_f.shape[0]) < fraccion
        quitadas += int(sel_f.sum())
        self.fruta_pos, self.fruta_edad = self.fruta_pos[~sel_f], self.fruta_edad[~sel_f]
        return int(quitadas)

    def exportar(self):
        return {"bayas": self.arbusto_bayas.tolist(), "fruta_pos": self.fruta_pos.tolist(),
                "fruta_edad": self.fruta_edad.tolist()}

    def importar(self, d):
        self.arbusto_bayas = np.array(d["bayas"], dtype=float)
        self.fruta_pos = np.array(d["fruta_pos"], dtype=float).reshape(-1, 2)
        self.fruta_edad = np.array(d["fruta_edad"], dtype=float)

    def estado(self):
        return {
            "arbustos": np.round(self.arbusto_pos, 2).tolist(),
            "bayas": np.floor(self.arbusto_bayas).astype(int).tolist(),
            "maximos": self.arbusto_max.astype(int).tolist(),
            "frutas": np.round(self.fruta_pos, 2).tolist(),
        }

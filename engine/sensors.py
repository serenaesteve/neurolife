"""Sistema sensorial: lo que una criatura percibe, convertido en estímulos 0-1 por canal.

Las criaturas no conocen el mundo: solo reciben estos números, uno por neurona sensorial.

Vista
    Campo de visión limitado (ángulo y alcance del genoma; de noche el alcance baja con la luz).
    Se divide en tres sectores: izquierda, centro y derecha. La intensidad de cada sector es la
    cercanía del objeto más próximo de esa categoría (1 = pegado, 0 = en el límite). El agua y
    los obstáculos se buscan con tres rayos por la rejilla del mundo. No hay oclusión entre
    objetos (simplificación).
Olfato
    Dos puntos de muestreo a los lados de la cabeza. La comida huele con una caída exponencial
    (λ = 5 m); la diferencia entre los dos lados se realza (inhibición lateral entre glomérulos),
    así que la criatura puede saber de qué lado viene el olor, no dónde está la comida. También
    huele la humedad (cercanía al agua), a los depredadores, a sus congéneres y las feromonas de
    alarma que dejan las criaturas heridas.
Tacto
    Choque al intentar moverse contra algo, contacto con comida, con agua o con otra criatura.
Sensaciones internas
    Hambre, sed, cansancio, dolor, frío, calor y salud baja.
"""

import math

import numpy as np

from .anatomy import CANALES, INDICE_CANAL

LAMBDA_OLOR = 5.0
ESCALA_OLOR = 4.0       # unidades de olor que dan una intensidad del 63 %
SEPARACION_NARINAS = 0.7
ANGULO_NARINAS = math.radians(55)
MUESTRAS_RAYO = 1.0     # m entre muestras de cada rayo


class Contexto:
    """Lo que hace falta saber del mundo en un tick, calculado una vez para todas las criaturas."""

    def __init__(self, mundo, criaturas):
        self.mundo = mundo
        self.criaturas = criaturas
        self.vegetal_pos, self.vegetal_cant = mundo.recursos.fuentes_vegetales()
        n = len(criaturas)
        self.pos = np.array([[c.x, c.y] for c in criaturas]).reshape(n, 2)
        self.especie = np.array([c.especie.identificador for c in criaturas])
        self.carnivoro = np.array([c.especie.dieta == "carnívora" for c in criaturas], dtype=bool)
        self.refugiado = np.array([c.refugiada for c in criaturas], dtype=bool)
        self.tamano = np.array([c.tamano_actual for c in criaturas])
        self.indice = {c.identificador: i for i, c in enumerate(criaturas)}


def _lim(v):
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else float(v)


def _sectores(rel_ang, dist, alcance, medio_fov, mascara=None):
    """Intensidad (cercanía) en los sectores izq/centro/der del campo visual."""
    visible = (np.abs(rel_ang) <= medio_fov) & (dist <= alcance)
    if mascara is not None:
        visible &= mascara
    if not visible.any():
        return 0.0, 0.0, 0.0
    cercania = np.where(visible, 1.0 - dist / alcance, 0.0)
    tercio = medio_fov / 3.0
    izq = cercania[rel_ang > tercio].max(initial=0.0)
    centro = cercania[np.abs(rel_ang) <= tercio].max(initial=0.0)
    der = cercania[rel_ang < -tercio].max(initial=0.0)
    return float(izq), float(centro), float(der)


def _angulo_relativo(dx, dy, rumbo):
    return (np.arctan2(dy, dx) - rumbo + np.pi) % (2 * np.pi) - np.pi


def percibir(c, ctx):
    """Devuelve el vector de estímulos (uno por canal de anatomy.CANALES) de la criatura c."""
    m = ctx.mundo
    e = np.zeros(len(CANALES))
    g = c.genoma
    alcance = g["rango_vision"] * (0.35 + 0.65 * m.luz)
    medio_fov = math.radians(g["angulo_vision"]) / 2.0
    yo = ctx.indice[c.identificador]

    # ── Comida (según la dieta) ────────────────────────────────────────────────────────────
    comida_pos, comida_cant = c.fuentes_de_comida(ctx, yo)
    if comida_pos.shape[0]:
        dx, dy = comida_pos[:, 0] - c.x, comida_pos[:, 1] - c.y
        dist = np.hypot(dx, dy)
        ang = _angulo_relativo(dx, dy, c.angulo)
        e[INDICE_CANAL["vista·comida·izq"]:INDICE_CANAL["vista·comida·der"] + 1] = _sectores(ang, dist, alcance, medio_fov)
        # Saliencia continua (para el sistema de valores, no es un canal sensorial): cercanía de la
        # comida visible ponderada por lo alineada que está con la cabeza
        visible = (np.abs(ang) <= medio_fov) & (dist <= alcance)
        c.saliencia_comida = float(((1.0 - dist / alcance) * (0.5 + 0.5 * np.cos(ang)))[visible].max(initial=0.0))
        # Olfato bilateral
        olores = []
        for lado in (1.0, -1.0):
            nx = c.x + SEPARACION_NARINAS * math.cos(c.angulo + lado * ANGULO_NARINAS)
            ny = c.y + SEPARACION_NARINAS * math.sin(c.angulo + lado * ANGULO_NARINAS)
            d = np.hypot(comida_pos[:, 0] - nx, comida_pos[:, 1] - ny)
            olores.append(float((comida_cant * np.exp(-d / LAMBDA_OLOR)).sum()))
        total = olores[0] + olores[1]
        intensidad = 1.0 - math.exp(-g["olfato"] * total / ESCALA_OLOR)
        contraste = (olores[0] - olores[1]) / (total + 1e-9)
        e[INDICE_CANAL["olfato·comida·izq"]] = intensidad * _lim(0.5 + 2.5 * contraste)
        e[INDICE_CANAL["olfato·comida·der"]] = intensidad * _lim(0.5 - 2.5 * contraste)
        alcance_boca = 0.9 + 0.5 * c.tamano_actual
        e[INDICE_CANAL["tacto·comida"]] = 1.0 if dist.min() <= alcance_boca else 0.0
        c.olor_comida = intensidad
    else:
        c.olor_comida = 0.0
        c.saliencia_comida = 0.0

    # ── Agua y obstáculos con tres rayos ───────────────────────────────────────────────────
    angulos = np.array([min(medio_fov * 0.66, math.radians(60)), 0.0, -min(medio_fov * 0.66, math.radians(60))])
    distancias = np.arange(MUESTRAS_RAYO, alcance + 1e-9, MUESTRAS_RAYO)
    rx = c.x + np.cos(c.angulo + angulos)[:, None] * distancias[None, :]
    ry = c.y + np.sin(c.angulo + angulos)[:, None] * distancias[None, :]
    fuera = (rx < 0) | (ry < 0) | (rx >= m.lado) | (ry >= m.lado)
    i, j = m._celda(rx, ry)
    agua = m.agua[i, j] & ~fuera
    bloque = m.bloqueo[i, j] | fuera
    for k, sufijo in enumerate(("izq", "centro", "der")):
        if agua[k].any():
            e[INDICE_CANAL[f"vista·agua·{sufijo}"]] = 1.0 - distancias[np.argmax(agua[k])] / alcance
        if bloque[k].any():
            e[INDICE_CANAL[f"vista·obstáculo·{sufijo}"]] = 1.0 - distancias[np.argmax(bloque[k])] / alcance
    e[INDICE_CANAL["olfato·humedad"]] = m.humedad_en(c.x, c.y)
    delante = m.es_agua(c.x + math.cos(c.angulo) * 1.2, c.y + math.sin(c.angulo) * 1.2)
    e[INDICE_CANAL["tacto·agua"]] = 1.0 if (delante or m.es_agua(c.x, c.y)) else 0.0

    # ── Otras criaturas ────────────────────────────────────────────────────────────────────
    if ctx.pos.shape[0] > 1:
        otros = np.ones(ctx.pos.shape[0], dtype=bool)
        otros[yo] = False
        dx, dy = ctx.pos[:, 0] - c.x, ctx.pos[:, 1] - c.y
        dist = np.hypot(dx, dy)
        ang = _angulo_relativo(dx, dy, c.angulo)
        misma = (ctx.especie == c.especie.identificador) & otros
        extrana = (ctx.especie != c.especie.identificador) & otros
        visible = (np.abs(ang) <= medio_fov) & (dist <= alcance)
        for nombre, mascara in (("congénere", misma), ("extraño", extrana)):
            sel = mascara & visible
            if sel.any():
                cerc = np.where(sel, 1.0 - dist / alcance, 0.0)
                e[INDICE_CANAL[f"vista·{nombre}·izq"]] = cerc[ang > 0].max(initial=0.0)
                e[INDICE_CANAL[f"vista·{nombre}·der"]] = cerc[ang <= 0].max(initial=0.0)
        olor_dep = (np.exp(-dist / 8.0) * (ctx.carnivoro & extrana)).sum()
        e[INDICE_CANAL["olfato·depredador"]] = 1.0 - math.exp(-1.5 * g["olfato"] * olor_dep)
        olor_cong = (np.exp(-dist / 6.0) * misma).sum()
        e[INDICE_CANAL["olfato·congénere"]] = 1.0 - math.exp(-g["olfato"] * olor_cong)
        contacto = otros & (dist <= 0.5 + 0.45 * (ctx.tamano + c.tamano_actual))
        e[INDICE_CANAL["tacto·criatura"]] = 1.0 if contacto.any() else 0.0
    e[INDICE_CANAL["olfato·alarma"]] = 1.0 - math.exp(-g["olfato"] * m.alarma_en(c.x, c.y))

    # ── Tacto y sensaciones internas ───────────────────────────────────────────────────────
    e[INDICE_CANAL["tacto·colisión"]] = c.choque
    e[INDICE_CANAL["hambre"]] = c.hambre
    e[INDICE_CANAL["sed"]] = c.sed
    e[INDICE_CANAL["cansancio"]] = 1.0 - c.energia
    e[INDICE_CANAL["dolor"]] = min(1.0, c.dolor)
    e[INDICE_CANAL["frío"]] = _lim((36.5 - c.temperatura) / 6.0)
    e[INDICE_CANAL["calor"]] = _lim((c.temperatura - 39.0) / 4.0)
    e[INDICE_CANAL["salud·baja"]] = _lim(1.0 - c.salud)
    return np.clip(e, 0.0, 1.0)

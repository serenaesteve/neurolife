"""Evolución: reproducción, herencia, mutación, inmigración y genealogía.

Selección natural sin árbitro: nadie puntúa a las criaturas. Solo se reproducen las que siguen
vivas, son adultas, están sanas y bien alimentadas, encuentran pareja de su especie y las dos
«quieren» (su grupo motor de apareamiento está activo a la vez). Lo que se conserva entre
generaciones es lo que permite llegar a ese momento.

Aprendizaje frente a evolución:
  · Las crías reciben un cerebro nuevo construido desde su genoma (recombinado y mutado).
  · No heredan los pesos aprendidos por sus padres. La opción experimental
    `herencia_lamarckiana` copia la matriz sensorial→motora aprendida (media de los padres) para
    poder comparar ambos modelos; viene desactivada.

Inmigración: si una especie herbívora cae por debajo de la población mínima, llegan fundadores
nuevos con genomas aleatorios alrededor de la plantilla de su especie (no copias de las «mejores»,
para no introducir selección artificial). Se registran como inmigrantes en la genealogía y se
puede desactivar desde el laboratorio.
"""

import math

import numpy as np

from .anatomy import INDICE_ACCION
from .genetics import Genoma

VENTANA_MUTUA = 25        # ticks en los que el intento de la pareja sigue contando


class Evolucion:
    def __init__(self, sim):
        self.sim = sim
        self.genealogia = {}          # identificador → ficha (vivas y muertas)
        self.mutaciones_recientes = 0

    # ── Registro genealógico ───────────────────────────────────────────────────────────────
    def registrar_nacimiento(self, c, origen):
        self.genealogia[c.identificador] = {
            "id": c.identificador, "nombre": c.nombre, "especie": c.especie.identificador, "sexo": c.sexo,
            "generacion": c.generacion, "padres": list(c.padres), "hijos": [], "nacimiento": c.nacimiento,
            "muerte": None, "edad": 0, "causa": None, "origen": origen, "tono": round(c.genoma["tono"]),
            "genes": {k: round(v, 4) for k, v in c.genoma.valores.items()},
            "mutaciones": [list(m) for m in c.genoma.mutaciones], "comidas": 0, "crias": 0,
            "genoma_id": c.genoma.identificador,
        }
        for p in c.padres:
            if p in self.genealogia:
                self.genealogia[p]["hijos"].append(c.identificador)

    def registrar_muerte(self, c):
        f = self.genealogia.get(c.identificador)
        if f:
            f.update(muerte=c.muerte, edad=c.edad, causa=c.causa_muerte, comidas=c.estadisticas["comidas"],
                     crias=c.estadisticas["crias"])

    def actualizar_vivas(self):
        for c in self.sim.criaturas.values():
            f = self.genealogia.get(c.identificador)
            if f:
                f.update(edad=c.edad, comidas=c.estadisticas["comidas"], crias=c.estadisticas["crias"])

    # ── Reproducción ───────────────────────────────────────────────────────────────────────
    def intentar_apareamiento(self, c, pareja, tick):
        """c quiere aparearse y toca a `pareja`. Devuelve la cría si hay acuerdo mutuo."""
        sim = self.sim
        cfg = sim.config
        if not cfg.reproduccion:
            return None
        if pareja.especie.identificador != c.especie.identificador or pareja.sexo == c.sexo:
            return None
        if not (c.puede_aparearse(tick, cfg) and pareja.puede_aparearse(tick, cfg)):
            return None
        quiere = (tick - pareja.intento_apareamiento <= VENTANA_MUTUA
                  or pareja.musculos[INDICE_ACCION["aparearse"]] > 0.2)
        if not quiere:
            return None
        if len(sim.criaturas) + len(sim.nacimientos_pendientes) >= cfg.poblacion_maxima:
            return None
        madre, padre = (c, pareja) if c.sexo == "hembra" else (pareja, c)
        for p in (madre, padre):
            p.ultimo_apareamiento = tick
            p.estadisticas["apareamientos"] += 1
            p.estadisticas["crias"] += 1
        madre.energia -= 0.25
        madre.hambre = min(1.0, madre.hambre + 0.15)
        padre.energia -= 0.1
        sim.nacimientos_pendientes.append((madre, padre))
        madre.anotar(tick, "apareamiento", f"Se aparea con {padre.nombre}", 1.5)
        padre.anotar(tick, "apareamiento", f"Se aparea con {madre.nombre}", 1.5)
        return True

    def genoma_de_cria(self, madre, padre):
        sim = self.sim
        cfg = sim.config
        if cfg.evolucion:
            genoma = Genoma.cruzar(madre.genoma, padre.genoma, sim.rng)
            cambios = genoma.mutar(sim.rng, cfg.tasa_mutacion)
            self.mutaciones_recientes += len(cambios)
        else:
            # Sin evolución: las crías salen de la plantilla de su especie, sin herencia
            e = madre.especie
            genoma = Genoma.aleatorio(sim.rng, e.genes_base, e.dispersion, e.mapa_base)
            genoma.padres = (madre.genoma.identificador, padre.genoma.identificador)
            genoma.generacion = max(madre.generacion, padre.generacion) + 1
        return genoma

    def nacer(self, madre, padre, tick):
        sim = self.sim
        genoma = self.genoma_de_cria(madre, padre)
        ang = sim.rng.uniform(0, 2 * math.pi)
        x, y = madre.x + 1.2 * math.cos(ang), madre.y + 1.2 * math.sin(ang)
        if not sim.mundo.libre(x, y, 0.8):
            x, y = madre.x, madre.y
        generacion = max(madre.generacion, padre.generacion) + 1
        cria = sim.anadir_criatura(madre.especie.identificador, x, y, genoma, (madre.identificador, padre.identificador),
                                   generacion, origen="nacimiento")
        madre.hijos.append(cria.identificador)
        padre.hijos.append(cria.identificador)
        if sim.config.herencia_lamarckiana:
            self._copiar_aprendizaje(cria, madre, padre)
        sim.registrar_evento("nacimiento", f"Nace {cria.nombre} ({madre.nombre} × {padre.nombre})",
                             cria.identificador, {"madre": madre.identificador, "padre": padre.identificador,
                                                  "generacion": generacion,
                                                  "mutaciones": [list(m) for m in genoma.mutaciones]})
        return cria

    def _copiar_aprendizaje(self, cria, madre, padre):
        """Opción experimental: la cría recibe la matriz sensorial→motora aprendida por sus padres."""
        matriz = (madre.cerebro.matriz_sensorimotora() + padre.cerebro.matriz_sensorimotora()) / 2
        cerebro = cria.cerebro
        t = cerebro.tejido
        r = cerebro.registro
        rango = cerebro.rango_sinapsis()
        sel = np.flatnonzero(cerebro.vias == "sensorial→motora") + rango.start
        pre = t.s["pre"][sel] - r.inicio
        post = t.s["post"][sel] - r.inicio
        canal = np.searchsorted(cerebro.poblaciones["sens"], pre)
        accion = (post - cerebro.poblaciones["motor"][0]) // cerebro.plan.neuronas_por_accion
        t.s["peso"][sel] = np.minimum(matriz[canal, accion], t.s["peso_max"][sel])

    # ── Inmigración ────────────────────────────────────────────────────────────────────────
    def inmigracion(self, tick):
        sim = self.sim
        cfg = sim.config
        if not cfg.inmigracion:
            return
        for e in sim.especies.values():
            if e.dieta == "carnívora" or not sim.especie_activa.get(e.identificador, False):
                continue
            n = sum(1 for c in sim.criaturas.values() if c.especie.identificador == e.identificador)
            minimo = max(2, int(round(cfg.poblacion_minima * sim.proporcion_especie(e.identificador))))
            while n < minimo and len(sim.criaturas) < cfg.poblacion_maxima:
                genoma = Genoma.aleatorio(sim.rng, e.genes_base, e.dispersion, e.mapa_base)
                # quien llega se une al grupo de su especie, si queda alguien
                grupo = [o for o in sim.criaturas.values() if o.especie.identificador == e.identificador]
                x, y = sim.cerca_de((grupo[0].x, grupo[0].y), 8.0) if grupo else (None, None)
                # llegan jóvenes adultas, como los individuos que se dispersan de otra población
                c = sim.anadir_criatura(e.identificador, x, y, genoma=genoma, origen="inmigración",
                                        edad=float(genoma["madurez"]) * 1.05)
                sim.registrar_evento("inmigración", f"Llega {c.nombre} ({e.nombre})", c.identificador, {})
                n += 1

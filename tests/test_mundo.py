"""Pruebas del mundo: genética, recursos, reproducción y estado guardado."""

import unittest

import numpy as np

from config import ConfigSimulacion
from engine.genetics import GEN, GENES, Genoma, diversidad
from engine.simulation import Simulacion


def simulacion(**cambios):
    datos = dict(semilla=7, poblacion_inicial=6, inmigracion=False)
    datos.update(cambios)
    return Simulacion(ConfigSimulacion(**datos))


class PruebasGenetica(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)
        self.madre = Genoma.aleatorio(self.rng)
        self.padre = Genoma.aleatorio(self.rng)

    def test_los_valores_quedan_dentro_de_su_rango(self):
        g = Genoma({"velocidad": 99.0, "umbral": -200.0}, np.full((30, 8), 3.0))
        self.assertEqual(g["velocidad"], GEN["velocidad"].maximo)
        self.assertEqual(g["umbral"], GEN["umbral"].minimo)
        self.assertTrue((g.mapa_innato <= 1.0).all())

    def test_la_cria_hereda_cada_gen_de_un_progenitor_o_de_la_media(self):
        for _ in range(20):
            cria = Genoma.cruzar(self.madre, self.padre, self.rng)
            for gen in GENES:
                a, b, c = self.madre[gen.nombre], self.padre[gen.nombre], cria[gen.nombre]
                opciones = [a, b] if gen.nombre == "tono" else [a, b, gen.limitar((a + b) / 2)]
                self.assertTrue(any(abs(c - o) < 1e-9 for o in opciones), gen.nombre)
            # el mapa innato se hereda por filas completas (un canal sensorial)
            for fila in range(cria.mapa_innato.shape[0]):
                self.assertTrue(np.array_equal(cria.mapa_innato[fila], self.madre.mapa_innato[fila])
                                or np.array_equal(cria.mapa_innato[fila], self.padre.mapa_innato[fila]))

    def test_generacion_y_padres(self):
        self.padre.generacion = 3
        cria = Genoma.cruzar(self.madre, self.padre, self.rng)
        self.assertEqual(cria.generacion, 4)
        self.assertEqual(cria.padres, (self.madre.identificador, self.padre.identificador))

    def test_sin_tasa_no_hay_mutaciones(self):
        antes = dict(self.madre.valores)
        self.assertEqual(self.madre.mutar(self.rng, 0.0), [])
        self.assertEqual(self.madre.valores, antes)

    def test_las_mutaciones_se_anotan_y_respetan_los_limites(self):
        cambios = self.madre.mutar(self.rng, 1.0)
        self.assertGreater(len(cambios), 10)
        for nombre, antes, despues in (c for c in cambios if c[0] != "mapa_innato"):
            self.assertEqual(self.madre[nombre], despues)
            self.assertNotEqual(antes, despues)
            gen = GEN[nombre]
            self.assertTrue(gen.minimo <= despues <= gen.maximo)
            if gen.entero:
                self.assertEqual(despues, round(despues))

    def test_misma_semilla_mismo_genoma(self):
        a = Genoma.aleatorio(np.random.default_rng(5))
        b = Genoma.aleatorio(np.random.default_rng(5))
        self.assertEqual(a.valores, b.valores)
        self.assertTrue(np.array_equal(a.mapa_innato, b.mapa_innato))

    def test_ida_y_vuelta_por_diccionario(self):
        self.madre.mutar(self.rng, 0.5)
        copia = Genoma.desde_dict(self.madre.como_dict())
        self.assertEqual(copia.valores, self.madre.valores)
        self.assertEqual(copia.mutaciones, self.madre.mutaciones)
        self.assertTrue(np.allclose(copia.mapa_innato, self.madre.mapa_innato, atol=1e-4))

    def test_diversidad(self):
        self.assertAlmostEqual(diversidad([self.madre, Genoma.desde_dict(self.madre.como_dict())]), 0.0, places=4)
        self.assertGreater(diversidad([self.madre, self.padre]), 0.0)


class PruebasRecursos(unittest.TestCase):
    def setUp(self):
        self.sim = simulacion()
        self.r = self.sim.mundo.recursos

    def test_comer_al_alcance_consume_una_unidad(self):
        k = int(np.argmax(self.r.arbusto_bayas))
        x, y = self.r.arbusto_pos[k]
        frutas = self.r.fruta_pos.shape[0]
        total = self.r.total_disponible()
        nutricion, tipo = self.r.comer_cerca(float(x), float(y), 1.0)
        self.assertGreater(nutricion, 0)
        self.assertEqual(self.r.consumidas, 1)
        if tipo == "baya":
            self.assertEqual(self.r.fruta_pos.shape[0], frutas)
        self.assertLessEqual(self.r.total_disponible(), total)

    def test_lejos_de_todo_no_se_come(self):
        self.r.eliminar_recursos()
        self.assertEqual(self.r.total_disponible(), 0)
        self.assertEqual(self.r.comer_cerca(10.0, 10.0, 2.0), (0.0, None))

    def test_anadir_y_quitar_comida_en_un_radio(self):
        self.r.eliminar_recursos()
        x, y = self.sim.mundo._posicion_libre(margen=8.0)
        anadidas = self.r.anadir_comida(x, y, cantidad=6, radio=4.0)
        self.assertGreater(anadidas, 0)
        self.assertEqual(self.r.total_disponible(), anadidas)
        self.assertEqual(self.r.eliminar_recursos(x, y, radio=5.0), anadidas)
        self.assertEqual(self.r.total_disponible(), 0)


class PruebasReproduccion(unittest.TestCase):
    def pareja_lista(self, sim):
        madre = sim.anadir_criatura("lumis", edad=0.4)
        padre = sim.anadir_criatura("lumis", madre.x + 0.6, madre.y, edad=0.4)
        madre.sexo, padre.sexo = "hembra", "macho"
        for c in (madre, padre):
            c.hambre = c.sed = 0.1
            c.energia = c.salud = 1.0
        return madre, padre

    def test_dos_adultas_aptas_tienen_una_cria(self):
        sim = simulacion(poblacion_inicial=0)
        madre, padre = self.pareja_lista(sim)
        t = sim.mundo.tick
        padre.intento_apareamiento = t
        self.assertTrue(sim.evolucion.intentar_apareamiento(madre, padre, t))
        sim.tick()
        crias = [c for c in sim.criaturas.values() if c.padres]
        self.assertEqual(len(crias), 1)
        cria = crias[0]
        self.assertEqual(set(cria.padres), {madre.identificador, padre.identificador})
        self.assertEqual(cria.generacion, 1)
        self.assertEqual(cria.vivido, 0)
        self.assertEqual(sim.contadores["nacimientos"], 1)
        self.assertIn(cria.identificador, madre.hijos)

    def test_no_hay_cria_entre_especies_ni_mismo_sexo_ni_juveniles(self):
        sim = simulacion(poblacion_inicial=0)
        madre, padre = self.pareja_lista(sim)
        t = sim.mundo.tick
        padre.intento_apareamiento = t
        padre.sexo = "hembra"
        self.assertIsNone(sim.evolucion.intentar_apareamiento(madre, padre, t))
        padre.sexo = "macho"
        madre.edad = 10
        self.assertIsNone(sim.evolucion.intentar_apareamiento(madre, padre, t))

    def test_sin_reproduccion_no_nace_nadie(self):
        sim = simulacion(poblacion_inicial=0, reproduccion=False)
        madre, padre = self.pareja_lista(sim)
        padre.intento_apareamiento = sim.mundo.tick
        self.assertIsNone(sim.evolucion.intentar_apareamiento(madre, padre, sim.mundo.tick))

    def test_sin_evolucion_la_cria_sale_de_la_plantilla(self):
        sim = simulacion(poblacion_inicial=0, evolucion=False)
        madre, padre = self.pareja_lista(sim)
        padre.intento_apareamiento = sim.mundo.tick
        sim.evolucion.intentar_apareamiento(madre, padre, sim.mundo.tick)
        sim.tick()
        cria = next(c for c in sim.criaturas.values() if c.padres)
        self.assertEqual(cria.genoma.mutaciones, [])


class PruebasEstado(unittest.TestCase):
    def test_misma_semilla_misma_historia(self):
        a, b = simulacion(), simulacion()
        for _ in range(60):
            a.tick()
            b.tick()
        # los identificadores son uuid y no dependen de la semilla: se compara todo lo demás
        pos = lambda s: sorted((c.nombre, round(c.x, 9), round(c.y, 9), c.accion) for c in s.criaturas.values())
        self.assertEqual(pos(a), pos(b))
        self.assertTrue(np.array_equal(a.tejido.s["peso"], b.tejido.s["peso"]))

    def test_guardar_y_restaurar_continua_igual(self):
        a = simulacion()
        for _ in range(40):
            a.tick()
        npz, meta = a.exportar()
        b = Simulacion.restaurar(npz, meta)
        for _ in range(40):
            a.tick()
            b.tick()
        self.assertEqual(a.mundo.tick, b.mundo.tick)
        for ident, c in a.criaturas.items():
            d = b.criaturas[ident]
            self.assertAlmostEqual(c.x, d.x, places=9)
            self.assertAlmostEqual(c.hambre, d.hambre, places=9)
            self.assertEqual(c.edad_inicial, d.edad_inicial)
        self.assertTrue(np.array_equal(a.tejido.s["peso"], b.tejido.s["peso"]))

    def test_las_fundadoras_llegan_con_edad_pero_sin_experiencia(self):
        sim = simulacion()
        self.assertTrue(any(c.edad > 0 for c in sim.criaturas.values()))
        for c in sim.criaturas.values():
            self.assertEqual(c.vivido, 0)

    def test_morir_no_resta_cambio_sinaptico(self):
        sim = simulacion()
        for _ in range(30):
            sim.tick()
        antes = float(sim.tejido.s["cambio_acumulado"].sum()) + sim.tejido.cambio_retirado
        victima = next(iter(sim.criaturas))
        sim.matar(victima)
        despues = float(sim.tejido.s["cambio_acumulado"].sum()) + sim.tejido.cambio_retirado
        self.assertNotIn(victima, sim.criaturas)
        self.assertAlmostEqual(antes, despues, places=6)


if __name__ == "__main__":
    unittest.main()

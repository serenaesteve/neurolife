"""Pruebas del motor neuronal (Fase 1): LIF, transmisión, inhibición, STDP y dopamina."""

import math
import unittest

import numpy as np

from neuroscience import lif, memory, stdp
from neuroscience.neuron import (INHIBIDORA, INTERNEURONA, MEMORIA, RECOMPENSA, REGION_INTEGRACION,
                                 REGION_MEMORIA, REGION_RECOMPENSA, EspecNeurona, ParametrosLIF)
from neuroscience.synapse import FIJA, HEBBIANA, MODULADA, EspecSinapsis
from neuroscience.tejido import Tejido


def neurona(signo=1.0, **parametros):
    return EspecNeurona(INTERNEURONA, REGION_INTEGRACION, signo, ParametrosLIF(**parametros))


def forzar_impulso(tejido, indice_global):
    """Lleva una neurona por encima del umbral para que dispare en el siguiente paso."""
    tejido.n["v"][indice_global] = 0.0


class PruebasLIF(unittest.TestCase):
    def test_dispara_al_superar_el_umbral_y_no_por_debajo(self):
        t = Tejido(dt=0.1)
        p = ParametrosLIF()
        t.anadir_red([neurona(), neurona()], [])
        corriente_sobre = 20.0   # v_inf = -45 mV > umbral -50 mV
        corriente_bajo = 14.0    # v_inf = -51 mV < umbral
        t.n["corriente_ext"][:] = [corriente_sobre, corriente_bajo]
        t.n["v"][:] = p.v_reinicio
        primer = None
        for paso in range(3000):
            disparo = t.paso()
            if disparo[0] and primer is None:
                primer = (paso + 1) * t.dt
        self.assertGreater(t.n["disparos_total"][0], 0)
        self.assertEqual(t.n["disparos_total"][1], 0, "por debajo del umbral no debe disparar")
        teorico = lif.tiempo_hasta_disparo(corriente_sobre, p)
        self.assertAlmostEqual(primer, teorico, delta=0.05 * teorico)

    def test_frecuencia_coincide_con_la_teoria(self):
        t = Tejido(dt=0.1)
        p = ParametrosLIF()
        t.anadir_red([neurona()], [])
        t.n["corriente_ext"][:] = 30.0
        t.paso(10000)   # 1 s
        teorica = lif.frecuencia_teorica(30.0, p)
        self.assertAlmostEqual(float(t.n["disparos_total"][0]), teorica, delta=0.06 * teorica)

    def test_el_potencial_decae_hacia_el_reposo_sin_estimulo(self):
        t = Tejido(dt=0.1)
        p = ParametrosLIF()
        t.anadir_red([neurona()], [])
        t.n["v"][0] = -55.0
        t.paso(200)   # 20 ms = una constante de tiempo
        esperado = p.v_reposo + (-55.0 - p.v_reposo) * math.exp(-20.0 / p.tau_membrana)
        self.assertAlmostEqual(float(t.n["v"][0]), esperado, delta=0.1)
        t.paso(2000)
        self.assertAlmostEqual(float(t.n["v"][0]), p.v_reposo, delta=0.01)

    def test_periodo_refractario(self):
        t = Tejido(dt=0.1)
        t.anadir_red([neurona(refractario=5.0)], [])
        t.n["corriente_ext"][0] = 500.0    # tan fuerte que dispararía en cada paso
        instantes = []
        for _ in range(500):
            if t.paso()[0]:
                instantes.append(t.paso_actual)
            if t.n["cuenta_refractaria"][0] > 0:
                self.assertEqual(t.n["v"][0], -70.0, "en refractario la membrana queda en el reinicio")
        intervalos = np.diff(instantes) * t.dt
        self.assertGreater(len(intervalos), 5)
        self.assertTrue(np.all(intervalos >= 5.0 - 1e-9), intervalos)

    def test_habituacion_por_adaptacion(self):
        t = Tejido(dt=1.0)
        t.anadir_red([EspecNeurona(0, 0, 1.0, memory.parametros_sensoriales(0.8))], [])
        t.n["corriente_ext"][0] = 30.0
        t.paso(200)
        al_principio = int(t.n["disparos_total"][0])
        t.paso(2600)
        antes = int(t.n["disparos_total"][0])
        t.paso(200)
        al_final = int(t.n["disparos_total"][0]) - antes
        self.assertLess(al_final, 0.7 * al_principio, "un estímulo sostenido debe provocar menos impulsos")
        # Tras retirarlo un rato, la respuesta se recupera
        t.n["corriente_ext"][0] = 0.0
        t.paso(8000)
        antes = int(t.n["disparos_total"][0])
        t.n["corriente_ext"][0] = 30.0
        t.paso(200)
        self.assertGreater(int(t.n["disparos_total"][0]) - antes, 0.8 * al_principio)


class PruebasTransmision(unittest.TestCase):
    def test_un_impulso_viaja_con_su_retraso(self):
        t = Tejido(dt=1.0)
        t.anadir_red([neurona(), neurona()], [EspecSinapsis(0, 1, peso=20.0, retraso=3.0, peso_max=30.0)])
        forzar_impulso(t, 0)
        instantes = {0: [], 1: []}
        for _ in range(10):
            disparo = t.paso()
            for i in (0, 1):
                if disparo[i]:
                    instantes[i].append(t.paso_actual - 1)
        self.assertEqual(instantes[0], [0])
        self.assertEqual(instantes[1], [3], "la neurona destino dispara 3 ms después")

    def test_un_peso_debil_no_basta_pero_varios_impulsos_se_suman(self):
        t = Tejido(dt=1.0)
        t.anadir_red([neurona(), neurona()], [EspecSinapsis(0, 1, peso=6.0, retraso=1.0)])
        forzar_impulso(t, 0)
        t.paso(10)
        self.assertEqual(t.n["disparos_total"][1], 0)
        # Ráfaga rápida: la suma temporal lleva la membrana al umbral
        for _ in range(4):
            forzar_impulso(t, 0)
            t.paso(3)
        self.assertGreater(t.n["disparos_total"][1], 0)

    def test_conexion_inhibidora_reduce_la_actividad(self):
        def frecuencia_destino(con_inhibicion):
            t = Tejido(dt=1.0, semilla=1)
            especs = [neurona(), neurona(signo=INHIBIDORA)]
            sinapsis = [EspecSinapsis(1, 0, peso=10.0, retraso=1.0, peso_max=20.0)] if con_inhibicion else []
            t.anadir_red(especs, sinapsis)
            t.n["corriente_ext"][:] = [25.0, 40.0]   # ritmos distintos: si fueran idénticas, la
            # inhibición llegaría siempre durante el refractario de la destino
            t.paso(1000)
            return int(t.n["disparos_total"][0])

        libre, inhibida = frecuencia_destino(False), frecuencia_destino(True)
        self.assertGreater(libre, 20)
        self.assertLess(inhibida, 0.5 * libre)

    def test_inhibidora_baja_el_potencial(self):
        t = Tejido(dt=1.0)
        t.anadir_red([neurona(), neurona(signo=INHIBIDORA)], [EspecSinapsis(1, 0, peso=5.0, retraso=1.0)])
        forzar_impulso(t, 1)
        t.paso(2)
        self.assertLess(t.n["v"][0], -65.0 - 4.0)


class PruebasPlasticidad(unittest.TestCase):
    def emparejar(self, desfase, plasticidad=HEBBIANA, repeticiones=30, **params):
        """Fuerza impulsos de pre (0) y post (1) separados `desfase` ms, una y otra vez."""
        t = Tejido(dt=1.0, pasos_normalizacion=0)
        t.anadir_red([neurona(), neurona()],
                     [EspecSinapsis(0, 1, peso=2.0, retraso=1.0, plasticidad=plasticidad)],
                     {"eta_hebbiana": 1.0, "amplitud_stdp": 0.05, **params})
        for _ in range(repeticiones):
            primero, segundo = (0, 1) if desfase > 0 else (1, 0)
            forzar_impulso(t, primero)
            t.paso(abs(desfase))
            forzar_impulso(t, segundo)
            t.paso(100)
        return t

    def test_stdp_refuerza_si_el_origen_dispara_antes(self):
        t = self.emparejar(+5)
        self.assertGreater(t.s["peso"][0], 2.0 + 0.5)

    def test_stdp_debilita_si_el_origen_dispara_despues(self):
        t = self.emparejar(-5)
        self.assertLess(t.s["peso"][0], 2.0 - 0.5)

    def test_cuanto_mas_lejos_menos_cambia(self):
        cerca = self.emparejar(+3).s["peso"][0] - 2.0
        lejos = self.emparejar(+40).s["peso"][0] - 2.0
        self.assertGreater(cerca, 2 * lejos)
        self.assertGreater(lejos, 0)

    def test_ventana_teorica(self):
        self.assertGreater(stdp.ventana(10), 0)
        self.assertLess(stdp.ventana(-10), 0)
        self.assertAlmostEqual(stdp.ventana(20), math.exp(-1))

    def test_las_sinapsis_fijas_no_cambian(self):
        t = self.emparejar(+5, plasticidad=FIJA)
        self.assertEqual(t.s["peso"][0], 2.0)

    def test_historial_de_pesos(self):
        t = self.emparejar(+5)
        historial = t.historial_peso(0)
        self.assertGreater(len(historial), 3)
        self.assertLess(historial[0][1], historial[-1][1])


class PruebasDopamina(unittest.TestCase):
    """R-STDP: el emparejamiento solo deja huella si llega dopamina mientras dura la elegibilidad."""

    def red(self):
        t = Tejido(dt=1.0, pasos_normalizacion=0, semilla=3)
        especs = [neurona(), neurona()]
        especs += [EspecNeurona(RECOMPENSA, REGION_RECOMPENSA, 1.0, ParametrosLIF(ruido=1.5)) for _ in range(4)]
        t.anadir_red(especs, [EspecSinapsis(0, 1, peso=2.0, retraso=1.0, plasticidad=MODULADA)],
                     {"eta": 0.02, "amplitud_stdp": 0.05, "tau_elegibilidad": 500.0})
        from neuroscience.neuromodulation import corriente_para_recompensa
        t.n["corriente_ext"][2:] = corriente_para_recompensa(0.0)
        t.paso(4000)    # la línea base de dopamina se asienta con el disparo tónico
        return t, corriente_para_recompensa

    def ensayo(self, recompensa):
        t, corriente = self.red()
        peso_inicial = t.s["peso"][0]
        for _ in range(10):
            forzar_impulso(t, 0)
            t.paso(5)
            forzar_impulso(t, 1)
            t.paso(50)                       # la recompensa llega 50 ms después (diferida)
            t.n["corriente_ext"][2:] = corriente(recompensa)
            t.paso(100)
            t.n["corriente_ext"][2:] = corriente(0.0)
            t.paso(700)
        return t.s["peso"][0] - peso_inicial

    def test_la_recompensa_refuerza(self):
        self.assertGreater(self.ensayo(1.0), 1.0)

    def test_sin_recompensa_apenas_cambia(self):
        self.assertLess(abs(self.ensayo(0.0)), 0.5)

    def test_el_castigo_debilita(self):
        self.assertLess(self.ensayo(-1.0), -0.3)

    def test_la_recompensa_pesa_mas_que_el_azar(self):
        self.assertGreater(self.ensayo(1.0), self.ensayo(0.0) + 0.8)

    def test_sin_aprendizaje_no_cambia_nada(self):
        t, corriente = self.red()
        t.b["aprendizaje"][:] = 0.0
        forzar_impulso(t, 0)
        t.paso(5)
        forzar_impulso(t, 1)
        t.paso(20)
        t.n["corriente_ext"][2:] = corriente(1.0)
        t.paso(200)
        self.assertEqual(t.s["peso"][0], 2.0)
        self.assertNotEqual(t.s["elegibilidad"][0], 0.0, "la traza se calcula aunque no se aprenda")


class PruebasMemoria(unittest.TestCase):
    def test_actividad_persistente_tras_el_estimulo(self):
        def persistencia(recurrencia):
            t = Tejido(dt=1.0, semilla=5, pasos_normalizacion=0)
            n = 12
            especs = [EspecNeurona(MEMORIA, REGION_MEMORIA, 1.0, memory.PARAMETROS_MEMORIA) for _ in range(n)]
            especs += [EspecNeurona(MEMORIA, REGION_MEMORIA, INHIBIDORA, memory.PARAMETROS_MEMORIA_INHIBIDORA)
                       for _ in range(2)]
            rng = np.random.default_rng(0)
            sinapsis = []
            for i in range(n):
                for j in range(n):
                    if i != j and rng.random() < 0.5:
                        sinapsis.append(EspecSinapsis(i, j, peso=recurrencia, retraso=float(rng.integers(1, 5))))
                for k in (n, n + 1):
                    sinapsis.append(EspecSinapsis(i, k, peso=3.0))
                    sinapsis.append(EspecSinapsis(k, i, peso=memory.PESO_INHIBICION_MEMORIA))
            ident = t.anadir_red(especs, sinapsis)
            g = t.observar(ident)
            t.paso(300)
            t.n["corriente_ext"][:n] = 30.0
            t.paso(150)
            t.n["corriente_ext"][:n] = 0.0
            t.paso(700)
            _, _, impulsos = g.ordenada()
            return memory.duracion_persistencia(impulsos[:, :n], t.dt, fin_estimulo=450)

        sin = persistencia(0.0)
        con = persistencia(memory.PESO_RECURRENTE)
        self.assertLess(sin, 60)
        self.assertGreater(con, 3 * max(sin, 20), f"sin recurrencia {sin} ms, con recurrencia {con} ms")

    def test_familiaridad(self):
        self.assertAlmostEqual(memory.familiaridad([1, 0, 2], [2, 0, 4]), 1.0)
        self.assertAlmostEqual(memory.familiaridad([1, 0], [0, 1]), 0.0)


class PruebasTejido(unittest.TestCase):
    def test_quitar_una_red_conserva_las_demas(self):
        t = Tejido(dt=1.0)
        a = t.anadir_red([neurona(), neurona()], [EspecSinapsis(0, 1, peso=20.0, peso_max=30.0)])
        b = t.anadir_red([neurona(), neurona(), neurona()], [EspecSinapsis(0, 2, peso=20.0, retraso=2.0, peso_max=30.0)])
        c = t.anadir_red([neurona()], [])
        t.n["v"][3] = -60.0
        t.quitar_red(a)
        self.assertEqual(t.num_neuronas, 4)
        self.assertEqual(t.registro(b).inicio, 0)
        self.assertEqual(t.registro(c).inicio, 3)
        self.assertEqual(t.n["v"][1], -60.0)
        self.assertEqual((int(t.s["pre"][0]), int(t.s["post"][0])), (0, 2))
        forzar_impulso(t, 0)
        t.paso(4)
        self.assertEqual(t.n["disparos_total"][2], 1, "la red que queda sigue transmitiendo")

    def test_las_redes_no_se_mezclan(self):
        t = Tejido(dt=1.0)
        t.anadir_red([neurona(), neurona()], [EspecSinapsis(0, 1, peso=20.0, peso_max=30.0)])
        t.anadir_red([neurona(), neurona()], [])
        forzar_impulso(t, 0)
        t.paso(5)
        self.assertEqual(t.n["disparos_total"][1], 1)
        self.assertEqual(t.n["disparos_total"][2:].sum(), 0)

    def test_exportar_e_importar(self):
        t = Tejido(dt=1.0, semilla=2)
        t.anadir_red([neurona(ruido=3.0) for _ in range(5)],
                     [EspecSinapsis(i, (i + 1) % 5, peso=4.0, plasticidad=HEBBIANA) for i in range(5)])
        t.n["corriente_ext"][:] = 14.0
        t.paso(300)
        datos, meta = t.exportar()
        copia = Tejido(dt=1.0)
        copia.importar(datos, meta)
        np.testing.assert_array_equal(copia.n["v"], t.n["v"])
        np.testing.assert_array_equal(copia.s["peso"], t.s["peso"])
        self.assertEqual(copia.paso_actual, t.paso_actual)


if __name__ == "__main__":
    unittest.main()

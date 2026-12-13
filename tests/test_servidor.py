"""Pruebas de la base de datos (repositorio en memoria), la persistencia por lotes y la API."""

import shutil
import tempfile
import time
import unittest

from config import ConfigServidor, ConfigSimulacion
from database.connection import RepositorioSBD
from engine.simulation import Simulacion
from services.persistence import Persistencia


def repositorio():
    repo = RepositorioSBD(None)
    repo.preparar_esquema()
    return repo


class PruebasRepositorio(unittest.TestCase):
    def setUp(self):
        self.repo = repositorio()
        self.eco = self.repo.insertar("ecosistemas", {"nombre": "prueba", "semilla": 1, "configuracion": {"a": [1, 2]}})

    def test_esquema_completo(self):
        self.assertEqual(len(self.repo.tablas()), 16)

    def test_json_y_filtros(self):
        fila = self.repo.uno("ecosistemas", {"id": self.eco})
        self.assertEqual(fila["configuracion"], {"a": [1, 2]})
        self.repo.insertar_varios("eventos", [{"ecosistema_id": self.eco, "tick": i, "dia": 0, "tipo": "t",
                                               "texto": f"e{i}"} for i in range(900)])
        self.assertEqual(self.repo.contar("eventos", {"ecosistema_id": self.eco}), 900)
        filas = self.repo.buscar("eventos", {"tick": [3, 5, 7]}, orden="tick", desc=True)
        self.assertEqual([f["tick"] for f in filas], [7, 5, 3])
        pagina = self.repo.buscar("eventos", {"ecosistema_id": self.eco}, orden="tick", limite=10, saltar=20)
        self.assertEqual([f["tick"] for f in pagina], list(range(20, 30)))

    def test_transaccion_que_falla_no_deja_nada(self):
        with self.assertRaises(RuntimeError):
            with self.repo.transaccion():
                self.repo.insertar("eventos", {"ecosistema_id": self.eco, "tick": 1, "dia": 0, "tipo": "t", "texto": "x"})
                raise RuntimeError("falla a mitad")
        self.assertEqual(self.repo.contar("eventos", {"ecosistema_id": self.eco}), 0)

    def test_borrar_exige_filtro(self):
        with self.assertRaises(Exception):
            self.repo.borrar("eventos", {})


class PruebasPersistencia(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp(prefix="neurolife-")
        self.repo = repositorio()
        self.p = Persistencia(self.repo, self.carpeta)
        self.sim = Simulacion(ConfigSimulacion(semilla=3, poblacion_inicial=6))
        self.p.nuevo_ecosistema(self.sim, "prueba")

    def tearDown(self):
        self.p.cerrar()
        shutil.rmtree(self.carpeta, ignore_errors=True)

    def test_volcado_por_lotes(self):
        for _ in range(120):
            self.sim.tick()
        self.p.volcar(self.sim)
        self.p.esperar()
        self.assertIsNone(self.p.ultimo_error)
        eco = self.p.ecosistema_id
        self.assertEqual(self.repo.contar("criaturas", {"ecosistema_id": eco}), len(self.sim.evolucion.genealogia))
        self.assertGreater(self.repo.contar("genes"), 0)
        self.assertGreater(self.repo.contar("estadisticas", {"ecosistema_id": eco}), 0)
        # un segundo volcado sin cambios no duplica criaturas
        self.p.volcar(self.sim)
        self.p.esperar()
        self.assertEqual(self.repo.contar("criaturas", {"ecosistema_id": eco}), len(self.sim.evolucion.genealogia))

    def test_guardar_y_leer_estado_con_huella(self):
        for _ in range(30):
            self.sim.tick()
        eid = self.p.guardar_estado(self.sim, "foto").result(timeout=30)
        fila, npz, meta = self.p.leer_estado(eid)
        self.assertEqual(fila["tick"], self.sim.mundo.tick)
        copia = Simulacion.restaurar(npz, meta)
        self.assertEqual(sorted(copia.criaturas), sorted(self.sim.criaturas))

    def test_instantanea_de_cerebro(self):
        self.sim.tick()
        ident = next(iter(self.sim.criaturas))
        self.p.volcar(self.sim)
        self.p.esperar()
        resultado = self.p.instantanea_cerebro(self.sim, ident, "prueba")
        if hasattr(resultado, "result"):
            resultado = resultado.result(timeout=30)
        cerebro = self.sim.criaturas[ident].cerebro
        self.assertEqual(self.repo.contar("neuronas"), cerebro.registro.fin - cerebro.registro.inicio)
        self.assertEqual(self.repo.contar("sinapsis"), cerebro.rango_sinapsis().stop - cerebro.rango_sinapsis().start)


class PruebasAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import crear_app
        cls.carpeta = tempfile.mkdtemp(prefix="neurolife-api-")
        cfg = ConfigServidor(bd="memoria", carpeta_estados=cls.carpeta, clave_secreta="pruebas", requiere_cuenta=False)
        cls.app, _ = crear_app(cfg, ConfigSimulacion(semilla=5, poblacion_inicial=6), arrancar=True)
        cls.motor = cls.app.config["MOTOR"]
        cls.c = cls.app.test_client()
        fin = time.time() + 20
        while cls.motor.sim.mundo.tick < 5 and time.time() < fin:
            time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.motor.detener()
        cls.app.config["PERSISTENCIA"].cerrar()
        shutil.rmtree(cls.carpeta, ignore_errors=True)

    def get(self, ruta, codigo=200):
        r = self.c.get(ruta)
        self.assertEqual(r.status_code, codigo, f"{ruta}: {r.get_data(as_text=True)[:200]}")
        return r.get_json()

    def post(self, ruta, datos=None, codigo=200):
        r = self.c.post(ruta, json=datos or {})
        self.assertEqual(r.status_code, codigo, f"{ruta}: {r.get_data(as_text=True)[:200]}")
        return r.get_json()

    def test_estado_y_mundo(self):
        d = self.get("/api/estado")["datos"]
        self.assertEqual(d["bd"]["motor"], "sbd")
        self.assertGreaterEqual(d["vivas"], 1)
        self.assertIn("alturas", self.get("/api/mundo/estatico")["datos"])

    def test_criatura_y_su_cerebro_real(self):
        ident = self.get("/api/criaturas")["datos"][0]["id"]
        ficha = self.get(f"/api/criaturas/{ident}")["datos"]
        self.assertEqual(ficha["id"], ident)
        cerebro = self.get(f"/api/criaturas/{ident}/cerebro")["datos"]
        real = self.motor.ejecutar(lambda s: s.criaturas[ident].cerebro.registro)
        self.assertEqual(len(cerebro["neuronas"]), real.fin - real.inicio)
        neurona = self.get(f"/api/criaturas/{ident}/neurona/0")["datos"]
        self.assertIn("umbral", neurona)

    def test_laboratorio_valida_y_aplica(self):
        antes = self.motor.ejecutar(lambda s: s.mundo.recursos.total_disponible())
        n = self.post("/api/lab/anadir_comida", {"cantidad": 5})["datos"]
        despues = self.motor.ejecutar(lambda s: s.mundo.recursos.total_disponible())
        self.assertGreaterEqual(despues, antes + n - 3)   # mientras tanto alguna puede haberse comido
        self.post("/api/lab/anadir_criatura", {"especie": "nadie"}, codigo=400)
        self.post("/api/lab/temperatura", {"ajuste": 3})
        self.assertEqual(self.motor.ejecutar(lambda s: s.config.temperatura_ajuste), 3.0)
        self.post("/api/lab/temperatura", {"ajuste": 0})

    def test_laboratorio_vuelve_a_los_valores_de_origen(self):
        self.post("/api/lab/temperatura", {"ajuste": -9})
        self.post("/api/lab/sequia", {"activa": True})
        self.post("/api/lab/neuronal", {"multiplicador_ruido": 2.5})
        self.post("/api/lab/origen", {"grupo": "entorno"})
        c = self.motor.ejecutar(lambda s: (s.config.temperatura_ajuste, s.config.sequia, s.config.multiplicador_ruido))
        self.assertEqual(c[:2], (0.0, False))
        self.assertEqual(c[2], 2.5)                     # los cerebros no se tocan al reiniciar el entorno
        self.post("/api/lab/origen", {"grupo": "cerebros"})
        self.assertEqual(self.motor.ejecutar(lambda s: s.config.multiplicador_ruido), 1.0)
        self.post("/api/lab/origen", {"grupo": "otro"}, codigo=400)

    def test_control_de_velocidad(self):
        self.post("/api/control", {"velocidad": 2})
        self.assertEqual(self.get("/api/estado")["datos"]["velocidad"], 2)
        self.post("/api/control", {"velocidad": 1})

    def test_exportar_csv_y_json(self):
        r = self.c.get("/api/exportar/genealogia.csv")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.content_type)
        self.assertGreater(len(r.get_data(as_text=True).splitlines()), 1)
        self.assertEqual(self.c.get("/api/exportar/series.json").status_code, 200)
        self.assertEqual(self.c.get("/api/exportar/series.xml").status_code, 400)

    def test_cuentas(self):
        self.post("/api/registro", {"nombre": "ana", "clave": "corta"}, codigo=400)
        self.post("/api/registro", {"nombre": "ana_lab", "clave": "una clave larga"})
        self.post("/api/registro", {"nombre": "ana_lab", "clave": "otra clave larga"}, codigo=400)
        self.post("/api/salir")
        self.post("/api/entrar", {"nombre": "ana_lab", "clave": "mal"}, codigo=401)
        self.assertEqual(self.post("/api/entrar", {"nombre": "ana_lab", "clave": "una clave larga"})["datos"]["usuario"], "ana_lab")
        self.post("/api/salir")


if __name__ == "__main__":
    unittest.main()

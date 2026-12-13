"""El motor en marcha: un hilo propio que avanza la simulación sin bloquear Flask.

  · Todas las modificaciones de la simulación (laboratorio, editor, cargar estados…) entran por
    `ejecutar(funcion)`: se ponen en una cola y el hilo las aplica entre dos ticks, así nunca hay
    dos hilos tocando los arrays del tejido a la vez.
  · Los paquetes para la interfaz se agrupan: posiciones a ~12 por segundo, actividad del cerebro
    observado a ~10, resumen y series cuando cambian. Cada paquete sale de datos reales del motor.
  · Cada VOLCADO_CADA_TICKS se manda un lote a la base de datos (services/persistence.py) y cada
    `guardar_cada_ticks` un estado completo automático.
"""

import queue
import threading
import time
import traceback
from concurrent.futures import Future

import numpy as np

from config import ConfigSimulacion
from engine.simulation import Simulacion
from services.persistence import VOLCADO_CADA_TICKS

VELOCIDADES = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 0.0)     # 0 = lo más rápido posible
TICKS_MAXIMOS_POR_VUELTA = 12


class Motor:
    def __init__(self, socketio, persistencia, cfg_servidor, config_sim=None, nombre="Ecosistema principal"):
        self.socketio = socketio
        self.persistencia = persistencia
        self.cfg = cfg_servidor
        self.sim = Simulacion(config_sim or ConfigSimulacion())
        self.nombre = nombre
        self.pausado = False
        self.velocidad = 1.0
        self.ticks_por_segundo = 0.0
        self._ordenes = queue.Queue()
        self._parar = threading.Event()
        self._hilo = None
        self._observadas = {}            # criatura → número de clientes mirando su cerebro
        self._ultimo_paso_cerebro = {}
        self._neurona_elegida = {}       # criatura → neurona cuya traza de potencial se envía
        self._ultimo_evento = 0
        self._ultima_serie = -1
        self._ultimo_volcado = 0
        self._ultimo_autoguardado = 0
        self._marcas = {"mundo": 0.0, "resumen": 0.0, "recursos": 0.0}
        self._ticks_medidos = []
        self.ecosistema_id = None
        self.error = None
        self.clientes = 0                # navegadores conectados por Socket.IO
        self._sin_publico_desde = time.monotonic()
        self.reanudado = None

    # ── Arranque y parada ──────────────────────────────────────────────────────────────────
    def arrancar(self):
        if self.persistencia:
            if not (getattr(self.cfg, "reanudar", False) and self._reanudar()):
                self.ecosistema_id = self.persistencia.nuevo_ecosistema(self.sim, self.nombre)
        self._ultimo_volcado = self._ultimo_autoguardado = self.sim.mundo.tick
        self._hilo = threading.Thread(target=self._bucle, name="neurolife-motor", daemon=True)
        self._hilo.start()

    def _reanudar(self):
        """Continúa el último ecosistema desde su estado guardado más reciente."""
        try:
            fila = self.persistencia.ultimo_estado()
            if not fila:
                return False
            _, npz, meta = self.persistencia.leer_estado(fila["id"])
            sim = Simulacion.restaurar(npz, meta)
            eco = self.persistencia.repo.uno("ecosistemas", {"id": fila["ecosistema_id"]})
            self.sim = sim
            self.nombre = eco["nombre"] if eco else self.nombre
            self.ecosistema_id = self.persistencia.continuar_ecosistema(sim, fila["ecosistema_id"])
            self._ultimo_evento = max((e.get("n", 0) for e in sim.eventos), default=0)
            self._ultima_serie = sim.series[-1]["tick"] if sim.series else -1
            self.reanudado = {"estado": fila["id"], "tick": sim.mundo.tick}
            print(f"NeuroLife: reanudado «{self.nombre}» desde el tick {sim.mundo.tick} (estado {fila['id']})", flush=True)
            return True
        except Exception as e:     # un estado dañado no impide arrancar: se empieza un mundo nuevo
            print(f"NeuroLife: no se ha podido reanudar ({type(e).__name__}: {e}); mundo nuevo", flush=True)
            self.sim = Simulacion(self.sim.config)
            return False

    def detener(self):
        if self._parar.is_set():
            return
        self._parar.set()
        if self._hilo:
            self._hilo.join(timeout=5)
        if self.persistencia:
            try:
                self.persistencia.volcar(self.sim)
                if getattr(self.cfg, "reanudar", False):
                    self.persistencia.guardar_estado(self.sim, "Al parar el servidor", automatico=True).result(timeout=30)
                self.persistencia.esperar()
            except Exception:
                traceback.print_exc()

    def conectado(self, mas):
        """Lleva la cuenta de navegadores conectados (para la pausa sin público)."""
        self.clientes = max(0, self.clientes + (1 if mas else -1))
        if self.clientes == 0:
            self._sin_publico_desde = time.monotonic()

    @property
    def dormido(self):
        """Con NEUROLIFE_PAUSA_SIN_PUBLICO=s, el mundo se detiene si nadie lo mira durante s segundos."""
        espera = getattr(self.cfg, "pausa_sin_publico", 0)
        return bool(espera) and self.clientes == 0 and time.monotonic() - self._sin_publico_desde > espera

    # ── Órdenes desde otros hilos ──────────────────────────────────────────────────────────
    def ejecutar(self, funcion, esperar=True, tiempo=30):
        """Ejecuta funcion(sim) en el hilo del motor. Devuelve su resultado (o el futuro)."""
        futuro = Future()
        self._ordenes.put((funcion, futuro))
        return futuro.result(timeout=tiempo) if esperar else futuro

    def _atender_ordenes(self):
        while True:
            try:
                funcion, futuro = self._ordenes.get_nowait()
            except queue.Empty:
                return
            if not futuro.set_running_or_notify_cancel():
                continue
            try:
                futuro.set_result(funcion(self.sim))
            except Exception as e:      # el error vuelve a quien lo pidió; el motor sigue
                futuro.set_exception(e)

    # ── Bucle principal ────────────────────────────────────────────────────────────────────
    def _bucle(self):
        siguiente = time.perf_counter()
        while not self._parar.is_set():
            try:
                self._atender_ordenes()
                ahora = time.perf_counter()
                hechos = 0
                if not self.pausado and not self.dormido and self.sim is not None:
                    if self.velocidad == 0:
                        limite = ahora + 0.06
                        while time.perf_counter() < limite and hechos < 60:
                            self._un_tick()
                            hechos += 1
                        siguiente = time.perf_counter()
                    else:
                        intervalo = self.sim.config.segundos_por_tick / self.velocidad
                        while ahora >= siguiente and hechos < TICKS_MAXIMOS_POR_VUELTA:
                            self._un_tick()
                            hechos += 1
                            siguiente += intervalo
                        if ahora - siguiente > 1.0:       # el ordenador no llega: no acumular deuda
                            siguiente = ahora
                else:
                    siguiente = ahora
                self._emitir(time.perf_counter())
                espera = 0.004 if self.velocidad == 0 and not self.pausado else \
                    max(0.002, min(0.03, siguiente - time.perf_counter()))
                time.sleep(espera)
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                traceback.print_exc()
                self.pausado = True
                self._emitir_aviso("El motor se ha pausado por un error: " + self.error)

    def _un_tick(self):
        sim = self.sim
        sim.tick()
        ahora = time.perf_counter()
        self._ticks_medidos.append(ahora)
        while self._ticks_medidos and ahora - self._ticks_medidos[0] > 2.0:
            self._ticks_medidos.pop(0)
        t = sim.mundo.tick
        if self.persistencia:
            if t - self._ultimo_volcado >= VOLCADO_CADA_TICKS:
                self._ultimo_volcado = t
                self.persistencia.volcar(sim)
            if t - self._ultimo_autoguardado >= sim.config.guardar_cada_ticks:
                self._ultimo_autoguardado = t
                self.persistencia.guardar_estado(sim, f"Autoguardado del día {sim.mundo.dia}", automatico=True)

    # ── Paquetes para la interfaz ──────────────────────────────────────────────────────────
    def _emitir(self, ahora):
        if self.socketio is None:
            return
        sim, m = self.sim, self._marcas
        if ahora - m["mundo"] >= 1.0 / self.cfg.fps_mundo:
            m["mundo"] = ahora
            paquete = {"tick": sim.mundo.tick, "clima": sim.mundo.estado_clima(),
                       "criaturas": [c.resumen(sim.config) for c in sim.criaturas.values()]}
            if ahora - m["recursos"] >= 0.5:
                m["recursos"] = ahora
                paquete["recursos"] = sim.mundo.recursos.estado()
            self.socketio.emit("mundo", paquete)
            self._emitir_cerebros()
        if ahora - m["resumen"] >= 1.0:
            m["resumen"] = ahora
            self.socketio.emit("resumen", self.resumen())
            nuevas = [s for s in sim.series if s["tick"] > self._ultima_serie]
            if nuevas:
                self._ultima_serie = nuevas[-1]["tick"]
                self.socketio.emit("series", nuevas)
            eventos = [e for e in sim.eventos if e.get("n", 0) > self._ultimo_evento]
            if eventos:
                self._ultimo_evento = eventos[-1]["n"]
                self.socketio.emit("eventos", eventos[-30:])

    def _emitir_cerebros(self):
        sim = self.sim
        for ident in list(self._observadas):
            c = sim.criaturas.get(ident)
            if c is None:
                self.socketio.emit("cerebro_fin", {"id": ident}, to=f"cerebro:{ident}")
                self._observadas.pop(ident, None)
                sim.tejido.observar(ident, False)
                continue
            self.socketio.emit("cerebro", self.actividad_cerebro(ident), to=f"cerebro:{ident}")

    def actividad_cerebro(self, ident, desde=None):
        """Impulsos y potenciales reales grabados desde el último paquete."""
        sim = self.sim
        c = sim.criaturas[ident]
        t = sim.tejido
        g = t.observar(ident)
        pasos, v, imp = g.ordenada()
        ultimo = self._ultimo_paso_cerebro.get(ident, -1) if desde is None else desde
        nuevos = pasos > ultimo
        if pasos.size:
            self._ultimo_paso_cerebro[ident] = int(pasos[-1])
        filas, neuronas = np.nonzero(imp[nuevos])
        p_nuevos = pasos[nuevos]
        r = c.cerebro.registro
        d, d_base = c.cerebro.dopamina
        return {
            "id": ident, "tick": sim.mundo.tick, "paso": int(pasos[-1]) if pasos.size else 0,
            "impulsos": [[int(n), int(p_nuevos[f])] for f, n in zip(filas, neuronas)][-3000:],
            "potencial": np.round(t.n["v"][r.inicio:r.fin], 1).tolist(),
            "umbral": np.round(t.n["umbral"][r.inicio:r.fin], 1).tolist(),
            "tasa": np.round(t.n["tasa"][r.inicio:r.fin], 1).tolist(),
            "neurona": self._neurona_elegida.get(ident),
            "traza": self._traza(ident, p_nuevos, v[nuevos]),
            "dopamina": round(d, 4), "dopamina_base": round(d_base, 4),
            "recompensa": round(c.ultima_recompensa, 4),
            "musculos": np.round(c.musculos, 3).tolist(), "accion": c.accion,
            "estimulos": np.round(c.ultimos_estimulos, 3).tolist(),
            "regiones": {k: round(v_, 2) for k, v_ in c.cerebro.actividad_regiones().items()},
        }

    def _traza(self, ident, pasos, v):
        k = self._neurona_elegida.get(ident)
        if k is None or not v.size or k >= v.shape[1]:
            return []
        return [[int(p), round(float(x), 2)] for p, x in zip(pasos[-500:], v[-500:, k])]

    def elegir_neurona(self, ident, indice):
        self._neurona_elegida[ident] = None if indice is None else int(indice)

    def observar(self, ident, activar):
        """Un cliente empieza o deja de mirar el cerebro de una criatura (hilo del motor)."""
        def f(sim):
            if ident not in sim.criaturas:
                return False
            n = self._observadas.get(ident, 0) + (1 if activar else -1)
            if n <= 0:
                self._observadas.pop(ident, None)
                sim.tejido.observar(ident, False)
                self._ultimo_paso_cerebro.pop(ident, None)
                self._neurona_elegida.pop(ident, None)
            else:
                self._observadas[ident] = n
                sim.tejido.observar(ident, True)
            return True
        return self.ejecutar(f)

    def _emitir_aviso(self, texto):
        if self.socketio:
            self.socketio.emit("aviso", {"texto": texto})

    def resumen(self):
        sim = self.sim
        r = sim.resumen()
        r.update({
            "pausado": self.pausado, "velocidad": self.velocidad,
            "ticks_por_segundo": round(len(self._ticks_medidos) / 2.0, 1),
            "tiempo_tick_ms": round(sim.tiempo_tick_ms, 2), "ecosistema": self.nombre,
            "ecosistema_id": self.ecosistema_id,
            "dias_simulados": round(sim.mundo.tick / sim.config.ticks_por_dia, 2),
            "segundos_simulados": round(sim.mundo.tick * sim.config.segundos_por_tick, 1),
            "aprendizaje": sim.config.aprendizaje, "evolucion": sim.config.evolucion,
            "bd": {"motor": self.persistencia.repo.motor if self.persistencia else None,
                   "volcados": self.persistencia.volcados if self.persistencia else 0,
                   "error": self.persistencia.ultimo_error if self.persistencia else None},
            "error_motor": self.error,
        })
        return r

    # ── Control ────────────────────────────────────────────────────────────────────────────
    def fijar_velocidad(self, v):
        v = float(v)
        if v not in VELOCIDADES:
            raise ValueError(f"velocidad no válida: {v}")
        self.velocidad = v

    def pausar(self, pausado):
        self.pausado = bool(pausado)
        if not self.pausado:
            self.error = None

    def reemplazar(self, sim, nombre, ecosistema_id=None):
        """Cambia la simulación entera (nuevo ecosistema o estado cargado). Hilo del motor."""
        for ident in list(self._observadas):
            self.sim.tejido.observar(ident, False)
        self._observadas.clear()
        self._ultimo_paso_cerebro.clear()
        self.sim = sim
        self.nombre = nombre
        self.ecosistema_id = ecosistema_id
        self._ultimo_evento = max((e.get("n", 0) for e in sim.eventos), default=0)
        self._ultima_serie = sim.series[-1]["tick"] if sim.series else -1
        self._ultimo_volcado = self._ultimo_autoguardado = sim.mundo.tick
        if self.socketio:
            self.socketio.emit("reinicio", {"tick": sim.mundo.tick, "nombre": nombre})

"""NeuroLife · servidor web.

    python app.py                       # http://127.0.0.1:8109
    NEUROLIFE_PUERTO=8200 python app.py

Flask sirve la interfaz y la API; Flask-SocketIO (modo threading) envía en tiempo real lo que
produce el motor, que corre en su propio hilo (services/runner.py).
"""

import atexit
import logging
import os
import secrets
import signal
import sys
from collections import defaultdict

from flask import Flask, redirect, render_template, request, session
from flask_socketio import SocketIO, join_room, leave_room

from api.rutas import api
from config import ConfigServidor, ConfigSimulacion
from database.connection import abrir
from services.experimentos import Laboratorio
from services.persistence import Persistencia
from services.runner import VELOCIDADES, Motor

registro = logging.getLogger("neurolife")


def crear_app(cfg=None, config_sim=None, arrancar=True):
    cfg = cfg or ConfigServidor()
    app = Flask(__name__, static_folder="static", template_folder="templates")
    clave = cfg.clave_secreta
    if not clave:
        clave = secrets.token_hex(32)
        registro.warning("NEUROLIFE_CLAVE_SECRETA no está definida: las sesiones se perderán al reiniciar")
    app.config.update(
        SECRET_KEY=clave, JSON_AS_ASCII=False, MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("NEUROLIFE_HTTPS", "0") == "1",
        SEND_FILE_MAX_AGE_DEFAULT=3600,
    )
    app.json.ensure_ascii = False
    socketio = SocketIO(app, async_mode="threading", ping_interval=20, ping_timeout=30)
    if cfg.proxy:     # detrás de Apache o nginx: IP y esquema reales (después de SocketIO, para que también los vea)
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    repo = abrir(cfg)
    persistencia = Persistencia(repo, cfg.carpeta_estados)
    motor = Motor(socketio, persistencia, cfg, config_sim)
    laboratorio = Laboratorio(repo, procesos=max(1, cfg.procesos_experimentos),
                              al_cambiar=lambda p: socketio.emit("experimento", p))
    app.config.update(SERVIDOR=cfg, REPO=repo, PERSISTENCIA=persistencia, MOTOR=motor, LABORATORIO=laboratorio,
                      SOCKETIO=socketio)
    app.register_blueprint(api)

    @app.after_request
    def cabeceras(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return resp

    @app.get("/")
    def inicio():
        if cfg.requiere_cuenta and not session.get("usuario_id"):
            return redirect("/entrar")
        return render_template("index.html", velocidades=VELOCIDADES, requiere_cuenta=cfg.requiere_cuenta)

    @app.get("/entrar")
    def pagina_entrar():
        return render_template("entrar.html")

    @app.get("/salud")
    def salud():
        return {"ok": True, "tick": motor.sim.mundo.tick, "bd": repo.motor}

    # ── Tiempo real ────────────────────────────────────────────────────────────────────────
    observando = defaultdict(set)           # sid → criaturas cuyo cerebro mira

    @socketio.on("connect")
    def conectar(auth=None):
        if cfg.requiere_cuenta and not session.get("usuario_id"):
            return False
        motor.conectado(True)

    @socketio.on("observar")
    def observar(datos):
        ident = str((datos or {}).get("id", ""))[:24]
        sid = request.sid
        for anterior in list(observando[sid]):
            if anterior != ident:
                leave_room(f"cerebro:{anterior}")
                observando[sid].discard(anterior)
                motor.observar(anterior, False)
        if ident and ident not in observando[sid]:
            if motor.observar(ident, True):
                join_room(f"cerebro:{ident}")
                observando[sid].add(ident)
                return {"ok": True}
            return {"ok": False}
        return {"ok": True}

    @socketio.on("dejar")
    def dejar(_=None):
        sid = request.sid
        for ident in list(observando.pop(sid, ())):
            leave_room(f"cerebro:{ident}")
            motor.observar(ident, False)

    @socketio.on("disconnect")
    def desconectar(*_):
        motor.conectado(False)
        for ident in list(observando.pop(request.sid, ())):
            try:
                motor.observar(ident, False)
            except Exception:
                pass

    if arrancar:
        motor.arrancar()

        hecho = []

        def al_salir():
            if hecho:
                return
            hecho.append(True)
            motor.detener()
            persistencia.cerrar()
            repo.cerrar()
        atexit.register(al_salir)
        app.config["AL_SALIR"] = al_salir
    return app, socketio


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = ConfigServidor()
    app, socketio = crear_app(cfg, ConfigSimulacion())

    def parar(*_):
        # systemd para con SIGTERM: se guarda el estado aquí, antes de que Python cierre los hilos
        app.config["AL_SALIR"]()
        sys.exit(0)
    signal.signal(signal.SIGTERM, parar)
    registro.info("NeuroLife en http://%s:%s · base de datos: %s", cfg.host, cfg.puerto,
                  app.config["REPO"].descripcion)
    socketio.run(app, host=cfg.host, port=cfg.puerto, allow_unsafe_werkzeug=True, use_reloader=False)


if __name__ == "__main__":
    main()

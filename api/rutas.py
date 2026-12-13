"""API REST de NeuroLife. Todo lo que modifica la simulación pasa por motor.ejecutar(), que lo
aplica en el hilo del motor entre dos ticks."""

import csv
import io
import json
import math
import threading
import time
from functools import wraps

import numpy as np
from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from config import ConfigSimulacion
from engine.anatomy import ACCIONES, CANALES
from engine.creature import Especie, mapa_reflejos
from engine.genetics import GENES
from engine.simulation import Simulacion
from neuroscience.neuron import NOMBRES_REGION, NOMBRES_TIPO
from neuroscience.synapse import NOMBRES_PLASTICIDAD
from services.experimentos import limpiar_ajustes

api = Blueprint("api", __name__, url_prefix="/api")


# ── Utilidades ─────────────────────────────────────────────────────────────────────────────
def _motor():
    return current_app.config["MOTOR"]


def _persistencia():
    return current_app.config["PERSISTENCIA"]


def _repo():
    return current_app.config["REPO"]


def _datos():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _num(d, clave, defecto=None, minimo=None, maximo=None, tipo=float):
    v = d.get(clave, defecto)
    if v is None:
        if defecto is None:
            raise ValueError(f"falta «{clave}»")
        v = defecto
    v = tipo(v)
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError(f"«{clave}» no es un número válido")
    if minimo is not None and v < minimo or maximo is not None and v > maximo:
        raise ValueError(f"«{clave}» debe estar entre {minimo} y {maximo}")
    return v


def _limpio(o):
    """Convierte escalares y arrays de numpy para jsonify."""
    if isinstance(o, dict):
        return {str(k): _limpio(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_limpio(v) for v in o]
    if isinstance(o, np.ndarray):
        return _limpio(o.tolist())
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def ok(datos=None, **extra):
    return jsonify(_limpio({"ok": True, **({"datos": datos} if datos is not None else {}), **extra}))


def error(texto, codigo=400):
    return jsonify({"ok": False, "error": texto}), codigo


def usuario_actual():
    return session.get("usuario_id")


def requiere_cuenta(f):
    """Si NEUROLIFE_REQUIERE_CUENTA=1, las rutas de la API piden haber iniciado sesión."""
    @wraps(f)
    def envoltura(*a, **kw):
        if current_app.config["SERVIDOR"].requiere_cuenta and not usuario_actual():
            return error("inicia sesión para continuar", 401)
        try:
            return f(*a, **kw)
        except (ValueError, KeyError, TypeError) as e:
            texto = str(e).strip("'\"") or type(e).__name__
            return error(texto)
        except TimeoutError:
            return error("el motor está ocupado; inténtalo de nuevo", 503)
    return envoltura


# ── Cuentas (opcionales) ───────────────────────────────────────────────────────────────────
@api.get("/sesion")
def sesion_actual():
    uid = usuario_actual()
    nombre = None
    if uid:
        fila = _repo().uno("usuarios", {"id": uid}, columnas=["nombre"])
        nombre = fila and fila["nombre"]
    return ok({"requiere_cuenta": current_app.config["SERVIDOR"].requiere_cuenta, "usuario": nombre})


_intentos = {}
_cerrojo_intentos = threading.Lock()


def _frenar(tipo, maximo, ventana=3600):
    """Freno sencillo por IP: como mucho `maximo` intentos de `tipo` por ventana de segundos."""
    ahora = time.time()
    clave = (tipo, request.remote_addr)
    with _cerrojo_intentos:
        recientes = [t for t in _intentos.get(clave, ()) if ahora - t < ventana]
        if len(recientes) >= maximo:
            _intentos[clave] = recientes
            return True
        recientes.append(ahora)
        _intentos[clave] = recientes
        if len(_intentos) > 5000:
            _intentos.clear()
    return False


@api.post("/registro")
def registro():
    if _frenar("registro", 5):
        return error("demasiadas cuentas nuevas desde esta conexión; prueba más tarde", 429)
    d = _datos()
    nombre = str(d.get("nombre", "")).strip()
    clave = str(d.get("clave", ""))
    if not 3 <= len(nombre) <= 40 or not nombre.replace("_", "").replace(".", "").isalnum():
        return error("el nombre debe tener de 3 a 40 letras, números, puntos o guiones bajos")
    if len(clave) < 8:
        return error("la contraseña necesita al menos 8 caracteres")
    if _repo().uno("usuarios", {"nombre": nombre}):
        return error("ese nombre ya está en uso")
    uid = _repo().insertar("usuarios", {"nombre": nombre, "clave_hash": generate_password_hash(clave)})
    session.clear()
    session["usuario_id"] = uid
    return ok({"usuario": nombre})


@api.post("/entrar")
def entrar():
    if _frenar("entrar", 20, 900):
        return error("demasiados intentos; espera unos minutos", 429)
    d = _datos()
    fila = _repo().uno("usuarios", {"nombre": str(d.get("nombre", "")).strip()})
    if not fila or not check_password_hash(fila["clave_hash"], str(d.get("clave", ""))):
        return error("nombre o contraseña incorrectos", 401)
    session.clear()
    session["usuario_id"] = fila["id"]
    return ok({"usuario": fila["nombre"]})


@api.post("/salir")
def salir():
    session.clear()
    return ok()


@api.get("/preferencias")
@requiere_cuenta
def preferencias():
    filas = _repo().buscar("configuraciones", {"usuario_id": usuario_actual()})
    return ok({f["clave"]: f["valor"] for f in filas})


@api.post("/preferencias")
@requiere_cuenta
def guardar_preferencias():
    uid = usuario_actual()
    if not uid:
        return ok(guardado=False)       # sin cuenta, la interfaz las guarda en el navegador
    for clave, valor in _datos().items():
        clave = str(clave)[:60]
        if clave not in ("tema", "vista", "calidad", "camara"):
            continue
        if _repo().uno("configuraciones", {"usuario_id": uid, "clave": clave}):
            _repo().actualizar("configuraciones", {"usuario_id": uid, "clave": clave}, {"valor": valor})
        else:
            _repo().insertar("configuraciones", {"usuario_id": uid, "clave": clave, "valor": valor})
    return ok(guardado=True)


# ── Estado general ─────────────────────────────────────────────────────────────────────────
@api.get("/estado")
@requiere_cuenta
def estado():
    m = _motor()
    return ok(m.ejecutar(lambda s: m.resumen()))


@api.get("/mundo/estatico")
@requiere_cuenta
def mundo_estatico():
    def f(sim):
        d = sim.mundo.descripcion_estatica()
        d["especies"] = [e.como_dict() for e in sim.especies.values()]
        d["agua"] = np.round(sim.mundo.nivel_agua, 3)
        return d
    return ok(_motor().ejecutar(f))


@api.get("/mundo")
@requiere_cuenta
def mundo():
    return ok(_motor().ejecutar(lambda s: s.estado_mundo()))


@api.get("/series")
@requiere_cuenta
def series():
    desde = request.args.get("desde", -1, type=int)
    return ok(_motor().ejecutar(lambda s: [x for x in s.series if x["tick"] > desde]))


@api.get("/eventos")
@requiere_cuenta
def eventos():
    tipo = request.args.get("tipo")
    return ok(_motor().ejecutar(lambda s: [e for e in s.eventos if not tipo or e["tipo"] == tipo]))


@api.post("/control")
@requiere_cuenta
def control():
    d, m = _datos(), _motor()
    if "pausado" in d:
        m.pausar(bool(d["pausado"]))
    if "velocidad" in d:
        m.fijar_velocidad(d["velocidad"])
    if d.get("paso"):
        n = int(_num(d, "paso", 1, 1, 200))
        m.ejecutar(lambda s: [m._un_tick() for _ in range(n)])
    return ok(m.ejecutar(lambda s: m.resumen()))


# ── Criaturas ──────────────────────────────────────────────────────────────────────────────
@api.get("/criaturas")
@requiere_cuenta
def criaturas():
    def f(sim):
        cfg = sim.config
        return [{**c.resumen(cfg), "nombre": c.nombre, "especie": c.especie.identificador,
                 "generacion": c.generacion, "edad_dias": round(c.edad / cfg.ticks_por_dia, 2),
                 "salud": round(c.salud, 3), "hambre": round(c.hambre, 3), "sed": round(c.sed, 3),
                 "energia": round(c.energia, 3), "accion": c.accion} for c in sim.criaturas.values()]
    return ok(_motor().ejecutar(f))


def _criatura(sim, ident):
    c = sim.criaturas.get(ident)
    if c is None:
        raise KeyError("esa criatura ya no está viva")
    return c


@api.get("/criaturas/<ident>")
@requiere_cuenta
def criatura(ident):
    def f(sim):
        c = _criatura(sim, ident)
        ficha = c.ficha(sim.config, sim.mundo.tick)
        ficha["genealogia"] = _arbol_local(sim, ident)
        return ficha
    return ok(_motor().ejecutar(f))


def _arbol_local(sim, ident, niveles=2):
    g = sim.evolucion.genealogia
    nodo = g.get(ident)
    if not nodo:
        return None

    def ficha(i):
        x = g.get(i)
        return x and {k: x[k] for k in ("id", "nombre", "especie", "generacion", "muerte", "causa", "tono")}

    padres = [ficha(p) for p in nodo["padres"]]
    abuelos = [ficha(a) for p in nodo["padres"] if p in g for a in g[p]["padres"]]
    hijos = [ficha(h) for h in nodo["hijos"]]
    nietos = [ficha(n) for h in nodo["hijos"] if h in g for n in g[h]["hijos"]]
    return {"padres": [p for p in padres if p], "abuelos": [a for a in abuelos if a],
            "hijos": [h for h in hijos if h], "nietos": [n for n in nietos if n]}


@api.get("/criaturas/<ident>/cerebro")
@requiere_cuenta
def cerebro(ident):
    """Estructura completa del cerebro: neuronas, sinapsis y pesos actuales (datos del tejido)."""
    def f(sim):
        c = _criatura(sim, ident)
        t, cer = sim.tejido, c.cerebro
        r = cer.registro
        n, s = t.n, t.s
        rs = cer.rango_sinapsis()
        poblacion = [""] * r.num_neuronas
        for nombre in ("sens", "nec", "integ_exc", "integ_inh", "mem_exc", "mem_inh", "da", "motor", "motor_inh"):
            for i in cer.poblaciones.get(nombre, []):
                poblacion[int(i)] = nombre
        sl = slice(r.inicio, r.fin)
        return {
            "id": ident, "nombre": c.nombre,
            "neuronas": [{"i": i, "etiqueta": r.etiquetas[i], "poblacion": poblacion[i],
                          "tipo": NOMBRES_TIPO[int(tp)], "region": NOMBRES_REGION[int(rg)], "signo": int(sg)}
                         for i, (tp, rg, sg) in enumerate(zip(n["tipo"][sl], n["region"][sl], n["signo"][sl]))],
            "sinapsis": {
                "pre": (s["pre"][rs] - r.inicio).tolist(), "post": (s["post"][rs] - r.inicio).tolist(),
                "peso": np.round(s["peso"][rs], 3).tolist(),
                "peso_inicial": np.round(s["peso_inicial"][rs], 3).tolist(),
                "plasticidad": s["plasticidad"][rs].tolist(), "via": cer.vias.tolist(),
                "retraso": s["retraso"][rs].tolist(),
            },
            "plasticidad": {int(k): v for k, v in NOMBRES_PLASTICIDAD.items()},
            "canales": CANALES, "acciones": ACCIONES,
            "matriz": np.round(cer.matriz_sensorimotora(), 3).tolist(),
            "pesos_por_via": cer.pesos_por_via(),
            "aprendizaje": cer.aprendizaje,
            "cambio_sinaptico": cer.cambio_sinaptico_total(),
        }
    return ok(_motor().ejecutar(f))


@api.get("/criaturas/<ident>/neurona/<int:k>")
@requiere_cuenta
def neurona(ident, k):
    def f(sim):
        c = _criatura(sim, ident)
        t, cer = sim.tejido, c.cerebro
        r = cer.registro
        if not 0 <= k < r.num_neuronas:
            raise ValueError("esa neurona no existe")
        g = r.inicio + k
        n, s = t.n, t.s
        rs = cer.rango_sinapsis()
        idx = np.arange(rs.start, rs.stop)
        entrantes = idx[s["post"][rs] == g]
        salientes = idx[s["pre"][rs] == g]

        def sinapsis(j, extremo):
            otro = int(s[extremo][j]) - r.inicio
            return {"sinapsis": int(j - rs.start), "neurona": otro, "etiqueta": r.etiquetas[otro],
                    "peso": round(float(s["peso"][j]), 4), "peso_inicial": round(float(s["peso_inicial"][j]), 4),
                    "efectivo": round(float(s["peso"][j] * n["signo"][s["pre"][j]]), 4),
                    "plasticidad": NOMBRES_PLASTICIDAD[int(s["plasticidad"][j])],
                    "via": str(cer.vias[j - rs.start]), "retraso_ms": float(s["retraso"][j] * t.dt)}

        plasticas = [j for j in entrantes if s["plasticidad"][j] != 0]
        plasticas.sort(key=lambda j: -abs(s["peso"][j] - s["peso_inicial"][j]))
        return {
            "i": k, "etiqueta": r.etiquetas[k], "tipo": NOMBRES_TIPO[int(n["tipo"][g])],
            "region": NOMBRES_REGION[int(n["region"][g])],
            "signo": "excitadora" if n["signo"][g] > 0 else "inhibidora",
            "potencial": round(float(n["v"][g]), 3), "umbral": round(float(n["umbral"][g]), 3),
            "umbral_inicial": round(float(n["umbral_inicial"][g]), 3),
            "adaptacion": round(float(n["adaptacion"][g]), 3),
            "frecuencia": round(float(n["tasa"][g]), 3), "disparos": int(n["disparos_total"][g]),
            "tau_membrana": float(n["tau_membrana"][g]), "refractario_ms": float(n["refractario"][g] * t.dt),
            "corriente_usuario": float(n["corriente_usuario"][g]),
            "tasa_objetivo": None if np.isnan(n["tasa_objetivo"][g]) else float(n["tasa_objetivo"][g]),
            "impulsos_ms": t.historial_impulsos(g), "ahora_ms": float(t.paso_actual * t.dt),
            "entrantes": [sinapsis(j, "pre") for j in entrantes],
            "salientes": [sinapsis(j, "post") for j in salientes],
            "historial_pesos": [{"sinapsis": int(j - rs.start), "etiqueta": r.etiquetas[int(s["pre"][j]) - r.inicio],
                                 "puntos": t.historial_peso(int(j))} for j in plasticas[:6]],
        }
    return ok(_motor().ejecutar(f))


@api.post("/criaturas/<ident>/estimular")
@requiere_cuenta
def estimular(ident):
    d = _datos()
    k = int(_num(d, "neurona", tipo=int))
    corriente = _num(d, "corriente", 0.0, -40.0, 60.0)

    def f(sim):
        c = _criatura(sim, ident)
        if not 0 <= k < c.cerebro.num_neuronas:
            raise ValueError("esa neurona no existe")
        sim.estimular_neurona(ident, k, corriente)
        if corriente:
            sim.registrar_evento("laboratorio", f"Estímulo de {corriente:+.0f} mV en la neurona {k} de {c.nombre}",
                                 ident, {"neurona": k, "corriente": corriente})
        return {"neurona": k, "corriente": corriente}
    return ok(_motor().ejecutar(f))


@api.post("/criaturas/<ident>/aprendizaje")
@requiere_cuenta
def aprendizaje_criatura(ident):
    activo = bool(_datos().get("activo", True))

    def f(sim):
        _criatura(sim, ident).cerebro.aprendizaje = activo
        return activo
    return ok(_motor().ejecutar(f))


@api.post("/criaturas/<ident>/instantanea")
@requiere_cuenta
def instantanea(ident):
    p = _persistencia()
    futuro = _motor().ejecutar(lambda s: p.instantanea_cerebro(s, ident, "manual"))
    return ok({"cerebro_id": futuro.result(timeout=60)})


@api.post("/criaturas/<ident>/retirar")
@requiere_cuenta
def retirar(ident):
    def f(sim):
        _criatura(sim, ident)
        sim.matar(ident, "retirada por el laboratorio")
        return True
    return ok(_motor().ejecutar(f))


@api.post("/criaturas/<ident>/observar")
@requiere_cuenta
def observar(ident):
    d = _datos()
    m = _motor()
    if "neurona" in d:
        m.ejecutar(lambda s: m.elegir_neurona(ident, d["neurona"]))
    return ok()


# ── Genealogía ─────────────────────────────────────────────────────────────────────────────
CAMPOS_ARBOL = ("id", "nombre", "especie", "sexo", "generacion", "padres", "hijos", "nacimiento", "muerte",
                "edad", "causa", "origen", "tono", "comidas", "crias")


@api.get("/genealogia")
@requiere_cuenta
def genealogia():
    limite = request.args.get("limite", 400, type=int)

    def f(sim):
        tpd = sim.config.ticks_por_dia
        fichas = sorted(sim.evolucion.genealogia.values(), key=lambda x: x["nacimiento"])[-max(10, min(limite, 3000)):]
        return {"tick": sim.mundo.tick, "ticks_por_dia": tpd, "vivas": list(sim.criaturas),
                "nodos": [{**{k: x[k] for k in CAMPOS_ARBOL}, "mutaciones": len(x["mutaciones"])} for x in fichas]}
    return ok(_motor().ejecutar(f))


@api.get("/genealogia/<ident>")
@requiere_cuenta
def genealogia_ficha(ident):
    def f(sim):
        x = sim.evolucion.genealogia.get(ident)
        if not x:
            raise KeyError("no está en la genealogía")
        padres = [sim.evolucion.genealogia.get(p) for p in x["padres"]]
        heredado = {}
        for gen, valor in x["genes"].items():
            vp = [p["genes"][gen] for p in padres if p]
            heredado[gen] = {"valor": valor, "padres": vp,
                             "media_padres": round(float(np.mean(vp)), 4) if vp else None}
        return {**x, "heredado": heredado, "viva": ident in sim.criaturas}
    return ok(_motor().ejecutar(f))


@api.get("/comparar")
@requiere_cuenta
def comparar():
    ids = [i for i in request.args.get("ids", "").split(",") if i][:6]
    if len(ids) < 2:
        return error("elige al menos dos criaturas")

    def f(sim):
        g = sim.evolucion.genealogia
        filas = [g[i] for i in ids if i in g]
        return {"criaturas": [{k: x[k] for k in CAMPOS_ARBOL} | {"genes": x["genes"],
                                                                "mutaciones": x["mutaciones"]} for x in filas],
                "genes": [{"nombre": gen.nombre, "minimo": gen.minimo, "maximo": gen.maximo,
                           "categoria": gen.categoria, "descripcion": gen.descripcion} for gen in GENES]}
    return ok(_motor().ejecutar(f))


# ── Laboratorio ────────────────────────────────────────────────────────────────────────────
def _registrar(sim, texto, datos=None):
    sim.registrar_evento("laboratorio", texto, None, datos or {})


def _posicion(sim, d):
    lado = sim.mundo.lado
    if d.get("x") is None or d.get("y") is None:
        return None, None
    return _num(d, "x", minimo=0, maximo=lado), _num(d, "y", minimo=0, maximo=lado)


@api.post("/lab/<accion>")
@requiere_cuenta
def laboratorio(accion):
    d = _datos()

    def anadir_criatura(sim):
        especie = str(d.get("especie", "lumis"))
        if especie not in sim.especies:
            raise ValueError("especie desconocida")
        n = int(_num(d, "cantidad", 1, 1, 10, int))
        if len(sim.criaturas) + n > sim.config.poblacion_maxima + 10:
            raise ValueError("el ecosistema está lleno")
        x, y = _posicion(sim, d)
        nuevas = [sim.anadir_criatura(especie, x, y, origen="laboratorio") for _ in range(n)]
        _registrar(sim, f"Se añaden {n} {sim.especies[especie].nombre}", {"especie": especie, "cantidad": n})
        return [c.identificador for c in nuevas]

    def anadir_comida(sim):
        x, y = _posicion(sim, d)
        if x is None:
            x = y = sim.mundo.lado / 2
        n = sim.mundo.recursos.anadir_comida(x, y, int(_num(d, "cantidad", 10, 1, 60, int)),
                                             _num(d, "radio", 6.0, 1.0, 30.0))
        _registrar(sim, f"Se añaden {n} frutas en ({x:.0f}, {y:.0f})", {"x": x, "y": y, "cantidad": n})
        return n

    def eliminar_recursos(sim):
        x, y = _posicion(sim, d)
        radio = None if x is None else _num(d, "radio", 12.0, 1.0, 200.0)
        n = sim.mundo.recursos.eliminar_recursos(x, y, radio, _num(d, "fraccion", 1.0, 0.0, 1.0))
        _registrar(sim, f"Se eliminan {n} unidades de comida", {"cantidad": n})
        return n

    def obstaculo(sim):
        x, y = _posicion(sim, d)
        if x is None:
            raise ValueError("indica dónde poner el obstáculo")
        sim.mundo.anadir_obstaculo(x, y, _num(d, "radio", 2.0, 0.5, 8.0))
        _registrar(sim, f"Nuevo obstáculo en ({x:.0f}, {y:.0f})")
        return sim.mundo.obstaculos_usuario[-1]

    def temperatura(sim):
        sim.config.temperatura_ajuste = _num(d, "ajuste", 0.0, -20.0, 20.0)
        _registrar(sim, f"Ajuste de temperatura: {sim.config.temperatura_ajuste:+.1f} °C")
        return sim.config.temperatura_ajuste

    def sequia(sim):
        sim.config.sequia = bool(d.get("activa", True))
        _registrar(sim, "Empieza una sequía provocada" if sim.config.sequia else "Termina la sequía provocada")
        return sim.config.sequia

    def lluvia(sim):
        sim.config.lluvia_probabilidad = _num(d, "probabilidad", 1.0, 0.0, 4.0)
        return sim.config.lluvia_probabilidad

    def regeneracion(sim):
        sim.config.regeneracion_recursos = _num(d, "valor", 1.0, 0.0, 4.0)
        _registrar(sim, f"Regeneración de recursos ×{sim.config.regeneracion_recursos:.2f}")
        return sim.config.regeneracion_recursos

    def depredador(sim):
        n = int(_num(d, "cantidad", 1, 1, 5, int))
        x, y = _posicion(sim, d)
        for _ in range(n):
            sim.introducir_depredador(x, y)
        _registrar(sim, f"Se introducen {n} depredadores", {"cantidad": n})
        return n

    def reproduccion(sim):
        if "activa" in d:
            sim.config.reproduccion = bool(d["activa"])
        if "velocidad" in d:
            sim.config.velocidad_reproduccion = _num(d, "velocidad", 1.0, 0.1, 5.0)
        _registrar(sim, f"Reproducción {'activa' if sim.config.reproduccion else 'desactivada'}, "
                        f"velocidad ×{sim.config.velocidad_reproduccion:.2f}")
        return {"activa": sim.config.reproduccion, "velocidad": sim.config.velocidad_reproduccion}

    def mutacion(sim):
        sim.config.tasa_mutacion = _num(d, "tasa", 0.08, 0.0, 0.5)
        _registrar(sim, f"Tasa de mutación: {sim.config.tasa_mutacion:.3f}")
        return sim.config.tasa_mutacion

    def neuronal(sim):
        if "multiplicador_aprendizaje" in d:
            sim.fijar_multiplicador_aprendizaje(_num(d, "multiplicador_aprendizaje", 1.0, 0.0, 5.0))
        if "multiplicador_ruido" in d:
            sim.fijar_ruido(_num(d, "multiplicador_ruido", 1.0, 0.1, 3.0))
        _registrar(sim, f"Parámetros neuronales: aprendizaje ×{sim.config.multiplicador_aprendizaje:.2f}, "
                        f"ruido ×{sim.config.multiplicador_ruido:.2f}")
        return {"multiplicador_aprendizaje": sim.config.multiplicador_aprendizaje,
                "multiplicador_ruido": sim.config.multiplicador_ruido}

    def aprendizaje(sim):
        sim.fijar_aprendizaje(bool(d.get("activo", True)))
        _registrar(sim, "Aprendizaje " + ("activado" if sim.config.aprendizaje else "desactivado") + " en todos los cerebros")
        return sim.config.aprendizaje

    def evolucion(sim):
        sim.config.evolucion = bool(d.get("activa", True))
        _registrar(sim, "Evolución " + ("activada" if sim.config.evolucion else "desactivada: las crías nacen con el genoma de la especie"))
        return sim.config.evolucion

    def inmigracion(sim):
        sim.config.inmigracion = bool(d.get("activa", True))
        return sim.config.inmigracion

    def origen(sim):
        """Devuelve un grupo de mandos del laboratorio a los valores con los que arranca el mundo."""
        grupo = str(d.get("grupo", ""))
        if grupo not in GRUPOS_ORIGEN:
            raise ValueError("grupo desconocido")
        base = ConfigSimulacion()
        for campo in GRUPOS_ORIGEN[grupo]:
            if campo == "aprendizaje":
                sim.fijar_aprendizaje(base.aprendizaje)
            elif campo == "multiplicador_aprendizaje":
                sim.fijar_multiplicador_aprendizaje(base.multiplicador_aprendizaje)
            elif campo == "multiplicador_ruido":
                sim.fijar_ruido(base.multiplicador_ruido)
            else:
                setattr(sim.config, campo, getattr(base, campo))
        nombre = {"entorno": "Entorno", "evolucion": "Evolución", "cerebros": "Cerebros"}[grupo]
        _registrar(sim, f"{nombre}: vuelven los valores de origen")
        return {k: getattr(sim.config, k) for k in GRUPOS_ORIGEN[grupo]}

    acciones = {f.__name__: f for f in (anadir_criatura, anadir_comida, eliminar_recursos, obstaculo, temperatura,
                                        sequia, lluvia, regeneracion, depredador, reproduccion, mutacion, neuronal,
                                        aprendizaje, evolucion, inmigracion, origen)}
    if accion not in acciones:
        return error("acción desconocida", 404)
    return ok(_motor().ejecutar(acciones[accion]))


# Mandos del laboratorio que se pueden devolver juntos a su valor de partida
GRUPOS_ORIGEN = {
    "entorno": ("temperatura_ajuste", "regeneracion_recursos", "lluvia_probabilidad", "sequia"),
    "evolucion": ("evolucion", "reproduccion", "inmigracion", "velocidad_reproduccion", "tasa_mutacion"),
    "cerebros": ("aprendizaje", "multiplicador_aprendizaje", "multiplicador_ruido"),
}


@api.get("/lab/config")
@requiere_cuenta
def config_actual():
    return ok(_motor().ejecutar(lambda s: {**s.config.como_dict(), "obstaculos": s.mundo.obstaculos_usuario}))


# ── Especies ───────────────────────────────────────────────────────────────────────────────
@api.get("/especies")
@requiere_cuenta
def especies():
    def f(sim):
        return {"especies": [{**e.como_dict(), "vivas": sum(1 for c in sim.criaturas.values()
                                                           if c.especie.identificador == e.identificador)}
                             for e in sim.especies.values()],
                "genes": [{"nombre": g.nombre, "minimo": g.minimo, "maximo": g.maximo, "defecto": g.defecto,
                           "categoria": g.categoria, "descripcion": g.descripcion, "entero": g.entero}
                          for g in GENES],
                "canales": CANALES, "acciones": ACCIONES}
    return ok(_motor().ejecutar(f))


@api.post("/especies")
@requiere_cuenta
def crear_especie():
    d = _datos()
    nombre = str(d.get("nombre", "")).strip()[:40]
    if len(nombre) < 2:
        return error("ponle un nombre de al menos dos letras")
    dieta = d.get("dieta", "herbívora")
    if dieta not in ("herbívora", "carnívora", "omnívora"):
        return error("dieta no válida")
    color = str(d.get("color", "#b9a6f0"))
    if not (len(color) == 7 and color.startswith("#") and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])):
        return error("color no válido")
    genes = {}
    for g in GENES:
        if g.nombre in (d.get("genes") or {}):
            genes[g.nombre] = g.limitar(float(d["genes"][g.nombre]))
    forma_in = d.get("forma") or {}
    forma = {"cuerpo": forma_in.get("cuerpo") if forma_in.get("cuerpo") in ("gota", "redondo", "alargado") else "gota",
             "orejas": float(np.clip(float(forma_in.get("orejas", 0.5)), 0, 1)),
             "cola": float(np.clip(float(forma_in.get("cola", 0.5)), 0, 1)),
             "antenas": float(np.clip(float(forma_in.get("antenas", 0)), 0, 1)),
             "patas": int(np.clip(int(forma_in.get("patas", 4)), 2, 6)),
             "manchas": float(np.clip(float(forma_in.get("manchas", 0.3)), 0, 1))}
    reflejos = d.get("reflejos", True)
    mapa = (mapa_reflejos() if reflejos else mapa_reflejos({}, fondo=0.1)).tolist()
    especie = Especie(identificador="", nombre=nombre, dieta=dieta, color=color, forma=forma, genes_base=genes,
                      mapa_base=mapa, dispersion=float(np.clip(float(d.get("dispersion", 0.12)), 0.0, 0.4)),
                      descripcion=str(d.get("descripcion", ""))[:300], creada_por_usuario=True)
    poblar = int(np.clip(int(d.get("poblar", 0)), 0, 10))
    p, uid = _persistencia(), usuario_actual()

    def f(sim):
        base = "".join(ch for ch in nombre.lower() if ch.isalnum())[:16] or "especie"
        ident, n = base, 2
        while ident in sim.especies:
            ident, n = f"{base}{n}", n + 1
        especie.identificador = ident
        sim.especies[ident] = especie
        sim.especie_activa[ident] = True
        p.registrar_especie(especie, uid)
        for _ in range(poblar):
            sim.anadir_criatura(ident, origen="laboratorio")
        _registrar(sim, f"Nueva especie: {nombre}" + (f" ({poblar} ejemplares)" if poblar else ""),
                   {"especie": ident})
        return especie.como_dict()
    return ok(_motor().ejecutar(f))


@api.post("/especies/previsualizar")
@requiere_cuenta
def previsualizar_especie():
    """Construye (sin añadirlo al mundo) el cerebro que tendría una criatura con estos genes."""
    from engine.creature import plan_desde_genoma
    from engine.genetics import GEN, Genoma
    from neuroscience.brain import construir
    d = _datos()
    valores = {g.nombre: g.defecto for g in GENES}
    for k, v in (d.get("genes") or {}).items():
        if k in GEN:
            valores[k] = GEN[k].limitar(float(v))
    mapa = mapa_reflejos() if d.get("reflejos", True) else mapa_reflejos({}, fondo=0.1)
    plan = plan_desde_genoma(Genoma(valores, mapa), 1, ConfigSimulacion())
    neuronas, sinapsis, _, poblaciones, _ = construir(plan)
    return ok({"neuronas": len(neuronas), "sinapsis": len(sinapsis),
               "poblaciones": {k: len(v) for k, v in poblaciones.items() if k not in ("integ", "mem")}})


# ── Ecosistemas y estados guardados ────────────────────────────────────────────────────────
@api.get("/estados")
@requiere_cuenta
def estados():
    return ok(_repo().buscar("estados_guardados", orden="id", desc=True, limite=60))


@api.post("/estados")
@requiere_cuenta
def guardar_estado():
    nombre = str(_datos().get("nombre", "")).strip()[:120] or "Estado guardado"
    p = _persistencia()
    futuro = _motor().ejecutar(lambda s: p.guardar_estado(s, nombre))
    return ok({"id": futuro.result(timeout=120)})


@api.post("/estados/<int:eid>/cargar")
@requiere_cuenta
def cargar_estado(eid):
    p, m = _persistencia(), _motor()
    fila, npz, meta = p.leer_estado(eid)
    sim = Simulacion.restaurar(npz, meta)

    def f(_):
        nuevo = p.adoptar_restaurado(sim, fila)
        nombre = p.repo.uno("ecosistemas", {"id": nuevo})["nombre"]
        m.reemplazar(sim, nombre, nuevo)
        return {"ecosistema_id": nuevo, "nombre": nombre, "tick": sim.mundo.tick}
    return ok(m.ejecutar(f, tiempo=120))


@api.delete("/estados/<int:eid>")
@requiere_cuenta
def borrar_estado(eid):
    return ok(_persistencia().borrar_estado(eid))


@api.get("/ecosistemas")
@requiere_cuenta
def ecosistemas():
    return ok(_repo().buscar("ecosistemas", orden="id", desc=True, limite=40,
                             columnas=["id", "nombre", "semilla", "tick_actual", "origen_id", "origen_tick", "creado"]))


@api.post("/ecosistemas")
@requiere_cuenta
def nuevo_ecosistema():
    d = _datos()
    ajustes = limpiar_ajustes(d.get("ajustes"))
    semilla = int(_num(d, "semilla", 42, 0, 2 ** 31 - 2, int))
    nombre = str(d.get("nombre", "")).strip()[:120] or f"Ecosistema {semilla}"
    cfg = ConfigSimulacion.desde_dict({**ConfigSimulacion().como_dict(), **ajustes, "semilla": semilla})
    sim = Simulacion(cfg)
    p, m, uid = _persistencia(), _motor(), usuario_actual()

    def f(_):
        eid = p.nuevo_ecosistema(sim, nombre, uid)
        m.reemplazar(sim, nombre, eid)
        return {"ecosistema_id": eid, "nombre": nombre}
    return ok(m.ejecutar(f, tiempo=120))


# ── Experimentos ───────────────────────────────────────────────────────────────────────────
@api.get("/experimentos")
@requiere_cuenta
def experimentos():
    filas = _repo().buscar("experimentos", orden="id", desc=True, limite=50)
    for f in filas:
        if f.get("resultados") and "condiciones" in f["resultados"]:
            for c in f["resultados"]["condiciones"]:
                c.pop("replicas", None)       # el detalle completo va en /experimentos/<id>
    return ok({"experimentos": filas, "progreso": current_app.config["LABORATORIO"].progreso})


@api.get("/experimentos/<int:eid>")
@requiere_cuenta
def experimento(eid):
    e = _repo().uno("experimentos", {"id": eid})
    return ok(e) if e else error("no existe", 404)


@api.post("/experimentos")
@requiere_cuenta
def crear_experimento():
    lab = current_app.config["LABORATORIO"]
    eid = lab.crear(_datos(), usuario_actual(), _motor().ecosistema_id)
    if _datos().get("lanzar", True):
        lab.lanzar(eid)
    return ok({"id": eid})


@api.post("/experimentos/<int:eid>/repetir")
@requiere_cuenta
def repetir_experimento(eid):
    d = _datos()
    lab = current_app.config["LABORATORIO"]
    nuevo = lab.repetir(eid, d.get("semilla_base"), usuario_actual())
    lab.lanzar(nuevo)
    return ok({"id": nuevo})


@api.post("/experimentos/<int:eid>/lanzar")
@requiere_cuenta
def lanzar_experimento(eid):
    try:
        return ok({"id": current_app.config["LABORATORIO"].lanzar(eid)})
    except RuntimeError as e:
        return error(str(e), 409)


@api.delete("/experimentos/<int:eid>")
@requiere_cuenta
def borrar_experimento(eid):
    if current_app.config["LABORATORIO"].progreso.get("id") == eid and \
            current_app.config["LABORATORIO"].progreso.get("estado") == "en curso":
        return error("no se puede borrar mientras se ejecuta", 409)
    return ok(_repo().borrar("experimentos", {"id": eid}))


# ── Base de datos y exportación ────────────────────────────────────────────────────────────
@api.get("/bd")
@requiere_cuenta
def bd():
    repo = _repo()
    eco = _motor().ecosistema_id
    return ok({"motor": repo.motor, "descripcion": repo.descripcion,
               "tablas": {t: repo.contar(t) for t in ("ecosistemas", "especies", "criaturas", "genomas", "genes",
                                                      "cerebros", "neuronas", "sinapsis", "experiencias",
                                                      "generaciones", "eventos", "experimentos", "estadisticas",
                                                      "estados_guardados", "usuarios")},
               "ecosistema_id": eco, "volcados": _persistencia().volcados, "error": _persistencia().ultimo_error})


@api.get("/generaciones")
@requiere_cuenta
def generaciones():
    eco = _motor().ecosistema_id
    return ok(_repo().buscar("generaciones", {"ecosistema_id": eco}, orden="numero"))


def _csv(filas, columnas, nombre):
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(columnas)
    for f in filas:
        w.writerow([json.dumps(f.get(c), ensure_ascii=False) if isinstance(f.get(c), (dict, list)) else f.get(c)
                    for c in columnas])
    return Response(salida.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}.csv"'})


def _json(datos, nombre):
    return Response(json.dumps(_limpio(datos), ensure_ascii=False, indent=1), mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}.json"'})


@api.get("/exportar/<que>.<formato>")
@requiere_cuenta
def exportar(que, formato):
    if formato not in ("csv", "json"):
        return error("formato: csv o json")
    m = _motor()
    if que == "series":
        filas = m.ejecutar(lambda s: list(s.series))
        columnas = [k for k in (filas[0] if filas else {}) if k not in ("por_especie",)] + (["por_especie"] if filas else [])
    elif que == "genealogia":
        filas = m.ejecutar(lambda s: [dict(x) for x in s.evolucion.genealogia.values()])
        if formato == "csv":
            filas = [{**{k: x[k] for k in CAMPOS_ARBOL}, **{f"gen_{g}": v for g, v in x["genes"].items()},
                      "mutaciones": len(x["mutaciones"])} for x in filas]
        columnas = list(filas[0]) if filas else []
    elif que == "eventos":
        eco = m.ecosistema_id
        filas = _repo().buscar("eventos", {"ecosistema_id": eco}, orden="id")
        columnas = ["tick", "dia", "tipo", "texto", "criatura_codigo", "datos"]
    elif que == "generaciones":
        filas = _repo().buscar("generaciones", {"ecosistema_id": m.ecosistema_id}, orden="numero")
        columnas = ["numero", "nacidas", "muertas", "vida_media", "genes_medios"]
    elif que.startswith("experimento-"):
        e = _repo().uno("experimentos", {"id": int(que.split("-", 1)[1])})
        if not e:
            return error("no existe", 404)
        if formato == "json":
            return _json(e, que)
        filas = [{"condicion": c["nombre"], **{k: r[k] for k in ("semilla", "vida_media", "supervivientes", "comidas",
                                                                  "bebidas", "cambio_sinaptico_supervivientes")},
                  "tasa_consumo": r["tasa_consumo"]}
                 for c in (e.get("resultados") or {}).get("condiciones", []) for r in c.get("replicas", [])]
        columnas = ["condicion", "semilla", "vida_media", "supervivientes", "comidas", "bebidas",
                    "cambio_sinaptico_supervivientes", "tasa_consumo"]
    else:
        return error("no se puede exportar eso", 404)
    return _json(filas, f"neurolife-{que}") if formato == "json" else _csv(filas, columnas, f"neurolife-{que}")

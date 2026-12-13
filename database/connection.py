"""Acceso a la base de datos de NeuroLife con dos motores intercambiables.

    SBD (por defecto)  · un fichero local (NEUROLIFE_SBD_RUTA) o un servidor SBD remoto
                         (NEUROLIFE_SBD_URL + NEUROLIFE_SBD_CLAVE + NEUROLIFE_SBD_BASE).
    MySQL              · NEUROLIFE_BD=mysql y MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD,
                         MYSQL_DATABASE.

El resto del programa solo usa las operaciones del repositorio (insertar, insertar_varios,
actualizar, buscar, uno, contar, borrar, transaccion), así que no sabe qué motor hay debajo. Las
credenciales vienen siempre de variables de entorno (ver config.py y .env.example).

Las escrituras se hacen por lotes desde services/persistence.py: nunca una consulta por impulso.
"""

import json
import re
import threading
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

CARPETA = Path(__file__).resolve().parent

TABLAS = ("usuarios", "ecosistemas", "especies", "genomas", "genes", "criaturas", "cerebros", "neuronas",
          "sinapsis", "experiencias", "generaciones", "eventos", "experimentos", "estadisticas",
          "configuraciones", "estados_guardados")

# Columnas que guardan JSON (texto en SBD, JSON en MySQL): se codifican y decodifican solas
COLUMNAS_JSON = {
    "ecosistemas": {"configuracion"},
    "especies": {"forma", "genes_base", "mapa_base"},
    "genomas": {"mapa_innato", "mutaciones"},
    "cerebros": {"pesos_por_via"},
    "generaciones": {"genes_medios"},
    "eventos": {"datos"},
    "experimentos": {"configuracion", "resultados"},
    "estadisticas": {"datos"},
    "configuraciones": {"valor"},
    "estados_guardados": {"resumen"},
}
COLUMNAS_LOGICAS = {"ecosistemas": {"activo"}}

_IDENTIFICADOR = re.compile(r"^[a-z_][a-z0-9_]*$")
LOTE_MAXIMO = 400          # filas por orden de inserción múltiple


class ErrorBaseDatos(RuntimeError):
    pass


def _nombre(n):
    """Los nombres de tabla y columna nunca vienen del usuario, pero se comprueban igualmente."""
    if not _IDENTIFICADOR.match(n):
        raise ErrorBaseDatos(f"nombre no válido: {n!r}")
    return n


def _a_json(o):
    if hasattr(o, "tolist"):
        return o.tolist()
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, Decimal):
        return float(o)
    raise TypeError(f"no serializable: {type(o)}")


class Repositorio:
    """Operaciones comunes. Las subclases solo saben construir y ejecutar las órdenes."""

    motor = "?"

    def __init__(self):
        self._cerrojo = threading.RLock()

    # ── A implementar por cada motor ───────────────────────────────────────────────────────
    def _ejecutar(self, orden, parametros=()):
        raise NotImplementedError

    def _orden_insertar(self, tabla, columnas, filas):
        raise NotImplementedError

    def _orden_seleccion(self, tabla, condiciones, columnas, orden, desc, limite, saltar, contar):
        raise NotImplementedError

    def _orden_actualizar(self, tabla, columnas, condiciones):
        raise NotImplementedError

    def _orden_borrar(self, tabla, condiciones):
        raise NotImplementedError

    def _condicion(self, columna, valor):
        raise NotImplementedError

    def _empezar(self):
        raise NotImplementedError

    def _confirmar(self):
        raise NotImplementedError

    def _deshacer(self):
        raise NotImplementedError

    def preparar_esquema(self):
        raise NotImplementedError

    def cerrar(self):
        pass

    # ── Codificación de valores ────────────────────────────────────────────────────────────
    def _codificar(self, tabla, datos):
        json_cols = COLUMNAS_JSON.get(tabla, ())
        salida = {}
        for k, v in datos.items():
            _nombre(k)
            if k in json_cols and v is not None and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False, default=_a_json)
            elif hasattr(v, "item") and not isinstance(v, (str, bytes)):
                v = v.item()       # escalares de numpy
            salida[k] = v
        return salida

    def _decodificar(self, tabla, fila):
        json_cols = COLUMNAS_JSON.get(tabla, ())
        logicas = COLUMNAS_LOGICAS.get(tabla, ())
        for k, v in fila.items():
            if v is None:
                continue
            if k in json_cols and isinstance(v, (str, bytes)):
                try:
                    fila[k] = json.loads(v)
                except ValueError:
                    pass
            elif k in logicas:
                fila[k] = bool(v)
            elif isinstance(v, datetime):
                fila[k] = v.strftime("%Y-%m-%d %H:%M:%S")
            elif isinstance(v, date):
                fila[k] = v.isoformat()
            elif isinstance(v, Decimal):
                fila[k] = float(v)
        return fila

    def _condiciones(self, filtros):
        partes, parametros = [], []
        for columna, valor in (filtros or {}).items():
            texto, ps = self._condicion(_nombre(columna), valor)
            partes.append(texto)
            parametros.extend(ps)
        return partes, parametros

    # ── Operaciones ────────────────────────────────────────────────────────────────────────
    def insertar(self, tabla, datos):
        """Inserta una fila y devuelve su id."""
        datos = self._codificar(_nombre(tabla), datos)
        columnas = list(datos)
        orden, ps = self._orden_insertar(tabla, columnas, [[datos[c] for c in columnas]])
        with self._cerrojo:
            return self._ejecutar(orden, ps).lastrowid

    def insertar_varios(self, tabla, filas):
        """Inserta muchas filas con pocas órdenes (todas deben tener las mismas columnas)."""
        if not filas:
            return 0
        _nombre(tabla)
        filas = [self._codificar(tabla, f) for f in filas]
        columnas = list(filas[0])
        total = 0
        with self._cerrojo:
            for i in range(0, len(filas), LOTE_MAXIMO):
                trozo = [[f.get(c) for c in columnas] for f in filas[i:i + LOTE_MAXIMO]]
                orden, ps = self._orden_insertar(tabla, columnas, trozo)
                self._ejecutar(orden, ps)
                total += len(trozo)
        return total

    def actualizar(self, tabla, filtros, datos):
        """Cambia las columnas de `datos` en las filas que cumplen `filtros`. Devuelve cuántas."""
        if not datos:
            return 0
        datos = self._codificar(_nombre(tabla), datos)
        conds, ps_cond = self._condiciones(filtros)
        orden = self._orden_actualizar(tabla, list(datos), conds)
        with self._cerrojo:
            return self._ejecutar(orden, list(datos.values()) + ps_cond).rowcount or 0

    def buscar(self, tabla, filtros=None, columnas=None, orden=None, desc=False, limite=None, saltar=None):
        conds, ps = self._condiciones(filtros)
        cols = [_nombre(c) for c in columnas] if columnas else None
        texto = self._orden_seleccion(_nombre(tabla), conds, cols, orden and _nombre(orden), desc,
                                      None if limite is None else int(limite),
                                      None if saltar is None else int(saltar), False)
        with self._cerrojo:
            filas = self._ejecutar(texto, ps).dicts()
        return [self._decodificar(tabla, dict(f)) for f in filas]

    def uno(self, tabla, filtros=None, **kw):
        filas = self.buscar(tabla, filtros, limite=1, **kw)
        return filas[0] if filas else None

    def contar(self, tabla, filtros=None):
        conds, ps = self._condiciones(filtros)
        texto = self._orden_seleccion(_nombre(tabla), conds, None, None, False, None, None, True)
        with self._cerrojo:
            return int(self._ejecutar(texto, ps).scalar() or 0)

    def borrar(self, tabla, filtros):
        if not filtros:
            raise ErrorBaseDatos("borrar sin filtros no está permitido")
        conds, ps = self._condiciones(filtros)
        with self._cerrojo:
            return self._ejecutar(self._orden_borrar(_nombre(tabla), conds), ps).rowcount or 0

    @contextmanager
    def transaccion(self):
        """Agrupa varias escrituras: o se guardan todas o ninguna."""
        with self._cerrojo:
            self._empezar()
            try:
                yield self
            except BaseException:
                self._deshacer()
                raise
            else:
                self._confirmar()

    def tablas(self):
        return [t for t in TABLAS if self._existe(t)]


# ══ SBD ═══════════════════════════════════════════════════════════════════════════════════
class RepositorioSBD(Repositorio):
    motor = "sbd"

    def __init__(self, ruta=None, url=None, clave=None, base=None):
        super().__init__()
        import sbd
        self._sbd = sbd
        if url:
            if not clave:
                raise ErrorBaseDatos("NEUROLIFE_SBD_URL necesita NEUROLIFE_SBD_CLAVE")
            self._db = sbd.Cliente(url, clave, base or "neurolife")
            self._db.abrir_sesion()          # la sesión mantiene la base y las transacciones
            self._remota = True
            self.descripcion = f"SBD remoto · base {self._db.base}"
        else:
            if ruta:
                Path(ruta).parent.mkdir(parents=True, exist_ok=True)
            self._db = sbd.conectar(ruta)
            self._remota = False
            self.descripcion = f"SBD local · {Path(ruta).name}" if ruta else "SBD en memoria"

    def _ejecutar(self, orden, parametros=()):
        try:
            if self._remota:
                return self._db.ejecutar(orden, list(parametros))
            return self._db.execute(orden, list(parametros))
        except self._sbd.SBDError as e:
            raise ErrorBaseDatos(f"SBD: {e}") from e
        except self._sbd.ErrorServidor as e:
            raise ErrorBaseDatos(f"SBD remoto: {e}") from e

    def _orden_insertar(self, tabla, columnas, filas):
        hueco = "(" + ", ".join("?" for _ in columnas) + ")"
        orden = f"insertar en {tabla} ({', '.join(columnas)}) " + " ".join(hueco for _ in filas)
        return orden, [v for f in filas for v in f]

    def _condicion(self, columna, valor):
        if valor is None:
            return f"{columna} es nulo", []
        if isinstance(valor, (list, tuple, set)):
            valor = list(valor)
            if not valor:
                return "falso", []
            return f"{columna} en [{', '.join('?' for _ in valor)}]", valor
        return f"{columna} = ?", [valor]

    def _orden_seleccion(self, tabla, condiciones, columnas, orden, desc, limite, saltar, contar):
        partes = [f"buscar {tabla}"]
        if contar:
            partes.append("mostrar contar() como n")
        elif columnas:
            partes.append("mostrar " + ", ".join(columnas))
        if condiciones:
            partes.append("donde " + " y ".join(condiciones))
        if orden:
            partes.append(f"ordenar {orden}" + (" desc" if desc else ""))
        if limite is not None:
            partes.append(f"limite {limite}")
        if saltar:
            partes.append(f"saltar {saltar}")
        return " ".join(partes)

    def _orden_actualizar(self, tabla, columnas, condiciones):
        orden = f"actualizar {tabla} poner " + ", ".join(f"{c} = ?" for c in columnas)
        return orden + (" donde " + " y ".join(condiciones) if condiciones else "")

    def _orden_borrar(self, tabla, condiciones):
        return f"borrar de {tabla} donde " + " y ".join(condiciones)

    def _empezar(self):
        self._ejecutar("empezar")

    def _confirmar(self):
        self._ejecutar("confirmar")

    def _deshacer(self):
        self._ejecutar("deshacer")

    def _existe(self, tabla):
        return tabla in self._tablas_existentes()

    def _tablas_existentes(self):
        return {f["nombre"] for f in self._ejecutar("tablas").dicts()}

    def preparar_esquema(self):
        """Crea las tablas e índices de schema.sbd que aún no existan."""
        texto = re.sub(r"--[^\n]*", "", (CARPETA / "schema.sbd").read_text(encoding="utf-8"))
        ordenes = [o.strip() for o in re.split(r"\n(?=crear tabla|indexar)", texto) if o.strip()]
        with self._cerrojo:
            existentes = self._tablas_existentes()
            nuevas = set()
            for o in ordenes:
                m = re.match(r"crear tabla (\w+)", o)
                if m:
                    if m.group(1) in existentes:
                        continue
                    nuevas.add(m.group(1))
                else:
                    tabla = re.match(r"indexar (\w+)", o).group(1)
                    if tabla not in nuevas:
                        continue           # el índice ya se creó con la tabla
                self._ejecutar(o)
        return sorted(nuevas)

    def cerrar(self):
        with self._cerrojo:
            if self._remota:
                self._db.cerrar_sesion()
            else:
                self._db.close()


# ══ MySQL ═════════════════════════════════════════════════════════════════════════════════
class RepositorioMySQL(Repositorio):
    motor = "mysql"

    def __init__(self, host, puerto, usuario, clave, base):
        super().__init__()
        try:
            import pymysql
        except ImportError as e:
            raise ErrorBaseDatos("para usar MySQL instala PyMySQL (pip install PyMySQL)") from e
        self._pymysql = pymysql
        self._base = _nombre(base)
        datos = dict(host=host, port=int(puerto), user=usuario, password=clave, charset="utf8mb4",
                     cursorclass=pymysql.cursors.DictCursor, autocommit=True)
        try:
            inicial = pymysql.connect(**datos)
            with inicial.cursor() as cur:
                cur.execute(f"CREATE DATABASE IF NOT EXISTS `{self._base}` "
                            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            inicial.close()
            self._db = pymysql.connect(database=self._base, **datos)
        except pymysql.MySQLError as e:
            raise ErrorBaseDatos(f"MySQL: {e}") from e
        self.descripcion = f"MySQL · {host}:{puerto}/{self._base}"

    def _ejecutar(self, orden, parametros=()):
        try:
            self._db.ping(reconnect=True)
            cur = self._db.cursor()
            cur.execute(orden, list(parametros))
            return _ResultadoMySQL(cur)
        except self._pymysql.MySQLError as e:
            raise ErrorBaseDatos(f"MySQL: {e}") from e

    def _orden_insertar(self, tabla, columnas, filas):
        hueco = "(" + ", ".join("%s" for _ in columnas) + ")"
        cols = ", ".join(f"`{c}`" for c in columnas)
        return f"INSERT INTO `{tabla}` ({cols}) VALUES " + ", ".join(hueco for _ in filas), \
            [v for f in filas for v in f]

    def _condicion(self, columna, valor):
        if valor is None:
            return f"`{columna}` IS NULL", []
        if isinstance(valor, (list, tuple, set)):
            valor = list(valor)
            if not valor:
                return "FALSE", []
            return f"`{columna}` IN ({', '.join('%s' for _ in valor)})", valor
        return f"`{columna}` = %s", [valor]

    def _orden_seleccion(self, tabla, condiciones, columnas, orden, desc, limite, saltar, contar):
        if contar:
            sel = "COUNT(*) AS n"
        else:
            sel = ", ".join(f"`{c}`" for c in columnas) if columnas else "*"
        texto = f"SELECT {sel} FROM `{tabla}`"
        if condiciones:
            texto += " WHERE " + " AND ".join(condiciones)
        if orden:
            texto += f" ORDER BY `{orden}`" + (" DESC" if desc else "")
        if limite is not None:
            texto += f" LIMIT {limite}"
            if saltar:
                texto += f" OFFSET {saltar}"
        elif saltar:
            texto += f" LIMIT 18446744073709551615 OFFSET {saltar}"
        return texto

    def _orden_actualizar(self, tabla, columnas, condiciones):
        texto = f"UPDATE `{tabla}` SET " + ", ".join(f"`{c}` = %s" for c in columnas)
        return texto + (" WHERE " + " AND ".join(condiciones) if condiciones else "")

    def _orden_borrar(self, tabla, condiciones):
        return f"DELETE FROM `{tabla}` WHERE " + " AND ".join(condiciones)

    def _empezar(self):
        self._db.begin()

    def _confirmar(self):
        self._db.commit()

    def _deshacer(self):
        self._db.rollback()

    def _existe(self, tabla):
        return bool(self._ejecutar("SHOW TABLES LIKE %s", [tabla]).dicts())

    def preparar_esquema(self):
        """Aplica schema.sql (todas sus tablas usan CREATE TABLE IF NOT EXISTS)."""
        texto = re.sub(r"--[^\n]*", "", (CARPETA / "schema.sql").read_text(encoding="utf-8"))
        antes = set(self.tablas())
        with self._cerrojo:
            for orden in texto.split(";"):
                orden = orden.strip()
                if not orden or re.match(r"(CREATE DATABASE|USE)\b", orden, re.I):
                    continue           # la base la fija MYSQL_DATABASE
                self._ejecutar(orden)
        return sorted(set(self.tablas()) - antes)

    def cerrar(self):
        with self._cerrojo:
            try:
                self._db.close()
            except self._pymysql.MySQLError:
                pass


class _ResultadoMySQL:
    """Lo mismo que ofrece un Result de SBD: dicts(), scalar(), lastrowid y rowcount."""

    def __init__(self, cur):
        self._filas = cur.fetchall() if cur.description else []
        self.lastrowid = cur.lastrowid
        self.rowcount = cur.rowcount

    def dicts(self):
        return list(self._filas)

    def scalar(self):
        if not self._filas:
            return None
        return next(iter(self._filas[0].values()))


# ══ Fábrica ═══════════════════════════════════════════════════════════════════════════════
def abrir(cfg):
    """Abre el repositorio que pida la configuración del servidor y prepara el esquema."""
    motor = (cfg.bd or "sbd").lower()
    if motor == "mysql":
        repo = RepositorioMySQL(cfg.mysql_host, cfg.mysql_puerto, cfg.mysql_usuario, cfg.mysql_clave,
                                cfg.mysql_base)
    elif motor == "sbd":
        repo = RepositorioSBD(cfg.sbd_ruta, cfg.sbd_url, cfg.sbd_clave, cfg.sbd_base)
    elif motor in ("memoria", "ninguna"):
        repo = RepositorioSBD(None)
    else:
        raise ErrorBaseDatos(f"NEUROLIFE_BD desconocido: {cfg.bd!r} (usa sbd o mysql)")
    repo.preparar_esquema()
    return repo

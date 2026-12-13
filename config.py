"""Configuración de NeuroLife.

Dos niveles:
  · ConfigSimulacion: parámetros del experimento (mundo, población, neuronas…). Se guardan con
    cada ecosistema y experimento para poder repetirlos.
  · ConfigServidor: dónde escucha la web y qué base de datos usa. Sale de variables de entorno
    (o de un fichero .env), nunca del código: las credenciales no se escriben en el repositorio.
"""

import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

try:  # .env opcional
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
except ImportError:  # pragma: no cover
    pass


def _ruta(valor):
    """Las rutas relativas del .env se entienden desde la carpeta del proyecto."""
    return str(valor if os.path.isabs(valor) else RAIZ / valor)


@dataclass
class ConfigSimulacion:
    semilla: int = 42
    # Mundo
    tamano_mundo: float = 120.0          # lado del mundo cuadrado (m)
    num_arbustos: int = 80
    num_arboles: int = 28
    num_rocas: int = 22
    num_refugios: int = 4
    ticks_por_dia: int = 1200
    dias_por_estacion: int = 3
    temperatura_ajuste: float = 0.0      # °C añadidos al clima (laboratorio)
    regeneracion_recursos: float = 1.0   # multiplicador de crecimiento de frutos
    sequia: bool = False                 # sequía forzada desde el laboratorio
    lluvia_probabilidad: float = 1.0     # multiplicador de la probabilidad de lluvia
    # Tiempo
    dt_neuronal: float = 1.0             # ms por paso neuronal
    pasos_por_tick: int = 20             # pasos neuronales por tick del mundo (20 ms de cerebro)
    segundos_por_tick: float = 0.1       # tiempo físico del cuerpo por tick (s)
    # Población
    poblacion_inicial: int = 16
    poblacion_maxima: int = 40
    poblacion_minima: int = 6            # por debajo, llegan inmigrantes (ver evolution.py)
    inmigracion: bool = True
    reproduccion: bool = True
    depredadores_iniciales: int = 0
    # Aprendizaje y evolución
    aprendizaje: bool = True
    evolucion: bool = True
    herencia_lamarckiana: bool = False   # si True, las crías heredan los pesos aprendidos (solo para comparar)
    tasa_mutacion: float = 0.08
    velocidad_reproduccion: float = 1.0
    # Multiplicadores neuronales globales (laboratorio)
    multiplicador_aprendizaje: float = 1.0
    multiplicador_ruido: float = 1.0
    neuronas_extra: int = 0              # interneuronas añadidas a cada cerebro nuevo
    # Persistencia
    guardar_cada_ticks: int = 3000       # estado completo
    estadisticas_cada_ticks: int = 50

    def como_dict(self):
        return asdict(self)

    @classmethod
    def desde_dict(cls, datos):
        validos = {f.name: f.type for f in fields(cls)}
        limpio = {}
        for k, v in (datos or {}).items():
            if k not in validos:
                continue
            tipo = validos[k]
            if tipo in ("bool", bool):
                limpio[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "si", "sí", "on")
            elif tipo in ("int", int):
                limpio[k] = int(float(v))
            elif tipo in ("float", float):
                limpio[k] = float(v)
            else:
                limpio[k] = v
        return cls(**limpio)


@dataclass
class ConfigServidor:
    host: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_HOST", "127.0.0.1"))
    puerto: int = field(default_factory=lambda: int(os.environ.get("NEUROLIFE_PUERTO", "8109")))
    clave_secreta: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_CLAVE_SECRETA", ""))
    requiere_cuenta: bool = field(default_factory=lambda: os.environ.get("NEUROLIFE_REQUIERE_CUENTA", "0") == "1")
    # Base de datos: «sbd» (por defecto, sin instalar nada) o «mysql»
    bd: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_BD", "sbd").lower())
    sbd_ruta: str = field(default_factory=lambda: _ruta(os.environ.get("NEUROLIFE_SBD_RUTA", "datos/neurolife.base")))
    sbd_url: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_SBD_URL", ""))
    sbd_clave: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_SBD_CLAVE", ""))
    sbd_base: str = field(default_factory=lambda: os.environ.get("NEUROLIFE_SBD_BASE", "neurolife"))
    mysql_host: str = field(default_factory=lambda: os.environ.get("MYSQL_HOST", "127.0.0.1"))
    mysql_puerto: int = field(default_factory=lambda: int(os.environ.get("MYSQL_PORT", "3306")))
    mysql_usuario: str = field(default_factory=lambda: os.environ.get("MYSQL_USER", "neurolife"))
    mysql_clave: str = field(default_factory=lambda: os.environ.get("MYSQL_PASSWORD", ""))
    mysql_base: str = field(default_factory=lambda: os.environ.get("MYSQL_DATABASE", "neurolife"))
    carpeta_estados: str = field(default_factory=lambda: _ruta(os.environ.get("NEUROLIFE_ESTADOS", "datos/estados")))
    # Servidor público
    proxy: bool = field(default_factory=lambda: os.environ.get("NEUROLIFE_PROXY", "0") == "1")
    reanudar: bool = field(default_factory=lambda: os.environ.get("NEUROLIFE_REANUDAR", "1") == "1")
    pausa_sin_publico: int = field(default_factory=lambda: int(os.environ.get("NEUROLIFE_PAUSA_SIN_PUBLICO", "0")))
    procesos_experimentos: int = field(default_factory=lambda: int(os.environ.get(
        "NEUROLIFE_PROCESOS", str(max(1, min(6, (os.cpu_count() or 2) - 1))))))
    # Envío por WebSocket
    fps_mundo: float = 12.0        # paquetes de posiciones por segundo
    fps_cerebro: float = 10.0      # paquetes de actividad del cerebro observado

# NeuroLife · documentación técnica

Este documento explica cómo está construido NeuroLife: los procesos, el motor neuronal, el mundo, el tiempo real, la base de datos y la API. El modelo biológico y los resultados están en [CIENTIFICO.md](CIENTIFICO.md).

## 1. Arquitectura

```
navegador ──HTTP/JSON──▶ Flask (api/rutas.py) ──órdenes──▶ cola ──▶ hilo del motor (services/runner.py)
    ▲                                                                   │  Simulacion.tick()
    └────────── Socket.IO (mundo, resumen, series, eventos, cerebro) ◀──┤
                                                                        │ cada 250 ticks: recoger()
                                                                        ▼
                                              hilo escritor (services/persistence.py) ──▶ SBD | MySQL
                                              procesos de experimentos (services/experimentos.py)
```

- **Un solo hilo toca la simulación.** Las peticiones HTTP no modifican el mundo directamente: encolan una función y esperan su resultado (`Motor.ejecutar`, con un `Future`). Así no hay cerrojos en el motor y cada orden se aplica entre dos ticks.
- **La base de datos nunca frena al motor.** En el hilo del motor solo se *recoge* lo que hay que guardar (sin E/S). La escritura la hace un hilo aparte, por lotes y dentro de una transacción.
- **Los experimentos corren en procesos.** Cada réplica es una simulación independiente en un `ProcessPoolExecutor`, sin interfaz, para no competir con el ecosistema en vivo.

| Carpeta | Contenido |
|---|---|
| `neuroscience/` | `neuron.py` (tipos y parámetros), `lif.py`, `synapse.py`, `stdp.py`, `plasticity.py`, `neuromodulation.py`, `memory.py`, `tejido.py` (todas las redes en arrays) y `brain.py` (cerebro por regiones). |
| `engine/` | `anatomy.py` (canales y acciones), `ecosystem.py`, `resources.py`, `sensors.py`, `creature.py`, `genetics.py`, `evolution.py` y `simulation.py` (bucle). |
| `services/` | `runner.py` (motor en hilo y Socket.IO), `persistence.py`, `experimentos.py`. |
| `api/rutas.py` | Blueprint `/api`. |
| `database/` | `connection.py` (repositorio), `schema.sbd`, `schema.sql`. |
| `static/js/` | `app.js` (rutas y socket), `inspector.js`, `criaturas3d.js` y una vista por sección en `vistas/`. |

## 2. Motor neuronal

### 2.1 Tejido vectorizado

Todas las neuronas y sinapsis de todas las criaturas viven en **un único tejido** (`neuroscience/tejido.py`): diccionarios de vectores NumPy, un elemento por neurona (`n`), por sinapsis (`s`) o por cerebro (`b`). Cada criatura ocupa un rango contiguo de neuronas. Al morir se retira su rango y se recolocan los índices sin perder el estado de las demás.

- La propagación usa índices CSR por neurona de origen: en cada paso solo se recorren las sinapsis de las neuronas que han disparado.
- Los retrasos sinápticos (1 a 4 ms) se resuelven con un búfer circular de `retraso_maximo` pasos.
- `dt = 1 ms`. Cada tick del mundo ejecuta 20 pasos neuronales, así que una criatura piensa 20 ms por cada 0,1 s de cuerpo.

### 2.2 Neurona LIF

```
τ_m · dv/dt = −(v − v_reposo) + R·(I_ext + I_base + I_lenta)
v ← v + Σ signo·w   (impulsos que llegan)
v ← v + σ·√dt·ξ     (ruido de membrana)
si v ≥ θ + a: impulso, v ← v_reinicio, refractario t_ref, a ← a + Δa
```

- `a` es la adaptación (habituación), que decae con τ_a.
- `I_lenta` es una corriente sináptica lenta, de tipo NMDA, que da persistencia a la memoria.
- El potencial tiene un suelo de −90 mV.
- Los parámetros por defecto son θ = −50 mV, τ_m = 20 ms y t_ref = 2 ms. El genoma mueve el umbral, τ_m, el ruido y la excitabilidad de las motoras.

### 2.3 Plasticidad

| Regla | Dónde | Cómo |
|---|---|---|
| STDP con trazas | Vías hebbianas (memoria, integración) | `Δw = η_h·(A+·x_pre − A−·y_post)` en el momento |
| R-STDP | Vías moduladas (hacia las motoras y la dopamina) | La STDP va a una traza de elegibilidad `e` (τ_e de 200 a 1200 ms según el gen). Cada 10 pasos, `Δw = η·(D − D̄)·e·dt` |
| Normalización | Todas las excitadoras plásticas | Si la suma de entradas de una neurona supera su presupuesto (1,3 × la inicial), se escalan a la baja |
| Plasticidad intrínseca | Motoras | El umbral se mueve, como mucho ±15 mV, para mantener unos 15 Hz |
| Maduración | Todo el cerebro | La plasticidad crece de 0 a 1 en los primeros 3 s de vida neuronal |

- En las sinapsis moduladas, A− = 0,3·A+ (`asimetria_modulada`).
- La elegibilidad está centrada: a la STDP acumulada se le resta la que cabría esperar si origen y destino dispararan de forma independiente a sus frecuencias medias. Así la traza tiene media cero y la actividad de fondo no se refuerza por sí sola (regla tipo R-max).
- `D` es la concentración de dopamina que dejan los impulsos de las neuronas dopaminérgicas. `D̄` es su línea base lenta (τ = 1 s).

### 2.4 Cerebro por regiones

`brain.construir(plan)` traduce un `PlanCerebro` (salido del genoma) a neuronas y sinapsis.

| Población | Neuronas | Notas |
|---|---|---|
| Sensorial | 30 | Una por canal; corriente = 13 mV + 30 mV × estímulo |
| Necesidad | 5 × 2 | Hambre, sed, cansancio, peligro y temperatura; reciben las sensaciones internas por cableado fijo |
| Integración | 8 a 40 (gen) | 25 % inhibidoras; recurrente |
| Memoria | 4 a 24 (gen) + 2 inhibidoras | Recurrente lenta, con actividad persistente |
| Dopamina | 4 | Tónicas; la recompensa del cuerpo entra como corriente |
| Motora | 8 acciones × 3 | Avanzar, girar a la izquierda, girar a la derecha, comer, beber, descansar, aparearse e interactuar |
| Inhibición motora | 4 | Competencia entre acciones |

Los cerebros del ecosistema inicial tienen de 94 a 112 neuronas (101 de media) y de 1783 a 2446 sinapsis. El genoma permite de 86 a 138. El enunciado pedía de 40 a 100. La parte fija (sentidos, necesidades, dopamina y motoras) ya suma 72, así que he preferido conservar un canal por sentido y tres neuronas por acción antes que bajar de 100.

Las vías, con su probabilidad, su peso inicial y su tipo de plasticidad, están en `brain.VIAS`. La vía sensorial→motora tiene una conexión de cada neurona sensorial a cada motora: el sesgo innato del genoma se suma ahí (`PESO_INNATO` = 4 mV por unidad del mapa).

### 2.5 De impulsos a acción

1. El cuerpo fija los 30 estímulos (0-1) y la recompensa del tick anterior.
2. El tejido avanza 20 pasos y cuenta los impulsos de cada grupo motor.
3. Cada músculo es una media móvil: `m ← 0,5·m + 0,5·min(1, impulsos / (1,5 × 3))`.
4. Si el músculo más activo de las acciones que ocupan el turno (comer, beber, descansar, aparearse, interactuar) supera 0,42, se intenta esa acción. Si no, la criatura se desplaza: avanza según el músculo de avanzar y gira según la diferencia entre los dos de giro.

No hay ninguna regla del tipo «si tiene hambre, come». Lo que sí está programado es qué pasa en el mundo cuando se intenta una acción (comer solo funciona con comida al alcance) y qué recompensa recibe el cuerpo (sección 3.3).

## 3. Mundo y criaturas

### 3.1 Ecosistema (`engine/ecosystem.py`, `resources.py`)

- **Terreno** de 120 × 120 m en celdas de 2 m, generado con la semilla: colinas, montañas en los bordes, lagos en las cuencas y un río tallado. El agua profunda (más de 0,9 m) no se puede cruzar.
- **Clima**: ciclo de día y noche (1200 ticks por día), cuatro estaciones de 3 días, temperatura según la estación, la hora, la altura y la lluvia, y sequías en verano. El nivel del agua sube con la lluvia y baja con la sequía.
- **Recursos**: arbustos con bayas que crecen según la estación y frutas que caen de los árboles y se pudren. Una baya nutre 0,28 y una fruta 0,34; la fruta también quita algo de sed.
- **Refugios**: cúpulas donde los depredadores grandes no caben.

### 3.2 Sensores (`engine/sensors.py`)

Hay 30 canales (`engine/anatomy.py`):

- **Vista** en tres sectores: comida, agua y obstáculos en izquierda, centro y derecha; congéneres y extraños en izquierda y derecha.
- **Olfato**: dos narinas para la comida (el gradiente entre las dos), humedad, depredador, congénere y alarma (feromona que deja una criatura herida).
- **Tacto**: colisión, comida, agua y criatura.
- **Interocepción**: hambre, sed, cansancio, dolor, frío, calor y salud baja.

El alcance y el ángulo de visión y la sensibilidad del olfato vienen del genoma. No hay oclusión: la vista atraviesa árboles y rocas.

### 3.3 Cuerpo y recompensa (`engine/creature.py`)

Cada tick sube el hambre y la sed (según el metabolismo, el tamaño, la actividad y el calor) y cambian la energía y la temperatura corporal. Con hambre o sed al máximo, con frío o calor extremos o con la vejez, la criatura pierde salud. Muere al llegar a 0.

La recompensa del tick es la suma de estos términos, recortada a [−1, 2]:

| Suceso | Recompensa |
|---|---|
| Comer | `2,5 · (nutrición/0,3) · (0,25 + hambre)` |
| Beber | `7 · agua · (0,25 + sed)` |
| Aparearse | +1,5 |
| Descansar con energía < 0,6 | `0,4 · (1 − energía)` |
| Daño | `−30 · daño` |
| Chocar | −0,15 |
| Llegar a un refugio en peligro | +0,8 |
| Señal apetitiva | `k · (V_t − V_{t−1})`, recortada a ±0,6, con `V = hambre·comida_percibida + sed·agua_percibida − 0,8·depredador` |

Esto es el **sistema de valores innato**: está programado y lo comparten todas las especies.

### 3.4 Genoma y evolución (`engine/genetics.py`, `evolution.py`)

- **26 genes** con rango biológico: cuerpo, sentidos, ciclo de vida, aspecto y cerebro (umbral, τ_m, ruido, tasas de aprendizaje, τ de elegibilidad, densidades, número de neuronas…).
- **Mapa innato** de 30 × 8: un sesgo de peso por cada par canal→acción.
- **Cruce**: cada gen viene de uno de los progenitores (25 % de las veces, de la media de los dos). Las filas del mapa se heredan enteras.
- **Mutación**: cada gen cambia con probabilidad `tasa_mutacion` (0,08 por defecto) con un salto normal de σ = 10 % de su rango; cada casilla del mapa, con la mitad de esa probabilidad.
- **Reproducción**: dos adultas de la misma especie y de sexo distinto que se tocan, con hambre < 0,8, sed < 0,85, energía > 0,25 y salud > 0,4, y si la pareja también ha intentado aparearse en los últimos 25 ticks (o lo está intentando).
- **Inmigración**: si una especie baja de su mínimo, llegan jóvenes adultas que se unen al grupo. Se puede desactivar.
- Los pesos aprendidos **no se heredan**. La herencia lamarckiana solo existe como opción para comparar.

### 3.5 Orden de un tick (`Simulacion.tick`)

1. Cada criatura percibe y su cerebro recibe estímulos y recompensa.
2. El tejido avanza 20 ms.
3. Las acciones se ejecutan en orden aleatorio.
4. Metabolismo y recompensa del cuerpo.
5. Muertes y nacimientos.
6. Inmigración (cada 200 ticks).
7. El mundo avanza: clima, agua y recursos.
8. Estadísticas cada 50 ticks.

Con la misma semilla, dos simulaciones producen exactamente la misma historia, y restaurar un estado guardado continúa igual que el original (lo comprueban las pruebas).

### 3.6 Rendimiento

Con 16 criaturas (unas 1600 neuronas y 33 000 sinapsis), un tick tarda entre 10 y 25 ms en un procesador de escritorio. A velocidad ×1 el mundo va a 10 ticks/s; en «máx», a lo que dé la máquina.

## 4. Tiempo real (`services/runner.py`)

| Evento Socket.IO | Frecuencia | Contenido |
|---|---|---|
| `mundo` | 12 por segundo | Posiciones, ángulos, acción y vitales de cada criatura; recursos cada 0,5 s |
| `resumen` | 1 por segundo | Cifras del panel, clima, velocidad, ticks/s |
| `series` | 1 por segundo | Muestras estadísticas nuevas |
| `eventos` | 1 por segundo | Nacimientos, muertes, inmigración y laboratorio |
| `cerebro` | 10 por segundo, a la sala `cerebro:{id}` | Impulsos (neurona, paso), potencial, umbral, tasa, dopamina, músculos y estímulos de la criatura observada |
| `experimento` | Al avanzar | Progreso de un experimento |

El cerebro solo se graba (potencial paso a paso) mientras alguien lo está mirando: el motor cuenta los observadores de cada criatura.

## 5. Base de datos

### 5.1 Motores

`database/connection.py` define un `Repositorio` con la misma interfaz para los dos motores: `insertar`, `insertar_varios` (por lotes de hasta 400), `actualizar`, `buscar` (filtros, orden, límite y salto), `uno`, `contar`, `borrar` y `transaccion()`.

- **SBD** (por defecto): el motor embebido de la carpeta `sbd/`, con lenguaje propio en español. Funciona con un fichero local o con un servidor remoto (`NEUROLIFE_SBD_URL`).
- **MySQL 8**: PyMySQL con `DictCursor`.

Los dos crean al arrancar las tablas que falten. Las columnas JSON se codifican y decodifican solas.

### 5.2 Persistencia por lotes

Nunca se escribe una consulta por impulso ni por tick:

- **Cada 250 ticks** (`VOLCADO_CADA_TICKS`): altas de criaturas con su genoma y sus genes, bajas con el resumen de su cerebro, progreso de las vivas, muestras estadísticas, eventos, experiencias y agregados por generación. Va todo en una transacción.
- **Cada 3000 ticks**: un autoguardado del estado completo (`.npz` con los arrays del tejido y `.json` con el resto, con huella sha256). Se conservan los 4 últimos.
- **A petición**: instantánea de un cerebro (todas sus neuronas y sinapsis), estados guardados a mano y experimentos.

Cargar un estado no sobrescribe la historia: crea una **rama** del ecosistema (`origen_id`, `origen_tick`).

Al parar el servidor (SIGTERM o Ctrl+C) se hace un último volcado y un estado automático. Al arrancar, con `NEUROLIFE_REANUDAR=1`, se restaura el estado más reciente y se **sigue escribiendo en el mismo ecosistema**: no se repiten las criaturas ya dadas de alta ni las series ya guardadas. Si el estado está dañado (no coincide su huella), se empieza un mundo nuevo.

### 5.3 Tablas

| Tabla | Contenido |
|---|---|
| `usuarios` | Cuentas (contraseña con hash de Werkzeug) |
| `ecosistemas` | Cada mundo o rama: semilla, configuración, tick actual, origen |
| `especies` | Especies del ecosistema y las creadas en el editor |
| `genomas`, `genes` | Genoma de cada criatura y sus genes en filas (para consultar por gen) |
| `criaturas` | Ficha: padres, generación, nacimiento, muerte, causa, estadísticas |
| `cerebros`, `neuronas`, `sinapsis` | Instantáneas de cerebros |
| `experiencias` | Lo que ha vivido cada criatura (comer, beber, daño, cooperación…) |
| `generaciones` | Agregados por generación: nacidas, muertas, vida media, genes medios |
| `eventos` | Cuaderno de campo |
| `estadisticas` | Series muestreadas cada 50 ticks |
| `experimentos` | Configuración, semillas y resultados de los experimentos |
| `configuraciones` | Preferencias de cada usuario |
| `estados_guardados` | Índice de los estados en disco, con su huella |

Las claves foráneas borran en cascada lo que depende de un ecosistema y anulan las referencias opcionales. El detalle está en `schema.sbd` y `schema.sql`.

## 6. API

Todas las rutas cuelgan de `/api` y responden `{"ok": true, "datos": …}` o `{"ok": false, "error": "…"}`. Una petición mal formada devuelve 400 y un motor ocupado, 503.

| Grupo | Rutas |
|---|---|
| Cuentas | `GET /sesion`, `POST /registro`, `POST /entrar`, `POST /salir`, `GET y POST /preferencias` |
| Mundo | `GET /estado`, `/mundo/estatico`, `/mundo`, `/series?desde=`, `/eventos`; `POST /control` (pausa, velocidad, paso) |
| Criaturas | `GET /criaturas`, `/criaturas/<id>`, `/criaturas/<id>/cerebro`, `/criaturas/<id>/neurona/<k>`; `POST …/estimular`, `…/aprendizaje`, `…/instantanea`, `…/retirar`, `…/observar` |
| Genealogía | `GET /genealogia`, `/genealogia/<id>`, `/comparar?ids=` |
| Laboratorio | `POST /lab/<acción>`: `anadir_criatura`, `anadir_comida`, `eliminar_recursos`, `obstaculo`, `temperatura`, `sequia`, `lluvia`, `regeneracion`, `depredador`, `reproduccion`, `mutacion`, `neuronal`, `aprendizaje`, `evolucion`, `inmigracion`, `origen` (devuelve a sus valores de partida el grupo `entorno`, `evolucion` o `cerebros`); `GET /lab/config` |
| Especies | `GET y POST /especies`, `POST /especies/previsualizar` |
| Estados | `GET y POST /estados`, `POST /estados/<id>/cargar`, `DELETE /estados/<id>`, `GET y POST /ecosistemas` |
| Experimentos | `GET y POST /experimentos`, `GET y DELETE /experimentos/<id>`, `POST …/repetir`, `POST …/lanzar` |
| Datos | `GET /bd`, `/generaciones`, `/exportar/<series|genealogia|eventos|generaciones|experimento-N>.<csv|json>` |

## 7. Seguridad

- Las credenciales salen de variables de entorno o de `.env`, que no se sube al repositorio.
- Cookies de sesión `HttpOnly` y `SameSite=Lax`, y `Secure` con `NEUROLIFE_HTTPS=1`. Cabeceras `X-Content-Type-Options`, `Referrer-Policy` y `X-Frame-Options`.
- Con `NEUROLIFE_REQUIERE_CUENTA=1`, tanto la API como el socket rechazan a quien no ha entrado.
- Toda entrada numérica se recorta a su rango. Los identificadores de tabla y columna se validan contra listas fijas antes de construir una consulta, y los valores siempre van como parámetros.
- Las peticiones están limitadas a 2 MB.
- Freno por IP: como mucho 5 cuentas nuevas por hora y 20 intentos de entrar cada 15 minutos. Detrás de un proxy, con `NEUROLIFE_PROXY=1`, la IP sale de `X-Forwarded-For`.
- Con `NEUROLIFE_PAUSA_SIN_PUBLICO`, el mundo se detiene cuando nadie lo mira, para no gastar CPU ni llenar la base sin visitas. El servicio de ejemplo (`despliegue/neurolife.service`) limita además la CPU y la memoria, y solo puede escribir en su carpeta de datos.

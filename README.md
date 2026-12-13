# NeuroLife

**Biological Artificial Intelligence Simulator.** Es un invernadero de vida artificial: criaturas con cerebros de neuronas de impulsos que perciben, deciden, aprenden, se reproducen y evolucionan en un ecosistema 3D.

No hay perceptrones, retropropagación, redes densas ni modelos de lenguaje. Cada cerebro es una red de entre 86 y 138 neuronas *leaky integrate-and-fire*, organizada por regiones. Aprende con STDP y con STDP modulada por dopamina (R-STDP con trazas de elegibilidad). Lo que una criatura hace en cada momento sale de los impulsos de sus neuronas motoras.

![Fase 1 del motor neuronal](docs/img/fase1_motor.svg)

## Qué hay dentro

| Parte | Qué hace |
|---|---|
| `neuroscience/` | Motor neuronal propio en NumPy: LIF, sinapsis con retraso, STDP, dopamina, homeostasis, memoria y cerebro por regiones. Todas las redes viven en un único tejido vectorizado. |
| `engine/` | Mundo y vida: terreno, agua, clima y estaciones, recursos, sensores, criaturas, genoma, reproducción, mutación y selección. |
| `services/` | Hilo del motor, envío en tiempo real, persistencia por lotes y experimentos en paralelo. |
| `api/` | API REST en Flask. |
| `database/` | Repositorio para SBD (por defecto) o MySQL, con los dos esquemas: `schema.sbd` y `schema.sql`. |
| `static/`, `templates/` | Interfaz: Three.js para el mundo, Chart.js para las gráficas, y HTML, CSS y JS sin framework. |
| `experiments/` | Experimentos reproducibles con y sin aprendizaje, con las mismas semillas. |
| `tests/` | Pruebas automatizadas del motor neuronal, del mundo, de la base de datos y de la API. |
| `sbd/` | SBD, el motor de base de datos embebido que usa NeuroLife por defecto. |

## Secciones de la web

- **Mundo** (la portada): el ecosistema en 3D. Puedes girar, acercar, seleccionar o seguir a una criatura, y poner comida, obstáculos, criaturas o depredadores. La primera vez aparece una guía de tres pasos.
- **Panel**: seis cifras (criaturas vivas, nacimientos, generación, comida, actividad neuronal y variedad genética), las gráficas principales en tiempo real y el cuaderno de campo. Con «Ver todas las gráficas» se despliegan las doce series, la tabla de generaciones y el estado de la base de datos; «Exportar» descarga las series, la genealogía, las generaciones y los eventos en CSV o JSON.
- **Cerebro**: la red de la criatura elegida, con sus impulsos reales. Al tocar una neurona ves su potencial, umbral, frecuencia, conexiones y la evolución de sus pesos, y puedes estimularla. Desde aquí también se puede poner el mundo a cámara lenta (×0,25 y ×0,5).
- **Laboratorio**: cambia el clima, los recursos, la reproducción, la mutación y los parámetros neuronales (cada grupo tiene un botón para volver a sus valores de origen); guarda y carga estados; lanza experimentos con réplicas y compáralos.
- **Especies**: diseña una especie (cuerpo, sentidos, metabolismo, cerebro y reflejos) con una vista previa en 3D.
- **Genealogía**: el árbol por generaciones, con lo que se heredó, las mutaciones, la causa de muerte y la comparación de hasta cuatro criaturas.

En la interfaz, un «paso» es un tick del mundo: 20 ms de cerebro y 0,1 s de cuerpo.

## Instalación en Ubuntu 24.04

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git

git clone <url-del-repositorio> neurolife
cd neurolife
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# pon una clave de sesión en NEUROLIFE_CLAVE_SECRETA:
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Arranca el servidor:

```bash
python app.py
```

Y abre <http://127.0.0.1:8109>. La primera vez se crea la base `datos/neurolife.base` con sus 16 tablas. Al parar el servidor (Ctrl+C o SIGTERM) se guarda el mundo, y al volver a arrancarlo continúa donde estaba.

### Con MySQL en lugar de SBD

```bash
sudo apt install -y mysql-server
sudo mysql -e "CREATE DATABASE neurolife CHARACTER SET utf8mb4;
               CREATE USER 'neurolife'@'localhost' IDENTIFIED BY 'una-contraseña-larga';
               GRANT ALL ON neurolife.* TO 'neurolife'@'localhost';"
```

En `.env`, pon `NEUROLIFE_BD=mysql` y rellena `MYSQL_USER`, `MYSQL_PASSWORD` y `MYSQL_DATABASE`. Al arrancar, NeuroLife aplica `database/schema.sql` y crea solo las tablas que falten.

> El esquema de MySQL sigue al de SBD tabla a tabla, pero no lo he probado contra un servidor MySQL real; el que está probado a fondo es SBD.

### Como servicio (systemd) detrás de nginx

```ini
# /etc/systemd/system/neurolife.service
[Unit]
Description=NeuroLife
After=network.target

[Service]
WorkingDirectory=/opt/neurolife
EnvironmentFile=/opt/neurolife/.env
ExecStart=/opt/neurolife/.venv/bin/python app.py
User=neurolife
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```nginx
location / {
    proxy_pass http://127.0.0.1:8109;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;     # WebSocket
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

Con HTTPS, pon `NEUROLIFE_HTTPS=1` para que la cookie de sesión solo viaje cifrada, y `NEUROLIFE_PROXY=1` para que NeuroLife vea la IP real de cada visitante (la usa para frenar los intentos repetidos de crear cuentas o entrar). En un servidor compartido conviene también `NEUROLIFE_PAUSA_SIN_PUBLICO=60` y `NEUROLIFE_PROCESOS=2`. Si la web va a ser pública, activa también `NEUROLIFE_REQUIERE_CUENTA=1`: así hay que crear una cuenta para mirar y tocar el ecosistema.

## Variables de entorno

Todas están en `.env.example`. Las credenciales nunca van en el código.

| Variable | Por defecto | Para qué |
|---|---|---|
| `NEUROLIFE_HOST`, `NEUROLIFE_PUERTO` | `127.0.0.1`, `8109` | Dónde escucha la web |
| `NEUROLIFE_CLAVE_SECRETA` | (aleatoria) | Firma de las cookies de sesión. Sin ella, las sesiones se pierden al reiniciar |
| `NEUROLIFE_REQUIERE_CUENTA` | `0` | `1` obliga a entrar con una cuenta |
| `NEUROLIFE_HTTPS` | `0` | `1` marca la cookie como `Secure` |
| `NEUROLIFE_ESTADOS` | `datos/estados` | Carpeta de los estados guardados |
| `NEUROLIFE_PROXY` | `0` | `1` detrás de Apache o nginx: usa la IP y el esquema reales |
| `NEUROLIFE_REANUDAR` | `1` | Al parar se guarda el mundo y al arrancar continúa desde ahí |
| `NEUROLIFE_PAUSA_SIN_PUBLICO` | `0` | Segundos sin nadie mirando tras los que el mundo se detiene (`0` = nunca) |
| `NEUROLIFE_PROCESOS` | núcleos − 1 (máx. 6) | Procesos para los experimentos del laboratorio |
| `NEUROLIFE_BD` | `sbd` | `sbd` o `mysql` |
| `NEUROLIFE_SBD_RUTA` | `datos/neurolife.base` | Fichero de la base SBD |
| `NEUROLIFE_SBD_URL`, `_CLAVE`, `_BASE` | (vacías) | Servidor SBD remoto, en lugar del fichero |
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | | Conexión a MySQL |

## Pruebas

```bash
python -m unittest discover -s tests
```

Son 57 pruebas en tres bloques:

- **Motor neuronal**: disparo del LIF, refractario, transmisión con retraso, inhibición, ventana STDP, R-STDP con dopamina y memoria.
- **Mundo**: herencia por genes y por filas del mapa innato, mutación dentro de rango, consumo de recursos, apareamiento, determinismo con la misma semilla y restauración exacta de un estado guardado.
- **Servidor**: repositorio, transacciones, persistencia por lotes, instantáneas de cerebro, API, cuentas y exportación.

## Experimentos

Todos comparan la condición con aprendizaje y sin él, con las mismas semillas (el mismo mundo, los mismos genomas y los mismos cerebros iniciales):

```bash
python -m experiments.fase1_motor                              # figura del motor: docs/img/fase1_motor.svg
python -m experiments.banco_operante --replicas 8 --ensayos 300 # un cerebro, una tarea de giro hacia la comida
python -m experiments.conducta --replicas 8 --ticks 8000       # conducta en el mundo por edades
python -m experiments.aprendizaje --replicas 6 --ticks 6000    # consumo y supervivencia en el mundo
```

Los resultados se guardan en `experiments/resultados/`. Lo que muestran (y lo que no) está en [docs/CIENTIFICO.md](docs/CIENTIFICO.md).

Desde la web, el **Laboratorio** lanza experimentos con plantillas (aprendizaje, temperatura, sequía, mutación y ruido) y los guarda en la base para repetirlos o compararlos.

## Documentación

- [docs/TECNICO.md](docs/TECNICO.md): arquitectura, motor neuronal, mundo, tiempo real, base de datos y API.
- [docs/CIENTIFICO.md](docs/CIENTIFICO.md): modelo biológico, qué es innato y qué es aprendido, resultados medidos y limitaciones.
- [database/schema.sbd](database/schema.sbd) y [database/schema.sql](database/schema.sql): el esquema de las 16 tablas.

## Licencias de terceros

Three.js (MIT), Chart.js (MIT) y Socket.IO (MIT) van en `static/vendor/`. Poppins (SIL OFL 1.1) va en `static/fonts/`.

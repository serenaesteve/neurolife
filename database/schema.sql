-- NeuroLife · esquema para MySQL 8 (equivalente a schema.sbd)
-- mysql -u root -p < database/schema.sql   (o lo aplica connection.py al arrancar)

CREATE DATABASE IF NOT EXISTS neurolife CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE neurolife;

CREATE TABLE IF NOT EXISTS usuarios (
  id INT AUTO_INCREMENT PRIMARY KEY,
  nombre VARCHAR(60) NOT NULL UNIQUE,
  clave_hash VARCHAR(255) NOT NULL,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ecosistemas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  usuario_id INT NULL,
  origen_id INT NULL,
  origen_tick BIGINT NULL,
  nombre VARCHAR(120) NOT NULL,
  semilla INT NOT NULL,
  configuracion JSON,
  tick_actual BIGINT DEFAULT 0,
  activo BOOLEAN DEFAULT TRUE,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL,
  FOREIGN KEY (origen_id) REFERENCES ecosistemas(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS especies (
  id INT AUTO_INCREMENT PRIMARY KEY,
  usuario_id INT NULL,
  ecosistema_id INT NULL,
  codigo VARCHAR(40) NOT NULL,
  nombre VARCHAR(60) NOT NULL,
  dieta VARCHAR(20) NOT NULL,
  color VARCHAR(9),
  forma JSON,
  genes_base JSON,
  mapa_base JSON,
  descripcion TEXT,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL,
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS genomas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  codigo VARCHAR(24) NOT NULL UNIQUE,
  generacion INT DEFAULT 0,
  madre_genoma VARCHAR(24),
  padre_genoma VARCHAR(24),
  mapa_innato JSON,
  mutaciones JSON,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS genes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  genoma_id INT NOT NULL,
  nombre VARCHAR(40) NOT NULL,
  valor DOUBLE NOT NULL,
  UNIQUE KEY (genoma_id, nombre),
  FOREIGN KEY (genoma_id) REFERENCES genomas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS criaturas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  codigo VARCHAR(24) NOT NULL,
  ecosistema_id INT NOT NULL,
  especie_id INT NULL,
  genoma_id INT NULL,
  nombre VARCHAR(40),
  sexo VARCHAR(10),
  generacion INT DEFAULT 0,
  madre_codigo VARCHAR(24),
  padre_codigo VARCHAR(24),
  origen VARCHAR(20),
  nacimiento_tick BIGINT,
  muerte_tick BIGINT,
  edad BIGINT,
  causa_muerte VARCHAR(40),
  comidas INT DEFAULT 0,
  bebidas INT DEFAULT 0,
  crias INT DEFAULT 0,
  distancia DOUBLE DEFAULT 0,
  recompensa_total DOUBLE DEFAULT 0,
  UNIQUE KEY (ecosistema_id, codigo),
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE,
  FOREIGN KEY (especie_id) REFERENCES especies(id) ON DELETE SET NULL,
  FOREIGN KEY (genoma_id) REFERENCES genomas(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS cerebros (
  id INT AUTO_INCREMENT PRIMARY KEY,
  criatura_id INT NOT NULL,
  tick BIGINT,
  motivo VARCHAR(20),
  num_neuronas INT,
  num_sinapsis INT,
  frecuencia_media DOUBLE,
  cambio_sinaptico DOUBLE,
  pesos_por_via JSON,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (criatura_id) REFERENCES criaturas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS neuronas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  cerebro_id INT NOT NULL,
  indice INT NOT NULL,
  etiqueta VARCHAR(60),
  tipo VARCHAR(20),
  region VARCHAR(20),
  signo TINYINT,
  umbral DOUBLE,
  tau_membrana DOUBLE,
  potencial DOUBLE,
  frecuencia DOUBLE,
  disparos BIGINT,
  UNIQUE KEY (cerebro_id, indice),
  FOREIGN KEY (cerebro_id) REFERENCES cerebros(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS sinapsis (
  id INT AUTO_INCREMENT PRIMARY KEY,
  cerebro_id INT NOT NULL,
  origen INT NOT NULL,
  destino INT NOT NULL,
  peso DOUBLE,
  peso_inicial DOUBLE,
  retraso DOUBLE,
  plasticidad VARCHAR(20),
  via VARCHAR(40),
  cambio_acumulado DOUBLE,
  INDEX (cerebro_id),
  FOREIGN KEY (cerebro_id) REFERENCES cerebros(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS experiencias (
  id INT AUTO_INCREMENT PRIMARY KEY,
  criatura_id INT NOT NULL,
  tick BIGINT,
  tipo VARCHAR(20),
  texto TEXT,
  recompensa DOUBLE,
  INDEX (criatura_id),
  FOREIGN KEY (criatura_id) REFERENCES criaturas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS generaciones (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ecosistema_id INT NOT NULL,
  numero INT NOT NULL,
  nacidas INT DEFAULT 0,
  muertas INT DEFAULT 0,
  vida_media DOUBLE,
  genes_medios JSON,
  UNIQUE KEY (ecosistema_id, numero),
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS eventos (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ecosistema_id INT NOT NULL,
  tick BIGINT,
  dia INT,
  tipo VARCHAR(20),
  texto TEXT,
  criatura_codigo VARCHAR(24),
  datos JSON,
  INDEX (ecosistema_id),
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS experimentos (
  id INT AUTO_INCREMENT PRIMARY KEY,
  usuario_id INT NULL,
  ecosistema_id INT NULL,
  nombre VARCHAR(120) NOT NULL,
  descripcion TEXT,
  tipo VARCHAR(30),
  configuracion JSON,
  semilla INT,
  estado VARCHAR(20) DEFAULT 'pendiente',
  resultados JSON,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP,
  terminado DATETIME NULL,
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL,
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS estadisticas (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ecosistema_id INT NOT NULL,
  tick BIGINT NOT NULL,
  dia INT,
  poblacion INT,
  nacimientos INT,
  muertes INT,
  generacion_max INT,
  recursos DOUBLE,
  temperatura DOUBLE,
  actividad_neuronal DOUBLE,
  cambio_sinaptico DOUBLE,
  diversidad DOUBLE,
  datos JSON,
  INDEX (ecosistema_id),
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS configuraciones (
  id INT AUTO_INCREMENT PRIMARY KEY,
  usuario_id INT NULL,
  clave VARCHAR(60) NOT NULL,
  valor JSON,
  UNIQUE KEY (usuario_id, clave),
  FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS estados_guardados (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ecosistema_id INT NOT NULL,
  nombre VARCHAR(120),
  tick BIGINT,
  archivo VARCHAR(255) NOT NULL,
  tamano BIGINT,
  sha256 CHAR(64),
  resumen JSON,
  creado DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (ecosistema_id) REFERENCES ecosistemas(id) ON DELETE CASCADE
) ENGINE=InnoDB;

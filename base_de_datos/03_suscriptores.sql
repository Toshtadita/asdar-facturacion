-- =====================================================
-- ASDAR Facturación - Bloque 2: Suscriptores, predios y medidores
-- =====================================================

-- La PERSONA o EMPRESA titular
CREATE TABLE suscriptor (
    id               INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    tipo_documento   ENUM('CC','CE','NIT','TI','PAS') NOT NULL,
    numero_documento VARCHAR(20)  NOT NULL,
    nombre           VARCHAR(150) NOT NULL,
    telefono         VARCHAR(20)  NULL,
    correo           VARCHAR(100) NULL,
    creado_en        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                     ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_suscriptor_documento UNIQUE (tipo_documento, numero_documento)
) ENGINE = InnoDB;

-- La CASA, LOTE u OBRA que recibe el servicio (la factura es del predio)
CREATE TABLE predio (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    codigo         VARCHAR(10)  NOT NULL,
    suscriptor_id  INT UNSIGNED NOT NULL,
    clase_uso_id   TINYINT UNSIGNED NOT NULL,
    ruta_id        SMALLINT UNSIGNED NOT NULL,
    orden_ruta     SMALLINT UNSIGNED NOT NULL,
    direccion      VARCHAR(150) NOT NULL,
    estado         ENUM('activo','suspendido','retirado') NOT NULL DEFAULT 'activo',
    fecha_alta     DATE NOT NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                   ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_predio_codigo     UNIQUE (codigo),
    CONSTRAINT fk_predio_suscriptor FOREIGN KEY (suscriptor_id) REFERENCES suscriptor(id),
    CONSTRAINT fk_predio_clase_uso  FOREIGN KEY (clase_uso_id)  REFERENCES clase_uso(id),
    CONSTRAINT fk_predio_ruta       FOREIGN KEY (ruta_id)       REFERENCES ruta(id)
) ENGINE = InnoDB;

-- Historial de MEDIDORES instalados en cada predio
CREATE TABLE medidor (
    id                INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id         INT UNSIGNED NOT NULL,
    numero_serie      VARCHAR(30)  NOT NULL,
    marca             VARCHAR(50)  NULL,
    lectura_inicial   INT UNSIGNED NOT NULL DEFAULT 0,
    fecha_instalacion DATE NOT NULL,
    fecha_retiro      DATE NULL,
    motivo_retiro     VARCHAR(200) NULL,
    -- Columna calculada: vale predio_id si el medidor está activo, NULL si ya se retiró
    predio_activo     INT UNSIGNED AS (IF(fecha_retiro IS NULL, predio_id, NULL)) STORED,
    creado_en         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                      ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_medidor_serie          UNIQUE (numero_serie),
    CONSTRAINT uq_un_medidor_activo      UNIQUE (predio_activo),
    CONSTRAINT fk_medidor_predio         FOREIGN KEY (predio_id) REFERENCES predio(id),
    CONSTRAINT chk_medidor_fechas        CHECK (fecha_retiro IS NULL OR fecha_retiro >= fecha_instalacion)
) ENGINE = InnoDB;
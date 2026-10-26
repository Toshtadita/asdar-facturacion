-- =====================================================
-- ASDAR Facturación - Bloque 1: Catálogos
-- =====================================================

-- Clases de uso: residencial (con estrato), comercial, industrial, oficial, provisional
CREATE TABLE clase_uso (
    id          TINYINT UNSIGNED PRIMARY KEY,
    codigo      VARCHAR(5)  NOT NULL UNIQUE,
    tipo_uso    ENUM('residencial','comercial','industrial','oficial','provisional') NOT NULL,
    estrato     TINYINT UNSIGNED NULL,
    descripcion VARCHAR(50) NOT NULL,
    CHECK (
        (tipo_uso = 'residencial' AND estrato BETWEEN 1 AND 6)
        OR (tipo_uso <> 'residencial' AND estrato IS NULL)
    )
) ENGINE = InnoDB;

-- Ciclos de facturación
CREATE TABLE ciclo (
    id           TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nombre       VARCHAR(50) NOT NULL UNIQUE,
    dia_lectura  TINYINT UNSIGNED NOT NULL,
    activo       BOOLEAN NOT NULL DEFAULT TRUE,
    CHECK (dia_lectura BETWEEN 1 AND 28)
) ENGINE = InnoDB;

-- Rutas de lectura (cada ruta pertenece a un ciclo)
CREATE TABLE ruta (
    id          SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    ciclo_id    TINYINT UNSIGNED NOT NULL,
    nombre      VARCHAR(50) NOT NULL,
    descripcion VARCHAR(200),
    activo      BOOLEAN NOT NULL DEFAULT TRUE,
    FOREIGN KEY (ciclo_id) REFERENCES ciclo(id),
    UNIQUE (ciclo_id, nombre)
) ENGINE = InnoDB;

-- Tarifas por clase de uso, con fecha de vigencia
CREATE TABLE tarifa (
    id                       INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    clase_uso_id             TINYINT UNSIGNED NOT NULL,
    vigente_desde            DATE NOT NULL,
    cargo_fijo               DECIMAL(12,2) NOT NULL,
    limite_basico_m3         SMALLINT UNSIGNED NOT NULL,
    limite_complementario_m3 SMALLINT UNSIGNED NOT NULL,
    valor_m3_basico          DECIMAL(12,2) NOT NULL,
    valor_m3_complementario  DECIMAL(12,2) NOT NULL,
    valor_m3_suntuario       DECIMAL(12,2) NOT NULL,
    FOREIGN KEY (clase_uso_id) REFERENCES clase_uso(id),
    UNIQUE (clase_uso_id, vigente_desde),
    CHECK (limite_complementario_m3 > limite_basico_m3),
    CHECK (cargo_fijo >= 0)
) ENGINE = InnoDB;
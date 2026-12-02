-- =====================================================
-- ASDAR Facturación - Bloque 6: Periodos y lecturas
-- =====================================================

-- Un periodo de facturación de un ciclo (ej. Ciclo 1, 2026-11)
CREATE TABLE periodo (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    ciclo_id      TINYINT UNSIGNED NOT NULL,
    periodo       CHAR(7) NOT NULL,                 -- 'AAAA-MM'
    fecha_lectura DATE NOT NULL,
    estado        ENUM('abierto','liquidado') NOT NULL DEFAULT 'abierto',
    liquidado_en  DATETIME NULL,
    liquidado_por SMALLINT UNSIGNED NULL,
    creado_en     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_periodo_ciclo   UNIQUE (ciclo_id, periodo),
    CONSTRAINT fk_periodo_ciclo   FOREIGN KEY (ciclo_id) REFERENCES ciclo(id),
    CONSTRAINT fk_periodo_usuario FOREIGN KEY (liquidado_por) REFERENCES usuario(id),
    CONSTRAINT chk_periodo_formato CHECK (periodo REGEXP '^[0-9]{4}-(0[1-9]|1[0-2])$')
) ENGINE = InnoDB;

-- Una lectura por predio y periodo. Se crea vacía al abrir el periodo
-- (con la lectura anterior ya calculada) y el lector la completa.
CREATE TABLE lectura (
    id                 INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    periodo_id         INT UNSIGNED NOT NULL,
    predio_id          INT UNSIGNED NOT NULL,
    medidor_id         INT UNSIGNED NOT NULL,
    lectura_anterior   INT UNSIGNED NOT NULL,       -- "foto" del punto de partida
    lectura_actual     INT UNSIGNED NULL,
    consumo            INT NULL,                    -- actual - anterior (puede salir negativo si hay error)
    consumo_facturado  INT UNSIGNED NULL,           -- lo que se cobra tras la revisión
    metodo             ENUM('medido','promedio','ajustado') NULL,
    novedad            ENUM('ninguna','predio_cerrado','medidor_danado','medidor_tapado',
                            'sin_acceso','fuga_visible','otra') NOT NULL DEFAULT 'ninguna',
    observacion        VARCHAR(300) NULL,
    foto               VARCHAR(200) NULL,
    latitud            DECIMAL(9,6) NULL,
    longitud           DECIMAL(9,6) NULL,
    tomada_en          DATETIME NULL,
    lector_id          SMALLINT UNSIGNED NULL,
    origen             ENUM('app','oficina') NULL,
    alerta             VARCHAR(200) NULL,
    estado             ENUM('pendiente','registrada','aprobada') NOT NULL DEFAULT 'pendiente',
    revisada_por       SMALLINT UNSIGNED NULL,
    creado_en          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                       ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_lectura_predio_periodo UNIQUE (periodo_id, predio_id),
    CONSTRAINT fk_lectura_periodo FOREIGN KEY (periodo_id)   REFERENCES periodo(id),
    CONSTRAINT fk_lectura_predio  FOREIGN KEY (predio_id)    REFERENCES predio(id),
    CONSTRAINT fk_lectura_medidor FOREIGN KEY (medidor_id)   REFERENCES medidor(id),
    CONSTRAINT fk_lectura_lector  FOREIGN KEY (lector_id)    REFERENCES usuario(id),
    CONSTRAINT fk_lectura_revisor FOREIGN KEY (revisada_por) REFERENCES usuario(id),
    CONSTRAINT chk_lectura_aprobada CHECK (estado <> 'aprobada' OR (consumo_facturado IS NOT NULL AND metodo IS NOT NULL))
) ENGINE = InnoDB;

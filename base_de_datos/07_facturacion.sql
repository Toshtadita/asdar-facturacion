-- =====================================================
-- ASDAR Facturación - Bloque 7: Facturas, cargos, pagos
-- =====================================================

-- La factura es un documento fijo: guarda una "foto" de los datos con que se emitió
CREATE TABLE factura (
    id                  INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    numero              INT UNSIGNED NOT NULL,
    predio_id           INT UNSIGNED NOT NULL,
    periodo_id          INT UNSIGNED NOT NULL,
    lectura_id          INT UNSIGNED NULL,
    tarifa_id           INT UNSIGNED NOT NULL,
    suscriptor_nombre   VARCHAR(150) NOT NULL,
    suscriptor_documento VARCHAR(25) NOT NULL,
    direccion           VARCHAR(150) NOT NULL,
    ruta_nombre         VARCHAR(50)  NOT NULL,
    numero_medidor      VARCHAR(30)  NULL,
    clase_uso_texto     VARCHAR(50)  NOT NULL,
    lectura_anterior    INT UNSIGNED NULL,
    lectura_actual      INT UNSIGNED NULL,
    consumo_m3          INT UNSIGNED NOT NULL,
    metodo_consumo      ENUM('medido','promedio','ajustado') NOT NULL,
    dias_consumo        SMALLINT UNSIGNED NOT NULL,
    fecha_emision       DATE NOT NULL,
    fecha_vencimiento   DATE NOT NULL,
    fecha_limite_recargo DATE NOT NULL,
    total_periodo       DECIMAL(12,2) NOT NULL,     -- lo cobrado este mes
    saldo_anterior      DECIMAL(12,2) NOT NULL DEFAULT 0,
    facturas_vencidas   TINYINT UNSIGNED NOT NULL DEFAULT 0,
    total_a_pagar       DECIMAL(12,2) NOT NULL,
    estado              ENUM('emitida','anulada') NOT NULL DEFAULT 'emitida',
    motivo_anulacion    VARCHAR(200) NULL,
    -- Truco del medidor activo otra vez: solo UNA factura emitida por predio y periodo
    vigente_predio      INT UNSIGNED AS (IF(estado = 'emitida', predio_id, NULL)) STORED,
    creado_por          SMALLINT UNSIGNED NULL,
    creado_en           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                        ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_factura_numero        UNIQUE (numero),
    CONSTRAINT uq_factura_vigente       UNIQUE (vigente_predio, periodo_id),
    CONSTRAINT fk_factura_predio        FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_factura_periodo       FOREIGN KEY (periodo_id) REFERENCES periodo(id),
    CONSTRAINT fk_factura_lectura       FOREIGN KEY (lectura_id) REFERENCES lectura(id),
    CONSTRAINT fk_factura_tarifa        FOREIGN KEY (tarifa_id)  REFERENCES tarifa(id),
    CONSTRAINT fk_factura_usuario       FOREIGN KEY (creado_por) REFERENCES usuario(id),
    CONSTRAINT chk_factura_total        CHECK (total_periodo >= 0 AND total_a_pagar >= 0),
    CONSTRAINT chk_factura_fechas       CHECK (fecha_vencimiento >= fecha_emision
                                               AND fecha_limite_recargo >= fecha_vencimiento),
    INDEX ix_factura_predio (predio_id, fecha_emision)
) ENGINE = InnoDB;

-- Renglones de la factura: cargo fijo, consumos por rango, intereses, reconexión, otros
CREATE TABLE factura_detalle (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    factura_id     INT UNSIGNED NOT NULL,
    orden          TINYINT UNSIGNED NOT NULL,
    concepto       ENUM('cargo_fijo','consumo_basico','consumo_complementario','consumo_suntuario',
                        'interes_mora','reconexion','otro') NOT NULL,
    descripcion    VARCHAR(100) NOT NULL,
    cantidad       DECIMAL(10,2) NOT NULL DEFAULT 1,
    valor_unitario DECIMAL(12,2) NOT NULL,
    valor          DECIMAL(12,2) NOT NULL,
    CONSTRAINT fk_detalle_factura FOREIGN KEY (factura_id) REFERENCES factura(id),
    CONSTRAINT uq_detalle_orden   UNIQUE (factura_id, orden)
) ENGINE = InnoDB;

-- Cobros extra que entran en la próxima factura (reconexión, materiales, etc.)
CREATE TABLE cargo_adicional (
    id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id   INT UNSIGNED NOT NULL,
    concepto    ENUM('reconexion','otro') NOT NULL,
    descripcion VARCHAR(100) NOT NULL,
    valor       DECIMAL(12,2) NOT NULL,
    factura_id  INT UNSIGNED NULL,                  -- se llena cuando se factura
    creado_por  SMALLINT UNSIGNED NULL,
    creado_en   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_cargo_predio  FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_cargo_factura FOREIGN KEY (factura_id) REFERENCES factura(id),
    CONSTRAINT fk_cargo_usuario FOREIGN KEY (creado_por) REFERENCES usuario(id),
    CONSTRAINT chk_cargo_valor  CHECK (valor > 0)
) ENGINE = InnoDB;

-- Pagos (recibos de caja). Un pago puede ser un abono parcial.
CREATE TABLE pago (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    numero_recibo  INT UNSIGNED NOT NULL,
    predio_id      INT UNSIGNED NOT NULL,
    fecha          DATE NOT NULL,
    valor          DECIMAL(12,2) NOT NULL,
    medio          ENUM('efectivo_oficina','banco','transferencia','otro') NOT NULL,
    referencia     VARCHAR(50)  NULL,
    observacion    VARCHAR(200) NULL,
    estado         ENUM('aplicado','anulado') NOT NULL DEFAULT 'aplicado',
    motivo_anulacion VARCHAR(200) NULL,
    creado_por     SMALLINT UNSIGNED NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                   ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_pago_recibo  UNIQUE (numero_recibo),
    CONSTRAINT fk_pago_predio  FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_pago_usuario FOREIGN KEY (creado_por) REFERENCES usuario(id),
    CONSTRAINT chk_pago_valor  CHECK (valor > 0),
    INDEX ix_pago_fecha (fecha)
) ENGINE = InnoDB;

-- A qué facturas se aplicó cada pago (siempre a la más antigua primero)
CREATE TABLE pago_aplicacion (
    id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    pago_id    INT UNSIGNED NOT NULL,
    factura_id INT UNSIGNED NOT NULL,
    valor      DECIMAL(12,2) NOT NULL,
    CONSTRAINT fk_aplicacion_pago    FOREIGN KEY (pago_id)    REFERENCES pago(id),
    CONSTRAINT fk_aplicacion_factura FOREIGN KEY (factura_id) REFERENCES factura(id),
    CONSTRAINT chk_aplicacion_valor  CHECK (valor > 0)
) ENGINE = InnoDB;

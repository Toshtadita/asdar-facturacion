-- =====================================================
-- ASDAR Facturación - Bloque 8: Cartera social (acuerdos, cartas, suspensiones)
-- =====================================================

-- Acuerdos de pago: quien tiene uno vigente no recibe carta de cobro
CREATE TABLE acuerdo_pago (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id      INT UNSIGNED NOT NULL,
    fecha          DATE NOT NULL,
    deuda_acordada DECIMAL(12,2) NOT NULL,
    numero_cuotas  TINYINT UNSIGNED NOT NULL,
    valor_cuota    DECIMAL(12,2) NOT NULL,
    estado         ENUM('vigente','cumplido','incumplido','anulado') NOT NULL DEFAULT 'vigente',
    observacion    VARCHAR(300) NULL,
    creado_por     SMALLINT UNSIGNED NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                   ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_acuerdo_predio  FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_acuerdo_usuario FOREIGN KEY (creado_por) REFERENCES usuario(id),
    CONSTRAINT chk_acuerdo_valores CHECK (deuda_acordada > 0 AND numero_cuotas > 0 AND valor_cuota > 0)
) ENGINE = InnoDB;

-- Cartas de cobro / invitación a acuerdo de pago generadas automáticamente
CREATE TABLE aviso_cobro (
    id                INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id         INT UNSIGNED NOT NULL,
    fecha             DATE NOT NULL,
    facturas_vencidas TINYINT UNSIGNED NOT NULL,
    deuda             DECIMAL(12,2) NOT NULL,
    estado            ENUM('generado','entregado','atendido','anulado') NOT NULL DEFAULT 'generado',
    fecha_entrega     DATE NULL,
    observacion       VARCHAR(300) NULL,
    creado_por        SMALLINT UNSIGNED NULL,
    creado_en         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                      ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_aviso_predio  FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_aviso_usuario FOREIGN KEY (creado_por) REFERENCES usuario(id)
) ENGINE = InnoDB;

-- Suspensiones y reconexiones (desactivadas por defecto con el parámetro suspension_habilitada)
CREATE TABLE novedad_servicio (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id      INT UNSIGNED NOT NULL,
    tipo           ENUM('suspension','reconexion') NOT NULL,
    fecha          DATE NOT NULL,
    deuda          DECIMAL(12,2) NOT NULL,
    valor_pagado   DECIMAL(12,2) NOT NULL DEFAULT 0,
    valor_cobrado  DECIMAL(12,2) NOT NULL DEFAULT 0,
    observacion    VARCHAR(300) NULL,
    autorizado_por SMALLINT UNSIGNED NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_novedad_predio  FOREIGN KEY (predio_id)      REFERENCES predio(id),
    CONSTRAINT fk_novedad_usuario FOREIGN KEY (autorizado_por) REFERENCES usuario(id)
) ENGINE = InnoDB;

-- =====================================================
-- ASDAR Facturación - Bloque 13: financiación del medidor
-- Cuando se instala un medidor, el suscriptor lo paga en cuotas (6 o 12 meses)
-- que salen en cada factura junto con el consumo de agua.
-- =====================================================

ALTER TABLE factura_detalle MODIFY concepto
    ENUM('cargo_fijo','consumo_basico','consumo_complementario','consumo_suntuario',
         'interes_mora','reconexion','cuota_medidor','otro') NOT NULL;

CREATE TABLE financiacion (
    id             INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    predio_id      INT UNSIGNED NOT NULL,
    medidor_id     INT UNSIGNED NULL,
    concepto       ENUM('medidor','otro') NOT NULL DEFAULT 'medidor',
    descripcion    VARCHAR(60) NOT NULL,              -- lo que sale en la factura: "Cuota medidor"
    valor_total    DECIMAL(12,2) NOT NULL,
    numero_cuotas  TINYINT UNSIGNED NOT NULL,
    fecha_inicio   DATE NOT NULL,                     -- la primera cuota sale en la factura emitida desde esta fecha
    estado         ENUM('vigente','terminada','anulada') NOT NULL DEFAULT 'vigente',
    observacion    VARCHAR(200) NULL,
    creado_por     SMALLINT UNSIGNED NULL,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_financiacion_predio  FOREIGN KEY (predio_id)  REFERENCES predio(id),
    CONSTRAINT fk_financiacion_medidor FOREIGN KEY (medidor_id) REFERENCES medidor(id),
    CONSTRAINT fk_financiacion_usuario FOREIGN KEY (creado_por) REFERENCES usuario(id),
    CONSTRAINT chk_financiacion_valor  CHECK (valor_total > 0),
    CONSTRAINT chk_financiacion_cuotas CHECK (numero_cuotas BETWEEN 1 AND 36)
) ENGINE = InnoDB;

-- Una fila por cuota: se marca con la factura en la que salió
CREATE TABLE financiacion_cuota (
    id               INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    financiacion_id  INT UNSIGNED NOT NULL,
    numero           TINYINT UNSIGNED NOT NULL,
    valor            DECIMAL(12,2) NOT NULL,
    factura_id       INT UNSIGNED NULL,
    CONSTRAINT uq_cuota_numero          UNIQUE (financiacion_id, numero),
    CONSTRAINT fk_cuota_financiacion    FOREIGN KEY (financiacion_id) REFERENCES financiacion(id),
    CONSTRAINT fk_cuota_factura         FOREIGN KEY (factura_id) REFERENCES factura(id),
    CONSTRAINT chk_cuota_valor          CHECK (valor > 0)
) ENGINE = InnoDB;

INSERT INTO parametro (clave, valor, descripcion) VALUES
  ('valor_medidor', '0', 'Valor del medidor que se cobra al suscriptor al instalarlo (0 = escribirlo cada vez)'),
  ('cuotas_medidor', '6,12', 'Plazos permitidos para pagar el medidor, en meses, separados por coma');

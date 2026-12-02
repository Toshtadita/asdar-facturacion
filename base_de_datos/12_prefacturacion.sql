-- =====================================================
-- ASDAR Facturación - Bloque 12: pre-facturación
-- Antes de liquidar se simula cómo quedaría cada factura. Las que tienen alerta
-- deben quedar marcadas como revisadas (quién, cuándo y qué se encontró).
-- =====================================================

CREATE TABLE revision_prefactura (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    periodo_id    INT UNSIGNED NOT NULL,
    predio_id     INT UNSIGNED NOT NULL,
    revisado_por  SMALLINT UNSIGNED NOT NULL,
    revisado_en   DATETIME NOT NULL,
    nota          VARCHAR(300) NULL,
    CONSTRAINT uq_revision_predio_periodo UNIQUE (periodo_id, predio_id),
    CONSTRAINT fk_revision_periodo FOREIGN KEY (periodo_id)   REFERENCES periodo(id),
    CONSTRAINT fk_revision_predio  FOREIGN KEY (predio_id)    REFERENCES predio(id),
    CONSTRAINT fk_revision_usuario FOREIGN KEY (revisado_por) REFERENCES usuario(id)
) ENGINE = InnoDB;

INSERT INTO parametro (clave, valor, descripcion) VALUES
  ('factor_factura_alta', '1.5', 'Pre-facturación: alerta si el valor del mes supera este número de veces el promedio de sus facturas'),
  ('diferencia_minima_factura', '10000', 'Pre-facturación: diferencia mínima en pesos para alertar una factura más alta de lo normal');

-- =====================================================
-- ASDAR Facturación - Bloque 19: tercera revisión de código
--  - El acuerdo de pago anota qué pago lo dejó cumplido (si ese pago se anula, el acuerdo vuelve a vigente).
--  - Marca de comprobantes repetidos de antes de la regla de comprobante único (por si el bloque 17
--    se aplicó con una versión anterior). Si ya existe, el actualizador la omite.
-- =====================================================

ALTER TABLE acuerdo_pago ADD COLUMN cumplido_por_pago INT UNSIGNED NULL AFTER estado;
ALTER TABLE acuerdo_pago ADD CONSTRAINT fk_acuerdo_cumplido_pago FOREIGN KEY (cumplido_por_pago) REFERENCES pago(id);

ALTER TABLE pago ADD COLUMN referencia_duplicada BOOLEAN NOT NULL DEFAULT 0;

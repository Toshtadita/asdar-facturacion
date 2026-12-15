-- =====================================================
-- ASDAR Facturación - Bloque 18: segunda revisión de código
--  1. Lo cobrado por promedio se descuenta cuando vuelve a haber lectura real (sin cobrar dos veces).
--  2. La confirmación de la pre-facturación guarda la fecha de emisión con la que se revisó.
--  3. Si se cambia el medidor con el periodo abierto, se conserva el consumo del medidor retirado.
-- =====================================================

ALTER TABLE lectura ADD COLUMN consumo_promedio_descontado INT UNSIGNED NOT NULL DEFAULT 0 AFTER consumo_facturado;
ALTER TABLE lectura ADD COLUMN medidor_retirado_id INT UNSIGNED NULL AFTER medidor_id;
ALTER TABLE lectura ADD COLUMN lectura_retiro INT UNSIGNED NULL AFTER medidor_retirado_id;
ALTER TABLE lectura ADD COLUMN consumo_retirado INT UNSIGNED NOT NULL DEFAULT 0 AFTER lectura_retiro;
ALTER TABLE lectura ADD CONSTRAINT fk_lectura_medidor_retirado FOREIGN KEY (medidor_retirado_id) REFERENCES medidor(id);

ALTER TABLE medidor
    ADD COLUMN lectura_retiro INT UNSIGNED NULL AFTER fecha_retiro;

ALTER TABLE prefactura_confirmacion
    ADD COLUMN fecha_emision DATE NULL AFTER confirmado_en;

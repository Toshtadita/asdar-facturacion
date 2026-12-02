-- =====================================================
-- ASDAR Facturación - Bloque 15: corrección de lecturas desde el celular
-- El lector puede editar SU lectura (antes de que la oficina la apruebe) indicando el motivo.
-- Nunca se crea una segunda lectura: se corrige la misma y queda la constancia.
-- =====================================================

ALTER TABLE lectura
    ADD COLUMN correcciones      TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER alerta,
    ADD COLUMN motivo_correccion VARCHAR(200) NULL AFTER correcciones,
    ADD COLUMN valor_original    INT UNSIGNED NULL AFTER motivo_correccion;

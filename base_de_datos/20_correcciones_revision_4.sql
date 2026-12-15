-- =====================================================
-- ASDAR Facturación - Bloque 20: cuarta revisión de código
--  - La confirmación de la pre-facturación guarda cuánto se iba a cobrar a cada predio (mes + deuda
--    anterior - saldo a favor). Si antes de liquidar entra un pago o abono, el total cambia: la pantalla
--    de liquidar lo muestra predio por predio y pide confirmarlo antes de emitir.
-- =====================================================

ALTER TABLE prefactura_confirmacion ADD COLUMN valor_a_cobrar DECIMAL(14,2) NULL AFTER valor_total;
ALTER TABLE prefactura_confirmacion ADD COLUMN totales MEDIUMTEXT NULL AFTER huella;

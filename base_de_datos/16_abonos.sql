-- =====================================================
-- ASDAR Facturación - Bloque 16: abonos
-- Cada pago guarda cuánto se debía antes y cuánto quedó debiendo.
-- Así se sabe si fue un ABONO (quedó debiendo) o un PAGO TOTAL (quedó a paz y salvo).
-- =====================================================

ALTER TABLE pago
    ADD COLUMN deuda_antes   DECIMAL(12,2) NULL AFTER valor,
    ADD COLUMN deuda_despues DECIMAL(12,2) NULL AFTER deuda_antes;

-- Pagos que ya existían: se reconstruye la deuda de ese momento con las facturas y pagos anteriores
UPDATE pago p
JOIN (
    SELECT x.id,
           (SELECT COALESCE(SUM(f.total_periodo), 0) FROM factura f
             WHERE f.predio_id = x.predio_id AND f.estado = 'emitida' AND f.fecha_emision <= x.fecha)
         - (SELECT COALESCE(SUM(pa.valor), 0) FROM pago_aplicacion pa
             JOIN pago p2 ON p2.id = pa.pago_id JOIN factura f2 ON f2.id = pa.factura_id
             WHERE p2.predio_id = x.predio_id AND p2.estado = 'aplicado' AND p2.id <= x.id
               AND f2.estado = 'emitida' AND f2.fecha_emision <= x.fecha) AS despues,
           (SELECT COALESCE(SUM(pa.valor), 0) FROM pago_aplicacion pa
             JOIN factura f3 ON f3.id = pa.factura_id
             WHERE pa.pago_id = x.id AND f3.fecha_emision <= x.fecha) AS aplicado
    FROM pago x
    GROUP BY x.id, x.predio_id, x.fecha
) c ON c.id = p.id
SET p.deuda_despues = GREATEST(c.despues, 0),
    p.deuda_antes   = GREATEST(c.despues, 0) + c.aplicado;

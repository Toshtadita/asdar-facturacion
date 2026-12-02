-- =====================================================
-- ASDAR Facturación - Bloque 9: Vistas de saldos
-- Una VISTA es una consulta guardada con nombre: se usa como si fuera una tabla.
-- =====================================================

-- Saldo de cada factura emitida = lo cobrado en el periodo - lo pagado (pagos no anulados)
CREATE VIEW v_factura_saldo AS
SELECT f.id, f.numero, f.predio_id, f.periodo_id, f.fecha_emision, f.fecha_vencimiento,
       f.total_periodo,
       COALESCE(SUM(CASE WHEN p.estado = 'aplicado' THEN pa.valor END), 0) AS pagado,
       f.total_periodo - COALESCE(SUM(CASE WHEN p.estado = 'aplicado' THEN pa.valor END), 0) AS saldo
FROM factura f
LEFT JOIN pago_aplicacion pa ON pa.factura_id = f.id
LEFT JOIN pago p             ON p.id = pa.pago_id
WHERE f.estado = 'emitida'
GROUP BY f.id, f.numero, f.predio_id, f.periodo_id, f.fecha_emision, f.fecha_vencimiento, f.total_periodo;

-- Deuda de cada predio y cuántas facturas tiene vencidas hoy
CREATE VIEW v_cartera_predio AS
SELECT predio_id,
       SUM(saldo) AS deuda,
       SUM(CASE WHEN fecha_vencimiento < CURDATE() THEN 1 ELSE 0 END) AS facturas_vencidas,
       MIN(fecha_vencimiento) AS vencimiento_mas_antiguo
FROM v_factura_saldo
WHERE saldo > 0
GROUP BY predio_id;

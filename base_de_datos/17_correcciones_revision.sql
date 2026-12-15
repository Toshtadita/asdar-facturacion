-- =====================================================
-- ASDAR Facturación - Bloque 17: correcciones de la revisión de código
--  1. La factura guarda el saldo a favor (anticipo) que se le aplicó al emitirla: el total impreso es el neto.
--  4. Un comprobante bancario activo solo se puede registrar una vez (lo garantiza la base de datos).
--  5. Fecha en que se anuló cada factura y cada recibo, fecha de cada aplicación de pago y cierre
--     contable de cada mes: un mes cerrado siempre da las mismas cifras y lo que cambie después
--     aparece como ajuste en el mes siguiente.
-- =====================================================

ALTER TABLE factura ADD COLUMN anticipo_aplicado DECIMAL(12,2) NOT NULL DEFAULT 0 AFTER saldo_anterior;
ALTER TABLE factura ADD COLUMN anulada_en DATETIME NULL AFTER motivo_anulacion;

ALTER TABLE pago
    ADD COLUMN anulado_en DATETIME NULL AFTER motivo_anulacion;

ALTER TABLE pago_aplicacion
    ADD COLUMN creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;

-- Las aplicaciones que ya existían: se fechan cuando existieron el pago y la factura
UPDATE pago_aplicacion pa
JOIN pago p ON p.id = pa.pago_id
JOIN factura f ON f.id = pa.factura_id
SET pa.creado_en = GREATEST(p.creado_en, f.creado_en);

-- Fechas de anulación de lo ya anulado (se toman de la auditoría; si no aparece, la fecha de creación)
UPDATE pago p
SET p.anulado_en = COALESCE(
    (SELECT MIN(a.creado_en) FROM auditoria a
      WHERE a.accion = 'anular_pago' AND a.detalle LIKE CONCAT('Recibo ', p.numero_recibo, ':%')),
    p.creado_en)
WHERE p.estado = 'anulado';

UPDATE factura f
SET f.anulada_en = COALESCE(
    (SELECT MIN(a.creado_en) FROM auditoria a
      WHERE a.accion IN ('anular_factura', 'refacturar') AND a.detalle LIKE CONCAT('%', f.numero, '%')),
    f.creado_en)
WHERE f.estado = 'anulada';

-- Anticipos que se aplicaron a facturas ya emitidas (pagos hechos antes de crear la factura)
UPDATE factura f
JOIN (
    SELECT pa.factura_id, SUM(pa.valor) AS anticipo
    FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id JOIN factura f2 ON f2.id = pa.factura_id
    WHERE p.estado = 'aplicado' AND p.creado_en < f2.creado_en
    GROUP BY pa.factura_id
) x ON x.factura_id = f.id
SET f.anticipo_aplicado = x.anticipo,
    f.total_a_pagar = GREATEST(f.total_periodo + f.saldo_anterior - x.anticipo, 0);

-- Un comprobante de banco o transferencia activo, una sola vez.
-- Si ya había recibos con el mismo comprobante (de antes de esta regla), NO se frena la actualización:
-- se marcan para que la oficina los revise (Caja muestra la lista) y la regla aplica desde ahora.
ALTER TABLE pago ADD COLUMN referencia_duplicada BOOLEAN NOT NULL DEFAULT 0;

UPDATE pago p
JOIN (
    SELECT x.id FROM pago x
    JOIN (SELECT medio, referencia, MIN(id) AS primero FROM pago
          WHERE estado = 'aplicado' AND medio IN ('banco', 'transferencia') AND referencia IS NOT NULL
          GROUP BY medio, referencia HAVING COUNT(*) > 1) d
      ON d.medio = x.medio AND d.referencia = x.referencia AND x.id <> d.primero
    WHERE x.estado = 'aplicado'
    GROUP BY x.id
) r ON r.id = p.id
SET p.referencia_duplicada = 1;

ALTER TABLE pago
    ADD COLUMN referencia_activa VARCHAR(70)
        AS (IF(estado = 'aplicado' AND medio IN ('banco', 'transferencia') AND referencia IS NOT NULL
               AND referencia_duplicada = 0, CONCAT(medio, ':', referencia), NULL)) STORED;

ALTER TABLE pago ADD CONSTRAINT uq_pago_referencia_activa UNIQUE (referencia_activa);

-- Cierre contable de cada mes (lo hace el administrador cuando entrega el informe a la contadora)
CREATE TABLE cierre_contable (
    mes          CHAR(7) PRIMARY KEY,                -- 'AAAA-MM'
    cerrado_en   DATETIME NOT NULL,
    cerrado_por  SMALLINT UNSIGNED NOT NULL,
    CONSTRAINT fk_cierre_usuario FOREIGN KEY (cerrado_por) REFERENCES usuario(id)
) ENGINE = InnoDB;

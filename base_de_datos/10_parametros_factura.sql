-- =====================================================
-- ASDAR Facturación - Bloque 10: textos de la factura
-- (archivo nuevo porque 05 ya pudo haberse ejecutado: así se hacen las migraciones)
-- =====================================================

INSERT INTO parametro (clave, valor, descripcion) VALUES
  ('puntos_de_pago', 'Oficina de ASDAR (fines de semana).', 'Dónde se puede pagar. Si hay convenio con bancos o Nequi, deben quedar aquí (Circular SSPD 008 de 2005)'),
  ('mensaje_deuda', 'Usted tiene {facturas} facturas sin pagar. Acérquese a la oficina: podemos acordar un plan de pagos.', 'Mensaje para quien tiene 3 o más facturas sin pagar');

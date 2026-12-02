-- =====================================================
-- ASDAR Facturación - Bloque 11: pago por transferencia / QR de la cuenta de la asociación
-- =====================================================

INSERT INTO parametro (clave, valor, descripcion) VALUES
  ('pago_banco',         '', 'Banco de la cuenta de ASDAR (ej. Bancolombia). Vacío = no se muestra el recuadro de pago por transferencia'),
  ('pago_tipo_cuenta',   'Ahorros', 'Tipo de cuenta: Ahorros o Corriente'),
  ('pago_numero_cuenta', '', 'Número de la cuenta de la asociación'),
  ('pago_titular',       'ASDAR NIT 900177181-1', 'Titular de la cuenta (debe ser la asociación)'),
  ('pago_llave_breb',    '', 'Llave Bre-B de la asociación (opcional): sirve para pagar desde cualquier banco o Nequi'),
  ('pago_whatsapp',      '', 'WhatsApp para enviar el comprobante (vacío = teléfono de la empresa)');

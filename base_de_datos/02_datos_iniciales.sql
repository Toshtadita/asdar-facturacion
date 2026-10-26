-- =====================================================
-- ASDAR Facturación - Datos iniciales (tarifas reales sep-2026)
-- =====================================================

INSERT INTO clase_uso (id, codigo, tipo_uso, estrato, descripcion) VALUES
  (1, '1', 'residencial', 1,    'Residencial estrato 1'),
  (8, '8', 'provisional', NULL, 'Provisional - obra en construcción'),
  (9, '9', 'industrial',  NULL, 'Industrial');

INSERT INTO ciclo (nombre, dia_lectura) VALUES ('Ciclo 1', 28);

INSERT INTO ruta (ciclo_id, nombre, descripcion) VALUES
  (1, 'Ruta 1', 'Ruta única (se dividirá cuando se definan sectores)');

INSERT INTO tarifa (clase_uso_id, vigente_desde, cargo_fijo,
    limite_basico_m3, limite_complementario_m3,
    valor_m3_basico, valor_m3_complementario, valor_m3_suntuario)
VALUES
  (1, '2026-01-01',   7000.00, 20, 40, 1600.00, 1600.00, 1700.00),
  (8, '2026-01-01', 120000.00, 20, 40, 4000.00, 4000.00, 4000.00),
  (9, '2026-01-01',  90000.00, 20, 40, 4500.00, 4500.00, 4500.00);
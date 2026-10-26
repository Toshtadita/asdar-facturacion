-- =====================================================
-- DATOS DE DEMO - Personas y documentos INVENTADOS
-- ⚠️ NO ejecutar en la base real de la oficina
-- =====================================================

INSERT INTO suscriptor (tipo_documento, numero_documento, nombre, telefono) VALUES
  ('CC',  '1000000001', 'Ana María Restrepo Gómez',   '3000000001'),
  ('CC',  '1000000002', 'Jorge Iván Osorio Ríos',     '3000000002'),
  ('CC',  '1000000003', 'Luz Dary Peña Cardona',      NULL),
  ('CC',  '1000000004', 'Hernán Darío Muñoz Arango',  '3000000004'),
  ('NIT', '900000001',  'Construcciones Demo S.A.S.', '6040000001'),
  ('NIT', '900000002',  'Alimentos Demo S.A.S.',      '6040000002');

-- Predios: suscriptor_id, clase de uso, ruta (1 Mansión, 2 Retén, 3 Villada) y orden en la ruta
INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta) VALUES
  ('0001', 1, 1, 1, 1, 'Calle 1 # 1-01',     '2015-03-01'),
  ('0002', 2, 1, 1, 2, 'Calle 1 # 1-15',     '2016-07-01'),
  ('0003', 3, 1, 2, 1, 'Carrera 2 # 3-20',   '2018-01-01'),
  ('0004', 4, 1, 3, 1, 'Carrera 5 # 8-10',   '2020-05-01'),
  ('0005', 4, 1, 3, 2, 'Carrera 5 # 8-12',   '2022-09-01'),
  ('0006', 5, 8, 2, 2, 'Lote Obra Demo',     '2026-02-01'),
  ('0007', 6, 9, 3, 3, 'Bodega Demo km 1',   '2019-11-01');

-- Un medidor activo por predio
INSERT INTO medidor (predio_id, numero_serie, marca, lectura_inicial, fecha_instalacion) VALUES
  (1, 'DEMO-0001', 'Marca A', 0, '2015-03-01'),
  (2, 'DEMO-0002', 'Marca A', 0, '2016-07-01'),
  (3, 'DEMO-0003', 'Marca B', 0, '2018-01-01'),
  (4, 'DEMO-0004', 'Marca B', 0, '2020-05-01'),
  (5, 'DEMO-0005', 'Marca A', 0, '2022-09-01'),
  (6, 'DEMO-0006', 'Marca C', 0, '2026-02-01'),
  (7, 'DEMO-0007', 'Marca C', 0, '2019-11-01');
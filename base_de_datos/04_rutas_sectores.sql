-- =====================================================
-- ASDAR Facturación - Rutas reales por sector
-- =====================================================

-- La "Ruta 1" provisional pasa a ser el sector Mansión
UPDATE ruta
SET nombre = 'Mansión', descripcion = 'Sector Mansión'
WHERE id = 1;

INSERT INTO ruta (ciclo_id, nombre, descripcion) VALUES
  (1, 'Retén',   'Sector Retén'),
  (1, 'Villada', 'Sector Villada');
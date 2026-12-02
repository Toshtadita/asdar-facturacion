-- =====================================================
-- ASDAR Facturación - Bloque 5: Usuarios, lectores, parámetros y auditoría
-- =====================================================

-- Personas que usan el sistema (oficina y lectores)
CREATE TABLE usuario (
    id             SMALLINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nombre         VARCHAR(100) NOT NULL,
    usuario        VARCHAR(30)  NOT NULL,
    clave_hash     VARCHAR(255) NOT NULL,
    rol            ENUM('admin','facturacion','lector') NOT NULL,
    activo         BOOLEAN NOT NULL DEFAULT TRUE,
    creado_en      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                   ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_usuario_usuario UNIQUE (usuario)
) ENGINE = InnoDB;

-- Qué lector lee qué ruta (muchos a muchos: Marisa y Alberto leen Mansión y Retén)
CREATE TABLE ruta_lector (
    ruta_id    SMALLINT UNSIGNED NOT NULL,
    usuario_id SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (ruta_id, usuario_id),
    CONSTRAINT fk_ruta_lector_ruta    FOREIGN KEY (ruta_id)    REFERENCES ruta(id),
    CONSTRAINT fk_ruta_lector_usuario FOREIGN KEY (usuario_id) REFERENCES usuario(id)
) ENGINE = InnoDB;

-- Parámetros del negocio que la oficina puede cambiar sin tocar el código
CREATE TABLE parametro (
    clave          VARCHAR(50)  PRIMARY KEY,
    valor          VARCHAR(1000) NOT NULL,
    descripcion    VARCHAR(200) NOT NULL,
    actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                   ON UPDATE CURRENT_TIMESTAMP
) ENGINE = InnoDB;

INSERT INTO parametro (clave, valor, descripcion) VALUES
  ('empresa_nombre',    'ASOCIACIÓN DE SUSCRIPTORES DE ACUEDUCTO LA RÁPIDA', 'Nombre que sale en facturas y cartas'),
  ('empresa_sigla',     'ASDAR', 'Sigla'),
  ('empresa_nit',       '900177181-1', 'NIT'),
  ('empresa_direccion', 'CR 50 146S 390, Caldas - Antioquia', 'Dirección de la oficina'),
  ('empresa_telefono',  '3104300821', 'Teléfono de contacto'),
  ('empresa_correo',    'asdarcaldas2007@yahoo.com', 'Correo de contacto'),
  ('resolucion_facturacion', 'Autorización de numeración de facturación No. 0 del 2019/06/01, rango 1 - 99999999, vigencia hasta 01/07/2030', 'Texto legal de numeración'),
  ('siguiente_numero_factura', '42636', 'Número que tendrá la próxima factura'),
  ('siguiente_numero_recibo',  '14771', 'Número que tendrá el próximo recibo de caja'),
  ('dia_vencimiento',  '15', 'Día del mes siguiente en que vence la factura (pago sin recargo)'),
  ('dias_recargo',     '15', 'Días después del vencimiento para la fecha de pago con recargo'),
  ('tasa_mora_mensual', '0', 'Interés de mora mensual en %. 0 = no se cobra (ASDAR nunca lo ha cobrado)'),
  ('meses_para_aviso',  '3', 'Facturas vencidas a partir de las cuales se genera la carta de cobro'),
  ('suspension_habilitada', '0', '1 = permite registrar suspensiones. 0 = desactivado por la situación social del barrio'),
  ('valor_reconexion',  '100000', 'Valor de la reconexión, si algún día se cobra'),
  ('porcentaje_minimo_reconexion', '50', '% de la deuda que debe pagarse para reconectar'),
  ('factor_consumo_alto', '2', 'Alerta si el consumo supera este número de veces el promedio'),
  ('consumo_minimo_alerta', '10', 'No alerta por consumo alto si el consumo es menor a estos m³'),
  ('mensaje_factura', 'Conserve esta factura como soporte de pago. Para consultas comuníquese con ASDAR a través de los datos del encabezado.', 'Mensaje al usuario en la factura'),
  ('ciudad', 'Caldas, Antioquia', 'Ciudad que encabeza las cartas'),
  ('carta_cuerpo', 'Reciba un cordial saludo. Según nuestros registros, a la fecha su predio presenta {facturas} facturas pendientes de pago por un valor total de {deuda}. Sabemos que pueden presentarse dificultades, por eso lo invitamos a acercarse a la oficina de la Asociación dentro de los próximos 15 días para ponerse al día o acordar un plan de pagos que se ajuste a sus posibilidades. Si ya realizó el pago, por favor ignore esta comunicación.', 'Texto de la carta de cobro. {facturas} y {deuda} se reemplazan solos'),
  ('carta_firma', 'Administración ASDAR', 'Firma de la carta de cobro');

-- Registro de quién hizo qué (útil ante la Superservicios)
CREATE TABLE auditoria (
    id         BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    usuario_id SMALLINT UNSIGNED NULL,
    accion     VARCHAR(50)  NOT NULL,
    detalle    VARCHAR(500) NOT NULL,
    creado_en  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_auditoria_usuario FOREIGN KEY (usuario_id) REFERENCES usuario(id),
    INDEX ix_auditoria_fecha (creado_en)
) ENGINE = InnoDB;

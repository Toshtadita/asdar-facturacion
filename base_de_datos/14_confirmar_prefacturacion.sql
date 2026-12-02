-- =====================================================
-- ASDAR Facturación - Bloque 14: confirmación de la pre-facturación
-- No se liquida un periodo hasta que alguien confirme su pre-facturación.
-- La "huella" resume consumos y valores: si algo cambia después, hay que confirmar otra vez.
-- =====================================================

CREATE TABLE prefactura_confirmacion (
    periodo_id      INT UNSIGNED PRIMARY KEY,
    confirmado_por  SMALLINT UNSIGNED NOT NULL,
    confirmado_en   DATETIME NOT NULL,
    facturas        INT UNSIGNED NOT NULL,
    valor_total     DECIMAL(14,2) NOT NULL,
    huella          CHAR(64) NOT NULL,
    CONSTRAINT fk_confirmacion_periodo FOREIGN KEY (periodo_id)     REFERENCES periodo(id),
    CONSTRAINT fk_confirmacion_usuario FOREIGN KEY (confirmado_por) REFERENCES usuario(id)
) ENGINE = InnoDB;

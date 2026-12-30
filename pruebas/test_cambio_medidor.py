"""Cambio de medidor entre un mes liquidado y el siguiente: no se pierde ni se cobra dos veces ningún m³."""
from datetime import date

from pruebas.utilidades import entrar


def test_cambio_de_medidor_entre_dos_meses(app, monkeypatch):
    from flask import session
    from app import db
    from app.pdf import factura as pdf
    from app.servicios.facturacion import factura_completa, liquidar_periodo
    from app.servicios.general import parametros
    from app.servicios.lecturas import abrir_periodo, aprobar_lectura, registrar_lectura
    with app.app_context():
        ciclo = db.ejecutar("INSERT INTO ciclo (nombre, dia_lectura) VALUES ('Ciclo cambio', 20)")
        ruta = db.ejecutar("INSERT INTO ruta (ciclo_id, nombre) VALUES (%s, 'Ruta cambio')", (ciclo,))
        clase = db.valor("SELECT clase_uso_id FROM predio ORDER BY id LIMIT 1")
        sus = db.ejecutar("INSERT INTO suscriptor (tipo_documento, numero_documento, nombre) VALUES ('CC', '99000333', 'Cambia Medidor')")
        predio = db.ejecutar("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta)
                                VALUES ('C001', %s, %s, %s, 1, 'Calle cambio', '2030-01-01')""", (sus, clase, ruta))
        db.ejecutar("""INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                       VALUES (%s, 'CAM-1', 1090, '2030-01-01')""", (predio,))
        db.con().commit()

    def mes(periodo, lectura, novedad="ninguna"):
        """Abre, lee, aprueba y liquida un mes. Devuelve (lectura al abrir, factura)."""
        with app.test_request_context():
            session["usuario_id"] = db.valor("SELECT id FROM usuario WHERE usuario = 'admin'")
            pe, _ = abrir_periodo(ciclo, periodo, date.fromisoformat(f"{periodo}-20"))
            l = db.uno("SELECT * FROM lectura WHERE periodo_id = %s AND predio_id = %s", (pe, predio))
            registrar_lectura(l["id"], lectura, novedad=novedad)
            aprobar_lectura(l["id"])
            db.con().commit()
            liquidar_periodo(pe)
            f = factura_completa(db.valor("SELECT id FROM factura WHERE periodo_id = %s", (pe,)))
            textos = []
            original = pdf.canvas.Canvas.drawCentredString
            monkeypatch.setattr(pdf.canvas.Canvas, "drawCentredString",
                                lambda c, x, y, t, *a, **k: (textos.append(t), original(c, x, y, t, *a, **k))[1])
            assert pdf.pdf_facturas([f], parametros())
            monkeypatch.undo()
            return l, f, textos

    assert mes("2032-01", 1100)[1]["consumo_m3"] == 10
    assert mes("2032-02", None, "predio_cerrado")[1]["consumo_m3"] == 10  # por promedio

    c = app.test_client()
    datos = {"csrf_token": entrar(c), "numero_serie": "CAM-2", "lectura_inicial": "0", "fecha": "2032-03-05"}
    url = f"/suscriptores/predio/{predio}/medidor"
    assert "menor que la lectura anterior" in c.post(url, data={**datos, "lectura_retiro": "1099"},
                                                     follow_redirects=True).get_data(as_text=True)
    assert "El próximo mes se cobrarán 23 m³ del medidor viejo" in c.post(
        url, data={**datos, "lectura_retiro": "1123"}, follow_redirects=True).get_data(as_text=True)

    # 23 del viejo + 7 del nuevo, menos los 10 que ya se cobraron por promedio
    l, f, textos = mes("2032-03", 7)
    assert (l["consumo_retirado"], l["lectura_retiro"], l["lectura_anterior"]) == (23, 1123, 0)
    assert f["consumo_m3"] == 20
    assert {"MEDIDOR ANTERIOR", "1.100 a 1.123", "MEDIDOR NUEVO", "0 a 7",
            "23 + 7 − 10 ya cobrados por promedio"} <= set(textos)

    # El mes siguiente sigue solo con el medidor nuevo
    l, f, textos = mes("2032-04", 19)
    assert (l["consumo_retirado"], l["medidor_retirado_id"], l["lectura_anterior"], f["consumo_m3"]) == (0, None, 7, 12)
    assert "LECTURA ANTERIOR" in textos and "MEDIDOR ANTERIOR" not in textos

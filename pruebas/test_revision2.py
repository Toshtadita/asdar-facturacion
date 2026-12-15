"""Casos de la segunda revisión de código, en un ciclo aparte para no tocar los datos de las otras pruebas."""
from datetime import date

from pruebas.utilidades import entrar


def _escenario(app):
    """Un ciclo de prueba con un predio y su medidor (lectura inicial 100)."""
    from app import db
    with app.app_context():
        ciclo = db.ejecutar("INSERT INTO ciclo (nombre, dia_lectura) VALUES ('Ciclo revisión', 20)")
        ruta = db.ejecutar("INSERT INTO ruta (ciclo_id, nombre) VALUES (%s, 'Ruta revisión')", (ciclo,))
        clase = db.valor("SELECT clase_uso_id FROM predio ORDER BY id LIMIT 1")
        sus = db.ejecutar("""INSERT INTO suscriptor (tipo_documento, numero_documento, nombre)
                             VALUES ('CC', '99000111', 'Prueba Revisión')""")
        predio = db.ejecutar("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion,
                                                    fecha_alta) VALUES ('R001', %s, %s, %s, 1, 'Calle prueba', '2030-01-01')""",
                             (sus, clase, ruta))
        db.ejecutar("""INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                       VALUES (%s, 'REV-1', 100, '2030-01-01')""", (predio,))
        db.con().commit()
        return ciclo, ruta, clase, predio


def _lectura(db, periodo_id, predio):
    return db.uno("SELECT * FROM lectura WHERE periodo_id = %s AND predio_id = %s", (periodo_id, predio))


def test_segunda_revision(app):
    from flask import session
    from app import db
    from app.servicios import prefacturacion as pre
    from app.servicios.facturacion import liquidar_periodo, vista_previa
    from app.servicios.lecturas import abrir_periodo, aprobar_lectura, registrar_lectura
    ciclo, ruta, clase, predio = _escenario(app)
    c = app.test_client()
    token = entrar(c)

    with app.test_request_context():
        session["usuario_id"] = db.valor("SELECT id FROM usuario WHERE usuario = 'admin'")
        # Enero: lectura real 110 (consumo 10)
        ene, _ = abrir_periodo(ciclo, "2031-01", date(2031, 1, 20))
        l = _lectura(db, ene, predio)
        registrar_lectura(l["id"], 110)
        aprobar_lectura(l["id"])
        db.con().commit()
        liquidar_periodo(ene)
        # Febrero: sin acceso -> se cobra por promedio (10 m³)
        feb, _ = abrir_periodo(ciclo, "2031-02", date(2031, 2, 20))
        l = _lectura(db, feb, predio)
        assert l["lectura_anterior"] == 110
        registrar_lectura(l["id"], None, novedad="predio_cerrado")
        aprobar_lectura(l["id"])
        db.con().commit()
        liquidar_periodo(feb)
        assert _lectura(db, feb, predio)["consumo_facturado"] == 10
        # 1. Marzo: marca 130 -> 20 m³ reales desde enero, pero 10 ya se cobraron por promedio: se cobran 10
        mar, _ = abrir_periodo(ciclo, "2031-03", date(2031, 3, 20))
        l = _lectura(db, mar, predio)
        assert l["lectura_anterior"] == 110
        registrar_lectura(l["id"], 130)
        aprobar_lectura(l["id"])
        db.con().commit()
        l = _lectura(db, mar, predio)
        assert (l["consumo"], l["consumo_facturado"], l["consumo_promedio_descontado"]) == (20, 10, 10)
        liquidar_periodo(mar)
        fac_mar = db.uno("SELECT * FROM factura WHERE periodo_id = %s AND estado = 'emitida'", (mar,))
        assert fac_mar["consumo_m3"] == 10

        # 4. Abril abierto (arranca en 130); se corrige la lectura final de marzo a 125
        abr, _ = abrir_periodo(ciclo, "2031-04", date(2031, 4, 20))
        assert _lectura(db, abr, predio)["lectura_anterior"] == 130
        db.con().commit()
    r = c.post(f"/facturacion/{fac_mar['id']}/corregir", data={"csrf_token": token, "consumo": "5",
                                                               "lectura_actual": "125", "motivo": "Lectura mal escrita"},
               follow_redirects=True)
    assert "ahora arranca en 125" in r.get_data(as_text=True)
    with app.app_context():
        assert _lectura(db, abr, predio)["lectura_anterior"] == 125

    # 3. Abril: el lector registra 140 y luego se cambia el medidor: se conserva lo que marcó el viejo (15 m³)
    with app.test_request_context():
        session["usuario_id"] = db.valor("SELECT id FROM usuario WHERE usuario = 'admin'")
        registrar_lectura(_lectura(db, abr, predio)["id"], 140)
        db.con().commit()
    r = c.post(f"/suscriptores/predio/{predio}/medidor",
               data={"csrf_token": token, "numero_serie": "REV-2", "lectura_inicial": "0", "fecha": "2031-04-10"},
               follow_redirects=True)
    assert "15 m³ del medidor viejo" in r.get_data(as_text=True)
    with app.app_context():
        l = _lectura(db, abr, predio)
        assert (l["estado"], l["lectura_retiro"], l["consumo_retirado"], l["lectura_anterior"]) == ("pendiente", 140, 15, 0)
        assert db.valor("SELECT lectura_retiro FROM medidor WHERE numero_serie = 'REV-1'") == 140

    # 5. Un predio nuevo con el periodo abierto entra a la liquidación (no queda sin factura)
    with app.app_context():
        sus = db.ejecutar("""INSERT INTO suscriptor (tipo_documento, numero_documento, nombre)
                             VALUES ('CC', '99000222', 'Predio Nuevo')""")
        nuevo = db.ejecutar("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion,
                                                   fecha_alta) VALUES ('R002', %s, %s, %s, 2, 'Calle nueva', '2031-04-05')""",
                            (sus, clase, ruta))
        db.ejecutar("""INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                       VALUES (%s, 'REV-3', 0, '2031-04-05')""", (nuevo,))
        db.con().commit()
    with app.test_request_context():
        session["usuario_id"] = db.valor("SELECT id FROM usuario WHERE usuario = 'admin'")
        _, problemas = vista_previa(abr)
        assert any("R002" in p for p in problemas)
        assert _lectura(db, abr, nuevo) is not None
        # Medidor nuevo del predio R001 marca 5: el mes cobra 15 (viejo) + 5 (nuevo) = 20
        registrar_lectura(_lectura(db, abr, predio)["id"], 5)
        registrar_lectura(_lectura(db, abr, nuevo)["id"], 7)
        aprobar_lectura(_lectura(db, abr, predio)["id"])
        aprobar_lectura(_lectura(db, abr, nuevo)["id"])
        db.con().commit()
        assert _lectura(db, abr, predio)["consumo_facturado"] == 20

        # 2. Se confirma con fecha de emisión 28/04: al liquidar no se puede cambiar
        _, prefacturas, _, _ = pre.simular(abr, emision=date(2031, 4, 28))
        for f in prefacturas:
            if f["nivel"] == pre.ROJA:
                pre.marcar_revisada(abr, f["predio_id"], "Revisado en la prueba")
        pre.confirmar(abr, date(2031, 4, 28))
    r = c.post(f"/facturacion/liquidar/{abr}", data={"csrf_token": token, "fecha_emision": "2031-05-01"})
    assert r.status_code == 302
    with app.app_context():
        fechas = {f["fecha_emision"] for f in db.todos("SELECT fecha_emision FROM factura WHERE periodo_id = %s", (abr,))}
        assert fechas == {date(2031, 4, 28)}
        assert db.valor("SELECT COUNT(*) FROM factura WHERE periodo_id = %s AND estado = 'emitida'", (abr,)) == 2

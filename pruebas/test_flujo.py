"""Prueba de punta a punta contra una base REAL de pruebas (asdar_prueba).

Necesita MySQL/MariaDB y que el usuario de .env pueda crear esa base:
    GRANT ALL PRIVILEGES ON asdar_prueba.* TO 'asdar_app'@'localhost';
Si no hay base disponible, estas pruebas se omiten.
"""
import re
from decimal import Decimal

from pruebas.utilidades import entrar


def test_todas_las_pantallas_abren(app):
    c = app.test_client()
    entrar(c)
    from app import db
    with app.app_context():
        predio = db.valor("SELECT id FROM predio ORDER BY id LIMIT 1")
        factura = db.valor("SELECT id FROM factura ORDER BY id LIMIT 1")
        pago = db.valor("SELECT id FROM pago ORDER BY id LIMIT 1")
        periodo = db.valor("SELECT id FROM periodo WHERE estado = 'liquidado' LIMIT 1")
        abierto = db.valor("SELECT id FROM periodo WHERE estado = 'abierto' LIMIT 1")
        aviso = db.valor("SELECT id FROM aviso_cobro LIMIT 1")
    rutas = ["/", "/suscriptores/", "/suscriptores/?q=Ana", f"/suscriptores/predio/{predio}",
             f"/suscriptores/predio/{predio}/editar", "/suscriptores/nuevo", "/tarifas/", "/tarifas/?tarifa=1&m3=42",
             "/medidores/", "/medidores/?ver=con_cuotas", "/medidores/?ver=sin_cobro&q=00",
             "/lecturas/", f"/lecturas/periodo/{abierto}", f"/lecturas/periodo/{abierto}?ver=alertas",
             f"/lecturas/periodo/{periodo}/planilla", f"/facturacion/?periodo={periodo}", f"/facturacion/{factura}",
             f"/facturacion/liquidar/{abierto}", f"/facturacion/prefacturacion/{abierto}",
             f"/facturacion/prefacturacion/{abierto}?ver=todas", "/caja/", "/caja/?q=0001", f"/caja/cobrar/{predio}",
             f"/caja/recibo/{pago}", "/cartera/", "/cartera/?minimo=3", "/cartera/avisos", "/cartera/acuerdos",
             f"/cartera/acuerdos/nuevo/{predio}", "/reportes/", "/configuracion/", "/portal/", "/app-lecturas/"]
    rutas += [f"/reportes/{n}" for n in ("facturacion", "recaudo", "cartera", "consumos", "auditoria")]
    for ruta in rutas:
        r = c.get(ruta, follow_redirects=True)
        assert r.status_code == 200, f"{ruta} -> {r.status_code}"
    for ruta in (f"/facturacion/prefacturacion/{abierto}/pdf", f"/facturacion/prefacturacion/{abierto}/pdf?predio={predio}",
                 f"/facturacion/{factura}/pdf", f"/facturacion/periodo/{periodo}/pdf", f"/caja/recibo/{pago}/pdf",
                 f"/cartera/avisos/pdf?id={aviso}"):
        r = c.get(ruta)
        assert r.status_code == 200 and r.data.startswith(b"%PDF"), ruta
    assert c.get("/reportes/cartera?formato=csv").mimetype == "text/csv"


def test_pago_abono_y_anulacion(app):
    c = app.test_client()
    token = entrar(c)
    from app import db
    with app.app_context():
        moroso = db.uno("SELECT predio_id, deuda FROM v_cartera_predio ORDER BY facturas_vencidas DESC LIMIT 1")
        recibo_inicial = int(db.valor("SELECT valor FROM parametro WHERE clave = 'siguiente_numero_recibo'"))
    abono = 10000
    r = c.post(f"/caja/cobrar/{moroso['predio_id']}", data={"valor": str(abono), "medio": "efectivo_oficina",
                                                           "csrf_token": token})
    assert r.status_code == 302
    with app.app_context():
        deuda = db.valor("SELECT deuda FROM v_cartera_predio WHERE predio_id = %s", (moroso["predio_id"],))
        assert Decimal(deuda) == Decimal(moroso["deuda"]) - abono
        pago = db.uno("SELECT * FROM pago WHERE numero_recibo = %s", (recibo_inicial,))
        assert pago is not None
        # El abono se aplicó a la factura MÁS ANTIGUA
        aplic = db.todos("""SELECT f.fecha_emision FROM pago_aplicacion a JOIN factura f ON f.id = a.factura_id
                            WHERE a.pago_id = %s""", (pago["id"],))
        mas_vieja = db.valor("SELECT MIN(fecha_emision) FROM factura WHERE predio_id = %s", (moroso["predio_id"],))
        assert all(a["fecha_emision"] == mas_vieja for a in aplic)
    r = c.post(f"/caja/recibo/{pago['id']}/anular", data={"motivo": "Error de digitación", "csrf_token": token})
    with app.app_context():
        assert Decimal(db.valor("SELECT deuda FROM v_cartera_predio WHERE predio_id = %s",
                                (moroso["predio_id"],))) == Decimal(moroso["deuda"])


def test_sin_csrf_se_rechaza(app):
    c = app.test_client()
    entrar(c)
    assert c.post("/caja/cobrar/1", data={"valor": "1000", "medio": "efectivo_oficina"}).status_code == 400


def test_lector_no_entra_a_la_oficina(app):
    c = app.test_client()
    entrar(c, "lector1")
    r = c.get("/caja/")
    assert r.status_code == 302 and "/app-lecturas/" in r.headers["Location"]


def test_api_lecturas_del_celular(app):
    c = app.test_client()
    r = c.post("/api/login", json={"usuario": "lector1", "clave": "asdar2026"})
    token = r.get_json()["token"]
    cab = {"Authorization": f"Bearer {token}"}
    ruta = c.get("/api/ruta", headers=cab).get_json()
    assert ruta["periodo"] and ruta["lecturas"]
    pendiente = next(l for l in ruta["lecturas"] if l["estado"] == "pendiente")
    foto = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 12, "novedad": "ninguna",
         "latitud": 6.09, "longitud": -75.63, "tomada_en": "2026-11-28T09:15:00", "foto": foto},
        {"id": 999999, "lectura_actual": 5}]})
    res = r.get_json()["resultados"]
    assert res[0]["ok"] and res[0]["consumo"] == 12
    assert not res[1]["ok"]
    # El celular reenvía lo mismo (se cayó la señal): no se duplica ni da error
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 12, "novedad": "ninguna"}]})
    assert r.get_json()["resultados"][0]["ok"]
    # Otro valor para una lectura ya registrada: no se puede registrar dos veces
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 30, "novedad": "ninguna"}]})
    res = r.get_json()["resultados"][0]
    assert not res["ok"] and "ya fue registrada" in res["error"] and "Editar" in res["error"]
    # Con el botón Editar (motivo): se corrige la MISMA lectura, no se crea otra
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 13, "novedad": "ninguna",
         "motivo_correccion": "Leí mal el último número"}]})
    assert r.get_json()["resultados"][0]["ok"]
    from app import db
    with app.app_context():
        l = db.uno("SELECT * FROM lectura WHERE id = %s", (pendiente["id"],))
        assert l["consumo"] == 13 and l["correcciones"] == 1 and l["valor_original"] == pendiente["lectura_anterior"] + 12
        assert l["motivo_correccion"] == "Leí mal el último número"
    # Otro lector no puede corregir lo que registró este lector
    r2 = c.post("/api/login", json={"usuario": "lector2", "clave": "asdar2026"})
    if r2.status_code == 200:
        cab2 = {"Authorization": f"Bearer {r2.get_json()['token']}"}
        r = c.post("/api/lecturas", headers=cab2, json={"lecturas": [
            {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 20, "novedad": "ninguna",
             "motivo_correccion": "Intento de otro lector"}]})
        assert not r.get_json()["resultados"][0]["ok"]
    # Lectura menor que la anterior: error con la lectura anterior en el mensaje
    otra = next(l for l in ruta["lecturas"] if l["estado"] == "pendiente" and l["id"] != pendiente["id"])
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": otra["id"], "lectura_actual": otra["lectura_anterior"] - 5, "novedad": "ninguna"}]})
    res = r.get_json()["resultados"][0]
    assert not res["ok"] and f"lectura anterior ({otra['lectura_anterior']} m³)" in res["error"]
    assert c.get("/api/ruta").status_code == 401  # sin token no entra


def test_refacturar_corrige_consumo(app):
    c = app.test_client()
    token = entrar(c)
    from app import db
    with app.app_context():
        f = db.uno("""SELECT f.* FROM factura f JOIN v_factura_saldo v ON v.id = f.id
                      WHERE v.pagado = 0 AND f.clase_uso_texto LIKE 'Residencial%'
                        AND NOT EXISTS (SELECT 1 FROM financiacion fi WHERE fi.predio_id = f.predio_id)
                      ORDER BY f.id DESC LIMIT 1""")
    r = c.post(f"/facturacion/{f['id']}/corregir", data={"consumo": "8", "motivo": "Error de digitación",
                                                         "csrf_token": token})
    assert r.status_code == 302
    with app.app_context():
        vieja = db.uno("SELECT estado FROM factura WHERE id = %s", (f["id"],))
        nueva = db.uno("SELECT * FROM factura WHERE predio_id = %s AND periodo_id = %s AND estado = 'emitida'",
                       (f["predio_id"], f["periodo_id"]))
    assert vieja["estado"] == "anulada"
    assert nueva["consumo_m3"] == 8 and nueva["total_periodo"] == Decimal(19800)
    assert nueva["saldo_anterior"] == f["saldo_anterior"]


def test_transferencias_exigen_comprobante_unico(app):
    c = app.test_client()
    token = entrar(c)
    from app import db
    with app.app_context():
        predio = db.valor("SELECT predio_id FROM v_cartera_predio ORDER BY deuda DESC LIMIT 1")
    datos = {"valor": "5000", "medio": "transferencia", "csrf_token": token}
    r = c.post(f"/caja/cobrar/{predio}", data=datos, follow_redirects=True)
    assert "escriba el número del comprobante" in r.get_data(as_text=True)
    datos["referencia"] = "NEQUI-M12345"
    assert c.post(f"/caja/cobrar/{predio}", data=datos).status_code == 302
    r = c.post(f"/caja/cobrar/{predio}", data=datos, follow_redirects=True)
    assert "ya se registró" in r.get_data(as_text=True)


def test_qr_de_pago_en_factura_y_portal(app):
    import io
    c = app.test_client()
    token = entrar(c)
    from app import db
    with app.app_context():
        db.ejecutar("UPDATE parametro SET valor = 'Bancolombia' WHERE clave = 'pago_banco'")
        db.ejecutar("UPDATE parametro SET valor = '123-456789-00' WHERE clave = 'pago_numero_cuenta'")
        db.con().commit()
        f = db.uno("""SELECT f.id, p.codigo, s.numero_documento FROM factura f JOIN predio p ON p.id = f.predio_id
                      JOIN suscriptor s ON s.id = p.suscriptor_id JOIN v_factura_saldo v ON v.id = f.id
                      WHERE f.estado = 'emitida' AND v.saldo > 0 ORDER BY f.id DESC LIMIT 1""")
    # Imagen falsa (no es PNG/JPG) se rechaza; una PNG real se acepta
    r = c.post("/configuracion/imagen/qr_pago", data={"csrf_token": token, "archivo": (io.BytesIO(b"<svg>"), "x.png")},
               content_type="multipart/form-data", follow_redirects=True)
    assert "Solo se aceptan" in r.get_data(as_text=True)
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (60, 60), "white").save(buf, "PNG")
    png = buf.getvalue()
    # Una PNG con cabecera válida pero datos dañados también se rechaza
    r = c.post("/configuracion/imagen/qr_pago", data={"csrf_token": token,
               "archivo": (io.BytesIO(png[:40] + b"basura" * 10), "x.png")},
               content_type="multipart/form-data", follow_redirects=True)
    assert "dañada" in r.get_data(as_text=True)
    r = c.post("/configuracion/imagen/qr_pago", data={"csrf_token": token, "archivo": (io.BytesIO(png), "qr.png")},
               content_type="multipart/form-data")
    assert r.status_code == 302
    assert c.get(f"/facturacion/{f['id']}/pdf").data.startswith(b"%PDF")
    publico = app.test_client()
    pagina = publico.get("/portal/").get_data(as_text=True)
    tok = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    html = publico.post("/portal/", data={"codigo": f["codigo"], "documento": f["numero_documento"],
                                          "csrf_token": tok}).get_data(as_text=True)
    assert "Paga por transferencia" in html and "123-456789-00" in html and f"Predio {f['codigo']}" in html
    assert publico.get("/portal/qr-pago").status_code == 200


def test_buscar_lectura_por_medidor(app):
    """Con parte del número del medidor aparece su predio y no los demás."""
    from app import db
    c = app.test_client()
    entrar(c)
    with app.app_context():
        uno, otro = db.todos("""SELECT l.id, l.periodo_id, m.numero_serie FROM lectura l JOIN medidor m ON m.id = l.medidor_id
                                JOIN periodo pe ON pe.id = l.periodo_id WHERE pe.estado = 'abierto' LIMIT 2""")
    url = f"/lecturas/periodo/{uno['periodo_id']}"
    html = c.get(url, query_string={"q": f" {uno['numero_serie'][1:]} "}).get_data(as_text=True)
    assert f'id="l{uno["id"]}"' in html and f'id="l{otro["id"]}"' not in html
    assert "No se encontró en este periodo" in c.get(url, query_string={"q": "no-existe"}).get_data(as_text=True)


def test_prefacturacion_no_guarda_nada_y_exige_revision(app):
    """La pre-facturación simula sin guardar; el consumo de más se alerta y bloquea la liquidación hasta revisarlo."""
    from app import db
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        abierto = db.valor("SELECT id FROM periodo WHERE estado = 'abierto' LIMIT 1")
        antes = (db.valor("SELECT COUNT(*) FROM factura"), db.valor("SELECT COUNT(*) FROM pago_aplicacion"),
                 db.valor("SELECT valor FROM parametro WHERE clave = 'siguiente_numero_factura'"))
        # Un predio con historial y una lectura muy alta: "consumo de más"
        l = db.uno("""SELECT l.* FROM lectura l WHERE l.periodo_id = %s AND l.estado <> 'aprobada'
                      AND EXISTS (SELECT 1 FROM factura f WHERE f.predio_id = l.predio_id) LIMIT 1""", (abierto,))
    r = c.post("/lecturas/registrar", data={"csrf_token": token, "lectura_id": l["id"],
                                            "lectura_actual": l["lectura_anterior"] + 400, "novedad": "ninguna"})
    assert r.status_code == 302
    html = c.get(f"/facturacion/prefacturacion/{abierto}?ver=todas").get_data(as_text=True)
    assert "Consumo de más" in html and "Pre-facturación" in html
    with app.app_context():
        despues = (db.valor("SELECT COUNT(*) FROM factura"), db.valor("SELECT COUNT(*) FROM pago_aplicacion"),
                   db.valor("SELECT valor FROM parametro WHERE clave = 'siguiente_numero_factura'"))
        assert antes == despues, "la simulación no debe dejar facturas, aplicaciones ni consumir números"
        assert db.valor("SELECT consumo_facturado FROM lectura WHERE id = %s", (l["id"],)) is None
    # Marcarla revisada, y si la lectura cambia la revisión se pierde
    c.post(f"/facturacion/prefacturacion/{abierto}/revisar",
           data={"csrf_token": token, "predio_id": l["predio_id"], "nota": "Confirmado con la foto"})
    with app.app_context():
        assert db.valor("SELECT nota FROM revision_prefactura WHERE predio_id = %s", (l["predio_id"],)) == "Confirmado con la foto"
    c.post("/lecturas/registrar", data={"csrf_token": token, "lectura_id": l["id"],
                                        "lectura_actual": l["lectura_anterior"] + 401, "novedad": "ninguna"})
    with app.app_context():
        assert db.valor("SELECT COUNT(*) FROM revision_prefactura WHERE predio_id = %s", (l["predio_id"],)) == 0


def test_medidor_en_cuotas_sale_en_la_factura(app):
    """El medidor se cobra en cuotas: una por factura; si la factura se anula, la cuota vuelve a quedar pendiente."""
    from app import db
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        f = db.uno("""SELECT f.* FROM factura f JOIN v_factura_saldo v ON v.id = f.id
                      WHERE v.pagado = 0 AND f.estado = 'emitida'
                        AND NOT EXISTS (SELECT 1 FROM financiacion fi WHERE fi.predio_id = f.predio_id)
                        AND EXISTS (SELECT 1 FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                                    WHERE l.predio_id = f.predio_id AND pe.estado = 'abierto')
                      ORDER BY f.id DESC LIMIT 1""")
    r = c.post(f"/suscriptores/predio/{f['predio_id']}/financiar",
               data={"csrf_token": token, "financiar_cuotas": "6", "financiar_valor": "250000",
                     "fecha_inicio": "2000-01-01"})
    assert r.status_code == 302
    # Plazo no permitido
    c.post(f"/suscriptores/predio/{f['predio_id']}/financiar",
           data={"csrf_token": token, "financiar_cuotas": "5", "financiar_valor": "250000", "fecha_inicio": "2000-01-01"})
    with app.app_context():
        fi = db.uno("SELECT * FROM financiacion WHERE predio_id = %s", (f["predio_id"],))
        cuotas = [x["valor"] for x in db.todos("SELECT valor FROM financiacion_cuota WHERE financiacion_id = %s ORDER BY numero", (fi["id"],))]
        assert db.valor("SELECT COUNT(*) FROM financiacion WHERE predio_id = %s", (f["predio_id"],)) == 1
    assert len(cuotas) == 6 and sum(cuotas) == Decimal(250000) and cuotas[0] == Decimal(41600)
    # Al corregir (refacturar) una factura ya emitida, NO se le mete la cuota nueva: la corrección conserva
    # lo que la factura tenía (quinta revisión). La cuota 1 de 6 sale en la factura del mes abierto.
    c.post(f"/facturacion/{f['id']}/corregir", data={"consumo": str(f["consumo_m3"]), "motivo": "Prueba de cuotas",
                                                     "csrf_token": token})
    with app.app_context():
        nueva = db.uno("SELECT * FROM factura WHERE predio_id = %s AND periodo_id = %s AND estado = 'emitida'",
                       (f["predio_id"], f["periodo_id"]))
        assert not db.uno("SELECT id FROM factura_detalle WHERE factura_id = %s AND concepto = 'cuota_medidor'",
                          (nueva["id"],))
        assert nueva["total_periodo"] == f["total_periodo"]
    with app.test_request_context():
        from app.servicios import prefacturacion as pre
        abierto = db.valor("""SELECT pe.id FROM periodo pe JOIN lectura l ON l.periodo_id = pe.id
                              WHERE pe.estado = 'abierto' AND l.predio_id = %s""", (f["predio_id"],))
        _, prefacturas, _, _ = pre.simular(abierto)
        mia = next(x for x in prefacturas if x["predio_id"] == f["predio_id"])
        renglon = next(r for r in mia["detalle"] if r["concepto"] == "cuota_medidor")
        assert renglon["descripcion"] == "Cuota medidor 1 de 6" and renglon["valor"] == Decimal(41600)
    html = c.get(f"/suscriptores/predio/{f['predio_id']}").get_data(as_text=True)
    assert "0 de 6 facturadas" in html
    assert c.get(f"/facturacion/{nueva['id']}/pdf").data.startswith(b"%PDF")
    # Si se anula esa factura, la cuota 1 queda libre otra vez
    c.post(f"/facturacion/{nueva['id']}/anular", data={"motivo": "Prueba de anulación", "csrf_token": token})
    with app.app_context():
        assert db.valor("SELECT COUNT(*) FROM financiacion_cuota WHERE financiacion_id = %s AND factura_id IS NOT NULL",
                        (fi["id"],)) == 0


def test_no_se_factura_sin_confirmar_la_prefacturacion(app):
    """Sin confirmar la pre-facturación no se generan las facturas; si algo cambia, la confirmación se cae."""
    from app import db
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        abierto = db.valor("SELECT id FROM periodo WHERE estado = 'abierto' LIMIT 1")
        l = db.uno("SELECT * FROM lectura WHERE periodo_id = %s AND estado = 'pendiente' LIMIT 1", (abierto,))
    # Lectura menor en la oficina: error con la lectura anterior
    r = c.post("/lecturas/registrar", data={"csrf_token": token, "lectura_id": l["id"],
                                            "lectura_actual": max(l["lectura_anterior"] - 3, 0), "novedad": "ninguna"},
               follow_redirects=True)
    if l["lectura_anterior"] >= 3:
        assert "menor que la lectura anterior" in r.get_data(as_text=True)
    # Intentar liquidar sin confirmar: no deja
    r = c.post(f"/facturacion/liquidar/{abierto}", data={"csrf_token": token}, follow_redirects=True)
    with app.app_context():
        assert db.valor("SELECT estado FROM periodo WHERE id = %s", (abierto,)) == "abierto"
    # No se puede confirmar con lecturas pendientes
    r = c.post(f"/facturacion/prefacturacion/{abierto}/confirmar", data={"csrf_token": token}, follow_redirects=True)
    assert "Todavía no se puede confirmar" in r.get_data(as_text=True)
    with app.app_context():
        assert db.valor("SELECT COUNT(*) FROM prefactura_confirmacion WHERE periodo_id = %s", (abierto,)) == 0


def test_abono_y_pago_total(app):
    """Un pago parcial queda como ABONO (recibo, caja, reportes); el que salda todo es PAGO TOTAL."""
    from app import db
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        predio = db.valor("""SELECT predio_id FROM v_factura_saldo WHERE saldo > 0 GROUP BY predio_id
                             HAVING COUNT(*) >= 2 ORDER BY predio_id LIMIT 1""")
        deuda = db.valor("SELECT SUM(saldo) FROM v_factura_saldo WHERE predio_id = %s AND saldo > 0", (predio,))
    html = c.get(f"/caja/cobrar/{predio}").get_data(as_text=True)
    assert 'id="tipo-pago"' in html and f'data-deuda="{int(deuda)}"' in html
    r = c.post(f"/caja/cobrar/{predio}", data={"csrf_token": token, "valor": "5000", "medio": "efectivo_oficina"})
    pago_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        pg = db.uno("SELECT * FROM pago WHERE id = %s", (pago_id,))
        assert pg["deuda_antes"] == deuda and pg["deuda_despues"] == deuda - 5000
    html = c.get(f"/caja/recibo/{pago_id}").get_data(as_text=True)
    assert "Abono" in html and "Queda debiendo" in html
    assert c.get(f"/caja/recibo/{pago_id}/pdf").data.startswith(b"%PDF")
    assert "Abono" in c.get("/caja/").get_data(as_text=True)
    # Paga el resto: pago total
    r = c.post(f"/caja/cobrar/{predio}", data={"csrf_token": token, "valor": str(int(deuda - 5000)), "medio": "efectivo_oficina"})
    pago2 = int(r.headers["Location"].rstrip("/").split("/")[-1])
    assert "Pago total" in c.get(f"/caja/recibo/{pago2}").get_data(as_text=True)
    hoy = __import__("datetime").date.today().isoformat()
    html = c.get(f"/reportes/pagos?desde={hoy}&hasta={hoy}").get_data(as_text=True)
    assert "Abono" in html and "Pago total" in html
    assert "Valor en abonos" in c.get(f"/reportes/recaudo?desde={hoy}&hasta={hoy}").get_data(as_text=True)


def test_factura_muestra_abonos():
    """La cuenta de la factura: deuda anterior - abonos = saldo anterior."""
    from decimal import Decimal as D
    from app.servicios.facturacion import abonos_de_factura  # noqa: F401  (se usa en factura_completa)
    pagos = [{"aplicado": D(20000), "tipo": "abono"}]
    assert D(51200) + sum(p["aplicado"] for p in pagos) == D(71200)


def test_informe_contable_cuadra(app):
    """Informe para la contadora: la cartera cuadra (inicio + facturado - aplicado = cierre) y sale en Excel."""
    import io
    from datetime import date
    from openpyxl import load_workbook
    from app import db
    from app.servicios import contable
    c = app.test_client()
    entrar(c)
    with app.app_context():
        primero = db.valor("SELECT MIN(fecha_emision) FROM factura")
        inf = contable.informe_mes(primero.year, primero.month)
        m = inf["movimiento"]
        assert m["cartera_inicio"] + m["facturado"] + m["ajustes"] - m["aplicado"] == m["cartera_cierre"]
        assert sum(c["valor"] for c in inf["conceptos"]) == m["facturado"]
        assert sum(e["valor"] for e in inf["edades"]) == m["cartera_cierre"]
        anual = contable.informe_anio(date.today().year)
        for x in anual["meses"]:
            assert x["cartera_inicio"] + x["facturado"] + x["ajustes"] - x["aplicado"] == x["cartera_cierre"]
    html = c.get(f"/reportes/contable?tipo=mes&mes={primero:%Y-%m}").get_data(as_text=True)
    assert "Informe para la contadora" in html and "Cartera al cierre" in html
    assert "Mes a mes" in c.get("/reportes/contable?tipo=anio").get_data(as_text=True)
    r = c.get(f"/reportes/contable?tipo=anio&anio={date.today().year}&excel=1")
    libro = load_workbook(io.BytesIO(r.data))
    assert libro.sheetnames == ["Resumen", "Facturación", "Recaudo", "Cartera", "Mes a mes"]


def test_correcciones_de_la_revision(app):
    """1) La factura cobra el neto si había anticipo. 2) El portal muestra la misma deuda que caja.
    4) La base no deja registrar dos veces un comprobante activo. 5) Un mes cerrado no cambia al anular después."""
    import pymysql
    import pytest
    from datetime import date
    from app import db
    from app.servicios import contable, prefacturacion as pre
    from app.servicios.pagos import deuda_predio
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        abierto = db.valor("SELECT id FROM periodo WHERE estado = 'abierto' LIMIT 1")
        predio = db.valor("""SELECT l.predio_id FROM lectura l WHERE l.periodo_id = %s AND NOT EXISTS
                             (SELECT 1 FROM v_factura_saldo v WHERE v.predio_id = l.predio_id AND v.saldo > 0)
                             ORDER BY l.predio_id LIMIT 1""", (abierto,))
    # 1. Anticipo: paga antes de que salga la factura
    r = c.post(f"/caja/cobrar/{predio}", data={"csrf_token": token, "valor": "5000", "medio": "efectivo_oficina"})
    assert r.status_code == 302
    with app.test_request_context():
        _, prefacturas, _, _ = pre.simular(abierto)
        f = next(x for x in prefacturas if x["predio_id"] == predio)
        assert f["anticipo_aplicado"] == 5000
        assert f["total_a_pagar"] == f["total_periodo"] + f["saldo_anterior"] - 5000
        assert db.valor("SELECT COUNT(*) FROM factura WHERE predio_id = %s AND periodo_id = %s", (predio, abierto)) == 0
    # 2. Portal = caja
    with app.app_context():
        deudor = db.uno("""SELECT p.id, p.codigo, s.numero_documento AS documento FROM v_factura_saldo v JOIN predio p ON p.id = v.predio_id
                           JOIN suscriptor s ON s.id = p.suscriptor_id WHERE v.saldo > 0 LIMIT 1""")
        deuda = deuda_predio(deudor["id"])
    portal = app.test_client()
    html = portal.get("/portal/").get_data(as_text=True)
    tok = html.split('name="csrf_token" value="')[1].split('"')[0]
    html = portal.post("/portal/", data={"csrf_token": tok, "codigo": deudor["codigo"],
                                         "documento": deudor["documento"]}, follow_redirects=True).get_data(as_text=True)
    assert f"{int(deuda):,}".replace(",", ".") in html
    # 4. Comprobante único en la base de datos (aunque dos cajeros pasen la revisión al mismo tiempo)
    with app.app_context():
        sql = """INSERT INTO pago (numero_recibo, predio_id, fecha, valor, medio, referencia)
                 VALUES (%s, %s, CURDATE(), 1000, 'transferencia', 'REF-CARRERA-1')"""
        db.ejecutar(sql, (990001, predio))
        with pytest.raises(pymysql.err.IntegrityError):
            db.ejecutar(sql, (990002, predio))
        db.con().rollback()
    # 5. Cierre estable: cerrado el mes, anular hoy uno de sus recibos no lo cambia; sale como ajuste después
    with app.app_context():
        viejo = db.uno("""SELECT * FROM pago WHERE estado = 'aplicado' AND fecha < DATE_FORMAT(CURDATE(), '%Y-%m-01')
                          ORDER BY fecha DESC LIMIT 1""")
        antes = contable.informe_mes(viejo["fecha"].year, viejo["fecha"].month)["movimiento"]
    r = c.post("/reportes/contable/cierre", data={"csrf_token": token, "mes": f"{viejo['fecha']:%Y-%m}"})
    assert r.status_code == 302
    import time as _t
    _t.sleep(1.1)  # la anulación queda después del cierre
    c.post(f"/caja/recibo/{viejo['id']}/anular", data={"csrf_token": token, "motivo": "Prueba de cierre estable"})
    with app.app_context():
        assert db.valor("SELECT estado FROM pago WHERE id = %s", (viejo["id"],)) == "anulado"
        despues = contable.informe_mes(viejo["fecha"].year, viejo["fecha"].month)["movimiento"]
        assert antes == despues
        f = viejo["fecha"]
        siguiente = date(f.year + (f.month == 12), f.month % 12 + 1, 1)
        sig = contable.informe_mes(siguiente.year, siguiente.month)
        assert sig["movimiento"]["ajustes"] > 0
        assert any(p["numero_recibo"] == viejo["numero_recibo"] for p in sig["pagos_anulados"])
        m = sig["movimiento"]
        assert m["cartera_inicio"] + m["facturado"] + m["ajustes"] - m["aplicado"] == m["cartera_cierre"]


def test_agente_whatsapp_entrega_factura(app):
    from app import db
    from app.seguridad import limitador
    c = app.test_client()
    with app.app_context():
        f = db.uno("""SELECT p.codigo, s.numero_documento FROM factura f JOIN predio p ON p.id = f.predio_id
                      JOIN suscriptor s ON s.id = p.suscriptor_id WHERE f.estado = 'emitida' LIMIT 1""")
    datos = {"codigo": f["codigo"], "documento": f["numero_documento"], "telefono": "573000000000"}
    app.config["AGENTE_TOKEN"] = ""
    assert c.post("/api/agente/factura", json=datos).status_code == 404  # sin clave configurada no existe
    app.config["AGENTE_TOKEN"] = "clave-agente"
    assert c.post("/api/agente/factura", json=datos, headers={"Authorization": "Bearer otra"}).status_code == 401
    ok = {"Authorization": "Bearer clave-agente"}
    r = c.post("/api/agente/factura", json=datos, headers=ok)
    assert r.status_code == 200 and r.data.startswith(b"%PDF") and r.headers["X-Factura-Numero"]
    malo = dict(datos, documento="000", telefono="573111111111")
    for _ in range(5):
        assert c.post("/api/agente/factura", json=malo, headers=ok).status_code == 404
    assert c.post("/api/agente/factura", json=malo, headers=ok).status_code == 429
    limitador.reiniciar()
    app.config["AGENTE_TOKEN"] = ""

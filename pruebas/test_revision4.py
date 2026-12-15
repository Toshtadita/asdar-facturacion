"""Casos de la cuarta revisión de código."""
import json
import subprocess
from datetime import date, timedelta
from decimal import Decimal

import pytest

from pruebas.utilidades import entrar


def _predio(db):
    return db.valor("SELECT id FROM predio WHERE estado = 'activo' ORDER BY id LIMIT 1")


# 1. Cargos adicionales: 19.800,00 son $19.800 (no $1.980.000)
def test_cargo_adicional_lee_bien_el_valor(app):
    from app import db
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        predio = _predio(db)
    c.post(f"/suscriptores/predio/{predio}/cargo",
           data={"csrf_token": token, "descripcion": "Prueba revisión 4", "valor": "19.800,00"})
    r = c.post(f"/suscriptores/predio/{predio}/cargo",
               data={"csrf_token": token, "descripcion": "Prueba dudosa", "valor": "19,800"}, follow_redirects=True)
    assert "No se entiende el valor" in r.get_data(as_text=True)
    with app.app_context():
        filas = db.todos("SELECT descripcion, valor FROM cargo_adicional WHERE descripcion LIKE 'Prueba %%'")
        assert [(f["descripcion"], f["valor"]) for f in filas] == [("Prueba revisión 4", 19800)]
        db.ejecutar("DELETE FROM cargo_adicional WHERE descripcion LIKE 'Prueba %%' AND factura_id IS NULL")
        db.con().commit()


# 2. Tarifas: 1600.00 es $1.600 por m³ (no $160.000); lo ambiguo se rechaza
def test_tarifa_lee_bien_los_precios(app):
    from app import db
    c = app.test_client()
    token = entrar(c)
    base = {"csrf_token": token, "clase_uso_id": "1", "limite_basico_m3": "20", "limite_complementario_m3": "40",
            "cargo_fijo": "6.500", "valor_m3_complementario": "1.900,50", "valor_m3_suntuario": "2300"}
    c.post("/tarifas/nueva", data={**base, "vigente_desde": "2099-01-01", "valor_m3_basico": "1600.00"})
    r = c.post("/tarifas/nueva", data={**base, "vigente_desde": "2099-02-01", "valor_m3_basico": "1,600"},
               follow_redirects=True)
    assert "no se entiende el valor" in r.get_data(as_text=True)
    with app.app_context():
        t = db.uno("SELECT * FROM tarifa WHERE vigente_desde = '2099-01-01'")
        assert t["valor_m3_basico"] == Decimal("1600.00") and t["cargo_fijo"] == Decimal("6500.00")
        assert t["valor_m3_complementario"] == Decimal("1900.50")
        assert not db.uno("SELECT id FROM tarifa WHERE vigente_desde = '2099-02-01'")
        db.ejecutar("DELETE FROM tarifa WHERE vigente_desde >= '2099-01-01'")
        db.con().commit()


# 3. Un predio que empieza después del corte del mes no entra a ese mes
def test_predio_nuevo_no_entra_a_un_mes_anterior(app):
    from app import db
    from app.servicios.lecturas import corte_periodo, sincronizar_predios_nuevos
    with app.app_context():
        pe = db.uno("SELECT * FROM periodo WHERE estado = 'abierto' ORDER BY periodo LIMIT 1")
        corte = corte_periodo(pe)
        ruta = db.valor("SELECT id FROM ruta WHERE ciclo_id = %s LIMIT 1", (pe["ciclo_id"],))
        sus = db.valor("SELECT id FROM suscriptor LIMIT 1")
        ids = {}
        for nombre, inicio in (("R4TARDE", corte + timedelta(days=2)), ("R4ATIEMPO", corte - timedelta(days=3))):
            ids[nombre] = db.ejecutar(
                """INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta)
                   VALUES (%s, %s, 1, %s, 999, 'Prueba', %s)""", (nombre, sus, ruta, inicio))
            db.ejecutar("""INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                           VALUES (%s, %s, 0, %s)""", (ids[nombre], "M-" + nombre, inicio))
        # Lectura que quedó metida antes de la corrección: se saca porque todavía no tiene lectura
        db.ejecutar("""INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior)
                       SELECT %s, predio_id, id, 0 FROM medidor WHERE predio_id = %s""", (pe["id"], ids["R4TARDE"]))
        db.con().commit()
        sincronizar_predios_nuevos(pe["id"])
        en_mes = {r["predio_id"] for r in db.todos("SELECT predio_id FROM lectura WHERE periodo_id = %s", (pe["id"],))}
        assert ids["R4ATIEMPO"] in en_mes
        assert ids["R4TARDE"] not in en_mes
        for pid in ids.values():
            db.ejecutar("DELETE FROM lectura WHERE predio_id = %s", (pid,))
            db.ejecutar("DELETE FROM medidor WHERE predio_id = %s", (pid,))
            db.ejecutar("DELETE FROM predio WHERE id = %s", (pid,))
        db.con().commit()


# 4. Un pago no puede tener fecha futura; el tablero no suma pagos con fecha futura
def test_pago_con_fecha_futura(app):
    from flask import session
    from app import db
    from app.servicios import ErrorNegocio
    from app.servicios.pagos import deuda_predio, registrar_pago
    with app.test_request_context():
        session["usuario_id"] = 1
        predio = _predio(db)
        antes = deuda_predio(predio)
        with pytest.raises(ErrorNegocio, match="posterior a hoy"):
            registrar_pago(predio, date.today() + timedelta(days=31), 3000, "efectivo_oficina")
        with pytest.raises(ErrorNegocio, match="posterior a hoy"):
            registrar_pago(predio, (date.today() + timedelta(days=1)).isoformat(), 3000, "efectivo_oficina")
        assert deuda_predio(predio) == antes
    c = app.test_client()
    entrar(c)
    assert c.get("/").status_code == 200
    assert 'max="' in c.get(f"/caja/cobrar/{predio}").get_data(as_text=True)


# 5. Si falta una librería (como openpyxl), el programa la instala al arrancar
def test_libreria_que_falta_se_instala_sola(monkeypatch):
    import iniciar
    llamadas = []
    monkeypatch.setattr(iniciar, "LIBRERIAS", {**iniciar.LIBRERIAS, "libreria-inexistente": "libreria_inexistente_r4"})
    monkeypatch.setattr(subprocess, "run", lambda args, **k: llamadas.append(args) or subprocess.CompletedProcess(args, 0))
    iniciar.revisar_librerias()
    assert llamadas and llamadas[0][1:4] == ["-m", "pip", "install"] and "requirements.txt" in llamadas[0][-1]
    llamadas.clear()
    monkeypatch.setattr(iniciar, "LIBRERIAS", {"flask": "flask"})
    iniciar.revisar_librerias()
    assert not llamadas  # con todo instalado no se llama a pip


# 6. Un parámetro vacío no se guarda, y uno mal guardado no tumba el tablero
def test_parametros_validados(app):
    from app import db
    c = app.test_client()
    token = entrar(c)
    r = c.post("/configuracion/parametros", data={"csrf_token": token, "p_meses_para_aviso": "",
                                                  "p_dias_recargo": "20"}, follow_redirects=True)
    assert "no puede quedar vacío" in r.get_data(as_text=True)
    with app.app_context():
        assert db.valor("SELECT valor FROM parametro WHERE clave = 'meses_para_aviso'") == "3"
        assert db.valor("SELECT valor FROM parametro WHERE clave = 'dias_recargo'") == "15"  # no se guardó nada
    r = c.post("/configuracion/parametros", data={"csrf_token": token, "p_siguiente_numero_factura": "1"},
               follow_redirects=True)
    assert "debe ser mayor que el último usado" in r.get_data(as_text=True)
    with app.app_context():  # aunque quede mal escrito en la base (de antes), el tablero abre
        db.ejecutar("UPDATE parametro SET valor = '' WHERE clave = 'meses_para_aviso'")
        db.con().commit()
    try:
        assert c.get("/").status_code == 200
    finally:
        with app.app_context():
            db.ejecutar("UPDATE parametro SET valor = '3' WHERE clave = 'meses_para_aviso'")
            db.con().commit()


# 7. El PDF borrador usa la misma fecha de emisión que se ve en la pantalla
def test_pdf_prefactura_con_la_fecha_elegida(app, monkeypatch):
    from app import db
    c = app.test_client()
    entrar(c)
    with app.app_context():
        pe = db.uno("SELECT * FROM periodo WHERE estado = 'abierto' ORDER BY periodo LIMIT 1")
        predio = db.valor("SELECT predio_id FROM lectura WHERE periodo_id = %s LIMIT 1", (pe["id"],))
    anio, mes = map(int, pe["periodo"].split("-"))
    elegida = date(anio, mes, 25)
    pagina = c.get(f"/facturacion/prefacturacion/{pe['id']}?emision={elegida.isoformat()}").get_data(as_text=True)
    assert f"emision={elegida.isoformat()}" in pagina  # los enlaces al PDF llevan la fecha de la pantalla
    # Se revisa lo que recibe el generador del PDF (no depende de programas externos: sirve igual en Windows)
    import app.pdf.factura as modulo_pdf
    original, recibidas = modulo_pdf.pdf_facturas, []
    monkeypatch.setattr(modulo_pdf, "pdf_facturas",
                        lambda facturas, *a, **k: recibidas.extend(facturas) or original(facturas, *a, **k))
    r = c.get(f"/facturacion/prefacturacion/{pe['id']}/pdf?predio={predio}&emision={elegida.isoformat()}")
    assert r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
    assert recibidas and all(f["fecha_emision"] == elegida for f in recibidas)


# 8. Si entra un abono después de confirmar, liquidar muestra el cambio y pide confirmarlo
def test_cambio_de_total_despues_de_confirmar(app, monkeypatch):
    from flask import session
    from app import db
    from app.servicios import prefacturacion as pre
    from app.servicios.pagos import anular_pago, registrar_pago
    with app.test_request_context():
        session["usuario_id"] = 1
        pe = db.uno("SELECT * FROM periodo WHERE estado = 'abierto' ORDER BY periodo LIMIT 1")
        _, prefacturas, _, _ = pre.simular(pe["id"])
        emision = prefacturas[0]["fecha_emision"]
        _, prefacturas, _, _ = pre.simular(pe["id"], emision=emision)
        totales = pre._totales_a_cobrar(prefacturas)
        db.ejecutar("""REPLACE INTO prefactura_confirmacion (periodo_id, confirmado_por, confirmado_en, fecha_emision,
                           facturas, valor_total, valor_a_cobrar, huella, totales)
                       VALUES (%s, 1, NOW(), %s, %s, 0, %s, %s, %s)""",
                    (pe["id"], emision, len(prefacturas), sum(Decimal(v) for v in totales.values()),
                     pre.huella(prefacturas, emision), json.dumps(totales)))
        db.con().commit()
        assert pre.verificar_confirmada(pe["id"]) == (None, [])
        predio = prefacturas[0]["predio_id"]
        pago_id, _, _ = registrar_pago(predio, date.today(), 1000, "efectivo_oficina")
        motivo, cambios = pre.verificar_confirmada(pe["id"])
        assert motivo is None  # los consumos no cambiaron: se puede liquidar...
        assert [(x["predio_id"], x["diferencia"]) for x in cambios] == [(predio, Decimal(-1000))]  # ...pero se avisa
    # En los datos de prueba faltan lecturas por aprobar; para ver la pantalla se supone que todo lo demás está listo
    import app.rutas.facturacion as rutas_fact
    monkeypatch.setattr(rutas_fact, "vista_previa", lambda pid: (dict(pe, estado="abierto"), []))
    c = app.test_client()
    token = entrar(c)
    pagina = c.get(f"/facturacion/liquidar/{pe['id']}").get_data(as_text=True)
    assert "El total a cobrar cambió" in pagina and "bajó $ 1.000" in pagina
    r = c.post(f"/facturacion/liquidar/{pe['id']}", data={"csrf_token": token}, follow_redirects=True)
    assert "marque la casilla" in r.get_data(as_text=True)
    with app.test_request_context():
        session["usuario_id"] = 1
        assert db.valor("SELECT estado FROM periodo WHERE id = %s", (pe["id"],)) == "abierto"
        anular_pago(pago_id, "prueba revisión 4")
        pre.anular_confirmacion(pe["id"])


# 9. El reporte de suntuario solo trae lo que pasa del límite complementario
def test_reporte_suntuario_usa_el_rango_de_la_tarifa(app):
    from app import db
    c = app.test_client()
    entrar(c)
    with app.app_context():
        # el mes con más consumos en el rango complementario (los que antes se colaban como suntuarios)
        pe = db.valor("""SELECT f.periodo_id FROM factura f JOIN tarifa t ON t.id = f.tarifa_id
                         WHERE f.estado = 'emitida' GROUP BY f.periodo_id
                         ORDER BY SUM(f.consumo_m3 > t.limite_basico_m3) DESC, SUM(f.consumo_m3 > t.limite_complementario_m3) DESC
                         LIMIT 1""")
        esperados = db.valor(
            """SELECT COUNT(*) FROM factura f JOIN tarifa t ON t.id = f.tarifa_id
               WHERE f.periodo_id = %s AND f.estado = 'emitida' AND f.consumo_m3 > t.limite_complementario_m3""", (pe,))
        complementarios = db.valor(
            """SELECT COUNT(*) FROM factura f JOIN tarifa t ON t.id = f.tarifa_id WHERE f.periodo_id = %s
               AND f.estado = 'emitida' AND f.consumo_m3 > t.limite_basico_m3
               AND f.consumo_m3 <= t.limite_complementario_m3""", (pe,))
    csv = c.get(f"/reportes/consumos?periodo={pe}&formato=csv").get_data(as_text=True).strip().splitlines()[1:]
    assert len(csv) == esperados
    assert complementarios > 0  # hay consumos de 21 a 40 m³: no deben salir
    assert esperados > 0
    for fila in csv:
        partes = fila.split(";")
        assert int(partes[4]) >= int(partes[5])  # consumo >= "suntuario desde"


# 10. Las cuotas del acuerdo suman exactamente la deuda
def test_cuotas_del_acuerdo_suman_exacto(app):
    from flask import session
    from app import db
    from app.core.cartera import cuotas_acuerdo, texto_acuerdo
    from app.servicios.cartera import crear_acuerdo
    for deuda, n in ((134800, 7), (100000, 3), (19800, 1), (50000, 36), (99999, 12)):
        cuota, ultima = cuotas_acuerdo(deuda, n)
        assert cuota * (n - 1) + ultima == deuda and 0 <= ultima - cuota < n
    with app.test_request_context():
        session["usuario_id"] = 1
        predio = _predio(db)
        acuerdo_id = crear_acuerdo(predio, date.today(), 7, "prueba", deuda_acordada=134800)
        a = db.uno("SELECT * FROM acuerdo_pago WHERE id = %s", (acuerdo_id,))
        assert a["valor_cuota"] == 19257
        assert texto_acuerdo(a) == "6 cuotas de $ 19.257 y la última de $ 19.258"
        db.ejecutar("UPDATE acuerdo_pago SET estado = 'anulado' WHERE id = %s", (acuerdo_id,))
        db.con().commit()

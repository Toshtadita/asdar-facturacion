"""Casos de la tercera revisión de código."""
import threading
from datetime import date, datetime
from decimal import Decimal

import pymysql
import pytest

from pruebas.utilidades import entrar


def test_valor_recibido_sin_ambiguedad():
    from app.core.cartera import leer_pesos
    for texto in ("19800", "19.800", "19.800,00", "$ 19.800", "19800,00", " 19.800,0 "):
        assert leer_pesos(texto) == 19800, texto
    assert leer_pesos("19800.00") == 19800  # punto con 2 cifras no puede ser de miles: no hay ambigüedad
    for dudoso in ("19,800", "19.8", "19.800,50", "1.98.00", "abc", ""):
        assert leer_pesos(dudoso) is None, dudoso


def test_hora_de_la_lectura_en_bogota():
    from app.rutas.api import hora_bogota
    assert hora_bogota("2031-04-26T01:30:00.000Z") == datetime(2031, 4, 25, 20, 30)
    assert hora_bogota("2031-04-25T20:30:00") == datetime(2031, 4, 25, 20, 30)


def _deudor(db, minimo=2):
    return db.valor("""SELECT predio_id FROM v_factura_saldo WHERE saldo > 0 GROUP BY predio_id
                       HAVING COUNT(*) >= %s ORDER BY predio_id DESC LIMIT 1""", (minimo,))


def test_caja_formatos_y_cobros_simultaneos(app):
    from flask import session
    from app import db
    from app.servicios.pagos import deuda_predio, registrar_pago, saldo_a_favor
    c = app.test_client()
    token = entrar(c)
    with app.app_context():
        predio = _deudor(db)
        deuda = deuda_predio(predio)
    # 1. "19.800,00" es $19.800, no $1.980.000; "19,800" se rechaza
    r = c.post(f"/caja/cobrar/{predio}", data={"csrf_token": token, "valor": "1.000,00", "medio": "efectivo_oficina"})
    pago_id = int(r.headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        assert db.valor("SELECT valor FROM pago WHERE id = %s", (pago_id,)) == 1000
    r = c.post(f"/caja/cobrar/{predio}", data={"csrf_token": token, "valor": "19,800", "medio": "efectivo_oficina"},
               follow_redirects=True)
    assert "No se entiende el valor" in r.get_data(as_text=True)

    # 2. Dos cajeros cobran el mismo predio al mismo tiempo: el segundo espera y ve la deuda ya actualizada
    with app.app_context():
        deuda = deuda_predio(predio)
        favor = saldo_a_favor(predio)
    cobro = (deuda // 2 + 10000).quantize(Decimal(1))
    errores, listo = [], threading.Barrier(2)

    def cajero():
        try:
            with app.test_request_context():
                session["usuario_id"] = 1
                listo.wait()
                registrar_pago(predio, date.today(), cobro, "efectivo_oficina")
        except Exception as e:  # noqa: BLE001
            errores.append(e)

    hilos = [threading.Thread(target=cajero) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(30)
    assert not errores, errores
    with app.app_context():
        db.con().commit()
        assert deuda_predio(predio) == 0
        assert saldo_a_favor(predio) == favor + 2 * cobro - deuda
        assert db.valor("SELECT COUNT(*) FROM v_factura_saldo WHERE predio_id = %s AND saldo < 0", (predio,)) == 0


def test_acuerdo_vuelve_a_vigente_si_se_anula_el_pago(app):
    from flask import session
    from app import db
    from app.servicios.cartera import crear_acuerdo
    from app.servicios.pagos import anular_pago, deuda_predio, registrar_pago
    with app.test_request_context():
        session["usuario_id"] = 1
        predio = _deudor(db, 1)
        acuerdo = crear_acuerdo(predio, date.today(), 3)
        acuerdo_id = acuerdo[0] if isinstance(acuerdo, tuple) else acuerdo
        pago_id, _, _ = registrar_pago(predio, date.today(), deuda_predio(predio), "efectivo_oficina")
        assert db.valor("SELECT estado FROM acuerdo_pago WHERE id = %s", (acuerdo_id,)) == "cumplido"
        anular_pago(pago_id, "Prueba de acuerdo")
        assert deuda_predio(predio) > 0
        assert db.valor("SELECT estado FROM acuerdo_pago WHERE id = %s", (acuerdo_id,)) == "vigente"


def test_nota_y_foto_desde_el_celular(app):
    import base64
    from app import db
    c = app.test_client()
    tok = c.post("/api/login", json={"usuario": "lector1", "clave": "asdar2026"}).get_json()["token"]
    cab = {"Authorization": f"Bearer {tok}"}
    ruta = c.get("/api/ruta", headers=cab).get_json()
    l = next(x for x in ruta["lecturas"] if x["estado"] == "pendiente")
    jpg = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8" + b"foto" * 50).decode()
    base = {"id": l["id"], "lectura_actual": l["lectura_anterior"] + 8, "novedad": "ninguna",
            "tomada_en": "2031-04-26T01:30:00.000Z"}
    assert c.post("/api/lecturas", headers=cab, json={"lecturas": [{**base, "foto": jpg}]}).get_json()["resultados"][0]["ok"]
    carpeta = app.config["CARPETA_DATOS"] / "fotos"
    with app.app_context():
        primera = db.uno("SELECT foto, tomada_en FROM lectura WHERE id = %s", (l["id"],))
    assert (carpeta / primera["foto"]).exists()
    assert primera["tomada_en"] == datetime(2031, 4, 25, 20, 30)
    # Reenvío idéntico (se cayó la señal): no se guarda otra foto suelta
    antes = len(list(carpeta.iterdir()))
    assert c.post("/api/lecturas", headers=cab, json={"lecturas": [{**base}]}).get_json()["resultados"][0]["ok"]
    assert len(list(carpeta.iterdir())) == antes
    # Mismos m³, nueva nota y nueva foto: se guardan, y la foto vieja se borra
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [{**base, "observacion": "Perro bravo", "foto": jpg}]})
    assert r.get_json()["resultados"][0]["ok"]
    with app.app_context():
        nueva = db.uno("SELECT foto, observacion FROM lectura WHERE id = %s", (l["id"],))
    assert nueva["observacion"] == "Perro bravo" and nueva["foto"] != primera["foto"]
    assert (carpeta / nueva["foto"]).exists() and not (carpeta / primera["foto"]).exists()
    assert len(list(carpeta.iterdir())) == antes


def test_actualizacion_con_comprobantes_repetidos_y_reanudable(app):
    """Una base en la versión 16 con dos recibos que comparten comprobante se actualiza sin frenarse,
    los marca para revisar, y si la actualización quedó a mitad se puede reanudar."""
    from pathlib import Path

    from app.config import Config
    from scripts import migrar as mig
    cfg = dict(vars(Config))
    con = pymysql.connect(host=cfg["DB_HOST"], port=int(cfg["DB_PORT"]), user=cfg["DB_USUARIO"],
                          password=cfg["DB_CLAVE"], charset="utf8mb4", autocommit=True)
    base = "asdar_prueba_mig"
    try:
        with con.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {base}")
            cur.execute(f"CREATE DATABASE {base} CHARACTER SET utf8mb4 COLLATE utf8mb4_spanish_ci")
    except pymysql.err.OperationalError:
        pytest.skip("Sin permiso para crear la base de prueba de actualización")
    cfg["DB_NOMBRE"] = base
    original = mig.CARPETA
    todos = sorted(p for p in original.glob("*.sql") if p.name[:2].isdigit())
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    try:
        for p in todos:
            if p.name < "17_":
                shutil.copy(p, tmp / p.name)
        mig.CARPETA = tmp
        mig.migrar(cfg, mostrar=lambda m: None)
        con.select_db(base)
        with con.cursor() as cur:
            cur.execute("INSERT INTO suscriptor (tipo_documento, numero_documento, nombre) VALUES ('CC','1','A')")
            cur.execute("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta)
                           SELECT 'M1', LAST_INSERT_ID(), (SELECT MIN(id) FROM clase_uso), (SELECT MIN(id) FROM ruta), 1,
                                  'x', '2030-01-01'""")
            for n in (1, 2):
                cur.execute("""INSERT INTO pago (numero_recibo, predio_id, fecha, valor, medio, referencia)
                               VALUES (%s, LAST_INSERT_ID() * 0 + (SELECT id FROM predio WHERE codigo = 'M1'),
                                       '2030-02-01', 1000, 'transferencia', 'REPETIDA')""", (90000 + n,))
            # Simula una actualización anterior que quedó a mitad: la primera columna del bloque 17 ya existe
            cur.execute("ALTER TABLE factura ADD COLUMN anticipo_aplicado DECIMAL(12,2) NOT NULL DEFAULT 0")
        for p in todos:
            shutil.copy(p, tmp / p.name)
        mensajes = []
        mig.migrar(cfg, mostrar=mensajes.append)
        assert any("se omite" in m for m in mensajes)
        assert any("[REVISAR]" in m and "90002" in m for m in mensajes)
        with con.cursor() as cur:
            cur.execute("SELECT numero_recibo FROM pago WHERE referencia_duplicada = 1")
            assert [f[0] for f in cur.fetchall()] == [90002]
            cur.execute("SELECT COUNT(*) FROM schema_migracion WHERE archivo LIKE '1%'")
            assert cur.fetchone()[0] >= 9
    finally:
        mig.CARPETA = original
        shutil.rmtree(tmp, ignore_errors=True)
        with con.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {base}")
        con.close()

"""Casos de la quinta revisión de código."""
import shutil
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest

from pruebas.utilidades import entrar


# Error nuevo: corregir una factura vieja no le mete cargos registrados después ni cambia su deuda anterior
def test_refacturar_factura_vieja_conserva_lo_que_tenia(app):
    from flask import session
    from app import db
    from app.servicios.facturacion import refacturar
    with app.test_request_context():
        session["usuario_id"] = 1
        f = db.uno("""SELECT f.* FROM factura f JOIN v_factura_saldo v ON v.id = f.id
                      JOIN periodo pe ON pe.id = f.periodo_id
                      WHERE f.estado = 'emitida' AND f.lectura_id IS NOT NULL AND v.pagado = 0 AND pe.estado = 'liquidado'
                      ORDER BY pe.periodo, f.id LIMIT 1""")
        assert f, "se necesita una factura sin pagos para la prueba"
        antes = db.todos("""SELECT concepto, descripcion, valor FROM factura_detalle WHERE factura_id = %s
                            AND concepto NOT IN ('cargo_fijo','consumo_basico','consumo_complementario','consumo_suntuario')
                            ORDER BY orden""", (f["id"],))
        cargo = db.ejecutar("""INSERT INTO cargo_adicional (predio_id, concepto, descripcion, valor, creado_por)
                               VALUES (%s, 'otro', 'Cargo de diciembre (prueba)', 12500, 1)""", (f["predio_id"],))
        db.con().commit()
        nuevo_id, _ = refacturar(f["id"], int(f["consumo_m3"]) + 3, "Prueba revisión 5")
        n = db.uno("SELECT * FROM factura WHERE id = %s", (nuevo_id,))
        despues = db.todos("""SELECT concepto, descripcion, valor FROM factura_detalle WHERE factura_id = %s
                              AND concepto NOT IN ('cargo_fijo','consumo_basico','consumo_complementario','consumo_suntuario')
                              ORDER BY orden""", (nuevo_id,))
        assert despues == antes                                   # mismos cargos, cuotas e intereses que la original
        assert n["saldo_anterior"] == f["saldo_anterior"]          # misma deuda anterior
        assert n["fecha_emision"] == f["fecha_emision"]
        assert n["total_periodo"] == db.valor("SELECT SUM(valor) FROM factura_detalle WHERE factura_id = %s", (nuevo_id,))
        assert db.valor("SELECT factura_id FROM cargo_adicional WHERE id = %s", (cargo,)) is None  # sigue para la próxima
        db.ejecutar("DELETE FROM cargo_adicional WHERE id = %s", (cargo,))
        db.con().commit()


# Parcial: la lectura que quedó en el mes de un predio que empezó después del corte no se aprueba ni se factura
def test_lectura_de_predio_que_empezo_despues_no_se_factura(app):
    from flask import session
    from app import db
    from app.servicios import ErrorNegocio
    from app.servicios.facturacion import vista_previa
    from app.servicios.lecturas import aprobar_lectura, corte_periodo, lecturas_fuera_de_tiempo
    with app.test_request_context():
        session["usuario_id"] = 1
        pe = db.uno("SELECT * FROM periodo WHERE estado = 'abierto' ORDER BY periodo LIMIT 1")
        corte = corte_periodo(pe)
        assert isinstance(corte, date)
        ruta = db.valor("SELECT id FROM ruta WHERE ciclo_id = %s LIMIT 1", (pe["ciclo_id"],))
        sus = db.valor("SELECT id FROM suscriptor LIMIT 1")
        inicio = corte + timedelta(days=2)
        predio = db.ejecutar("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion,
                                    fecha_alta) VALUES ('R5TARDE', %s, 1, %s, 998, 'Prueba', %s)""", (sus, ruta, inicio))
        medidor = db.ejecutar("""INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                                 VALUES (%s, 'M-R5TARDE', 0, %s)""", (predio, inicio))
        # Como la dejó la versión anterior: ya registrada (con lectura), no solo pendiente
        lectura = db.ejecutar("""INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior, lectura_actual,
                                     consumo, estado) VALUES (%s, %s, %s, 0, 12, 12, 'registrada')""",
                              (pe["id"], predio, medidor))
        db.con().commit()
        assert lectura in {x["id"] for x in lecturas_fuera_de_tiempo(pe["id"])}
        with pytest.raises(ErrorNegocio, match="Sacar del mes"):
            aprobar_lectura(lectura)
        db.con().rollback()
        # Aunque hubiera quedado aprobada antes de la corrección, no se puede liquidar
        db.ejecutar("UPDATE lectura SET estado = 'aprobada', consumo_facturado = 12, metodo = 'medido' WHERE id = %s",
                    (lectura,))
        db.con().commit()
        _, problemas = vista_previa(pe["id"])
        assert any("R5TARDE" in p and "Sacar del mes" in p for p in problemas)
    c = app.test_client()
    token = entrar(c)
    assert "Sacar del mes" in c.get(f"/lecturas/periodo/{pe['id']}").get_data(as_text=True)
    c.post(f"/lecturas/sacar/{lectura}", data={"csrf_token": token})
    with app.app_context():
        assert not db.uno("SELECT id FROM lectura WHERE id = %s", (lectura,))
        assert "R5TARDE" in db.valor("SELECT detalle FROM auditoria WHERE accion = 'sacar_del_mes' ORDER BY id DESC LIMIT 1")
        db.ejecutar("DELETE FROM medidor WHERE id = %s", (medidor,))
        db.ejecutar("DELETE FROM predio WHERE id = %s", (predio,))
        db.con().commit()


# Pendiente 2: demo y oficina nunca comparten la carpeta de archivos
def test_demo_y_oficina_con_carpetas_distintas(tmp_path, monkeypatch):
    from app import marcar_carpeta_datos
    from app.config import carpeta_datos_para
    monkeypatch.delenv("CARPETA_DATOS", raising=False)
    oficina = carpeta_datos_para("asdar_facturacion")
    assert oficina.name == "datos"
    monkeypatch.setenv("CARPETA_DATOS", str(tmp_path / "datos_demo"))  # lo que hace demo.bat
    assert carpeta_datos_para("asdar_demo") != oficina
    from pathlib import Path
    demo_bat = (Path(__file__).resolve().parent.parent / "demo.bat").read_text(encoding="utf-8")
    assert "set CARPETA_DATOS=" in demo_bat and "datos_demo" in demo_bat
    marcar_carpeta_datos(tmp_path, "asdar_facturacion")
    marcar_carpeta_datos(tmp_path, "asdar_facturacion")  # la misma base puede volver a abrirla
    with pytest.raises(RuntimeError, match="cada base debe tener su propia carpeta"):
        marcar_carpeta_datos(tmp_path, "asdar_demo")


# Pendiente 1: el respaldo lleva la base y también fotos, logo y QR
@pytest.mark.skipif(not (shutil.which("mysqldump") or shutil.which("mariadb-dump")), reason="sin mysqldump")
def test_respaldo_incluye_fotos_logo_y_qr(app, tmp_path, monkeypatch):
    datos = tmp_path / "datos"
    (datos / "fotos").mkdir(parents=True)
    (datos / "fotos" / "medidor_1.jpg").write_bytes(b"foto")
    (datos / "logo.png").write_bytes(b"logo")
    (datos / "qr_pago.png").write_bytes(b"qr")
    (datos / "respaldos").mkdir()
    (datos / "respaldos" / "viejo.zip").write_bytes(b"no se mete un respaldo dentro de otro")
    monkeypatch.setenv("CARPETA_DATOS", str(datos))
    from scripts import respaldo
    archivo = respaldo.respaldar(tmp_path / "salida")
    nombres = zipfile.ZipFile(archivo).namelist()
    assert "base_de_datos.sql" in nombres
    assert {"archivos/fotos/medidor_1.jpg", "archivos/logo.png", "archivos/qr_pago.png"} <= set(nombres)
    assert not any("respaldos" in n for n in nombres)
    assert b"CREATE TABLE" in zipfile.ZipFile(archivo).read("base_de_datos.sql")


# Paquete para llevar los datos a la base nueva de la oficina (MySQL 8 -> MariaDB): solo datos, nunca sobre una base con predios
@pytest.mark.skipif(not (shutil.which("mysqldump") or shutil.which("mariadb-dump")), reason="sin mysqldump")
def test_respaldo_solo_datos_y_no_se_carga_sobre_una_base_con_predios(app, tmp_path, monkeypatch):
    monkeypatch.setenv("CARPETA_DATOS", str(tmp_path / "datos"))
    from scripts import respaldo
    archivo = respaldo.respaldar(tmp_path / "salida", solo_datos=True)
    z = zipfile.ZipFile(archivo)
    sql = z.read("base_de_datos.sql")
    assert b"CREATE TABLE" not in sql and b"INSERT INTO `predio`" in sql
    assert b"DELETE FROM `predio`;" in sql and b"schema_migracion" not in sql
    assert respaldo.SOLO_DATOS in z.read("RESPALDO.txt").decode()
    with pytest.raises(SystemExit, match="solo se usa en una base nueva"):
        respaldo.restaurar(archivo)

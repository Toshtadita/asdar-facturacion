"""Pruebas de seguridad (usan la misma base de pruebas que test_flujo)."""
import re

import pytest
from werkzeug.security import generate_password_hash

from app.seguridad import limitador, validar_clave
from pruebas.utilidades import entrar


@pytest.fixture(autouse=True)
def limpiar_bloqueos():
    limitador.reiniciar()
    yield
    limitador.reiniciar()


def _token(cliente, ruta="/entrar"):
    return re.search(r'name="csrf_token" value="([^"]+)"', cliente.get(ruta).get_data(as_text=True)).group(1)


def test_reglas_de_contrasena():
    assert validar_clave("corta1")
    assert validar_clave("solamenteletras")
    assert validar_clave("asdar2026")                 # demasiado común
    assert validar_clave("marisa12345", "marisa")     # contiene el usuario
    assert validar_clave("Acueducto-Rapida-2026") is None


def test_bloqueo_por_intentos_fallidos(app):
    c = app.test_client()
    for _ in range(5):
        tok = _token(c)
        r = c.post("/entrar", data={"usuario": "oficina", "clave": "mala-clave-1", "csrf_token": tok})
        assert "incorrectos" in r.get_data(as_text=True)
    # Ahora ni siquiera la clave correcta entra, durante 15 minutos
    tok = _token(c)
    r = c.post("/entrar", data={"usuario": "oficina", "clave": "asdar2026", "csrf_token": tok})
    assert "Demasiados intentos" in r.get_data(as_text=True)
    # La API del celular respeta el mismo bloqueo
    r = c.post("/api/login", json={"usuario": "oficina", "clave": "asdar2026"})
    assert r.status_code == 401 and "Demasiados" in r.get_json()["error"]
    from app import db
    with app.app_context():
        assert db.valor("SELECT COUNT(*) FROM auditoria WHERE accion = 'entrar_fallido'") >= 5


def test_usuario_inexistente_da_el_mismo_mensaje(app):
    c = app.test_client()
    r = c.post("/entrar", data={"usuario": "no-existe", "clave": "x", "csrf_token": _token(c)})
    assert "Usuario o contraseña incorrectos" in r.get_data(as_text=True)


def test_pantallas_de_oficina_no_salen_a_internet(app):
    c = app.test_client()
    entrar(c)
    # Por el dominio público o con la cabecera de Cloudflare: solo app de lecturas, API y portal
    for cab in ({"Host": "app.acueducto-asdar.com"}, {"CF-Connecting-IP": "181.50.1.2"}):
        assert c.get("/caja/", headers=cab).status_code == 404
        assert c.get("/configuracion/", headers=cab).status_code == 404
        assert c.get("/entrar", headers=cab).status_code == 404
        assert c.get("/portal/", headers=cab).status_code == 200
        assert c.get("/app-lecturas/", headers=cab).status_code == 200
    # En la red de la oficina sí funcionan
    assert c.get("/caja/").status_code == 200


def test_cabeceras_de_seguridad(app):
    c = app.test_client()
    r = c.get("/entrar")
    csp = r.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "'nonce-" in csp and "unsafe-inline" not in csp.split("style-src")[0]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Cache-Control"] == "no-store"
    cookie = r.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    # Ningún <script> en línea sin nonce
    entrar(c)
    html = c.get("/caja/cobrar/1").get_data(as_text=True)
    nonce = re.search(r"'nonce-([^']+)'", c.get("/caja/cobrar/1").headers["Content-Security-Policy"])
    assert nonce
    assert "onclick=" not in html and not re.search(r"<script(?![^>]*nonce=)(?![^>]*src=)", html)


def test_token_del_celular_se_invalida_al_cambiar_clave(app):
    c = app.test_client()
    token = c.post("/api/login", json={"usuario": "lector2", "clave": "asdar2026"}).get_json()["token"]
    cab = {"Authorization": f"Bearer {token}"}
    assert c.get("/api/ruta", headers=cab).status_code == 200
    from app import db
    with app.app_context():
        db.ejecutar("UPDATE usuario SET clave_hash = %s WHERE usuario = 'lector2'",
                    (generate_password_hash("Nueva-clave-2026"),))
        db.con().commit()
    assert c.get("/api/ruta", headers=cab).status_code == 401
    # Un token falsificado tampoco sirve
    assert c.get("/api/ruta", headers={"Authorization": "Bearer eyJ1IjoxfQ.falso.firma"}).status_code == 401


def test_usuario_desactivado_pierde_la_sesion(app):
    c = app.test_client()
    entrar(c, "oficina")
    assert c.get("/caja/").status_code == 200
    from app import db
    with app.app_context():
        db.ejecutar("UPDATE usuario SET activo = 0 WHERE usuario = 'oficina'")
        db.con().commit()
    assert c.get("/caja/").status_code == 302
    with app.app_context():
        db.ejecutar("UPDATE usuario SET activo = 1 WHERE usuario = 'oficina'")
        db.con().commit()


def test_rol_facturacion_no_entra_a_configuracion(app):
    c = app.test_client()
    entrar(c, "oficina")
    assert c.get("/configuracion/").status_code == 403


def test_portal_frena_a_quien_adivina_documentos(app):
    c = app.test_client()
    for i in range(5):
        r = c.post("/portal/", data={"codigo": "0001", "documento": f"99{i}", "csrf_token": _token(c, "/portal/")})
        assert "No encontramos" in r.get_data(as_text=True)
    # Aunque ahora acierte el documento, ese código queda bloqueado una hora
    r = c.post("/portal/", data={"codigo": "0001", "documento": "1000000001", "csrf_token": _token(c, "/portal/")})
    assert "Demasiados intentos" in r.get_data(as_text=True)
    # Y no puede descargar facturas de otro predio
    assert c.get("/portal/factura/1.pdf").status_code == 404


def test_redireccion_abierta_bloqueada(app):
    c = app.test_client()
    tok = _token(c)
    r = c.post("/entrar?siguiente=//sitio-malo.com", data={"usuario": "admin", "clave": "asdar2026", "csrf_token": tok})
    assert r.headers["Location"] in ("/", "http://localhost/")


def test_foto_que_no_es_jpeg_se_descarta(app):
    c = app.test_client()
    token = c.post("/api/login", json={"usuario": "admin", "clave": "asdar2026"}).get_json()["token"]
    cab = {"Authorization": f"Bearer {token}"}
    pendiente = next(l for l in c.get("/api/ruta", headers=cab).get_json()["lecturas"] if l["estado"] == "pendiente")
    import base64
    malicioso = "data:image/jpeg;base64," + base64.b64encode(b"<script>alert(1)</script>").decode()
    r = c.post("/api/lecturas", headers=cab, json={"lecturas": [
        {"id": pendiente["id"], "lectura_actual": pendiente["lectura_anterior"] + 5, "foto": malicioso}]})
    assert r.get_json()["resultados"][0]["ok"]
    from app import db
    with app.app_context():
        assert db.valor("SELECT foto FROM lectura WHERE id = %s", (pendiente["id"],)) is None

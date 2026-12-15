"""Configuración común de las pruebas: crea la base asdar_prueba con datos de demo.

Necesita MySQL/MariaDB y que el usuario de .env pueda crear esa base:
    GRANT ALL PRIVILEGES ON asdar_prueba.* TO 'asdar_app'@'localhost';
Si no hay base disponible, las pruebas de integración se omiten.
"""
import os

import pymysql
import pytest

from app.config import Config

BASE = "asdar_prueba"


@pytest.fixture(scope="session")
def app():
    cfg = dict(vars(Config))
    try:
        con = pymysql.connect(host=cfg["DB_HOST"], port=int(cfg["DB_PORT"]), user=cfg["DB_USUARIO"],
                              password=cfg["DB_CLAVE"], charset="utf8mb4")
    except pymysql.err.OperationalError:
        pytest.skip("No hay base de datos disponible para pruebas de integración")
    with con.cursor() as cur:
        try:
            cur.execute(f"DROP DATABASE IF EXISTS {BASE}")
            cur.execute(f"CREATE DATABASE {BASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_spanish_ci")
        except pymysql.err.OperationalError:
            pytest.skip(f"El usuario no tiene permiso sobre {BASE}")
    con.close()
    os.environ["DB_NOMBRE"] = BASE
    Config.DB_NOMBRE = BASE
    from scripts.migrar import migrar
    migrar(mostrar=lambda m: None)

    from app import create_app
    # Carpeta de archivos propia de las pruebas: nunca la de la oficina ni la de la demo
    from app.config import RAIZ
    aplicacion = create_app({"DB_NOMBRE": BASE, "TESTING": True, "SECRET_KEY": "pruebas",
                             "CARPETA_DATOS": RAIZ / "datos_pruebas"})
    with aplicacion.test_request_context():
        from flask import session

        from scripts import cargar_demo
        exec_demo(aplicacion, session, cargar_demo)
    yield aplicacion


def exec_demo(aplicacion, session, cargar_demo):
    import random
    session["usuario_id"] = cargar_demo.crear_usuarios()
    r = random.Random(7)
    cargar_demo.crear_predios(r, 30)
    cargar_demo.simular(r)

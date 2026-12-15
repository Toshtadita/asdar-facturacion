"""Acceso a la base de datos con SQL directo (PyMySQL).

Usamos SQL escrito a mano, el mismo que aprendiste en clase, en lugar de un ORM,
para que se vea exactamente qué consulta se ejecuta.
"""
from contextlib import contextmanager

import pymysql
import pymysql.cursors
from flask import current_app, g, has_app_context

from .config import Config

# Mismo comportamiento estricto en MySQL 8 (tu PC) y MariaDB (oficina)
MODO_SQL = "STRICT_TRANS_TABLES,ONLY_FULL_GROUP_BY,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO"


def conectar(config=None):
    cfg = config or (current_app.config if has_app_context() else vars(Config))
    con = pymysql.connect(
        host=cfg["DB_HOST"],
        port=int(cfg["DB_PORT"]),
        user=cfg["DB_USUARIO"],
        password=cfg["DB_CLAVE"],
        database=cfg["DB_NOMBRE"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
    )
    with con.cursor() as cur:
        cur.execute("SET SESSION sql_mode = %s", (MODO_SQL,))
        cur.execute("SET time_zone = '-05:00'")
        # Cada consulta ve lo último que ya se guardó (no una "foto" vieja del inicio de la transacción):
        # así, cuando dos cajeros cobran el mismo predio, el segundo ve la deuda ya descontada.
        cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
    con.commit()
    return con


def con():
    """Conexión de la petición actual (una por petición web)."""
    if "db" not in g:
        g.db = conectar()
    return g.db


def cerrar(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.rollback()
        finally:
            db.close()


def todos(sql, params=None):
    with con().cursor() as cur:
        cur.execute(sql, params if params else None)
        return cur.fetchall()


def uno(sql, params=None):
    with con().cursor() as cur:
        cur.execute(sql, params if params else None)
        return cur.fetchone()


def valor(sql, params=None):
    fila = uno(sql, params)
    return None if fila is None else next(iter(fila.values()))


def ejecutar(sql, params=None):
    """Ejecuta INSERT/UPDATE/DELETE. Devuelve el id insertado (si aplica)."""
    with con().cursor() as cur:
        cur.execute(sql, params if params else None)
        return cur.lastrowid


def ejecutar_varios(sql, filas):
    with con().cursor() as cur:
        cur.executemany(sql, filas)


@contextmanager
def transaccion():
    """Todo lo de adentro se guarda junto, o no se guarda nada."""
    c = con()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise

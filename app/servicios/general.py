"""Parámetros del sistema, auditoría y consecutivos."""
from decimal import Decimal

from flask import g, session

from .. import db


def parametros() -> dict:
    if "parametros" not in g:
        g.parametros = {f["clave"]: f["valor"] for f in db.todos("SELECT clave, valor FROM parametro")}
    return g.parametros


def param(clave, defecto=None):
    return parametros().get(clave, defecto)


def param_int(clave, defecto=0):
    return int(param(clave, defecto))


def param_dec(clave, defecto="0"):
    return Decimal(param(clave, defecto))


def usuario_id():
    return session.get("usuario_id") or g.get("usuario_api_id")


def auditar(accion, detalle):
    db.ejecutar("INSERT INTO auditoria (usuario_id, accion, detalle) VALUES (%s, %s, %s)",
                (usuario_id(), accion, str(detalle)[:500]))


def siguiente_consecutivo(clave):
    """Toma el siguiente número (factura o recibo) bloqueando la fila para que
    dos personas nunca obtengan el mismo número. Debe llamarse dentro de una transacción."""
    fila = db.uno("SELECT valor FROM parametro WHERE clave = %s FOR UPDATE", (clave,))
    numero = int(fila["valor"])
    db.ejecutar("UPDATE parametro SET valor = %s WHERE clave = %s", (str(numero + 1), clave))
    g.pop("parametros", None)
    return numero

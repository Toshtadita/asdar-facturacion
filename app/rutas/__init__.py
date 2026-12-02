"""Pantallas del sistema, una por módulo (blueprints de Flask)."""
from functools import wraps

from flask import abort, g


def rol(*roles):
    """Restringe una pantalla a ciertos roles: @rol('admin')."""
    def decorador(f):
        @wraps(f)
        def envoltura(*args, **kwargs):
            if not g.get("usuario") or g.usuario["rol"] not in roles:
                abort(403)
            return f(*args, **kwargs)
        return envoltura
    return decorador


def entero(valor, defecto=None):
    try:
        return int(str(valor).strip()) if valor not in (None, "") else defecto
    except ValueError:
        return defecto


def paginar(pagina, por_pagina=50):
    pagina = max(1, entero(pagina, 1))
    return pagina, (pagina - 1) * por_pagina, por_pagina

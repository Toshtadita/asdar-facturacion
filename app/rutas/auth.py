"""Inicio de sesión, salida y creación del primer administrador."""
from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db
from ..seguridad import (LOGIN_POR_IP, LOGIN_POR_USUARIO, intento_bloqueado, ip_cliente, limitador,
                         validar_clave)
from ..servicios.general import auditar

bp = Blueprint("auth", __name__)

# Hash de una clave cualquiera: se compara aunque el usuario no exista, para que la respuesta
# tarde lo mismo y no revele qué usuarios existen.
_HASH_FALSO = generate_password_hash("clave-que-no-existe-0")


def verificar_credenciales(usuario, clave, origen="oficina"):
    """Devuelve (usuario, error). Aplica bloqueo por intentos fallidos y deja registro."""
    usuario = (usuario or "").strip().lower()
    ip = ip_cliente()
    reglas = ((f"u:{usuario}", LOGIN_POR_USUARIO), (f"ip:{ip}", LOGIN_POR_IP))
    if intento_bloqueado(*reglas):
        return None, "Demasiados intentos fallidos. Espere 15 minutos e intente de nuevo."
    u = db.uno("SELECT * FROM usuario WHERE usuario = %s AND activo = 1", (usuario,))
    if not check_password_hash(u["clave_hash"] if u else _HASH_FALSO, clave or "") or not u:
        for clave_limite, _ in reglas:
            limitador.fallo(clave_limite)
        auditar("entrar_fallido", f"{usuario or '(vacío)'} desde {ip} ({origen})")
        db.con().commit()
        return None, "Usuario o contraseña incorrectos."
    limitador.limpiar(f"u:{usuario}")
    return u, None


@bp.route("/entrar", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u, error = verificar_credenciales(request.form.get("usuario"), request.form.get("clave"))
        if u:
            csrf = session.get("csrf")
            session.clear()
            session["usuario_id"] = u["id"]
            if csrf:
                session["csrf"] = csrf
            session.permanent = True
            auditar("entrar", f"{u['usuario']} desde {ip_cliente()}")
            db.con().commit()
            if u["rol"] == "lector":
                return redirect(url_for("pwa.inicio"))
            siguiente = request.args.get("siguiente", "")
            return redirect(siguiente if siguiente.startswith("/") and not siguiente.startswith("//")
                            else url_for("inicio.tablero"))
        flash(error, "error")
    return render_template("auth/login.html")


@bp.route("/salir")
def salir():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/configuracion-inicial", methods=["GET", "POST"])
def configuracion_inicial():
    if db.valor("SELECT COUNT(*) FROM usuario"):
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        usuario = request.form.get("usuario", "").strip().lower()
        clave = request.form.get("clave", "")
        error = validar_clave(clave, usuario)
        if not nombre or not usuario:
            error = "Escriba nombre y usuario."
        elif clave != request.form.get("clave2"):
            error = "Las contraseñas no coinciden."
        if error:
            flash(error, "error")
        else:
            uid = db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES (%s, %s, %s, 'admin')",
                              (nombre, usuario, generate_password_hash(clave)))
            session["usuario_id"] = uid
            auditar("configuracion_inicial", f"Administrador {usuario}")
            db.con().commit()
            flash("¡Listo! Usuario administrador creado.", "ok")
            return redirect(url_for("inicio.tablero"))
    return render_template("auth/configuracion_inicial.html")


@bp.route("/mi-clave", methods=["GET", "POST"])
def cambiar_clave():
    """Cada usuario cambia su propia contraseña (pide la actual)."""
    if request.method == "POST":
        u = db.uno("SELECT * FROM usuario WHERE id = %s", (g.usuario["id"],))
        actual, nueva = request.form.get("actual", ""), request.form.get("nueva", "")
        error = None
        if not check_password_hash(u["clave_hash"], actual):
            error = "La contraseña actual no es correcta."
        elif nueva != request.form.get("nueva2"):
            error = "Las contraseñas nuevas no coinciden."
        else:
            error = validar_clave(nueva, u["usuario"])
        if error:
            flash(error, "error")
        else:
            db.ejecutar("UPDATE usuario SET clave_hash = %s WHERE id = %s", (generate_password_hash(nueva), u["id"]))
            auditar("cambiar_clave", u["usuario"])
            db.con().commit()
            flash("Contraseña cambiada. El celular pedirá entrar de nuevo.", "ok")
            return redirect(url_for("inicio.tablero"))
    return render_template("auth/mi_clave.html")

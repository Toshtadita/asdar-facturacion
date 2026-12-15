"""Configuración: parámetros, usuarios, lectores por ruta, rutas y ciclos."""
import io

import pymysql
from PIL import Image
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, url_for
from werkzeug.security import generate_password_hash

from .. import db
from ..servicios import ErrorNegocio
from ..servicios.general import auditar, validar_parametro
from . import entero, rol
from ..seguridad import validar_clave

bp = Blueprint("configuracion", __name__, url_prefix="/configuracion")


IMAGENES = {
    "logo": "Logo de ASDAR (facturas, recibos y cartas)",
    "vigilado_superservicios": "Distintivo oficial \"Vigilado Superservicios\" (obligatorio en la factura)",
    "qr_pago": "QR de la cuenta bancaria de la asociación (factura y portal)",
}


def _ruta_imagen(tipo):
    carpeta = current_app.config["CARPETA_DATOS"]
    for ext in ("png", "jpg"):
        if (carpeta / f"{tipo}.{ext}").exists():
            return carpeta / f"{tipo}.{ext}"
    return None


@bp.route("/")
@rol("admin")
def inicio():
    return render_template(
        "configuracion/inicio.html", imagenes={k: (v, _ruta_imagen(k) is not None) for k, v in IMAGENES.items()},
        parametros=db.todos("SELECT * FROM parametro ORDER BY clave"),
        usuarios=db.todos("SELECT * FROM usuario ORDER BY activo DESC, nombre"),
        rutas=db.todos("SELECT r.*, c.nombre AS ciclo FROM ruta r JOIN ciclo c ON c.id = r.ciclo_id ORDER BY r.id"),
        ciclos=db.todos("SELECT * FROM ciclo ORDER BY id"),
        asignaciones={(a["ruta_id"], a["usuario_id"]) for a in db.todos("SELECT * FROM ruta_lector")})


@bp.route("/parametros", methods=["POST"])
@rol("admin")
def guardar_parametros():
    cambios = 0
    with db.transaccion():
        for clave, valor in request.form.items():
            if not clave.startswith("p_"):
                continue
            clave = clave[2:]
            anterior = db.valor("SELECT valor FROM parametro WHERE clave = %s", (clave,))
            if anterior is None or anterior == valor.strip():
                continue
            valor = validar_parametro(clave, valor)  # si algo está mal no se guarda nada y se explica qué corregir
            tabla = {"siguiente_numero_factura": ("factura", "numero", "factura"),
                     "siguiente_numero_recibo": ("pago", "numero_recibo", "recibo")}.get(clave)
            if tabla:
                ultimo = db.valor(f"SELECT COALESCE(MAX({tabla[1]}), 0) FROM {tabla[0]}")
                if int(valor) <= int(ultimo):
                    raise ErrorNegocio(f"El siguiente número de {tabla[2]} debe ser mayor que el último usado ({ultimo}).")
            if anterior != valor:
                db.ejecutar("UPDATE parametro SET valor = %s WHERE clave = %s", (valor, clave))
                auditar("parametro", f"{clave}: '{anterior}' -> '{valor}'")
                cambios += 1
    flash(f"Parámetros guardados ({cambios} cambios).", "ok")
    volver = request.form.get("volver", "")
    if volver.startswith("/") and not volver.startswith("//"):
        return redirect(volver)
    return redirect(url_for(".inicio"))


@bp.route("/usuarios", methods=["POST"])
@rol("admin")
def crear_usuario():
    f = request.form
    error = validar_clave(f.get("clave"), f.get("usuario", ""))
    if error:
        raise ErrorNegocio(error)
    try:
        db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES (%s, %s, %s, %s)",
                    (f["nombre"].strip(), f["usuario"].strip().lower(), generate_password_hash(f["clave"]), f["rol"]))
        auditar("crear_usuario", f"{f['usuario']} ({f['rol']})")
        db.con().commit()
        flash("Usuario creado.", "ok")
    except pymysql.err.IntegrityError:
        flash("Ese nombre de usuario ya existe.", "error")
    return redirect(url_for(".inicio"))


@bp.route("/usuarios/<int:usuario_id>", methods=["POST"])
@rol("admin")
def editar_usuario(usuario_id):
    f = request.form
    if f.get("clave"):
        error = validar_clave(f["clave"], db.valor("SELECT usuario FROM usuario WHERE id = %s", (usuario_id,)))
        if error:
            raise ErrorNegocio(error)
        db.ejecutar("UPDATE usuario SET clave_hash = %s WHERE id = %s", (generate_password_hash(f["clave"]), usuario_id))
    activo = 1 if f.get("activo") else 0
    db.ejecutar("UPDATE usuario SET rol = %s, activo = %s, nombre = %s WHERE id = %s",
                (f["rol"], activo, f["nombre"].strip(), usuario_id))
    if not db.valor("SELECT COUNT(*) FROM usuario WHERE rol = 'admin' AND activo = 1"):
        db.con().rollback()
        raise ErrorNegocio("Debe quedar al menos un administrador activo.")
    auditar("editar_usuario", f"Usuario {usuario_id}")
    db.con().commit()
    flash("Usuario actualizado.", "ok")
    return redirect(url_for(".inicio"))


@bp.route("/lectores", methods=["POST"])
@rol("admin")
def guardar_lectores():
    with db.transaccion():
        db.ejecutar("DELETE FROM ruta_lector")
        filas = []
        for clave in request.form:
            if clave.startswith("rl_"):
                _, ruta_id, usuario_id = clave.split("_")
                filas.append((int(ruta_id), int(usuario_id)))
        if filas:
            db.ejecutar_varios("INSERT INTO ruta_lector (ruta_id, usuario_id) VALUES (%s, %s)", filas)
        auditar("lectores_rutas", f"{len(filas)} asignaciones")
    flash("Asignación de lectores guardada.", "ok")
    return redirect(url_for(".inicio"))


@bp.route("/rutas", methods=["POST"])
@rol("admin")
def crear_ruta():
    f = request.form
    try:
        db.ejecutar("INSERT INTO ruta (ciclo_id, nombre, descripcion) VALUES (%s, %s, %s)",
                    (entero(f["ciclo_id"]), f["nombre"].strip(), f.get("descripcion") or None))
        auditar("crear_ruta", f["nombre"])
        db.con().commit()
        flash("Ruta creada.", "ok")
    except pymysql.err.IntegrityError:
        flash("Ya existe una ruta con ese nombre en el ciclo.", "error")
    return redirect(url_for(".inicio"))


@bp.route("/imagen/<tipo>", methods=["POST"])
@rol("admin")
def subir_imagen(tipo):
    """Sube logo, distintivo o QR. Solo PNG/JPEG reales de hasta 2 MB; queda en auditoría
    (cambiar el QR de pago es delicado: alguien podría poner la cuenta de otra persona)."""
    if tipo not in IMAGENES:
        abort(404)
    archivo = request.files.get("archivo")
    datos = archivo.read(2 * 1024 * 1024 + 1) if archivo else b""
    if not datos:
        raise ErrorNegocio("Seleccione una imagen.")
    if len(datos) > 2 * 1024 * 1024:
        raise ErrorNegocio("La imagen pesa más de 2 MB.")
    if not (datos.startswith(b"\x89PNG\r\n\x1a\n") or datos.startswith(b"\xff\xd8")):
        raise ErrorNegocio("Solo se aceptan imágenes PNG o JPG.")
    # Se abre y se vuelve a guardar como PNG limpio: una imagen dañada o manipulada no llega a las facturas
    try:
        with Image.open(io.BytesIO(datos)) as img:
            img.load()
            if img.width > 4000 or img.height > 4000:
                raise ErrorNegocio("La imagen es demasiado grande (máximo 4000 × 4000 píxeles).")
            limpia = io.BytesIO()
            img.convert("RGBA").save(limpia, "PNG")
    except ErrorNegocio:
        raise
    except Exception:  # noqa: BLE001
        raise ErrorNegocio("La imagen está dañada o no se puede leer.") from None
    anterior = _ruta_imagen(tipo)
    if anterior:
        anterior.unlink()
    (current_app.config["CARPETA_DATOS"] / f"{tipo}.png").write_bytes(limpia.getvalue())
    auditar("subir_imagen", f"{tipo}.png ({len(datos)} bytes)")
    db.con().commit()
    flash(f"Imagen guardada: {IMAGENES[tipo]}.", "ok")
    return redirect(url_for(".inicio") + "#imagenes")


@bp.route("/imagen/<tipo>")
@rol("admin")
def ver_imagen(tipo):
    ruta = _ruta_imagen(tipo) if tipo in IMAGENES else None
    if not ruta:
        abort(404)
    return send_file(ruta, max_age=0)

"""Cartera social: morosos, cartas automáticas, acuerdos, suspensión y reconexión."""
from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from .. import db
from ..pdf.carta import pdf_cartas
from ..servicios import ErrorNegocio
from ..servicios.cartera import (aviso_completo, cambiar_estado_acuerdo, cambiar_estado_aviso, candidatos_aviso,
                                 crear_acuerdo, generar_avisos, listado_cartera, registrar_reconexion,
                                 registrar_suspension)
from ..servicios.general import param_int, parametros
from ..servicios.pagos import deuda_predio
from . import entero, rol

bp = Blueprint("cartera", __name__, url_prefix="/cartera")


@bp.route("/")
def inicio():
    minimo = entero(request.args.get("minimo"), 1)
    ruta = entero(request.args.get("ruta"))
    filas = listado_cartera(minimo, ruta)
    return render_template("cartera/inicio.html", filas=filas, minimo=minimo, ruta=ruta,
                           total=sum(f["deuda"] for f in filas), candidatos=len(candidatos_aviso()),
                           rutas=db.todos("SELECT * FROM ruta ORDER BY id"),
                           meses_aviso=param_int("meses_para_aviso", 3),
                           suspension=param_int("suspension_habilitada", 0) == 1)


@bp.route("/avisos")
def avisos():
    estado = request.args.get("estado", "generado")
    filas = db.todos(
        """SELECT av.*, p.codigo, p.direccion, s.nombre, r.nombre AS ruta FROM aviso_cobro av
           JOIN predio p ON p.id = av.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           JOIN ruta r ON r.id = p.ruta_id
           WHERE (%s = 'todos' OR av.estado = %s) ORDER BY av.fecha DESC, r.id, p.orden_ruta LIMIT 500""",
        (estado, estado))
    return render_template("cartera/avisos.html", filas=filas, estado=estado, candidatos=candidatos_aviso())


@bp.route("/avisos/generar", methods=["POST"])
@rol("admin", "facturacion")
def generar():
    ids = generar_avisos()
    if ids:
        flash(f"Se generaron {len(ids)} cartas. Ya puede imprimirlas.", "ok")
    else:
        flash("No hay predios que necesiten carta hoy.", "aviso")
    return redirect(url_for(".avisos", estado="generado"))


@bp.route("/avisos/pdf")
def avisos_pdf():
    ids = [entero(i) for i in request.args.getlist("id")] or [
        f["id"] for f in db.todos("""SELECT av.id FROM aviso_cobro av JOIN predio p ON p.id = av.predio_id
                                     WHERE av.estado = 'generado' ORDER BY p.ruta_id, p.orden_ruta""")]
    if not ids:
        raise ErrorNegocio("No hay cartas para imprimir.")
    return Response(pdf_cartas([aviso_completo(i) for i in ids], parametros()), mimetype="application/pdf",
                    headers={"Content-Disposition": "inline; filename=cartas_cobro.pdf"})


@bp.route("/avisos/<int:aviso_id>/estado", methods=["POST"])
@rol("admin", "facturacion")
def estado_aviso(aviso_id):
    cambiar_estado_aviso(aviso_id, request.form.get("estado"), request.form.get("observacion"))
    flash("Carta actualizada.", "ok")
    return redirect(request.referrer or url_for(".avisos"))


@bp.route("/acuerdos")
def acuerdos():
    estado = request.args.get("estado", "vigente")
    filas = db.todos(
        """SELECT a.*, p.codigo, p.direccion, s.nombre, COALESCE(c.deuda, 0) AS deuda_actual
           FROM acuerdo_pago a JOIN predio p ON p.id = a.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           LEFT JOIN v_cartera_predio c ON c.predio_id = p.id
           WHERE (%s = 'todos' OR a.estado = %s) ORDER BY a.fecha DESC""", (estado, estado))
    return render_template("cartera/acuerdos.html", filas=filas, estado=estado)


@bp.route("/acuerdos/nuevo/<int:predio_id>", methods=["GET", "POST"])
@rol("admin", "facturacion")
def nuevo_acuerdo(predio_id):
    if request.method == "POST":
        f = request.form
        crear_acuerdo(predio_id, f.get("fecha") or date.today(), f.get("numero_cuotas"), f.get("observacion"))
        flash("Acuerdo de pago registrado. Este predio ya no recibirá cartas mientras el acuerdo esté vigente.", "ok")
        return redirect(url_for("suscriptores.ver_predio", predio_id=predio_id))
    p = db.uno("""SELECT p.*, s.nombre FROM predio p JOIN suscriptor s ON s.id = p.suscriptor_id
                  WHERE p.id = %s""", (predio_id,))
    return render_template("cartera/nuevo_acuerdo.html", p=p, deuda=deuda_predio(predio_id))


@bp.route("/acuerdos/<int:acuerdo_id>/estado", methods=["POST"])
@rol("admin", "facturacion")
def estado_acuerdo(acuerdo_id):
    cambiar_estado_acuerdo(acuerdo_id, request.form.get("estado"))
    flash("Acuerdo actualizado.", "ok")
    return redirect(request.referrer or url_for(".acuerdos"))


@bp.route("/suspender/<int:predio_id>", methods=["POST"])
@rol("admin")
def suspender(predio_id):
    registrar_suspension(predio_id, request.form.get("observacion"))
    flash("Suspensión registrada.", "ok")
    return redirect(url_for("suscriptores.ver_predio", predio_id=predio_id))


@bp.route("/reconectar/<int:predio_id>", methods=["POST"])
@rol("admin")
def reconectar(predio_id):
    registrar_reconexion(predio_id, request.form.get("cobrar") == "1", request.form.get("observacion"))
    flash("Reconexión registrada.", "ok")
    return redirect(url_for("suscriptores.ver_predio", predio_id=predio_id))

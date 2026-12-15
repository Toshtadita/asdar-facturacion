"""Caja: buscar al usuario, registrar el pago e imprimir el recibo."""
from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from .. import db
from ..pdf.recibo import pdf_recibo
from ..servicios import ErrorNegocio
from ..servicios.general import parametros
from ..core.cartera import cuotas_acuerdo, leer_pesos
from ..servicios.pagos import (MEDIOS, SQL_TIPO_PAGO, TIPOS_PAGO, anular_pago, deuda_predio, facturas_pendientes, pago_completo,
                               registrar_pago, saldo_a_favor)
from . import entero, rol

bp = Blueprint("caja", __name__, url_prefix="/caja")


@bp.route("/")
@rol("admin", "facturacion")
def inicio():
    q = request.args.get("q", "").strip()
    resultados = []
    if q:
        resultados = db.todos(
            """SELECT p.id, p.codigo, p.direccion, s.nombre, s.numero_documento, COALESCE(c.deuda, 0) AS deuda
               FROM predio p JOIN suscriptor s ON s.id = p.suscriptor_id
               LEFT JOIN v_cartera_predio c ON c.predio_id = p.id
               LEFT JOIN factura f ON f.predio_id = p.id AND f.numero = %s
               WHERE p.codigo = %s OR s.numero_documento = %s OR s.nombre LIKE %s OR f.id IS NOT NULL
               GROUP BY p.id, p.codigo, p.direccion, s.nombre, s.numero_documento, c.deuda
               ORDER BY s.nombre LIMIT 30""", (entero(q, -1), q, q, f"%{q}%"))
        if len(resultados) == 1:
            return redirect(url_for(".cobrar", predio_id=resultados[0]["id"]))
    hoy = date.today()
    del_dia = db.todos(f"""SELECT pg.*, {SQL_TIPO_PAGO} AS tipo, p.codigo, s.nombre FROM pago pg JOIN predio p ON p.id = pg.predio_id
                          JOIN suscriptor s ON s.id = p.suscriptor_id
                          WHERE pg.fecha = %s ORDER BY pg.id DESC""", (hoy,))
    total_dia = sum(p["valor"] for p in del_dia if p["estado"] == "aplicado")
    abonos_dia = sum(1 for p in del_dia if p["estado"] == "aplicado" and p["tipo"] == "abono")
    repetidos = db.todos(
        """SELECT pg.id, pg.numero_recibo, pg.fecha, pg.valor, pg.medio, pg.referencia, p.codigo,
                  (SELECT x.numero_recibo FROM pago x WHERE x.medio = pg.medio AND x.referencia = pg.referencia
                     AND x.id <> pg.id AND x.estado = 'aplicado' ORDER BY x.id LIMIT 1) AS otro_recibo
           FROM pago pg JOIN predio p ON p.id = pg.predio_id
           WHERE pg.referencia_duplicada = 1 AND pg.estado = 'aplicado' ORDER BY pg.numero_recibo""")
    futuros = db.todos(
        """SELECT pg.id, pg.numero_recibo, pg.fecha, pg.valor, p.codigo, pg.creado_en
           FROM pago pg JOIN predio p ON p.id = pg.predio_id
           WHERE pg.fecha > CURDATE() AND pg.estado = 'aplicado' ORDER BY pg.fecha""")
    return render_template("caja/inicio.html", q=q, resultados=resultados, del_dia=del_dia, total_dia=total_dia,
                           abonos_dia=abonos_dia, tipos=TIPOS_PAGO, medios=MEDIOS, repetidos=repetidos,
                           futuros=futuros)


@bp.route("/cobrar/<int:predio_id>", methods=["GET", "POST"])
@rol("admin", "facturacion")
def cobrar(predio_id):
    p = db.uno("""SELECT p.*, s.nombre, s.numero_documento FROM predio p
                  JOIN suscriptor s ON s.id = p.suscriptor_id WHERE p.id = %s""", (predio_id,))
    if not p:
        raise ErrorNegocio("El predio no existe.")
    if request.method == "POST":
        f = request.form
        valor = leer_pesos(f.get("valor"))
        if valor is None:
            raise ErrorNegocio(f"No se entiende el valor «{f.get('valor', '')}». Escríbalo en pesos enteros, "
                               "por ejemplo 19800 o 19.800 (sin centavos).")
        pago_id, numero, sobrante = registrar_pago(predio_id, f.get("fecha") or date.today(), valor,
                                                   f.get("medio"), f.get("referencia"), f.get("observacion"))
        msg = f"Pago registrado. Recibo No. {numero}."
        if sobrante > 0:
            msg += f" Quedó un saldo a favor de ${sobrante:,.0f} para la próxima factura."
        flash(msg, "ok")
        return redirect(url_for(".recibo", pago_id=pago_id))
    pendientes = facturas_pendientes(predio_id)
    deuda = deuda_predio(predio_id)
    acuerdo = db.uno("SELECT * FROM acuerdo_pago WHERE predio_id = %s AND estado = 'vigente'", (predio_id,))
    cuota_sugerida = None
    if acuerdo:
        # Si lo que falta cabe en la última cuota, se sugiere el saldo exacto (para que no quede $1 pendiente)
        _, ultima = cuotas_acuerdo(acuerdo["deuda_acordada"], acuerdo["numero_cuotas"])
        cuota_sugerida = deuda if 0 < deuda <= max(ultima, acuerdo["valor_cuota"]) else acuerdo["valor_cuota"]
    return render_template("caja/cobrar.html", p=p, pendientes=pendientes, medios=MEDIOS,
                           deuda=deuda, a_favor=saldo_a_favor(predio_id), acuerdo=acuerdo,
                           cuota_sugerida=cuota_sugerida)


@bp.route("/recibo/<int:pago_id>")
@rol("admin", "facturacion")
def recibo(pago_id):
    pago = pago_completo(pago_id)
    if not pago:
        raise ErrorNegocio("El pago no existe.")
    return render_template("caja/recibo.html", pago=pago, medios=MEDIOS)


@bp.route("/recibo/<int:pago_id>/pdf")
@rol("admin", "facturacion")
def recibo_pdf(pago_id):
    pago = pago_completo(pago_id)
    return Response(pdf_recibo(pago, parametros(), MEDIOS), mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=recibo_{pago['numero_recibo']}.pdf"})


@bp.route("/recibo/<int:pago_id>/anular", methods=["POST"])
@rol("admin")
def anular(pago_id):
    anular_pago(pago_id, request.form.get("motivo", ""))
    flash("Pago anulado. Las facturas que cubría volvieron a quedar pendientes.", "ok")
    return redirect(url_for(".recibo", pago_id=pago_id))

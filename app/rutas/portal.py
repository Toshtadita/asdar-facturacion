"""Portal del suscriptor: consulta y descarga de facturas con código de predio + documento."""
from flask import Blueprint, Response, abort, redirect, render_template, request, send_file, session, url_for

from .. import db
from ..servicios.pagos import SQL_TIPO_PAGO, deuda_predio
from ..seguridad import PORTAL_POR_CODIGO, PORTAL_POR_IP, iguales, intento_bloqueado, ip_cliente, limitador
from ..pdf import datos_pago
from ..pdf.factura import pdf_facturas
from ..servicios.facturacion import factura_completa
from ..servicios.general import parametros

bp = Blueprint("portal", __name__, url_prefix="/portal")


@bp.route("/", methods=["GET", "POST"])
def inicio():
    datos, error = None, None
    if request.method == "POST":
        ip = ip_cliente()
        codigo = request.form.get("codigo", "").strip()[:10]
        documento = request.form.get("documento", "").strip()[:20]
        # Freno contra quien intente adivinar documentos: por IP y por código de predio
        if not iguales(request.form.get("csrf_token"), session.get("csrf")):
            error = "El formulario expiró. Recargue la página."
        elif intento_bloqueado((f"pip:{ip}", PORTAL_POR_IP), (f"pcod:{codigo}", PORTAL_POR_CODIGO)):
            error = "Demasiados intentos. Espere unos minutos e intente de nuevo."
        else:
            p = db.uno("""SELECT p.id, p.codigo, p.direccion, s.nombre FROM predio p
                          JOIN suscriptor s ON s.id = p.suscriptor_id
                          WHERE p.codigo = %s AND s.numero_documento = %s
                            AND s.numero_documento NOT LIKE 'PEND-%%'""", (codigo, documento))
            # Los documentos "PEND-0001" son provisionales (carga de ZoftKrates) y fáciles de adivinar
            if not p:
                limitador.fallo(f"pip:{ip}")
                limitador.fallo(f"pcod:{codigo}")
                error = "No encontramos un predio con ese código y documento."
            else:
                session["portal_predio"] = p["id"]
    predio_id = session.get("portal_predio")
    if predio_id:
        p = db.uno("""SELECT p.id, p.codigo, p.direccion, s.nombre FROM predio p
                      JOIN suscriptor s ON s.id = p.suscriptor_id WHERE p.id = %s""", (predio_id,))
        facturas = db.todos(
            """SELECT f.id, f.numero, pe.periodo, f.consumo_m3, f.total_periodo, f.total_a_pagar,
                      f.fecha_vencimiento, COALESCE(v.saldo, 0) AS saldo
               FROM factura f JOIN periodo pe ON pe.id = f.periodo_id LEFT JOIN v_factura_saldo v ON v.id = f.id
               WHERE f.predio_id = %s AND f.estado = 'emitida' ORDER BY pe.periodo DESC LIMIT 12""", (predio_id,))
        # La deuda es la misma que ve caja (todas las facturas, no solo las 12 que se muestran)
        deuda = deuda_predio(p["id"])
        pagos = db.todos(
            f"""SELECT pg.fecha, pg.numero_recibo, pg.valor, pg.deuda_despues, {SQL_TIPO_PAGO} AS tipo
                FROM pago pg WHERE pg.predio_id = %s AND pg.estado = 'aplicado'
                ORDER BY pg.fecha DESC, pg.id DESC LIMIT 12""", (p["id"],))
        datos = {"p": p, "facturas": facturas, "deuda": deuda, "pagos": pagos,
                 "pago": datos_pago(parametros(), p["codigo"])}
    return render_template("portal/inicio.html", datos=datos, error=error, P=parametros())


@bp.route("/salir")
def salir():
    session.pop("portal_predio", None)
    return redirect(url_for(".inicio"))


@bp.route("/factura/<int:factura_id>.pdf")
def factura(factura_id):
    f = factura_completa(factura_id)
    if not f or f["predio_id"] != session.get("portal_predio") or f["estado"] != "emitida":
        abort(404)
    return Response(pdf_facturas([f], parametros()), mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=factura_{f['numero']}.pdf"})


@bp.route("/qr-pago")
def qr_pago():
    pago = datos_pago(parametros())
    if not pago or not pago["qr"]:
        abort(404)
    return send_file(pago["qr"], max_age=300)

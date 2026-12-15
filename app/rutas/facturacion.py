"""Liquidación del periodo, consulta, PDF y anulación de facturas."""
from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from .. import db
from ..pdf.factura import pdf_facturas
from ..servicios import ErrorNegocio
from ..servicios.facturacion import anular_factura, factura_completa, liquidar_periodo, refacturar, vista_previa
from ..servicios.general import parametros
from ..servicios import prefacturacion as pre
from . import entero, paginar, rol

bp = Blueprint("facturacion", __name__, url_prefix="/facturacion")


@bp.route("/")
def lista():
    periodo_id = entero(request.args.get("periodo"))
    q = request.args.get("q", "").strip()
    pagina, desde, cuantos = paginar(request.args.get("pagina"))
    periodos = db.todos("SELECT * FROM periodo ORDER BY periodo DESC")
    if periodo_id is None and periodos:
        liquidados = [p for p in periodos if p["estado"] == "liquidado"]
        periodo_id = liquidados[0]["id"] if liquidados else None
    filtros, params = ["f.periodo_id = %s"], [periodo_id]
    if q:
        filtros.append("(f.suscriptor_nombre LIKE %s OR f.numero = %s OR p.codigo = %s OR f.direccion LIKE %s)")
        params += [f"%{q}%", entero(q, -1), q, f"%{q}%"]
    where = " AND ".join(filtros)
    total = db.valor(f"SELECT COUNT(*) FROM factura f JOIN predio p ON p.id = f.predio_id WHERE {where}", params)
    facturas = db.todos(
        f"""SELECT f.*, p.codigo, COALESCE(v.saldo, 0) AS saldo FROM factura f
            JOIN predio p ON p.id = f.predio_id LEFT JOIN v_factura_saldo v ON v.id = f.id
            WHERE {where} ORDER BY f.numero LIMIT %s OFFSET %s""", params + [cuantos, desde])
    totales = db.uno(f"""SELECT COUNT(*) AS n, COALESCE(SUM(f.total_periodo), 0) AS valor,
                                COALESCE(SUM(f.consumo_m3), 0) AS m3
                         FROM factura f JOIN predio p ON p.id = f.predio_id
                         WHERE {where} AND f.estado = 'emitida'""", params)
    return render_template("facturacion/lista.html", facturas=facturas, periodos=periodos, periodo_id=periodo_id,
                           q=q, totales=totales, pagina=pagina, paginas=max(1, -(-total // cuantos)))


@bp.route("/liquidar/<int:periodo_id>", methods=["GET", "POST"])
@rol("admin", "facturacion")
def liquidar(periodo_id):
    pe, problemas = vista_previa(periodo_id)
    pendientes_revision = 0
    cambios = []
    if pe["estado"] == "abierto" and not problemas:
        motivo, cambios = pre.verificar_confirmada(periodo_id)
        if motivo:
            pendientes_revision = 1
            problemas = [motivo]
    if request.method == "POST":
        if pendientes_revision:
            raise ErrorNegocio(problemas[0] + " Confírmela en la pre-facturación antes de liquidar.")
        if problemas:
            raise ErrorNegocio(" ".join(problemas))
        if cambios and request.form.get("acepto_cambios") != "1":
            raise ErrorNegocio(f"Desde la confirmación cambió el total a pagar de {len(cambios)} facturas por pagos o "
                               "abonos registrados. Revíselas en esta pantalla y marque la casilla para continuar.")
        # Se emite con la fecha que se revisó y confirmó en la pre-facturación (no se puede cambiar aquí)
        n = liquidar_periodo(periodo_id, pre.confirmacion(periodo_id)["fecha_emision"])
        if cambios:
            from ..servicios.general import auditar
            auditar("liquidar_con_cambios", f"Periodo {pe['periodo']}: {len(cambios)} facturas con total distinto "
                                            "al confirmado por pagos posteriores: "
                                            + ", ".join(f"{c['codigo']} {c['confirmado']}->{c['ahora']}" for c in cambios[:30]))
            db.con().commit()
        flash(f"¡Periodo liquidado! Se generaron {n} facturas."
              + (f" {len(cambios)} salieron con un total distinto al confirmado por pagos o abonos recibidos después."
                 if cambios else ""), "ok")
        return redirect(url_for(".lista", periodo=periodo_id))
    from ..core.cartera import fechas_factura
    from ..servicios.general import param_int
    conf = pre.confirmacion(periodo_id) if pe["estado"] == "abierto" else None
    fechas = fechas_factura(pe["periodo"], param_int("dia_vencimiento", 15), param_int("dias_recargo", 15),
                            conf["fecha_emision"] if conf else None)
    estimado = db.uno(
        """SELECT COUNT(*) AS n, COALESCE(SUM(consumo_facturado), 0) AS m3,
                  SUM(metodo = 'promedio') AS promedio, SUM(metodo = 'ajustado') AS ajustado
           FROM lectura WHERE periodo_id = %s AND estado = 'aprobada'""", (periodo_id,))
    return render_template("facturacion/liquidar.html", pe=pe, problemas=problemas, fechas=fechas, estimado=estimado,
                           pendientes_revision=pendientes_revision, cambios=cambios, conf=conf,
                           total_cambios=sum(c["diferencia"] for c in cambios))


def _emision_elegida(conf):
    """La fecha de emisión que se está revisando: la de la pantalla (?emision=) o, si no, la confirmada.
    La pantalla y el PDF borrador usan siempre esta misma fecha."""
    try:
        emision = date.fromisoformat(request.args["emision"]) if request.args.get("emision") else None
    except ValueError:
        emision = None
    if emision is None and conf:
        emision = conf["fecha_emision"]
    return emision


@bp.route("/prefacturacion/<int:periodo_id>")
@rol("admin", "facturacion")
def prefacturacion(periodo_id):
    """Cómo quedaría cada factura del periodo, con alertas para revisar antes de liquidar."""
    conf = pre.confirmacion(periodo_id)
    emision = _emision_elegida(conf)
    pe, prefacturas, problemas, _ = pre.simular(periodo_id, emision=emision)
    res = pre.resumen(prefacturas)
    ver = request.args.get("ver", "alertas")
    ruta = entero(request.args.get("ruta"))
    q = request.args.get("q", "").strip().lower()
    lista = prefacturas
    if ver == "alertas":
        lista = [f for f in lista if f["nivel"] in (pre.ROJA, pre.AMBAR)]
    elif ver == "sin_revisar":
        lista = [f for f in lista if f["nivel"] == pre.ROJA and not f["revision"]]
    elif ver == "revisadas":
        lista = [f for f in lista if f["revision"]]
    if ruta:
        lista = [f for f in lista if f["ruta_id"] == ruta]
    if q:
        lista = [f for f in lista if q in f["suscriptor_nombre"].lower() or q == f["codigo"] or q in f["direccion"].lower()]
    orden = {pre.ROJA: 0, pre.AMBAR: 1}
    lista = sorted(lista, key=lambda f: (bool(f["revision"]), orden.get(f["nivel"], 2)))
    rutas = db.todos("SELECT id, nombre FROM ruta ORDER BY id")
    if conf and conf["huella"] != pre.huella(prefacturas, pe["emision"]):
        pre.anular_confirmacion(periodo_id)
        flash("Algo cambió después de confirmar la pre-facturación: hay que revisarla y confirmarla otra vez.", "aviso")
        conf = None
    return render_template("facturacion/prefacturacion.html", pe=pe, lista=lista, res=res, problemas=problemas,
                           ver=ver, ruta=ruta, q=q, rutas=rutas, conf=conf,
                           motivos=pre.motivos_para_no_confirmar(prefacturas, problemas))


@bp.route("/prefacturacion/<int:periodo_id>/confirmar", methods=["POST"])
@rol("admin", "facturacion")
def confirmar_prefacturacion(periodo_id):
    if request.form.get("deshacer"):
        pre.anular_confirmacion(periodo_id)
        flash("Se quitó la confirmación de la pre-facturación.", "ok")
    else:
        try:
            emision = date.fromisoformat(request.form.get("emision", ""))
        except ValueError:
            emision = None
        res = pre.confirmar(periodo_id, emision)
        flash(f"Pre-facturación confirmada: {res['n']} facturas. Ya se puede liquidar el periodo.", "ok")
    return redirect(url_for(".prefacturacion", periodo_id=periodo_id))


@bp.route("/prefacturacion/<int:periodo_id>/revisar", methods=["POST"])
@rol("admin", "facturacion")
def revisar_prefactura(periodo_id):
    predio_id = entero(request.form.get("predio_id"))
    if request.form.get("quitar"):
        pre.quitar_revision(periodo_id, predio_id)
        db.con().commit()
        flash("Se quitó la marca de revisada.", "ok")
    else:
        pre.marcar_revisada(periodo_id, predio_id, request.form.get("nota"))
        flash("Pre-factura marcada como revisada.", "ok")
    return redirect(request.referrer or url_for(".prefacturacion", periodo_id=periodo_id))


@bp.route("/prefacturacion/<int:periodo_id>/pdf")
@rol("admin", "facturacion")
def prefacturacion_pdf(periodo_id):
    """Borrador en PDF: de un predio (?predio=ID) o de todas las que tienen alerta (?alertas=1) o todas."""
    predio = entero(request.args.get("predio"))
    emision = _emision_elegida(pre.confirmacion(periodo_id))
    if predio:
        elegidos = [predio]
    elif request.args.get("alertas"):
        _, prefacturas, _, _ = pre.simular(periodo_id, emision=emision)
        elegidos = [f["predio_id"] for f in prefacturas if f["nivel"] in (pre.ROJA, pre.AMBAR)] or [-1]
    else:
        elegidos = []
    _, _, _, contenido = pre.simular(periodo_id, pdf_de=elegidos, emision=emision)
    if not contenido:
        raise ErrorNegocio("No hay pre-facturas para mostrar.")
    return Response(contenido, mimetype="application/pdf",
                    headers={"Content-Disposition": "inline; filename=prefacturas.pdf"})


@bp.route("/<int:factura_id>")
def ver(factura_id):
    f = factura_completa(factura_id)
    if not f:
        raise ErrorNegocio("La factura no existe.")
    aplicaciones = db.todos(
        """SELECT pa.valor, pg.numero_recibo, pg.fecha, pg.estado, pg.id AS pago_id FROM pago_aplicacion pa
           JOIN pago pg ON pg.id = pa.pago_id WHERE pa.factura_id = %s ORDER BY pg.fecha""", (factura_id,))
    return render_template("facturacion/ver.html", f=f, aplicaciones=aplicaciones)


@bp.route("/<int:factura_id>/pdf")
def pdf(factura_id):
    f = factura_completa(factura_id)
    if not f:
        raise ErrorNegocio("La factura no existe.")
    contenido = pdf_facturas([f], parametros())
    return Response(contenido, mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=factura_{f['numero']}.pdf"})


@bp.route("/periodo/<int:periodo_id>/pdf")
def pdf_periodo(periodo_id):
    """Todas las facturas del periodo en un solo PDF, en orden de ruta, para imprimir."""
    ruta = entero(request.args.get("ruta"))
    sql = """SELECT f.id FROM factura f JOIN predio p ON p.id = f.predio_id
             WHERE f.periodo_id = %s AND f.estado = 'emitida'"""
    params = [periodo_id]
    if ruta:
        sql += " AND p.ruta_id = %s"
        params.append(ruta)
    ids = [r["id"] for r in db.todos(sql + " ORDER BY p.ruta_id, p.orden_ruta", params)]
    if not ids:
        raise ErrorNegocio("No hay facturas para imprimir en ese periodo.")
    contenido = pdf_facturas([factura_completa(i) for i in ids], parametros())
    pe = db.uno("SELECT periodo FROM periodo WHERE id = %s", (periodo_id,))
    return Response(contenido, mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=facturas_{pe['periodo']}.pdf"})


@bp.route("/<int:factura_id>/anular", methods=["POST"])
@rol("admin")
def anular(factura_id):
    anular_factura(factura_id, request.form.get("motivo", ""))
    flash("Factura anulada.", "ok")
    return redirect(url_for(".ver", factura_id=factura_id))


@bp.route("/<int:factura_id>/corregir", methods=["POST"])
@rol("admin", "facturacion")
def corregir(factura_id):
    f = request.form
    consumo = entero(f.get("consumo"))
    if consumo is None:
        raise ErrorNegocio("Escriba el consumo correcto en m³.")
    motivo = (f.get("motivo") or "").strip()
    if len(motivo) < 5:
        raise ErrorNegocio("Escriba el motivo de la corrección.")
    nuevo, aviso = refacturar(factura_id, consumo, motivo, entero(f.get("lectura_actual")))
    flash("Factura corregida: la anterior quedó anulada y se generó una nueva.", "ok")
    if aviso:
        flash(aviso, "aviso")
    return redirect(url_for(".ver", factura_id=nuevo))

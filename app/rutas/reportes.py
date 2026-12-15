"""Reportes con exportación a CSV (se abre en Excel)."""
import csv
import io
from datetime import date, timedelta

from flask import Blueprint, Response, render_template, request

from .. import db
from ..servicios.pagos import MEDIOS, SQL_TIPO_PAGO, TIPOS_PAGO
from . import entero, rol

bp = Blueprint("reportes", __name__, url_prefix="/reportes")


def _csv(nombre, columnas, filas):
    salida = io.StringIO()
    salida.write("﻿")  # para que Excel lea bien las tildes
    w = csv.writer(salida, delimiter=";")
    w.writerow([titulo for _, titulo in columnas])
    for f in filas:
        w.writerow([f.get(c, "") for c, _ in columnas])
    return Response(salida.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={nombre}.csv"})


REPORTES = {
    "facturacion": "Facturación por periodo y ruta",
    "recaudo": "Recaudo por fechas y medio de pago",
    "pagos": "Pagos y abonos uno por uno",
    "cartera": "Cartera por antigüedad",
    "consumos": "Consumo suntuario del periodo",
    "auditoria": "Registro de auditoría",
}


@bp.route("/")
def inicio():
    return render_template("reportes/inicio.html", reportes=REPORTES)


@bp.route("/contable")
@rol("admin", "facturacion")
def contable():
    """Informe para la contadora: mensual o anual, en pantalla, para imprimir o en Excel."""
    from ..servicios import contable as ct
    from ..servicios.general import parametros
    hoy = date.today()
    tipo = request.args.get("tipo", "mes")
    if tipo == "anio":
        anio = entero(request.args.get("anio")) or hoy.year
        inf = ct.informe_anio(anio)
        nombre_archivo = f"informe_contable_{anio}"
    else:
        try:
            anio, mes = map(int, (request.args.get("mes") or "").split("-"))
            date(anio, mes, 1)
        except ValueError:
            primero = hoy.replace(day=1)
            anterior = primero - timedelta(days=1)
            anio, mes = (hoy.year, hoy.month) if hoy.day > 25 else (anterior.year, anterior.month)
        inf = ct.informe_mes(anio, mes)
        nombre_archivo = f"informe_contable_{anio}-{mes:02d}"
    if request.args.get("excel"):
        try:
            import openpyxl  # noqa: F401
        except ImportError:
            from ..servicios import ErrorNegocio
            raise ErrorNegocio("Falta la librería del Excel (openpyxl). Cierre el programa y ábralo de nuevo con "
                               "internet: se instala sola al arrancar. Si no, ejecute instalar.bat.")
        return Response(ct.excel(inf, parametros()),
                        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename={nombre_archivo}.xlsx"})
    anios = list(range(hoy.year, hoy.year - 6, -1))
    return render_template("reportes/contable.html", inf=inf, tipo=tipo, anio=anio,
                           mes=f"{anio}-{mes:02d}" if tipo != "anio" else hoy.strftime("%Y-%m"), anios=anios)


@bp.route("/contable/cierre", methods=["POST"])
@rol("admin")
def cierre_contable():
    from flask import flash, redirect, url_for
    from ..servicios import contable as ct
    anio, mes = map(int, request.form["mes"].split("-"))
    if request.form.get("reabrir"):
        ct.reabrir_mes(anio, mes)
        flash("Se reabrió el mes: sus cifras vuelven a mostrar el estado actual.", "aviso")
    else:
        ct.cerrar_mes(anio, mes)
        flash("Mes cerrado. Sus cifras ya no cambian; lo que se corrija después saldrá como ajuste el mes siguiente.",
              "ok")
    return redirect(url_for(".contable", tipo="mes", mes=f"{anio}-{mes:02d}"))


@bp.route("/<nombre>")
def ver(nombre):
    if nombre not in REPORTES:
        return ("Reporte no existe", 404)
    periodos = db.todos("SELECT * FROM periodo WHERE estado = 'liquidado' ORDER BY periodo DESC")
    periodo_id = entero(request.args.get("periodo")) or (periodos[0]["id"] if periodos else None)
    hoy = date.today()
    desde = request.args.get("desde") or hoy.replace(day=1).isoformat()
    hasta = request.args.get("hasta") or hoy.isoformat()
    columnas, filas, totales = [], [], {}

    if nombre == "facturacion":
        columnas = [("ruta", "Ruta"), ("clase", "Clase de uso"), ("facturas", "Facturas"), ("m3", "m³"),
                    ("promedio", "Por promedio"), ("valor", "Valor facturado")]
        filas = db.todos(
            """SELECT f.ruta_nombre AS ruta, f.clase_uso_texto AS clase, COUNT(*) AS facturas,
                      SUM(f.consumo_m3) AS m3, SUM(f.metodo_consumo = 'promedio') AS promedio,
                      SUM(f.total_periodo) AS valor
               FROM factura f WHERE f.periodo_id = %s AND f.estado = 'emitida'
               GROUP BY f.ruta_nombre, f.clase_uso_texto ORDER BY f.ruta_nombre""", (periodo_id,))
        totales = {"facturas": sum(f["facturas"] for f in filas), "m3": sum(f["m3"] for f in filas),
                   "valor": sum(f["valor"] for f in filas)}
    elif nombre == "recaudo":
        columnas = [("fecha", "Fecha"), ("medio", "Medio"), ("pagos", "Pagos"), ("totales", "Pagos totales"),
                    ("abonos", "Abonos"), ("valor_abonos", "Valor en abonos"), ("valor", "Valor")]
        filas = db.todos(
            f"""SELECT pg.fecha, pg.medio, COUNT(*) AS pagos,
                       SUM(({SQL_TIPO_PAGO}) IN ('total', 'anticipado')) AS totales,
                       SUM(({SQL_TIPO_PAGO}) = 'abono') AS abonos,
                       COALESCE(SUM(CASE WHEN ({SQL_TIPO_PAGO}) = 'abono' THEN pg.valor END), 0) AS valor_abonos,
                       SUM(pg.valor) AS valor FROM pago pg
               WHERE pg.estado = 'aplicado' AND pg.fecha BETWEEN %s AND %s
               GROUP BY pg.fecha, pg.medio ORDER BY pg.fecha, pg.medio""", (desde, hasta))
        for f in filas:
            f["medio"] = MEDIOS.get(f["medio"], f["medio"])
        totales = {k: sum(f[k] or 0 for f in filas) for k in ("pagos", "totales", "abonos", "valor_abonos", "valor")}
    elif nombre == "pagos":
        columnas = [("fecha", "Fecha"), ("numero_recibo", "Recibo"), ("codigo", "Predio"), ("nombre", "Suscriptor"),
                    ("tipo", "Tipo"), ("medio", "Medio"), ("valor", "Valor"), ("deuda_despues", "Queda debiendo")]
        filas = db.todos(
            f"""SELECT pg.fecha, pg.numero_recibo, p.codigo, s.nombre, {SQL_TIPO_PAGO} AS tipo, pg.medio, pg.valor,
                       pg.deuda_despues
                FROM pago pg JOIN predio p ON p.id = pg.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
                WHERE pg.estado = 'aplicado' AND pg.fecha BETWEEN %s AND %s
                ORDER BY pg.fecha, pg.numero_recibo""", (desde, hasta))
        for f in filas:
            f["tipo"] = TIPOS_PAGO.get(f["tipo"], "")
            f["medio"] = MEDIOS.get(f["medio"], f["medio"])
        totales = {"valor": sum(f["valor"] for f in filas)}
    elif nombre == "cartera":
        columnas = [("codigo", "Código"), ("nombre", "Suscriptor"), ("direccion", "Dirección"), ("ruta", "Ruta"),
                    ("facturas_vencidas", "Facturas vencidas"), ("deuda", "Deuda"), ("acuerdo", "Acuerdo vigente")]
        filas = db.todos(
            """SELECT p.codigo, s.nombre, p.direccion, r.nombre AS ruta, c.facturas_vencidas, c.deuda,
                      IF(EXISTS(SELECT 1 FROM acuerdo_pago a WHERE a.predio_id = p.id AND a.estado = 'vigente'),
                         'Sí', 'No') AS acuerdo
               FROM v_cartera_predio c JOIN predio p ON p.id = c.predio_id
               JOIN suscriptor s ON s.id = p.suscriptor_id JOIN ruta r ON r.id = p.ruta_id
               ORDER BY c.facturas_vencidas DESC, c.deuda DESC""")
        totales = {"deuda": sum(f["deuda"] for f in filas)}
        edades = {}
        for f in filas:
            k = "3 o más" if f["facturas_vencidas"] >= 3 else str(f["facturas_vencidas"])
            e = edades.setdefault(k, {"predios": 0, "deuda": 0})
            e["predios"] += 1
            e["deuda"] += f["deuda"]
        totales["edades"] = edades
    elif nombre == "consumos":
        # Suntuario = lo que pasa del límite complementario de la tarifa con que se facturó (no del básico):
        # se toma del renglón "Consumo suntuario" de cada factura, así el reporte cuadra con lo cobrado.
        columnas = [("codigo", "Código"), ("nombre", "Suscriptor"), ("direccion", "Dirección"), ("ruta", "Ruta"),
                    ("consumo_m3", "Consumo m³"), ("limite", "Suntuario desde (m³)"), ("m3_suntuario", "m³ suntuarios"),
                    ("metodo_consumo", "Método"), ("total_periodo", "Valor")]
        filas = db.todos(
            """SELECT p.codigo, f.suscriptor_nombre AS nombre, f.direccion, f.ruta_nombre AS ruta,
                      f.consumo_m3, t.limite_complementario_m3 + 1 AS limite,
                      d.cantidad AS m3_suntuario, f.metodo_consumo, f.total_periodo
               FROM factura f JOIN predio p ON p.id = f.predio_id JOIN tarifa t ON t.id = f.tarifa_id
               JOIN factura_detalle d ON d.factura_id = f.id AND d.concepto = 'consumo_suntuario' AND d.cantidad > 0
               WHERE f.periodo_id = %s AND f.estado = 'emitida'
               ORDER BY f.consumo_m3 DESC""", (periodo_id,))
    elif nombre == "auditoria":
        columnas = [("creado_en", "Fecha"), ("usuario", "Usuario"), ("accion", "Acción"), ("detalle", "Detalle")]
        filas = db.todos(
            """SELECT a.creado_en, COALESCE(u.usuario, '-') AS usuario, a.accion, a.detalle FROM auditoria a
               LEFT JOIN usuario u ON u.id = a.usuario_id
               WHERE DATE(a.creado_en) BETWEEN %s AND %s ORDER BY a.id DESC LIMIT 2000""", (desde, hasta))

    if request.args.get("formato") == "csv":
        return _csv(f"reporte_{nombre}", columnas, filas)
    return render_template("reportes/ver.html", nombre=nombre, titulo=REPORTES[nombre], columnas=columnas,
                           filas=filas, totales=totales, periodos=periodos, periodo_id=periodo_id,
                           desde=desde, hasta=hasta)

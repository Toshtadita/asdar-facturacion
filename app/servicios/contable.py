"""Informe para la contadora: mensual o anual.

Se calcula con las facturas vigentes (las anuladas se muestran aparte) y los pagos aplicados.
La cuenta de cartera siempre cuadra:  cartera al inicio + facturado - recaudo aplicado = cartera al cierre.
"""
import calendar
import io
from datetime import date, timedelta
from decimal import Decimal

from .. import db
from .pagos import MEDIOS, SQL_TIPO_PAGO

CONCEPTOS = {
    "cargo_fijo": "Cargo fijo",
    "consumo_basico": "Consumo básico",
    "consumo_complementario": "Consumo complementario",
    "consumo_suntuario": "Consumo suntuario",
    "interes_mora": "Intereses de mora",
    "reconexion": "Reconexión",
    "cuota_medidor": "Cuotas de medidor",
    "otro": "Otros cargos",
}
MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
         "Octubre", "Noviembre", "Diciembre"]
CERO = Decimal(0)


def _d(v):
    return Decimal(v or 0)


def cartera_al(fecha):
    """Lo que deben los suscriptores al final del día `fecha`."""
    facturado = _d(db.valor("SELECT SUM(total_periodo) FROM factura WHERE estado = 'emitida' AND fecha_emision <= %s",
                            (fecha,)))
    aplicado = _d(db.valor(
        """SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
           JOIN factura f ON f.id = pa.factura_id
           WHERE p.estado = 'aplicado' AND p.fecha <= %s AND f.estado = 'emitida' AND f.fecha_emision <= %s""",
        (fecha, fecha)))
    return facturado - aplicado


def saldo_a_favor_al(fecha):
    """Plata recibida que todavía no se ha aplicado a ninguna factura (anticipos)."""
    recibido = _d(db.valor("SELECT SUM(valor) FROM pago WHERE estado = 'aplicado' AND fecha <= %s", (fecha,)))
    aplicado = _d(db.valor(
        """SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
           JOIN factura f ON f.id = pa.factura_id
           WHERE p.estado = 'aplicado' AND p.fecha <= %s AND f.fecha_emision <= %s""", (fecha, fecha)))
    return max(recibido - aplicado, CERO)


def cartera_por_edades(fecha):
    filas = db.todos(
        """SELECT f.id, f.fecha_vencimiento,
                  f.total_periodo - COALESCE((SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
                                              WHERE pa.factura_id = f.id AND p.estado = 'aplicado' AND p.fecha <= %s), 0)
                    AS saldo
           FROM factura f WHERE f.estado = 'emitida' AND f.fecha_emision <= %s""", (fecha, fecha))
    rangos = [("Sin vencer", None, 0), ("1 a 30 días", 1, 30), ("31 a 60 días", 31, 60),
              ("61 a 90 días", 61, 90), ("Más de 90 días", 91, None)]
    edades = {r[0]: {"rango": r[0], "facturas": 0, "valor": CERO} for r in rangos}
    for f in filas:
        if f["saldo"] <= 0:
            continue
        dias = (fecha - f["fecha_vencimiento"]).days
        for nombre, desde, hasta in rangos:
            if (desde is None and dias <= 0) or (desde is not None and dias >= desde and (hasta is None or dias <= hasta)):
                edades[nombre]["facturas"] += 1
                edades[nombre]["valor"] += f["saldo"]
                break
    return list(edades.values())


def _facturacion(desde, hasta):
    conceptos = {r["concepto"]: r for r in db.todos(
        """SELECT d.concepto, SUM(d.valor) AS valor FROM factura_detalle d JOIN factura f ON f.id = d.factura_id
           WHERE f.estado = 'emitida' AND f.fecha_emision BETWEEN %s AND %s GROUP BY d.concepto""", (desde, hasta))}
    por_concepto = [{"concepto": nombre, "valor": _d(conceptos.get(c, {}).get("valor"))}
                    for c, nombre in CONCEPTOS.items() if c in conceptos]
    por_clase = db.todos(
        """SELECT clase_uso_texto AS clase, COUNT(*) AS facturas, SUM(consumo_m3) AS m3, SUM(total_periodo) AS valor
           FROM factura WHERE estado = 'emitida' AND fecha_emision BETWEEN %s AND %s
           GROUP BY clase_uso_texto ORDER BY clase_uso_texto""", (desde, hasta))
    resumen = db.uno(
        """SELECT COUNT(*) AS facturas, COALESCE(SUM(consumo_m3), 0) AS m3, COALESCE(SUM(total_periodo), 0) AS valor,
                  MIN(numero) AS desde_numero, MAX(numero) AS hasta_numero
           FROM factura WHERE estado = 'emitida' AND fecha_emision BETWEEN %s AND %s""", (desde, hasta))
    anuladas = db.todos(
        """SELECT f.numero, f.fecha_emision, s.nombre, f.total_periodo, f.motivo_anulacion
           FROM factura f JOIN predio p ON p.id = f.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           WHERE f.estado = 'anulada' AND f.fecha_emision BETWEEN %s AND %s ORDER BY f.numero""", (desde, hasta))
    return resumen, por_concepto, por_clase, anuladas


def _recaudo(desde, hasta):
    por_medio = db.todos(
        """SELECT medio, COUNT(*) AS pagos, SUM(valor) AS valor FROM pago
           WHERE estado = 'aplicado' AND fecha BETWEEN %s AND %s GROUP BY medio ORDER BY medio""", (desde, hasta))
    for f in por_medio:
        f["medio"] = MEDIOS.get(f["medio"], f["medio"])
    por_tipo = db.uno(
        f"""SELECT COALESCE(SUM(({SQL_TIPO_PAGO}) = 'abono'), 0) AS abonos,
                   COALESCE(SUM(CASE WHEN ({SQL_TIPO_PAGO}) = 'abono' THEN pg.valor END), 0) AS valor_abonos,
                   COALESCE(SUM(({SQL_TIPO_PAGO}) IN ('total', 'anticipado')), 0) AS totales,
                   COALESCE(SUM(CASE WHEN ({SQL_TIPO_PAGO}) IN ('total', 'anticipado') THEN pg.valor END), 0) AS valor_totales
            FROM pago pg WHERE pg.estado = 'aplicado' AND pg.fecha BETWEEN %s AND %s""", (desde, hasta))
    recibos = db.uno(
        """SELECT MIN(numero_recibo) AS desde_numero, MAX(numero_recibo) AS hasta_numero FROM pago
           WHERE fecha BETWEEN %s AND %s""", (desde, hasta))
    anulados = db.todos(
        """SELECT pg.numero_recibo, pg.fecha, s.nombre, pg.valor, pg.motivo_anulacion
           FROM pago pg JOIN predio p ON p.id = pg.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           WHERE pg.estado = 'anulado' AND pg.fecha BETWEEN %s AND %s ORDER BY pg.numero_recibo""", (desde, hasta))
    return por_medio, por_tipo, recibos, anulados


def _movimiento(desde, hasta):
    """Cartera al inicio + facturado - recaudo aplicado = cartera al cierre (siempre cuadra)."""
    inicio = cartera_al(desde - timedelta(days=1))
    cierre = cartera_al(hasta)
    facturado = _d(db.valor("""SELECT SUM(total_periodo) FROM factura WHERE estado = 'emitida'
                               AND fecha_emision BETWEEN %s AND %s""", (desde, hasta)))
    recaudado = _d(db.valor("SELECT SUM(valor) FROM pago WHERE estado = 'aplicado' AND fecha BETWEEN %s AND %s",
                            (desde, hasta)))
    aplicado = inicio + facturado - cierre
    favor_inicio = saldo_a_favor_al(desde - timedelta(days=1))
    favor_cierre = saldo_a_favor_al(hasta)
    return {"cartera_inicio": inicio, "facturado": facturado, "aplicado": aplicado, "cartera_cierre": cierre,
            "recaudado": recaudado, "favor_inicio": favor_inicio, "favor_cierre": favor_cierre}


def informe_mes(anio, mes):
    desde = date(anio, mes, 1)
    hasta = date(anio, mes, calendar.monthrange(anio, mes)[1])
    fac, conceptos, clases, anuladas = _facturacion(desde, hasta)
    medios, tipos, recibos, pagos_anulados = _recaudo(desde, hasta)
    return {
        "tipo": "mes", "titulo": f"{MESES[mes]} de {anio}", "desde": desde, "hasta": hasta,
        "facturacion": fac, "conceptos": conceptos, "clases": clases, "facturas_anuladas": anuladas,
        "medios": medios, "tipos": tipos, "recibos": recibos, "pagos_anulados": pagos_anulados,
        "movimiento": _movimiento(desde, hasta), "edades": cartera_por_edades(hasta),
    }


def informe_anio(anio):
    meses = []
    hoy = date.today()
    for mes in range(1, 13):
        desde = date(anio, mes, 1)
        if desde > hoy:
            break
        hasta = date(anio, mes, calendar.monthrange(anio, mes)[1])
        fac = db.uno("""SELECT COUNT(*) AS facturas, COALESCE(SUM(consumo_m3), 0) AS m3 FROM factura
                        WHERE estado = 'emitida' AND fecha_emision BETWEEN %s AND %s""", (desde, hasta))
        mov = _movimiento(desde, hasta)
        meses.append({"mes": MESES[mes], "facturas": fac["facturas"], "m3": fac["m3"], **mov})
    desde, hasta = date(anio, 1, 1), date(anio, 12, 31)
    fac, conceptos, clases, anuladas = _facturacion(desde, hasta)
    medios, tipos, recibos, pagos_anulados = _recaudo(desde, hasta)
    fin = min(hasta, hoy)
    return {
        "tipo": "anio", "titulo": f"Año {anio}", "desde": desde, "hasta": fin, "meses": meses,
        "facturacion": fac, "conceptos": conceptos, "clases": clases, "facturas_anuladas": anuladas,
        "medios": medios, "tipos": tipos, "recibos": recibos, "pagos_anulados": pagos_anulados,
        "movimiento": _movimiento(desde, fin), "edades": cartera_por_edades(fin),
    }


# ---------------------------------------------------------------- Excel
def excel(inf, P):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    azul, claro = "1C4587", "E8F0FB"
    titulo_f = Font(name="Arial", size=14, bold=True, color=azul)
    enc_f = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    enc_fill = PatternFill("solid", fgColor=azul)
    total_fill = PatternFill("solid", fgColor=claro)
    normal = Font(name="Arial", size=10)
    negrita = Font(name="Arial", size=10, bold=True)
    linea = Border(bottom=Side(style="thin", color="D6E0E8"))
    PESOS = '"$" #,##0'
    wb = Workbook()

    def hoja(nombre, primera=False):
        ws = wb.active if primera else wb.create_sheet()
        ws.title = nombre
        ws["A1"] = P.get("empresa_nombre", "ASDAR")
        ws["A1"].font = titulo_f
        ws["A2"] = f"NIT {P.get('empresa_nit', '')}  ·  Informe contable: {inf['titulo']}  " \
                   f"({inf['desde'].strftime('%d/%m/%Y')} a {inf['hasta'].strftime('%d/%m/%Y')})"
        ws["A2"].font = Font(name="Arial", size=9, color="5A6B7D")
        ws.sheet_view.showGridLines = False
        return ws

    def tabla(ws, fila, titulo, columnas, filas, totales=None):
        """columnas: [(clave, título, formato)] formato: 'pesos' | 'num' | None."""
        ws.cell(fila, 1, titulo).font = Font(name="Arial", size=11, bold=True, color=azul)
        fila += 1
        for i, (_, t, _) in enumerate(columnas, 1):
            c = ws.cell(fila, i, t)
            c.font, c.fill = enc_f, enc_fill
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for f in filas:
            fila += 1
            for i, (k, _, fmt) in enumerate(columnas, 1):
                v = f.get(k)
                if isinstance(v, Decimal):
                    v = float(v)
                c = ws.cell(fila, i, v)
                c.font, c.border = normal, linea
                if fmt == "pesos":
                    c.number_format = PESOS
                elif fmt == "num":
                    c.number_format = "#,##0"
                elif fmt == "fecha":
                    c.number_format = "DD/MM/YYYY"
        if totales:
            fila += 1
            for i, (k, _, fmt) in enumerate(columnas, 1):
                v = totales.get(k, "")
                c = ws.cell(fila, i, float(v) if isinstance(v, Decimal) else v)
                c.font, c.fill = negrita, total_fill
                if fmt == "pesos":
                    c.number_format = PESOS
                elif fmt == "num":
                    c.number_format = "#,##0"
        return fila + 2

    def anchos(ws, valores):
        for i, a in enumerate(valores, 1):
            ws.column_dimensions[get_column_letter(i)].width = a

    mov = inf["movimiento"]
    # 1. Resumen
    ws = hoja("Resumen", primera=True)
    filas = [
        {"c": "Cartera al inicio", "v": mov["cartera_inicio"]},
        {"c": "(+) Facturado en el periodo", "v": mov["facturado"]},
        {"c": "(-) Recaudo aplicado a facturas", "v": mov["aplicado"]},
        {"c": "(=) Cartera al cierre", "v": mov["cartera_cierre"]},
    ]
    f = tabla(ws, 4, "Movimiento de la cartera", [("c", "Concepto", None), ("v", "Valor", "pesos")], filas)
    filas = [
        {"c": "Total recaudado (recibos de caja)", "v": mov["recaudado"]},
        {"c": "Saldos a favor (anticipos) al inicio", "v": mov["favor_inicio"]},
        {"c": "Saldos a favor (anticipos) al cierre", "v": mov["favor_cierre"]},
    ]
    f = tabla(ws, f, "Recaudo y anticipos", [("c", "Concepto", None), ("v", "Valor", "pesos")], filas)
    filas = [
        {"c": "Facturas emitidas", "v": inf["facturacion"]["facturas"]},
        {"c": "Metros cúbicos facturados", "v": inf["facturacion"]["m3"]},
        {"c": "Numeración de facturas", "v": f"{inf['facturacion']['desde_numero'] or '—'} a {inf['facturacion']['hasta_numero'] or '—'}"},
        {"c": "Numeración de recibos", "v": f"{inf['recibos']['desde_numero'] or '—'} a {inf['recibos']['hasta_numero'] or '—'}"},
    ]
    tabla(ws, f, "Datos del periodo", [("c", "Concepto", None), ("v", "Valor", None)], filas)
    anchos(ws, [44, 22])

    # 2. Facturación
    ws = hoja("Facturación")
    tot = sum(c["valor"] for c in inf["conceptos"])
    f = tabla(ws, 4, "Facturado por concepto", [("concepto", "Concepto", None), ("valor", "Valor", "pesos")],
              inf["conceptos"], {"concepto": "Total facturado", "valor": tot})
    f = tabla(ws, f, "Facturado por clase de uso",
              [("clase", "Clase de uso", None), ("facturas", "Facturas", "num"), ("m3", "m³", "num"),
               ("valor", "Valor", "pesos")], inf["clases"],
              {"clase": "Total", "facturas": sum(c["facturas"] for c in inf["clases"]),
               "m3": sum(c["m3"] or 0 for c in inf["clases"]), "valor": sum(c["valor"] for c in inf["clases"])})
    tabla(ws, f, "Facturas anuladas (no suman en la facturación)",
          [("numero", "Factura", None), ("fecha_emision", "Emitida", "fecha"), ("nombre", "Suscriptor", None),
           ("total_periodo", "Valor", "pesos"), ("motivo_anulacion", "Motivo", None)], inf["facturas_anuladas"])
    anchos(ws, [32, 14, 34, 16, 40])

    # 3. Recaudo
    ws = hoja("Recaudo")
    f = tabla(ws, 4, "Recaudo por medio de pago",
              [("medio", "Medio", None), ("pagos", "Pagos", "num"), ("valor", "Valor", "pesos")], inf["medios"],
              {"medio": "Total", "pagos": sum(m["pagos"] for m in inf["medios"]),
               "valor": sum(m["valor"] for m in inf["medios"])})
    t = inf["tipos"]
    f = tabla(ws, f, "Abonos y pagos totales",
              [("tipo", "Tipo", None), ("n", "Pagos", "num"), ("valor", "Valor", "pesos")],
              [{"tipo": "Abonos (quedaron debiendo)", "n": t["abonos"], "valor": t["valor_abonos"]},
               {"tipo": "Pagos totales y anticipos", "n": t["totales"], "valor": t["valor_totales"]}])
    tabla(ws, f, "Recibos anulados (no suman en el recaudo)",
          [("numero_recibo", "Recibo", None), ("fecha", "Fecha", "fecha"), ("nombre", "Suscriptor", None),
           ("valor", "Valor", "pesos"), ("motivo_anulacion", "Motivo", None)], inf["pagos_anulados"])
    anchos(ws, [30, 14, 34, 16, 40])

    # 4. Cartera por edades
    ws = hoja("Cartera")
    tabla(ws, 4, f"Cartera por edades al {inf['hasta'].strftime('%d/%m/%Y')}",
          [("rango", "Vencimiento", None), ("facturas", "Facturas", "num"), ("valor", "Valor", "pesos")],
          inf["edades"], {"rango": "Total", "facturas": sum(e["facturas"] for e in inf["edades"]),
                          "valor": sum(e["valor"] for e in inf["edades"])})
    anchos(ws, [24, 12, 18])

    # 5. Mes a mes (solo anual)
    if inf["tipo"] == "anio":
        ws = hoja("Mes a mes")
        cols = [("mes", "Mes", None), ("facturas", "Facturas", "num"), ("m3", "m³", "num"),
                ("cartera_inicio", "Cartera inicio", "pesos"), ("facturado", "Facturado", "pesos"),
                ("recaudado", "Recaudado", "pesos"), ("aplicado", "Recaudo aplicado", "pesos"),
                ("cartera_cierre", "Cartera cierre", "pesos"), ("favor_cierre", "Saldos a favor", "pesos")]
        tabla(ws, 4, "Movimiento mes a mes", cols, inf["meses"],
              {"mes": "Total", "facturas": sum(m["facturas"] for m in inf["meses"]),
               "m3": sum(m["m3"] for m in inf["meses"]), "facturado": sum(m["facturado"] for m in inf["meses"]),
               "recaudado": sum(m["recaudado"] for m in inf["meses"]),
               "aplicado": sum(m["aplicado"] for m in inf["meses"])})
        anchos(ws, [14, 11, 10, 17, 17, 17, 17, 17, 16])

    for ws in wb.worksheets:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()

"""Informe para la contadora: mensual o anual.

Se calcula con las facturas vigentes (las anuladas se muestran aparte) y los pagos aplicados.
La cuenta de cartera siempre cuadra:  cartera al inicio + facturado - recaudo aplicado = cartera al cierre.
"""
import calendar
import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from .. import db
from . import ErrorNegocio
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


# Cierre contable: cuando el administrador cierra un mes, sus cifras quedan "como estaban en ese momento".
# Una factura o un recibo anulado DESPUÉS del cierre sigue contando en ese mes, y lo que se registre
# después con fecha atrás no lo cambia: esos cambios aparecen como "ajustes" en el mes siguiente.
# Un mes sin cerrar muestra siempre el estado actual.
def _mes(fecha):
    return fecha.strftime("%Y-%m")


def cierre(mes):
    return db.uno("""SELECT c.*, u.nombre AS cerrado_por_nombre FROM cierre_contable c
                     JOIN usuario u ON u.id = c.cerrado_por WHERE c.mes = %s""", (mes,))


def _corte(fecha):
    """Instante hasta el que se cuentan los registros del mes de `fecha`: su cierre, o ahora si no está cerrado."""
    c = cierre(_mes(fecha))
    return c["cerrado_en"] if c else datetime.now() + timedelta(seconds=1)


def _corte_inicio(desde):
    """Desde cuándo cuentan las anulaciones de un periodo: el cierre del mes anterior, o el inicio del periodo."""
    c = cierre(_mes(desde - timedelta(days=1)))
    return c["cerrado_en"] if c else datetime.combine(desde, time.min)


def cerrar_mes(anio, mes):
    from .general import auditar, usuario_id
    ultimo = date(anio, mes, calendar.monthrange(anio, mes)[1])
    if ultimo >= date.today():
        raise ErrorNegocio("Solo se puede cerrar un mes que ya terminó.")
    clave = f"{anio}-{mes:02d}"
    if cierre(clave):
        raise ErrorNegocio("Ese mes ya está cerrado.")
    db.ejecutar("INSERT INTO cierre_contable (mes, cerrado_en, cerrado_por) VALUES (%s, %s, %s)",
                (clave, datetime.now().replace(microsecond=0), usuario_id()))
    auditar("cerrar_mes", f"Cierre contable de {clave}")
    db.con().commit()


def reabrir_mes(anio, mes):
    from .general import auditar
    clave = f"{anio}-{mes:02d}"
    db.ejecutar("DELETE FROM cierre_contable WHERE mes = %s", (clave,))
    auditar("reabrir_mes", f"Se reabrió el cierre contable de {clave}")
    db.con().commit()


SQL_FACTURA_AL = """f.fecha_emision <= %(d)s AND f.creado_en < %(x)s
                    AND (f.estado = 'emitida' OR f.anulada_en >= %(x)s)"""
SQL_PAGO_AL = """p.fecha <= %(d)s AND p.creado_en < %(x)s
                 AND (p.estado = 'aplicado' OR p.anulado_en >= %(x)s)"""


def cartera(fecha, corte):
    """Lo que debían los suscriptores el día `fecha`, según lo que estaba registrado en el instante `corte`."""
    q = {"d": fecha, "x": corte}
    facturado = _d(db.valor(f"SELECT SUM(f.total_periodo) FROM factura f WHERE {SQL_FACTURA_AL}", q))
    aplicado = _d(db.valor(
        f"""SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
            JOIN factura f ON f.id = pa.factura_id
            WHERE pa.creado_en < %(x)s AND {SQL_PAGO_AL} AND {SQL_FACTURA_AL}""", q))
    return facturado - aplicado


def cartera_al(fecha):
    return cartera(fecha, _corte(fecha))


def saldo_a_favor_al(fecha):
    """Plata recibida que todavía no se había aplicado a ninguna factura (anticipos)."""
    q = {"d": fecha, "x": _corte(fecha)}
    recibido = _d(db.valor(f"SELECT SUM(p.valor) FROM pago p WHERE {SQL_PAGO_AL}", q))
    aplicado = _d(db.valor(
        f"""SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
            JOIN factura f ON f.id = pa.factura_id
            WHERE pa.creado_en < %(x)s AND {SQL_PAGO_AL} AND {SQL_FACTURA_AL}""", q))
    return max(recibido - aplicado, CERO)


def cartera_por_edades(fecha):
    q = {"d": fecha, "x": _corte(fecha)}
    filas = db.todos(
        f"""SELECT f.id, f.fecha_vencimiento,
                   f.total_periodo - COALESCE((SELECT SUM(pa.valor) FROM pago_aplicacion pa JOIN pago p ON p.id = pa.pago_id
                                               WHERE pa.factura_id = f.id AND pa.creado_en < %(x)s AND {SQL_PAGO_AL}), 0)
                     AS saldo
            FROM factura f WHERE {SQL_FACTURA_AL}""", q)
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
    q = {"d": hasta, "x": _corte(hasta), "desde": desde}
    vigente = f"{SQL_FACTURA_AL} AND f.fecha_emision >= %(desde)s"
    conceptos = {r["concepto"]: r for r in db.todos(
        f"""SELECT d.concepto, SUM(d.valor) AS valor FROM factura_detalle d JOIN factura f ON f.id = d.factura_id
            WHERE {vigente} GROUP BY d.concepto""", q)}
    por_concepto = [{"concepto": nombre, "valor": _d(conceptos.get(c, {}).get("valor"))}
                    for c, nombre in CONCEPTOS.items() if c in conceptos]
    por_clase = db.todos(
        f"""SELECT f.clase_uso_texto AS clase, COUNT(*) AS facturas, SUM(f.consumo_m3) AS m3, SUM(f.total_periodo) AS valor
            FROM factura f WHERE {vigente} GROUP BY f.clase_uso_texto ORDER BY f.clase_uso_texto""", q)
    resumen = db.uno(
        f"""SELECT COUNT(*) AS facturas, COALESCE(SUM(f.consumo_m3), 0) AS m3, COALESCE(SUM(f.total_periodo), 0) AS valor,
                   MIN(f.numero) AS desde_numero, MAX(f.numero) AS hasta_numero
            FROM factura f WHERE {vigente}""", q)
    # Anulaciones hechas DENTRO del periodo (de facturas de este u otros meses)
    anuladas = db.todos(
        """SELECT f.numero, f.fecha_emision, s.nombre, f.total_periodo, f.motivo_anulacion, f.anulada_en
           FROM factura f JOIN predio p ON p.id = f.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           WHERE f.estado = 'anulada' AND f.anulada_en >= %(ini)s AND f.anulada_en < %(x)s ORDER BY f.anulada_en""",
        {"ini": _corte_inicio(desde), "x": _corte(hasta)})
    return resumen, por_concepto, por_clase, anuladas


def _recaudo(desde, hasta):
    q = {"d": hasta, "x": _corte(hasta), "desde": desde}
    vigente = f"{SQL_PAGO_AL} AND p.fecha >= %(desde)s"
    por_medio = db.todos(
        f"""SELECT p.medio, COUNT(*) AS pagos, SUM(p.valor) AS valor FROM pago p
            WHERE {vigente} GROUP BY p.medio ORDER BY p.medio""", q)
    for f in por_medio:
        f["medio"] = MEDIOS.get(f["medio"], f["medio"])
    tipo = SQL_TIPO_PAGO.replace("pg.", "p.")
    por_tipo = db.uno(
        f"""SELECT COALESCE(SUM(({tipo}) = 'abono'), 0) AS abonos,
                   COALESCE(SUM(CASE WHEN ({tipo}) = 'abono' THEN p.valor END), 0) AS valor_abonos,
                   COALESCE(SUM(({tipo}) IN ('total', 'anticipado') OR ({tipo}) IS NULL), 0) AS totales,
                   COALESCE(SUM(CASE WHEN ({tipo}) = 'abono' THEN 0 ELSE p.valor END), 0) AS valor_totales
            FROM pago p WHERE {vigente}""", q)
    recibos = db.uno(
        """SELECT MIN(numero_recibo) AS desde_numero, MAX(numero_recibo) AS hasta_numero FROM pago
           WHERE fecha BETWEEN %s AND %s""", (desde, hasta))
    anulados = db.todos(
        """SELECT pg.numero_recibo, pg.fecha, s.nombre, pg.valor, pg.motivo_anulacion, pg.anulado_en
           FROM pago pg JOIN predio p ON p.id = pg.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           WHERE pg.estado = 'anulado' AND pg.anulado_en >= %(ini)s AND pg.anulado_en < %(x)s
           ORDER BY pg.anulado_en""", {"ini": _corte_inicio(desde), "x": _corte(hasta)})
    return por_medio, por_tipo, recibos, anulados


def _movimiento(desde, hasta):
    """Cartera al inicio + facturado + ajustes - recaudo aplicado = cartera al cierre (siempre cuadra).
    Los ajustes son cambios hechos en este periodo sobre meses anteriores (anulaciones, correcciones)."""
    antes = desde - timedelta(days=1)
    inicio = cartera(antes, _corte(antes))
    al_cierre = cartera(hasta, _corte(hasta))
    ajustes = cartera(antes, _corte(hasta)) - inicio
    q = {"d": hasta, "x": _corte(hasta), "desde": desde}
    facturado = _d(db.valor(f"SELECT SUM(f.total_periodo) FROM factura f WHERE {SQL_FACTURA_AL} "
                            f"AND f.fecha_emision >= %(desde)s", q))
    recaudado = _d(db.valor(f"SELECT SUM(p.valor) FROM pago p WHERE {SQL_PAGO_AL} AND p.fecha >= %(desde)s", q))
    aplicado = inicio + facturado + ajustes - al_cierre
    return {"cartera_inicio": inicio, "facturado": facturado, "ajustes": ajustes, "aplicado": aplicado,
            "cartera_cierre": al_cierre, "recaudado": recaudado,
            "favor_inicio": saldo_a_favor_al(antes), "favor_cierre": saldo_a_favor_al(hasta)}


def informe_mes(anio, mes):
    desde = date(anio, mes, 1)
    hasta = date(anio, mes, calendar.monthrange(anio, mes)[1])
    fac, conceptos, clases, anuladas = _facturacion(desde, hasta)
    medios, tipos, recibos, pagos_anulados = _recaudo(desde, hasta)
    return {
        "tipo": "mes", "titulo": f"{MESES[mes]} de {anio}", "desde": desde, "hasta": hasta,
        "cierre": cierre(f"{anio}-{mes:02d}"), "puede_cerrar": hasta < date.today(),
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
        fac = db.uno(f"""SELECT COUNT(*) AS facturas, COALESCE(SUM(f.consumo_m3), 0) AS m3 FROM factura f
                         WHERE {SQL_FACTURA_AL} AND f.fecha_emision >= %(desde)s""",
                     {"d": hasta, "x": _corte(hasta), "desde": desde})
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
        {"c": "(+/-) Ajustes de meses anteriores (anulaciones y correcciones)", "v": mov["ajustes"]},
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
    tabla(ws, f, "Facturas anuladas en el periodo",
          [("numero", "Factura", None), ("fecha_emision", "Emitida", "fecha"), ("anulada_en", "Anulada", "fecha"), ("nombre", "Suscriptor", None),
           ("total_periodo", "Valor", "pesos"), ("motivo_anulacion", "Motivo", None)], inf["facturas_anuladas"])
    anchos(ws, [32, 14, 14, 34, 16, 40])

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
    tabla(ws, f, "Recibos anulados en el periodo",
          [("numero_recibo", "Recibo", None), ("fecha", "Fecha", "fecha"), ("anulado_en", "Anulado", "fecha"), ("nombre", "Suscriptor", None),
           ("valor", "Valor", "pesos"), ("motivo_anulacion", "Motivo", None)], inf["pagos_anulados"])
    anchos(ws, [30, 14, 14, 34, 16, 40])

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
                ("ajustes", "Ajustes", "pesos"),
                ("recaudado", "Recaudado", "pesos"), ("aplicado", "Recaudo aplicado", "pesos"),
                ("cartera_cierre", "Cartera cierre", "pesos"), ("favor_cierre", "Saldos a favor", "pesos")]
        tabla(ws, 4, "Movimiento mes a mes", cols, inf["meses"],
              {"mes": "Total", "facturas": sum(m["facturas"] for m in inf["meses"]),
               "m3": sum(m["m3"] for m in inf["meses"]), "facturado": sum(m["facturado"] for m in inf["meses"]),
               "recaudado": sum(m["recaudado"] for m in inf["meses"]),
               "aplicado": sum(m["aplicado"] for m in inf["meses"])})
        anchos(ws, [14, 11, 10, 17, 17, 14, 17, 17, 17, 16])

    for ws in wb.worksheets:
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()

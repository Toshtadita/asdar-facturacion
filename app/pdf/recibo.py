"""Recibo de caja en PDF (media carta, en la parte superior de una hoja carta)."""
import io

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from . import dibujar_imagen, ondas_membrete, FB, F, AZUL, GRIS, GRIS_LINEA, ROJO, VERDE, en_letras, logo, periodo_texto, pesos

ANCHO, ALTO = letter
M = 36
NEGRO = HexColor("#1d252c")


def pdf_recibo(p, P, medios):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(f"Recibo de caja {p['numero_recibo']}")
    ondas_membrete(c, ANCHO, ALTO, arriba=True, alto=20)
    y = ALTO - M
    x = M
    if logo():
        dibujar_imagen(c, logo(), x, y - 44, 44, 44, preserveAspectRatio=True, mask="auto")
        x += 54
    c.setFillColor(AZUL)
    from reportlab.pdfbase.pdfmetrics import stringWidth
    nombre, tam = P.get("empresa_nombre", ""), 11
    while tam > 7 and stringWidth(nombre, FB, tam) > ANCHO - M - 180 - x:
        tam -= 0.5
    c.setFont(FB, tam)
    c.drawString(x, y - 12, nombre)
    c.setFillColor(NEGRO)
    c.setFont(F, 7.5)
    c.drawString(x, y - 24, f"NIT {P.get('empresa_nit', '')}  ·  {P.get('empresa_direccion', '')}  ·  Tel. {P.get('empresa_telefono', '')}")

    c.setFillColor(AZUL)
    c.roundRect(ANCHO - M - 170, y - 46, 170, 42, 5, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(FB, 9)
    c.drawCentredString(ANCHO - M - 85, y - 20, "RECIBO DE CAJA")
    c.setFont(FB, 14)
    c.drawCentredString(ANCHO - M - 85, y - 38, f"N.° {p['numero_recibo']}")

    filas = [
        ("Fecha", p["fecha"].strftime("%d/%m/%Y")),
        ("Recibimos de", p["suscriptor"]),
        ("Predio", f"{p['codigo']}  ·  {p['direccion']}"),
        ("La suma de", f"{pesos(p['valor'])}  ({en_letras(p['valor'])})"),
        ("Medio de pago", medios.get(p["medio"], p["medio"]) + (f"  ·  Ref. {p['referencia']}" if p["referencia"] else "")),
    ]
    if p["observacion"]:
        filas.append(("Observación", p["observacion"]))
    yy = y - 74
    for et, v in filas:
        c.setFont(F, 8)
        c.setFillColor(GRIS)
        c.drawString(M, yy, et)
        c.setFont(FB, 9)
        c.setFillColor(NEGRO)
        c.drawString(M + 90, yy, str(v)[:95])
        yy -= 15

    # Qué fue: abono (quedó debiendo) o pago total (quedó a paz y salvo)
    tipo = p.get("tipo")
    deuda_despues = p["deuda_despues"] if p.get("deuda_despues") is not None else p["deuda_actual"]
    if tipo:
        color = {"abono": HexColor("#9a6a00"), "total": VERDE, "anticipado": AZUL}[tipo]
        titulo = {"abono": "ABONO", "total": "PAGO TOTAL", "anticipado": "PAGO ANTICIPADO"}[tipo]
        detalle = {"abono": f"Queda debiendo {pesos(deuda_despues)}",
                   "total": "Quedó a paz y salvo",
                   "anticipado": "No tenía deuda: queda como saldo a favor"}[tipo]
        c.setFillColor(color)
        c.roundRect(M, yy - 12, ANCHO - 2 * M, 24, 5, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(FB, 12)
        c.drawString(M + 10, yy - 4.5, titulo)
        c.setFont(FB, 9.5)
        c.drawRightString(ANCHO - M - 10, yy - 4, detalle)
        yy -= 30

    yy -= 4
    c.setFont(FB, 8)
    c.setFillColor(AZUL)
    c.drawString(M, yy, "APLICADO A")
    yy -= 13
    c.setFont(F, 8.5)
    c.setFillColor(NEGRO)
    if not p["aplicaciones"]:
        c.drawString(M, yy, "Saldo a favor (se descontará de la próxima factura)")
        yy -= 12
    for a in p["aplicaciones"]:
        queda = a.get("queda") or 0
        accion = "Abono a la factura" if queda > 0 else "Pago de la factura"
        c.setFont(F, 8.5)
        c.setFillColor(NEGRO)
        c.drawString(M, yy, f"{accion} N.° {a['numero']}  ·  {periodo_texto(a['periodo'])}")
        c.setFont(FB, 8.5)
        c.drawRightString(M + 330, yy, pesos(a["valor"]))
        c.setFont(F, 8)
        c.setFillColor(HexColor("#9a6a00") if queda > 0 else VERDE)
        c.drawString(M + 345, yy, f"queda debiendo {pesos(queda)} de esa factura" if queda > 0 else "factura pagada")
        yy -= 13
    yy -= 6
    c.setStrokeColor(GRIS_LINEA)
    c.line(M, yy + 4, ANCHO - M, yy + 4)
    c.setFont(FB, 9)
    c.setFillColor(NEGRO)
    c.drawString(M, yy - 8, f"Deuda total pendiente: {pesos(deuda_despues)}")
    c.setFont(F, 8)
    if p["a_favor"] > 0:
        c.drawString(M, yy - 20, f"Saldo a favor: {pesos(p['a_favor'])}")
    c.line(ANCHO - M - 180, yy - 30, ANCHO - M, yy - 30)
    c.setFont(F, 7.5)
    c.drawCentredString(ANCHO - M - 90, yy - 40, f"Recibió: {p['cajero'] or ''}")

    if p["estado"] == "anulado":
        c.saveState()
        c.setFillColor(ROJO)
        c.setFillAlpha(0.3)
        c.setFont(FB, 48)
        c.translate(ANCHO / 2, ALTO - 200)
        c.rotate(18)
        c.drawCentredString(0, 0, "ANULADO")
        c.restoreState()
    c.showPage()
    c.save()
    return buf.getvalue()

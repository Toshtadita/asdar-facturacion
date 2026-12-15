"""Carta de cobro / invitación a acuerdo de pago (una por página)."""
from pathlib import Path
import io
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfgen import canvas

from . import dibujar_imagen, ondas_membrete, FB, F, AZUL, GRIS, GRIS_LINEA, fecha_larga, logo, periodo_texto, pesos

ANCHO, ALTO = letter
M = 60
NEGRO = HexColor("#1d252c")


def _membrete(c, P):
    """Hoja con el estilo del membrete: ondas arriba y abajo, logo de fondo muy suave y pie con los datos."""
    ondas_membrete(c, ANCHO, ALTO, arriba=True, alto=24)
    ondas_membrete(c, ANCHO, ALTO, arriba=False, alto=22)
    agua = Path(__file__).resolve().parent.parent / "static" / "marca" / "marca_agua.png"
    if agua.exists():
        tam = 330
        dibujar_imagen(c, str(agua), (ANCHO - tam) / 2, (ALTO - tam) / 2 - 20, tam, tam,
                       preserveAspectRatio=True, mask="auto")
    c.setFont(F, 7.5)
    c.setFillColor(GRIS)
    c.drawCentredString(ANCHO / 2, 30, f"{P.get('empresa_direccion', '')}  |  Tel. {P.get('empresa_telefono', '')}"
                                       f"  |  {P.get('empresa_correo', '')}")


def _carta(c, a, P):
    _membrete(c, P)
    y = ALTO - 50
    x = M
    if logo():
        dibujar_imagen(c, logo(), x, y - 50, 50, 50, preserveAspectRatio=True, mask="auto")
        x += 60
    c.setFillColor(AZUL)
    c.setFont(FB, 11)
    c.drawString(x, y - 14, P.get("empresa_nombre", ""))
    c.setFillColor(NEGRO)
    c.setFont(F, 8)
    c.drawString(x, y - 26, f"NIT {P.get('empresa_nit', '')}  ·  {P.get('empresa_direccion', '')}")
    c.drawString(x, y - 37, f"Tel. {P.get('empresa_telefono', '')}  ·  {P.get('empresa_correo', '')}")
    c.setStrokeColor(GRIS_LINEA)
    c.line(M, y - 58, ANCHO - M, y - 58)

    y -= 90
    c.setFont(F, 10)
    c.drawString(M, y, f"{P.get('ciudad', 'Caldas, Antioquia')}, {fecha_larga(a['fecha'])}")
    c.drawRightString(ANCHO - M, y, f"Comunicación N.° {a['id']:05d}")
    y -= 34
    for linea, negrita in [("Señor(a)", False), (a["nombre"], True), (a["direccion"], False),
                           (f"Código del predio: {a['codigo']}  ·  Ruta {a['ruta']}", False)]:
        c.setFont(FB if negrita else F, 10)
        c.drawString(M, y, linea)
        y -= 14
    y -= 14
    c.setFont(FB, 10)
    c.drawString(M, y, "Asunto: Invitación a ponerse al día o acordar un plan de pagos")
    y -= 24

    # Texto, detalle y total salen del mismo corte: los saldos al momento de imprimir
    total = sum(f["saldo"] for f in a["facturas"])
    texto = escape(P.get("carta_cuerpo") or "").replace("{facturas}", str(len(a["facturas"]))) \
        .replace("{deuda}", pesos(total))
    estilo = ParagraphStyle("cuerpo", fontName=F, fontSize=10.5, leading=15, textColor=NEGRO,
                            alignment=4)
    par = Paragraph(texto, estilo)
    _, alto = par.wrap(ANCHO - 2 * M, 300)
    par.drawOn(c, M, y - alto)
    y -= alto + 22

    # Tabla de facturas pendientes
    c.setFillColor(AZUL)
    c.rect(M, y - 4, ANCHO - 2 * M, 16, stroke=0, fill=1)
    c.setFillColor(HexColor("#ffffff"))
    c.setFont(FB, 8.5)
    cols = [M + 8, M + 100, M + 230, ANCHO - M - 8]
    c.drawString(cols[0], y + 1, "FACTURA")
    c.drawString(cols[1], y + 1, "PERIODO")
    c.drawString(cols[2], y + 1, "VENCIÓ")
    c.drawRightString(cols[3], y + 1, "SALDO")
    c.setFillColor(NEGRO)
    c.setFont(F, 9)
    for f in a["facturas"][:24]:
        y -= 15
        c.drawString(cols[0], y, str(f["numero"]))
        c.drawString(cols[1], y, periodo_texto(f["periodo"]))
        c.drawString(cols[2], y, f["fecha_vencimiento"].strftime("%d/%m/%Y"))
        c.drawRightString(cols[3], y, pesos(f["saldo"]))
    y -= 8
    c.setStrokeColor(GRIS_LINEA)
    c.line(M, y, ANCHO - M, y)
    y -= 14
    c.setFont(FB, 10)
    c.drawString(cols[0], y, "TOTAL PENDIENTE")
    c.drawRightString(cols[3], y, pesos(total))
    y -= 14
    c.setFont(F, 8)
    c.setFillColor(GRIS)
    c.drawString(cols[0], y, f"Saldos al {date.today().strftime('%d/%m/%Y')}, fecha de impresión. "
                             f"Carta generada el {a['fecha'].strftime('%d/%m/%Y')} con una deuda de {pesos(a['deuda'])}.")
    c.setFillColor(NEGRO)

    y -= 34
    c.setFont(F, 10)
    c.drawString(M, y, "Atentamente,")
    y -= 50
    c.line(M, y, M + 200, y)
    c.setFont(FB, 10)
    c.drawString(M, y - 14, P.get("carta_firma", "Administración"))
    c.setFont(F, 8)
    c.setFillColor(GRIS)
    c.drawString(M, 60, "Recibido por: ______________________________   Fecha: ______________   "
                        "Firma: ______________________")


def pdf_cartas(avisos, P):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Cartas de cobro")
    for a in avisos:
        _carta(c, a, P)
        c.showPage()
    c.save()
    return buf.getvalue()

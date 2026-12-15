"""Generación de PDF (factura, recibo, carta) con ReportLab."""
from decimal import Decimal
from pathlib import Path

from flask import current_app, has_app_context
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from ..config import Config


def _registrar_fuentes():
    """Usa Arial (Windows) o DejaVu (Linux) para que salgan bien tildes y el símbolo m³.
    Si no encuentra ninguna, usa Helvetica y escribe 'm3'."""
    candidatas = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/ariali.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
        ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf", "/Library/Fonts/Arial Italic.ttf"),
    ]
    for normal, negrita, cursiva in candidatas:
        if all(Path(p).exists() for p in (normal, negrita, cursiva)):
            pdfmetrics.registerFont(TTFont("Base", normal))
            pdfmetrics.registerFont(TTFont("Base-Bold", negrita))
            pdfmetrics.registerFont(TTFont("Base-Italic", cursiva))
            return "Base", "Base-Bold", "Base-Italic", "m³"
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "m3"


F, FB, FI, M3 = _registrar_fuentes()

AZUL = HexColor("#1c4587")      # azul del membrete
AZUL_CLARO = HexColor("#e8f0fb")
VERDE = HexColor("#3f8f2a")     # hoja del logo
GRIS = HexColor("#5b6670")
GRIS_LINEA = HexColor("#c9d3db")
ROJO = HexColor("#b5471b")


def _carpeta_datos():
    # La misma carpeta donde Configuración guarda las imágenes (puede no ser la de Config si la app usa otra base).
    return Path(current_app.config["CARPETA_DATOS"] if has_app_context() else Config.CARPETA_DATOS)


def logo():
    """Logo para los PDF: el que se suba en Configuración (datos/logo.*) o, si no hay, el oficial de ASDAR."""
    for nombre in ("logo.png", "logo.jpg", "logo.jpeg"):
        ruta = _carpeta_datos() / nombre
        if ruta.exists():
            return str(ruta)
    incluido = Path(__file__).resolve().parent.parent / "static" / "marca" / "logo.png"
    return str(incluido) if incluido.exists() else None


def imagen_opcional(*nombres):
    """Devuelve la ruta de la primera imagen que exista en la carpeta datos/."""
    for nombre in nombres:
        ruta = _carpeta_datos() / nombre
        if ruta.exists():
            return str(ruta)
    return None


def pesos(valor):
    v = Decimal(valor or 0).quantize(Decimal("1"))
    return "$ " + f"{v:,.0f}".replace(",", ".")


def miles(valor):
    return f"{int(valor or 0):,}".replace(",", ".")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(f):
    return f"{f.day} de {MESES[f.month - 1]} de {f.year}" if f else ""


def periodo_texto(periodo):
    anio, mes = periodo.split("-")
    return f"{MESES[int(mes) - 1].capitalize()} {anio}"


_UNIDADES = ["", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once",
             "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte",
             "veintiuno", "veintidós", "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete",
             "veintiocho", "veintinueve"]
_DECENAS = ["", "", "", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
_CENTENAS = ["", "ciento", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos",
             "setecientos", "ochocientos", "novecientos"]


def _menor_mil(n):
    if n == 100:
        return "cien"
    c, resto = divmod(n, 100)
    partes = [_CENTENAS[c]] if c else []
    if resto < 30:
        if resto:
            partes.append(_UNIDADES[resto])
    else:
        d, u = divmod(resto, 10)
        partes.append(_DECENAS[d] + (f" y {_UNIDADES[u]}" if u else ""))
    return " ".join(partes)


def en_letras(valor):
    """19800 -> 'diecinueve mil ochocientos pesos'. Para el recibo de caja."""
    n = int(Decimal(valor).quantize(Decimal("1")))
    if n == 0:
        return "cero pesos"
    millones, resto = divmod(n, 1_000_000)
    miles_, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append("un millón" if millones == 1 else _menor_mil(millones) + " millones")
    if miles_:
        partes.append("mil" if miles_ == 1 else _menor_mil(miles_) + " mil")
    if unidades:
        partes.append(_menor_mil(unidades))
    texto = " ".join(partes).replace("uno mil", "un mil").replace("veintiuno mil", "veintiún mil")
    if texto.endswith("veintiuno"):
        texto = texto[:-len("veintiuno")] + "veintiún"
    elif texto.endswith("uno"):
        texto = texto[:-1]
    return texto + (" de pesos" if millones and not miles_ and not unidades else " pesos")


def datos_pago(P, codigo=None, numero=None):
    """Líneas del recuadro "Paga por transferencia o QR". None si no hay cuenta configurada."""
    if not (P.get("pago_banco") and P.get("pago_numero_cuenta")):
        return None
    lineas = [f"{P['pago_banco']} · Cuenta de {P.get('pago_tipo_cuenta', 'ahorros').lower()} N.° {P['pago_numero_cuenta']}",
              f"Titular: {P.get('pago_titular', '')}"]
    if P.get("pago_llave_breb"):
        lineas.append(f"Llave Bre-B: {P['pago_llave_breb']} (desde cualquier banco o Nequi)")
    if codigo:
        ref = f"Predio {codigo}" + (f" - Factura {numero}" if numero else "")
        lineas.append(f"En la descripción del pago escriba: {ref}")
    whatsapp = P.get("pago_whatsapp") or P.get("empresa_telefono", "")
    if whatsapp:
        lineas.append(f"Envíe el comprobante por WhatsApp al {whatsapp}")
    return {"lineas": lineas, "qr": imagen_opcional("qr_pago.png", "qr_pago.jpg", "qr_pago.jpeg")}


def dibujar_imagen(c, ruta, *args, **kwargs):
    """Dibuja una imagen opcional; si el archivo está dañado, el PDF sale igual pero sin ella."""
    try:
        c.drawImage(ruta, *args, **kwargs)
        return True
    except Exception:  # noqa: BLE001
        return False


def ondas_membrete(c, ancho, alto_pagina, arriba=True, alto=18):
    """Dibuja las tres franjas onduladas del membrete de ASDAR en el borde de la página."""
    from reportlab.lib.colors import HexColor as _H
    capas = ((_H("#6aa84f"), 1.0), (_H("#a4c2f4"), 0.72), (_H("#1c4587"), 0.42))
    for color, f in capas:
        h = alto * f
        p = c.beginPath()
        if arriba:
            y0 = alto_pagina
            p.moveTo(0, y0)
            p.lineTo(ancho, y0)
            p.lineTo(ancho, y0 - h * 0.85)
            p.curveTo(ancho * 0.78, y0 - h * 1.5, ancho * 0.62, y0 - h * 0.25, ancho * 0.48, y0 - h * 0.8)
            p.curveTo(ancho * 0.3, y0 - h * 1.45, ancho * 0.16, y0 - h * 0.35, 0, y0 - h * 0.9)
        else:
            p.moveTo(0, 0)
            p.lineTo(ancho, 0)
            p.lineTo(ancho, h * 0.9)
            p.curveTo(ancho * 0.84, h * 0.35, ancho * 0.7, h * 1.45, ancho * 0.52, h * 0.8)
            p.curveTo(ancho * 0.38, h * 0.25, ancho * 0.22, h * 1.5, 0, h * 0.85)
        p.close()
        c.setFillColor(color)
        c.drawPath(p, stroke=0, fill=1)

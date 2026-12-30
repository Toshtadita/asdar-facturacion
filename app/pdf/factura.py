"""Factura de acueducto en PDF (tamaño carta, una por página, con desprendible).

Combina lo mejor de los dos formatos que usaba ASDAR:
  - del nuevo: diseño limpio y lecturas destacadas;
  - del viejo: cálculo visible (8 m³ × $1.600) y desprendible con desglose;
y corrige sus errores: la columna de consumo siempre muestra m³ (nunca pesos) y los días
de consumo se calculan bien.
"""
from decimal import Decimal
import io

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from . import (dibujar_imagen, ondas_membrete, AZUL, AZUL_CLARO, FB, FI, GRIS, GRIS_LINEA, M3, ROJO, VERDE, F, fecha_larga, logo, miles,
                periodo_texto, pesos, imagen_opcional, datos_pago)

ANCHO, ALTO = letter
M = 36  # margen
HexNegro = HexColor("#1d252c")

METODO = {"medido": "Medido", "promedio": "Por promedio (sin lectura)", "ajustado": "Ajustado en revisión"}


def _caja(c, x, y, w, h, titulo=None, relleno=None):
    c.setStrokeColor(GRIS_LINEA)
    c.setLineWidth(0.8)
    if relleno:
        c.setFillColor(relleno)
        c.roundRect(x, y, w, h, 5, stroke=1, fill=1)
    else:
        c.roundRect(x, y, w, h, 5, stroke=1, fill=0)
    if titulo:
        c.setFillColor(AZUL)
        c.roundRect(x, y + h - 15, w, 15, 5, stroke=0, fill=1)
        c.rect(x, y + h - 15, w, 7, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(FB, 8)
        c.drawString(x + 7, y + h - 11, titulo)
    c.setFillColor(GRIS)


def _ajustar(texto, fuente, tam, ancho_max):
    """Reduce el tamaño de letra hasta que el texto quepa en ancho_max."""
    while ancho_max and tam > 5.5 and stringWidth(texto, fuente, tam) > ancho_max:
        tam -= 0.25
    return tam


def _par(c, x, y, etiqueta, valor, ancho_etiqueta=88, tam=8.5, negrita=True, ancho_total=None, color=None):
    c.setFont(F, _ajustar(etiqueta, F, 7.5, ancho_etiqueta - 4))
    c.setFillColor(GRIS)
    c.drawString(x, y, etiqueta)
    texto = str(valor if valor is not None else "")
    fuente = FB if negrita else F
    c.setFont(fuente, _ajustar(texto, fuente, tam, (ancho_total - ancho_etiqueta - 8) if ancho_total else None))
    c.setFillColor(color or HexNegro)
    c.drawString(x + ancho_etiqueta, y, texto)


def _encabezado(c, f, P, y_sup, compacto=False, ancho=None):
    x = M
    ruta_logo = logo()
    if ruta_logo:
        tam = 30 if compacto else 58
        dibujar_imagen(c, ruta_logo, x, y_sup - tam, tam, tam, preserveAspectRatio=True, mask="auto")
        x += tam + 10
    c.setFillColor(AZUL)
    nombre = P.get("empresa_nombre", "")
    c.setFont(FB, _ajustar(nombre, FB, 10 if compacto else 11.5, (ancho - (x - M)) if ancho else None))
    c.drawString(x, y_sup - 12, nombre)
    c.setFillColor(HexNegro)
    c.setFont(F, 7.5)
    c.drawString(x, y_sup - 23, f"NIT {P.get('empresa_nit', '')}  ·  {P.get('empresa_direccion', '')}")
    if not compacto:
        c.drawString(x, y_sup - 33, f"Tel. {P.get('empresa_telefono', '')}  ·  {P.get('empresa_correo', '')}")
        sspd = imagen_opcional("vigilado_superservicios.png", "vigilado_superservicios.jpg")
        if sspd:
            # Distintivo oficial (Resolución SSPD 20131300030865 de 2013)
            dibujar_imagen(c, sspd, x, y_sup - 62, 120, 24, preserveAspectRatio=True, anchor="w", mask="auto")
        else:
            c.setFont(FB, 7)
            c.setFillColor(GRIS)
            c.drawString(x, y_sup - 45, "VIGILADO SUPERSERVICIOS")


def _factura(c, f, P):
    y = ALTO - M
    _encabezado(c, f, P, y, ancho=ANCHO - 2 * M - 200)

    # Recuadro del número de factura
    bw, bh = 190, 66
    bx = ANCHO - M - bw
    _caja(c, bx, y - bh, bw, bh, "FACTURA DE SERVICIO DE ACUEDUCTO")
    _par(c, bx + 8, y - 30, "Factura N.°", miles(f["numero"]).replace(".", ""), 70, 12)
    _par(c, bx + 8, y - 44, "Fecha de emisión", f["fecha_emision"].strftime("%d/%m/%Y"), 70)
    _par(c, bx + 8, y - 57, "Periodo", periodo_texto(f["periodo"]), 70)
    if f["estado"] == "anulada":
        c.saveState()
        c.setFillColor(ROJO)
        c.setFont(FB, 60)
        c.translate(ANCHO / 2, ALTO / 2)
        c.rotate(30)
        c.setFillAlpha(0.25)
        c.drawCentredString(0, 0, "ANULADA")
        c.restoreState()

    c.setFont(F, 6.3)
    c.setFillColor(GRIS)
    c.drawString(M, y - 76, P.get("resolucion_facturacion", ""))

    # Datos del suscriptor y fechas
    y2 = y - 84
    h = 76
    w1 = 330
    _caja(c, M, y2 - h, w1, h, "DATOS DEL SUSCRIPTOR")
    _par(c, M + 8, y2 - 28, "Suscriptor", f["suscriptor_nombre"], ancho_total=w1 - 12)
    _par(c, M + 8, y2 - 40, "Código del predio", f["codigo"], ancho_total=w1 - 12)
    _par(c, M + 8, y2 - 52, "Dirección", f["direccion"], ancho_total=w1 - 12)
    _par(c, M + 8, y2 - 64, "Medidor / Ruta", f"{f['numero_medidor'] or '-'}  ·  {f['ruta_nombre']}", ancho_total=w1 - 12)
    x2 = M + w1 + 10
    w2 = ANCHO - M - x2
    _caja(c, x2, y2 - h, w2, h, "FECHAS")
    _par(c, x2 + 8, y2 - 28, "Pago sin recargo", fecha_larga(f["fecha_vencimiento"]), 82, ancho_total=w2 - 12)
    _par(c, x2 + 8, y2 - 40, "Pago con recargo", fecha_larga(f["fecha_limite_recargo"]), 82, ancho_total=w2 - 12)
    _par(c, x2 + 8, y2 - 52, "Días de consumo", f["dias_consumo"], 82, ancho_total=w2 - 12)
    _par(c, x2 + 8, y2 - 64, "Clase de uso", f["clase_uso_texto"], 82, ancho_total=w2 - 12)

    # Franja de lecturas
    y3 = y2 - h - 10
    hf = 44
    _caja(c, M, y3 - hf, ANCHO - 2 * M, hf, relleno=AZUL_CLARO)
    lec = f.get("lectura") or {}
    columnas = [("ESTRATO", str(f["estrato"] or "-")),
                ("LECTURA ANTERIOR", "-" if f["lectura_anterior"] is None else f"{miles(f['lectura_anterior'])} {M3}"),
                ("LECTURA ACTUAL", "-" if f["lectura_actual"] is None else f"{miles(f['lectura_actual'])} {M3}"),
                ("CONSUMO FACTURADO", f"{miles(f['consumo_m3'])} {M3}")]
    # Mes en que se cambió el medidor: los dos por separado, para que el usuario vea que nada se sumó de más
    cambio = f["metodo_consumo"] == "medido" and lec.get("lectura_retiro") is not None
    detalles = []
    if cambio:
        viejo, nuevo = lec["consumo_retirado"], lec["consumo"] - lec["consumo_retirado"]
        columnas[1] = ("MEDIDOR ANTERIOR", f"{miles(lec['lectura_retiro'] - viejo)} a {miles(lec['lectura_retiro'])}")
        columnas[2] = ("MEDIDOR NUEVO", f"{miles(f['lectura_anterior'])} a {miles(f['lectura_actual'])}")
        detalles = ["", f"N.° {lec['serie_retirado']} · retirado {lec['fecha_retiro']:%d/%m/%Y} · {miles(viejo)} {M3}",
                    f"N.° {f['numero_medidor']} · {miles(nuevo)} {M3}",
                    f"{miles(viejo)} + {miles(nuevo)}" + (f" − {lec['consumo_promedio_descontado']} ya cobrados por promedio"
                                                         if lec["consumo_promedio_descontado"] else f" {M3}")]
    ancho_col = (ANCHO - 2 * M) / 4
    for i, (titulo, valor) in enumerate(columnas):
        cx = M + ancho_col * i + ancho_col / 2
        c.setFillColor(AZUL)
        c.setFont(FB, 7.5)
        c.drawCentredString(cx, y3 - 15, titulo)
        c.setFillColor(HexNegro)
        c.setFont(FB, 13)
        c.drawCentredString(cx, y3 - (29 if cambio else 33), valor)
        if cambio:
            c.setFont(F, _ajustar(detalles[i], F, 7, ancho_col - 6))
            c.drawCentredString(cx, y3 - 39, detalles[i])
    nota = None
    if f["metodo_consumo"] != "medido":
        nota = METODO[f["metodo_consumo"]]
    elif lec.get("consumo_promedio_descontado") and not cambio:
        nota = (f"Medido {lec['consumo']} m³ − {lec['consumo_promedio_descontado']} m³ ya cobrados por promedio")
    if nota:
        c.setFont(FI, 7)
        c.setFillColor(ROJO if f["metodo_consumo"] != "medido" else AZUL)
        c.drawRightString(ANCHO - M - 6, y3 - hf + 4, nota)

    # Liquidación
    y4 = y3 - hf - 12
    filas = f["detalle"]
    ht = 36 + 15 * len(filas)
    _caja(c, M, y4 - ht, ANCHO - 2 * M, ht, "LIQUIDACIÓN DEL PERIODO")
    cols = [M + 8, M + 190, M + 330, M + 410, ANCHO - M - 8]
    c.setFont(FB, 7.5)
    c.setFillColor(GRIS)
    yy = y4 - 26
    c.drawString(cols[0], yy, "CONCEPTO")
    c.drawString(cols[1], yy, "CÁLCULO")
    c.drawRightString(cols[2] + 40, yy, "CONSUMO")
    c.drawRightString(cols[3] + 50, yy, f"VALOR {M3}")
    c.drawRightString(cols[4], yy, "TOTAL")
    for r in filas:
        yy -= 15
        c.setFillColor(HexNegro)
        c.setFont(F, 8.5)
        c.drawString(cols[0], yy, r["descripcion"])
        es_consumo = r["concepto"].startswith("consumo_")
        if es_consumo:
            m3 = int(r["cantidad"])
            c.setFillColor(GRIS)
            c.drawString(cols[1], yy, f"{m3} {M3} × {pesos(r['valor_unitario'])}")
            c.setFillColor(HexNegro)
            c.drawRightString(cols[2] + 40, yy, f"{m3} {M3}")
            c.drawRightString(cols[3] + 50, yy, pesos(r["valor_unitario"]))
        c.setFont(FB, 8.5)
        c.drawRightString(cols[4], yy, pesos(r["valor"]))
    c.setStrokeColor(GRIS_LINEA)
    c.line(cols[3], yy - 6, cols[4], yy - 6)

    # Historial de consumo (barras) y estado de cuenta
    y5 = y4 - ht - 12
    hb = 108
    wb = 250
    _caja(c, M, y5 - hb, wb, hb, f"HISTORIAL DE CONSUMO ({M3})")
    hist = f.get("historial") or []
    if hist:
        maximo = max(h["consumo_m3"] for h in hist) or 1
        ancho_barra = (wb - 30) / max(len(hist), 1)
        for i, hh in enumerate(hist):
            alto_b = 60 * hh["consumo_m3"] / maximo
            bx = M + 15 + i * ancho_barra
            c.setFillColor(AZUL if hh["periodo"] == f["periodo"] else HexColor("#a4c2f4"))
            c.rect(bx + 4, y5 - hb + 22, ancho_barra - 8, max(alto_b, 1), stroke=0, fill=1)
            c.setFillColor(HexNegro)
            c.setFont(FB, 7)
            c.drawCentredString(bx + ancho_barra / 2, y5 - hb + 25 + alto_b, str(hh["consumo_m3"]))
            c.setFont(F, 6.5)
            c.setFillColor(GRIS)
            c.drawCentredString(bx + ancho_barra / 2, y5 - hb + 10, periodo_texto(hh["periodo"])[:3] + hh["periodo"][2:4])

    xe = M + wb + 10
    we = ANCHO - M - xe
    _caja(c, xe, y5 - hb, we, hb, "ESTADO DE CUENTA")
    abonos = f.get("abonos") or []
    anticipo = Decimal(f.get("anticipo_aplicado") or 0)
    sin_pagar = f" ({f['facturas_vencidas']} sin pagar)" if f["facturas_vencidas"] else ""
    # Renglones del estado de cuenta: (etiqueta, valor, color, raya debajo). La cuenta siempre se lee de arriba abajo.
    filas = []
    up = f.get("ultimo_pago")
    if abonos:
        # Deuda anterior - abonos = saldo anterior
        hubo_abono = any(a["tipo"] == "abono" for a in abonos)
        total_abonos = sum(a["aplicado"] for a in abonos)
        filas.append(("Deuda anterior", pesos(f["deuda_anterior"]), None, False))
        filas.append((("Abonos recibidos" if hubo_abono else "Pagos recibidos")
                      + (f" ({len(abonos)})" if len(abonos) > 1 else "") + " (se descuentan)",
                      pesos(total_abonos), VERDE, True))
        filas.append(("Saldo anterior" + sin_pagar, pesos(f["saldo_anterior"]), None, False))
    elif anticipo > 0:
        filas.append(("Último pago", f"{up['fecha'].strftime('%d/%m/%Y')}  ·  {pesos(up['valor'])}" if up
                      else "Sin pagos registrados", None, False))
        filas.append(("Saldo anterior" + sin_pagar, pesos(f["saldo_anterior"]), None, False))
    else:
        filas.append(("Último pago", f"{up['fecha'].strftime('%d/%m/%Y')}  ·  {pesos(up['valor'])}" if up
                      else "Sin pagos registrados", None, False))
        filas.append(("Facturas anteriores sin pagar", f["facturas_vencidas"], None, False))
        filas.append(("Saldo anterior", pesos(f["saldo_anterior"]), None, False))
    filas.append(("Valor de este mes", pesos(f["total_periodo"]), None, False))
    if anticipo > 0:
        # Tenía saldo a favor: se descuenta y el total es lo que de verdad debe pagar
        filas.append(("Saldo a favor (se descuenta)", pesos(anticipo), VERDE, False))
    inicio = 28 if len(filas) <= 4 else 25
    paso = (68 - inicio) / (len(filas) - 1) if len(filas) > 1 else 0
    for k, (etiqueta, valor, color, raya) in enumerate(filas):
        yy = y5 - inicio - paso * k
        _par(c, xe + 8, yy, etiqueta, valor, 128, ancho_total=we - 12, color=color)
        if raya:
            c.setStrokeColor(GRIS_LINEA)
            c.line(xe + 8 + 128, yy - min(4, paso * 0.3), xe + we - 10, yy - min(4, paso * 0.3))
    c.setFillColor(VERDE)
    c.roundRect(xe + 8, y5 - hb + 6, we - 16, 28, 5, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(FB, 9)
    c.drawString(xe + 16, y5 - hb + 16.5, "TOTAL A PAGAR")
    c.setFont(FB, 15)
    c.drawRightString(xe + we - 16, y5 - hb + 14.5, pesos(f["total_a_pagar"]))

    # Mensajes
    y6 = y5 - hb - 14
    c.setFont(F, 7.5)
    c.setFillColor(HexNegro)
    mensajes = []
    if f.get("acuerdo"):
        a = f["acuerdo"]
        mensajes.append(f"Acuerdo de pago vigente: {a['numero_cuotas']} cuotas de {pesos(a['valor_cuota'])}.")
    elif f["facturas_vencidas"] >= 3:
        mensajes.append(P.get("mensaje_deuda", "Usted tiene {facturas} facturas sin pagar.")
                        .replace("{facturas}", str(f["facturas_vencidas"])))
    if anticipo > 0:
        mensajes.append(f"Se descontaron {pesos(anticipo)} de saldo a favor (pagos anticipados). "
                        "El total a pagar ya tiene ese descuento.")
    if abonos:
        detalle = "; ".join(f"{a['fecha'].strftime('%d/%m/%Y')} recibo {a['numero_recibo']} {pesos(a['aplicado'])}"
                            + (" (abono)" if a["tipo"] == "abono" else "") for a in abonos[:4])
        mensajes.append(("Abonos recibidos: " if any(a["tipo"] == "abono" for a in abonos) else "Pagos recibidos: ")
                        + detalle + ("…" if len(abonos) > 4 else "") + ". Gracias.")
    if P.get("puntos_de_pago"):
        mensajes.append("Puntos de pago: " + P["puntos_de_pago"])
    mensajes.append(P.get("mensaje_factura", ""))
    for m in mensajes:
        c.drawString(M, y6, m[:150])
        y6 -= 11

    # Recuadro "Paga por transferencia o QR" (cuenta de la asociación, sin comisión de pasarela)
    pago = datos_pago(P, f["codigo"], f["numero"])
    if pago and f["estado"] == "emitida":
        arriba = min(y6 - 4, 262)
        alto = max(arriba - 186, 72)
        _caja(c, M, arriba - alto, ANCHO - 2 * M, alto, relleno=AZUL_CLARO)
        x_texto = M + 10
        if pago["qr"]:
            lado = alto - 10
            dibujar_imagen(c, pago["qr"], M + 6, arriba - alto + 5, lado, lado, preserveAspectRatio=True, mask="auto")
            x_texto = M + lado + 16
        c.setFillColor(AZUL)
        c.setFont(FB, 9)
        c.drawString(x_texto, arriba - 14, "PAGUE POR TRANSFERENCIA O ESCANEANDO EL QR, SIN HACER FILA")
        c.setFillColor(HexNegro)
        for i, linea in enumerate(pago["lineas"]):
            c.setFont(FB if linea.startswith("En la descripción") else F,
                      _ajustar(linea, F, 7.8, ANCHO - M - x_texto - 8))
            c.drawString(x_texto, arriba - 25 - 9 * i, linea)

    # Línea de corte
    yc = 178
    c.setDash(4, 3)
    c.setStrokeColor(GRIS)
    c.line(M, yc, ANCHO - M, yc)
    c.setDash()
    c.setFillColor(white)
    c.rect(ANCHO / 2 - 70, yc - 5, 140, 10, stroke=0, fill=1)
    c.setFillColor(GRIS)
    c.setFont(FB, 7)
    c.drawCentredString(ANCHO / 2, yc - 2.5, "DESPRENDIBLE DE PAGO")

    # Desprendible
    yd = yc - 14
    _encabezado(c, f, P, yd, compacto=True, ancho=ANCHO - 2 * M - 165)
    _par(c, M, yd - 46, "Suscriptor", f["suscriptor_nombre"], 70, ancho_total=205)
    _par(c, M, yd - 58, "Código / Factura", f"{f['codigo']}  ·  N.° {f['numero']}", 70)
    _par(c, M, yd - 70, "Periodo", periodo_texto(f["periodo"]), 70)
    _par(c, M, yd - 82, "Pago sin recargo", f["fecha_vencimiento"].strftime("%d/%m/%Y"), 70)
    _par(c, M, yd - 94, "Pago con recargo", f["fecha_limite_recargo"].strftime("%d/%m/%Y"), 70)

    # Desglose del desprendible (como la factura vieja)
    xg = M + 215
    cargo_fijo = sum(r["valor"] for r in f["detalle"] if r["concepto"] == "cargo_fijo")
    consumo = sum(r["valor"] for r in f["detalle"] if r["concepto"].startswith("consumo_"))
    otros = f["total_periodo"] - cargo_fijo - consumo
    renglones = [("Cargo fijo", cargo_fijo), ("Consumo", consumo), ("Otros cargos", otros),
                 ("Saldo anterior", f["saldo_anterior"])]
    if Decimal(f.get("anticipo_aplicado") or 0) > 0:
        renglones.append(("Saldo a favor", -Decimal(f["anticipo_aplicado"])))
    for i, (et, v) in enumerate(renglones):
        c.setFont(F, 7.5)
        c.setFillColor(GRIS)
        c.drawString(xg, yd - 46 - 12 * i, et)
        c.setFont(FB, 8)
        c.setFillColor(VERDE if v < 0 else HexNegro)
        c.drawRightString(xg + 112, yd - 46 - 12 * i, ("- " + pesos(-v)) if v < 0 else pesos(v))

    bx2 = ANCHO - M - 150
    c.setFillColor(VERDE)
    c.roundRect(bx2, yd - 58, 150, 40, 5, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(FB, 8)
    c.drawCentredString(bx2 + 75, yd - 30, "TOTAL A PAGAR")
    c.setFont(FB, 15)
    c.drawCentredString(bx2 + 75, yd - 50, pesos(f["total_a_pagar"]))

    codigo_pago = f"{f['codigo']}-{f['numero']}-{int(f['total_a_pagar'])}"
    barras = createBarcodeDrawing("Code128", value=codigo_pago, barHeight=24, barWidth=0.72, humanReadable=True,
                                  fontSize=6.5)
    renderPDF.draw(barras, c, ANCHO - M - barras.width, yd - 104)

    c.setFont(F, 6)
    c.setFillColor(GRIS)
    c.drawCentredString(ANCHO / 2, M - 12, f"{P.get('empresa_sigla', 'ASDAR')} · Sistema de facturación propio")


def _marca_borrador(c):
    """Marca de agua de la pre-factura: deja claro que no es una factura válida."""
    c.saveState()
    c.setFillColor(AZUL)
    c.setFillAlpha(0.13)
    c.setFont(FB, 64)
    c.translate(ANCHO / 2, ALTO / 2 + 40)
    c.rotate(30)
    c.drawCentredString(0, 0, "PRE-FACTURA")
    c.setFont(FB, 18)
    c.drawCentredString(0, -34, "Borrador para revisión · no es válida para pagar")
    c.restoreState()


def pdf_facturas(facturas, P, borrador=False):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    if borrador:
        c.setTitle("Pre-facturas (borrador)")
    else:
        c.setTitle("Facturas de acueducto" if len(facturas) > 1 else f"Factura {facturas[0]['numero']}")
    c.setAuthor(P.get("empresa_sigla", "ASDAR"))
    for f in facturas:
        ondas_membrete(c, ANCHO, ALTO, arriba=True, alto=20)
        ondas_membrete(c, ANCHO, ALTO, arriba=False, alto=12)
        _factura(c, f, P)
        if borrador:
            _marca_borrador(c)
        c.showPage()
    c.save()
    return buf.getvalue()

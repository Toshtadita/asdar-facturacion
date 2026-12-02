"""Pre-facturación: simula la liquidación del periodo SIN guardar nada.

Se usa exactamente el mismo cálculo de la liquidación real (tarifas, saldo anterior, intereses,
cargos y saldo a favor) dentro de una transacción que al final se deshace (rollback). Así lo que
se ve en la pre-factura es lo que va a salir en la factura.
"""
import hashlib
from datetime import datetime
from decimal import Decimal

from flask import g

from .. import db
from ..core.cartera import fechas_factura
from . import ErrorNegocio
from .facturacion import _facturar_lectura, _lecturas_para_facturar, dias_consumo, factura_completa
from .general import param_dec, param_int, usuario_id
from .lecturas import promedio_predio

ROJA, AMBAR, INFO = "rojo", "ambar", "info"


def _preparar_lecturas(periodo):
    """Fija temporalmente lo que se cobraría a las lecturas que aún no están aprobadas."""
    situacion = {}
    for l in db.todos("SELECT * FROM lectura WHERE periodo_id = %s AND estado <> 'aprobada'", (periodo["id"],)):
        if l["lectura_actual"] is not None and l["consumo"] is not None and l["consumo"] >= 0:
            facturado, metodo = int(l["consumo"]), "medido"
        else:
            facturado, metodo = promedio_predio(l["predio_id"], periodo["periodo"]), "promedio"
        db.ejecutar("UPDATE lectura SET consumo_facturado = %s, metodo = %s WHERE id = %s",
                    (facturado, metodo, l["id"]))
        situacion[l["predio_id"]] = (l["estado"], metodo)
    return situacion


def _historial_valores(predio_id, periodo):
    filas = db.todos(
        """SELECT f.total_periodo FROM factura f JOIN periodo pe ON pe.id = f.periodo_id
           WHERE f.predio_id = %s AND f.estado = 'emitida' AND pe.periodo < %s
           ORDER BY pe.periodo DESC LIMIT 6""", (predio_id, periodo))
    valores = [Decimal(f["total_periodo"]) for f in filas]
    return (sum(valores) / len(valores)).quantize(Decimal(1)) if valores else None


def _alertas(f, lectura, situacion, periodo):
    alertas = []
    estado, metodo = situacion.get(f["predio_id"], ("aprobada", f["metodo_consumo"]))
    if estado == "pendiente":
        alertas.append((ROJA, f"No se ha tomado la lectura: se cobraría por promedio ({f['consumo_m3']} m³)"))
    elif estado == "registrada" and lectura["alerta"]:
        alertas.append((ROJA, f"Lectura por revisar: {lectura['alerta']}"))
    elif estado == "registrada":
        alertas.append((AMBAR, "Lectura registrada pero sin aprobar"))
    elif lectura["alerta"]:
        alertas.append((AMBAR, f"Se aprobó con alerta: {lectura['alerta']}"))
    if lectura.get("correcciones"):
        antes = f" (antes {lectura['valor_original']})" if lectura.get("valor_original") is not None else ""
        alertas.append((AMBAR, f"Lectura corregida{antes}: {lectura['motivo_correccion'] or 'sin motivo'}"))
    if lectura["consumo"] is not None and lectura["consumo"] < 0:
        alertas.append((ROJA, "La lectura es menor que la anterior: corríjala antes de liquidar"))

    promedio_valor = _historial_valores(f["predio_id"], periodo["periodo"])
    f["promedio_valor"] = promedio_valor
    f["valor_alto"] = False
    if promedio_valor:
        factor = param_dec("factor_factura_alta", "1.5")
        minimo = Decimal(param_int("diferencia_minima_factura", 10000))
        actual = Decimal(f["total_periodo"])
        if actual > promedio_valor * factor and actual - promedio_valor >= minimo:
            f["valor_alto"] = True
            veces = (actual / promedio_valor).quantize(Decimal("0.1"))
            alertas.append((ROJA, f"Consumo de más: esta factura es {veces} veces lo normal"))
    if f["metodo_consumo"] == "medido" and f["consumo_m3"] == 0:
        alertas.append((AMBAR, "Consumo 0: confirme si la casa está sola o el medidor está parado"))
    if f["facturas_vencidas"] >= param_int("meses_para_aviso", 3):
        alertas.append((AMBAR, f"Debe {f['facturas_vencidas']} facturas: candidato a carta de cobro"))
    for r in f["detalle"]:
        if r["concepto"] == "cuota_medidor":
            alertas.append((INFO, f"Incluye {r['descripcion'].lower()} ($ {r['valor']:,.0f})".replace(",", ".")))
    if Decimal(f["pagado"]) > 0:
        alertas.append((INFO, "Se le descontará saldo a favor de pagos anteriores"))
    return alertas


def simular(periodo_id, pdf_de=None):
    """Devuelve (periodo, prefacturas, problemas). Con pdf_de=[predio_id...] devuelve además el PDF
    borrador de esas pre-facturas (se arma antes de deshacer la simulación)."""
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (periodo_id,))
    if not pe:
        raise ErrorNegocio("El periodo no existe.")
    if pe["estado"] != "abierto":
        raise ErrorNegocio("Este periodo ya fue liquidado: sus facturas están en Facturas.")
    c = db.con()
    c.rollback()  # empezar limpio: la simulación no debe mezclarse con nada pendiente
    problemas, prefacturas, pdf = [], [], None
    try:
        emision, vence, recargo = fechas_factura(pe["periodo"], param_int("dia_vencimiento", 15),
                                                 param_int("dias_recargo", 15))
        dias = dias_consumo(pe)
        tasa = param_dec("tasa_mora_mensual", "0")
        situacion = _preparar_lecturas(pe)
        lecturas = {l["predio_id"]: l for l in db.todos("SELECT * FROM lectura WHERE periodo_id = %s", (periodo_id,))}
        for l in _lecturas_para_facturar("l.periodo_id = %s", (periodo_id,)):
            try:
                factura_id, _ = _facturar_lectura(l, periodo_id, emision, vence, recargo, dias, tasa)
            except ErrorNegocio as e:
                if str(e) not in problemas:
                    problemas.append(str(e))
                continue
            f = factura_completa(factura_id)
            f["ruta_id"], f["lectura_id"] = l["ruta_id"], l["id"]
            lec = lecturas[l["predio_id"]]
            f["lectura_ant"], f["lectura_act"] = lec["lectura_anterior"], lec["lectura_actual"]
            f["estado_lectura"] = situacion.get(l["predio_id"], ("aprobada", None))[0]
            f["consumo_anterior"] = db.valor(
                """SELECT f.consumo_m3 FROM factura f JOIN periodo pe ON pe.id = f.periodo_id
                   WHERE f.predio_id = %s AND f.estado = 'emitida' AND pe.periodo < %s
                   ORDER BY pe.periodo DESC LIMIT 1""", (l["predio_id"], pe["periodo"]))
            f["promedio_m3"] = promedio_predio(l["predio_id"], pe["periodo"])
            f["alertas"] = _alertas(f, lecturas[l["predio_id"]], situacion, pe)
            niveles = {a[0] for a in f["alertas"]}
            f["nivel"] = ROJA if ROJA in niveles else AMBAR if AMBAR in niveles else "ok"
            prefacturas.append(f)
        if pdf_de is not None:
            from ..pdf.factura import pdf_facturas
            from .general import parametros
            elegidas = [f for f in prefacturas if not pdf_de or f["predio_id"] in pdf_de]
            pdf = pdf_facturas(elegidas, parametros(), borrador=True) if elegidas else None
    finally:
        c.rollback()
        g.pop("parametros", None)  # los consecutivos usados en la simulación no cuentan

    revisiones = {r["predio_id"]: r for r in db.todos(
        """SELECT r.*, u.nombre AS revisor FROM revision_prefactura r JOIN usuario u ON u.id = r.revisado_por
           WHERE r.periodo_id = %s""", (periodo_id,))}
    for f in prefacturas:
        f["revision"] = revisiones.get(f["predio_id"])
    return pe, prefacturas, problemas, pdf


def resumen(prefacturas):
    rojas = [f for f in prefacturas if f["nivel"] == ROJA]
    return {
        "n": len(prefacturas),
        "valor": sum(Decimal(f["total_periodo"]) for f in prefacturas),
        "m3": sum(int(f["consumo_m3"]) for f in prefacturas),
        "rojas": len(rojas),
        "ambar": sum(1 for f in prefacturas if f["nivel"] == AMBAR),
        "sin_revisar": sum(1 for f in rojas if not f["revision"]),
    }


def marcar_revisada(periodo_id, predio_id, nota=None):
    db.ejecutar(
        """INSERT INTO revision_prefactura (periodo_id, predio_id, revisado_por, revisado_en, nota)
           VALUES (%s, %s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE revisado_por = VALUES(revisado_por), revisado_en = VALUES(revisado_en),
                                   nota = VALUES(nota)""",
        (periodo_id, predio_id, usuario_id(), datetime.now(), (nota or "").strip()[:300] or None))
    db.con().commit()


def quitar_revision(periodo_id, predio_id):
    """Si la lectura cambia, la revisión anterior ya no vale."""
    db.ejecutar("DELETE FROM revision_prefactura WHERE periodo_id = %s AND predio_id = %s", (periodo_id, predio_id))


def huella(prefacturas):
    """Resumen de lo que se va a facturar (consumo y valor de cada predio). Si algo cambia, cambia la huella."""
    texto = "|".join(f"{f['predio_id']}:{f['consumo_m3']}:{Decimal(f['total_periodo']):.2f}"
                     for f in sorted(prefacturas, key=lambda x: x["predio_id"]))
    return hashlib.sha256(texto.encode()).hexdigest()


def motivos_para_no_confirmar(prefacturas, problemas):
    motivos = list(problemas)
    sin_aprobar = sum(1 for f in prefacturas if f["estado_lectura"] != "aprobada")
    if sin_aprobar:
        motivos.append(f"Faltan {sin_aprobar} lecturas por aprobar en Lecturas.")
    sin_revisar = resumen(prefacturas)["sin_revisar"]
    if sin_revisar:
        motivos.append(f"Faltan {sin_revisar} pre-facturas con alerta por revisar.")
    if not prefacturas:
        motivos.append("No hay facturas para generar.")
    return motivos


def confirmacion(periodo_id):
    return db.uno("""SELECT c.*, u.nombre AS confirmado_por_nombre FROM prefactura_confirmacion c
                     JOIN usuario u ON u.id = c.confirmado_por WHERE c.periodo_id = %s""", (periodo_id,))


def confirmar(periodo_id):
    """Deja constancia de que la pre-facturación se revisó completa y está lista para liquidar."""
    pe, prefacturas, problemas, _ = simular(periodo_id)
    motivos = motivos_para_no_confirmar(prefacturas, problemas)
    if motivos:
        raise ErrorNegocio("Todavía no se puede confirmar: " + " ".join(motivos))
    res = resumen(prefacturas)
    db.ejecutar(
        """REPLACE INTO prefactura_confirmacion (periodo_id, confirmado_por, confirmado_en, facturas, valor_total, huella)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (periodo_id, usuario_id(), datetime.now(), res["n"], res["valor"], huella(prefacturas)))
    from .general import auditar
    auditar("confirmar_prefacturacion", f"Periodo {pe['periodo']}: {res['n']} facturas por {res['valor']}")
    db.con().commit()
    return res


def anular_confirmacion(periodo_id):
    db.ejecutar("DELETE FROM prefactura_confirmacion WHERE periodo_id = %s", (periodo_id,))
    db.con().commit()


def verificar_confirmada(periodo_id):
    """Para liquidar: la pre-facturación debe estar confirmada y no haber cambiado desde entonces.
    Devuelve None si todo está bien, o el motivo por el que no se puede liquidar."""
    conf = confirmacion(periodo_id)
    if not conf:
        return "La pre-facturación de este periodo no se ha confirmado."
    _, prefacturas, _, _ = simular(periodo_id)
    if huella(prefacturas) != conf["huella"]:
        anular_confirmacion(periodo_id)
        return ("La pre-facturación cambió después de confirmarla (consumos, cargos o tarifas). "
                "Revísela y confírmela otra vez.")
    return None

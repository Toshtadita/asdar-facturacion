"""Liquidación del periodo: convierte lecturas aprobadas en facturas."""
from datetime import datetime, timedelta
from decimal import Decimal

from .. import db
from ..core.cartera import fechas_factura
from ..core.tarifas import Renglon, Tarifa, interes_mora, liquidar_consumo, pesos, total
from . import ErrorNegocio
from .general import auditar, param_dec, param_int, siguiente_consecutivo, usuario_id
from .medidores import renglones_de_cuotas, cuotas_para_factura, liberar_cuotas, marcar_cuotas
from .pagos import SQL_TIPO_PAGO, aplicar_saldo_a_favor, bloquear_predio


def tarifa_vigente(clase_uso_id, fecha):
    """La tarifa con la fecha 'vigente_desde' más reciente que no pase de la fecha dada."""
    return db.uno(
        """SELECT * FROM tarifa WHERE clase_uso_id = %s AND vigente_desde <= %s
           ORDER BY vigente_desde DESC LIMIT 1""", (clase_uso_id, fecha))


def dias_consumo(periodo):
    anterior = db.uno(
        """SELECT fecha_lectura FROM periodo WHERE ciclo_id = %s AND periodo < %s
           ORDER BY periodo DESC LIMIT 1""", (periodo["ciclo_id"], periodo["periodo"]))
    if not anterior:
        return 30
    return max(1, (periodo["fecha_lectura"] - anterior["fecha_lectura"]).days)


def vista_previa(periodo_id):
    """Revisa si se puede liquidar y cuánto se facturaría, sin guardar nada."""
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (periodo_id,))
    if not pe:
        raise ErrorNegocio("El periodo no existe.")
    problemas = []
    if pe["estado"] == "abierto":
        from .lecturas import sincronizar_predios_nuevos
        nuevos = sincronizar_predios_nuevos(periodo_id)
        if nuevos:
            problemas.append(f"Se agregaron {nuevos} predios nuevos al periodo: tómeles la lectura.")
        from .lecturas import lecturas_fuera_de_tiempo
        fuera = lecturas_fuera_de_tiempo(periodo_id)
        if fuera:
            problemas.append(f"{len(fuera)} predios empezaron el servicio después del corte de este mes "
                             f"({', '.join(x['codigo'] for x in fuera[:12])}): en Lecturas use «Sacar del mes».")
    sin_aprobar = db.todos("""SELECT p.codigo FROM lectura l JOIN predio p ON p.id = l.predio_id
                              WHERE l.periodo_id = %s AND l.estado <> 'aprobada' ORDER BY p.codigo""", (periodo_id,))
    if sin_aprobar:
        codigos = ", ".join(x["codigo"] for x in sin_aprobar[:12]) + ("…" if len(sin_aprobar) > 12 else "")
        problemas.append(f"Hay {len(sin_aprobar)} lecturas sin aprobar (predios {codigos}).")
    emision = fechas_factura(pe["periodo"], param_int("dia_vencimiento", 15), param_int("dias_recargo", 15))[0]
    sin_tarifa = db.todos(
        """SELECT DISTINCT cu.descripcion FROM lectura l JOIN predio p ON p.id = l.predio_id
           JOIN clase_uso cu ON cu.id = p.clase_uso_id
           WHERE l.periodo_id = %s AND NOT EXISTS (
               SELECT 1 FROM tarifa t WHERE t.clase_uso_id = p.clase_uso_id AND t.vigente_desde <= %s)""",
        (periodo_id, emision))
    for f in sin_tarifa:
        problemas.append(f"No hay tarifa vigente para '{f['descripcion']}'.")
    return pe, problemas


def liquidar_periodo(periodo_id, emision=None):
    """Genera una factura por cada lectura aprobada del periodo. Todo o nada."""
    pe, problemas = vista_previa(periodo_id)
    if pe["estado"] != "abierto":
        raise ErrorNegocio("Este periodo ya fue liquidado.")
    if problemas:
        raise ErrorNegocio(" ".join(problemas))

    emision, vence, recargo = fechas_factura(pe["periodo"], param_int("dia_vencimiento", 15),
                                             param_int("dias_recargo", 15), emision)
    dias = dias_consumo(pe)
    tasa = param_dec("tasa_mora_mensual", "0")
    creadas = 0
    with db.transaccion():
        db.uno("SELECT id FROM periodo WHERE id = %s FOR UPDATE", (periodo_id,))
        for l in _lecturas_para_facturar("l.periodo_id = %s", (periodo_id,)):
            _facturar_lectura(l, periodo_id, emision, vence, recargo, dias, tasa)
            creadas += 1
        db.ejecutar("UPDATE periodo SET estado = 'liquidado', liquidado_en = %s, liquidado_por = %s WHERE id = %s",
                    (datetime.now(), usuario_id(), periodo_id))
        auditar("liquidar_periodo", f"Periodo {pe['periodo']}: {creadas} facturas")
    return creadas


def _lecturas_para_facturar(condicion, params):
    return db.todos(
        f"""SELECT l.*, p.codigo, p.direccion, p.clase_uso_id, p.suscriptor_id, p.ruta_id,
                   s.nombre AS suscriptor_nombre,
                   CONCAT(s.tipo_documento, ' ', s.numero_documento) AS documento,
                   r.nombre AS ruta_nombre, cu.descripcion AS clase_uso_texto, m.numero_serie
            FROM lectura l
            JOIN predio p     ON p.id = l.predio_id
            JOIN suscriptor s ON s.id = p.suscriptor_id
            JOIN ruta r       ON r.id = p.ruta_id
            JOIN clase_uso cu ON cu.id = p.clase_uso_id
            JOIN medidor m    ON m.id = l.medidor_id
            WHERE {condicion}
            ORDER BY r.id, p.orden_ruta""", params)


def _facturar_lectura(l, periodo_id, emision, vence, recargo, dias, tasa, original=None):
    """Crea la factura de UNA lectura aprobada (la usan la liquidación y la refacturación).

    original: al CORREGIR una factura ya emitida (refacturar), lo que no es el consumo se copia tal cual de
    la factura original: sus mismos cargos, cuotas, intereses y deuda anterior. Así, corregir octubre en
    diciembre no le mete a octubre un cargo registrado en diciembre ni cambia su deuda anterior."""
    _verificar_inicio_servicio(l["predio_id"], emision)
    tarifa_fila = tarifa_vigente(l["clase_uso_id"], emision)
    if not tarifa_fila:
        raise ErrorNegocio(f"No hay tarifa vigente para {l['clase_uso_texto']}.")
    renglones = liquidar_consumo(int(l["consumo_facturado"]), Tarifa.desde_fila(tarifa_fila))

    if original:
        previas = {"deuda": original["saldo_anterior"], "n": original["facturas_vencidas"]}
        renglones += [Renglon(r["concepto"], r["descripcion"], Decimal(r["cantidad"]), Decimal(r["valor_unitario"]),
                              Decimal(r["valor"])) for r in original["mora"]]
        cargos = original["cargos"]
        cuotas = original["cuotas"]
        renglones_cuotas = renglones_de_cuotas(cuotas)
    else:
        # Deuda anterior (antes de esta factura)
        previas = db.uno(
            """SELECT COALESCE(SUM(saldo), 0) AS deuda, COUNT(*) AS n,
                      COALESCE(SUM(CASE WHEN fecha_vencimiento < %s THEN saldo END), 0) AS vencido
               FROM v_factura_saldo
               WHERE predio_id = %s AND saldo > 0 AND periodo_id <> %s AND fecha_emision <= %s""",
            (emision, l["predio_id"], periodo_id, emision))
        mora = interes_mora(Decimal(previas["vencido"]), tasa)
        if mora > 0:
            renglones.append(Renglon("interes_mora", f"Intereses de mora ({tasa}% mensual)", Decimal(1), mora, mora))
        # Solo los cargos registrados hasta la fecha de emisión; los posteriores van en la factura siguiente
        cargos = db.todos("""SELECT * FROM cargo_adicional WHERE predio_id = %s AND factura_id IS NULL
                             AND DATE(creado_en) <= %s ORDER BY id""", (l["predio_id"], emision))
        cuotas, renglones_cuotas = cuotas_para_factura(l["predio_id"], emision)
    for c in cargos:
        renglones.append(Renglon(c["concepto"], c["descripcion"], Decimal(1), Decimal(c["valor"]), pesos(c["valor"])))
    renglones += renglones_cuotas

    total_periodo = total(renglones)
    saldo_anterior = Decimal(previas["deuda"])
    numero = siguiente_consecutivo("siguiente_numero_factura")
    factura_id = db.ejecutar(
        """INSERT INTO factura (numero, predio_id, periodo_id, lectura_id, tarifa_id,
               suscriptor_nombre, suscriptor_documento, direccion, ruta_nombre, numero_medidor,
               clase_uso_texto, lectura_anterior, lectura_actual, consumo_m3, metodo_consumo,
               dias_consumo, fecha_emision, fecha_vencimiento, fecha_limite_recargo,
               total_periodo, saldo_anterior, facturas_vencidas, total_a_pagar, creado_por)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (numero, l["predio_id"], periodo_id, l["id"], tarifa_fila["id"],
         l["suscriptor_nombre"], l["documento"], l["direccion"], l["ruta_nombre"], l["numero_serie"],
         l["clase_uso_texto"], l["lectura_anterior"], l["lectura_actual"], l["consumo_facturado"],
         l["metodo"], dias, emision, vence, recargo,
         total_periodo, saldo_anterior, previas["n"], total_periodo + saldo_anterior, usuario_id()))
    db.ejecutar_varios(
        """INSERT INTO factura_detalle (factura_id, orden, concepto, descripcion, cantidad,
               valor_unitario, valor) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        [(factura_id, i + 1, r.concepto, r.descripcion, r.cantidad, r.valor_unitario, r.valor)
         for i, r in enumerate(renglones)])
    if cargos:
        db.ejecutar(f"UPDATE cargo_adicional SET factura_id = %s WHERE id IN ({','.join(['%s'] * len(cargos))})",
                    [factura_id] + [c["id"] for c in cargos])
    marcar_cuotas(cuotas, factura_id)
    # Si tenía saldo a favor (anticipos), se descuenta ya: la factura muestra lo que de verdad debe pagar
    bloquear_predio(l["predio_id"])
    anticipo = aplicar_saldo_a_favor(l["predio_id"])
    if anticipo > 0:
        db.ejecutar("""UPDATE factura SET anticipo_aplicado = %s, total_a_pagar = GREATEST(total_a_pagar - %s, 0)
                       WHERE id = %s""", (anticipo, anticipo, factura_id))
    return factura_id, numero


def _verificar_inicio_servicio(predio_id, emision):
    """Nunca se emite una factura con fecha anterior al inicio del servicio del predio."""
    from .lecturas import SQL_INICIO_SERVICIO
    inicio = db.valor("SELECT " + SQL_INICIO_SERVICIO + " FROM predio p WHERE p.id = %s", (predio_id,))
    if inicio and _como_fecha(inicio) > _como_fecha(emision):
        codigo = db.valor("SELECT codigo FROM predio WHERE id = %s", (predio_id,))
        raise ErrorNegocio(f"El predio {codigo} empezó el servicio el {_como_fecha(inicio):%d/%m/%Y}, después de la "
                           f"fecha de emisión ({_como_fecha(emision):%d/%m/%Y}): no se le puede facturar este mes. "
                           "Sáquelo del mes en Lecturas (botón «Sacar del mes»).")


def _como_fecha(v):
    from datetime import date as _d, datetime as _dt
    if isinstance(v, _dt):
        return v.date()
    if isinstance(v, _d):
        return v
    return _d.fromisoformat(str(v)[:10])


def refacturar(factura_id, consumo_correcto, motivo, lectura_actual=None):
    """Corrige una factura: la anula y genera otra del mismo periodo con el consumo correcto.
    Solo si la factura no tiene pagos (si los tiene, anule primero el pago)."""
    f = db.uno("SELECT * FROM factura WHERE id = %s AND estado = 'emitida'", (factura_id,))
    if not f or not f["lectura_id"]:
        raise ErrorNegocio("La factura no existe, ya está anulada o no tiene lectura asociada.")
    consumo_correcto = int(consumo_correcto)
    if consumo_correcto < 0:
        raise ErrorNegocio("El consumo no puede ser negativo.")
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (f["periodo_id"],))
    # Lo que la factura original cobraba además del consumo: se conserva igual en la corregida
    original = {
        "saldo_anterior": f["saldo_anterior"], "facturas_vencidas": f["facturas_vencidas"],
        "mora": db.todos("SELECT * FROM factura_detalle WHERE factura_id = %s AND concepto = 'interes_mora' ORDER BY orden",
                         (factura_id,)),
        "cargos": db.todos("SELECT * FROM cargo_adicional WHERE factura_id = %s ORDER BY id", (factura_id,)),
        "cuotas": db.todos("""SELECT fc.id, fc.numero, fc.valor, fi.id AS financiacion_id, fi.numero_cuotas,
                                     fi.descripcion
                              FROM financiacion_cuota fc JOIN financiacion fi ON fi.id = fc.financiacion_id
                              WHERE fc.factura_id = %s ORDER BY fi.id""", (factura_id,)),
    }
    with db.transaccion():
        _anular(factura_id, f"Refacturada: {motivo}")
        db.ejecutar("""UPDATE lectura SET consumo_facturado = %s, metodo = 'ajustado',
                           lectura_actual = COALESCE(%s, lectura_actual), revisada_por = %s WHERE id = %s""",
                    (consumo_correcto, lectura_actual, usuario_id(), f["lectura_id"]))
        l = _lecturas_para_facturar("l.id = %s", (f["lectura_id"],))[0]
        nuevo_id, numero = _facturar_lectura(l, f["periodo_id"], f["fecha_emision"], f["fecha_vencimiento"],
                                             f["fecha_limite_recargo"], f["dias_consumo"],
                                             param_dec("tasa_mora_mensual", "0"), original=original)
        auditar("refacturar", f"Factura {f['numero']} -> {numero} ({pe['periodo']}): {f['consumo_m3']} -> {consumo_correcto} m³. {motivo}")
        aviso = _ajustar_mes_siguiente(f, lectura_actual, numero) if lectura_actual is not None else None
    return nuevo_id, aviso


def _ajustar_mes_siguiente(f, lectura_actual, numero):
    """Si se corrigió la lectura final de un mes, el mes siguiente debe arrancar de ese valor."""
    from .lecturas import recalcular_lectura
    actual = db.uno("SELECT * FROM lectura WHERE id = %s", (f["lectura_id"],))
    sig = db.uno(
        """SELECT l.*, pe.periodo, pe.estado AS estado_periodo FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
           WHERE l.medidor_id = %s AND pe.periodo > (SELECT periodo FROM periodo WHERE id = %s)
           ORDER BY pe.periodo LIMIT 1""", (actual["medidor_id"], f["periodo_id"]))
    if not sig or int(sig["lectura_anterior"]) == int(lectura_actual):
        return None
    if sig["estado_periodo"] != "abierto":
        return (f"Ojo: la factura de {sig['periodo']} ya salió con lectura anterior {sig['lectura_anterior']}. "
                f"Revísela y corríjala también (ahora debería arrancar en {lectura_actual}).")
    db.ejecutar("UPDATE lectura SET lectura_anterior = %s WHERE id = %s", (int(lectura_actual), sig["id"]))
    recalcular_lectura(sig["id"], f"La lectura anterior cambió de {sig['lectura_anterior']} a {lectura_actual} "
                                  f"por la corrección de la factura (nueva {numero}). Revise el consumo.")
    return (f"La lectura de {sig['periodo']} ahora arranca en {lectura_actual}"
            + (" y quedó para revisar." if sig["estado"] != "pendiente" else "."))


def _anular(factura_id, motivo):
    f = db.uno("SELECT * FROM v_factura_saldo WHERE id = %s", (factura_id,))
    if not f:
        raise ErrorNegocio("La factura no existe o ya está anulada.")
    if Decimal(f["pagado"]) > 0:
        raise ErrorNegocio("La factura tiene pagos aplicados: anule primero los pagos.")
    db.ejecutar("UPDATE factura SET estado = 'anulada', motivo_anulacion = %s, anulada_en = NOW() WHERE id = %s",
                (motivo[:200], factura_id))
    db.ejecutar("UPDATE cargo_adicional SET factura_id = NULL WHERE factura_id = %s", (factura_id,))
    liberar_cuotas(factura_id)
    return f


def anular_factura(factura_id, motivo):
    """Anula una factura sin pagos. Sus cargos adicionales vuelven a quedar pendientes."""
    if not motivo or len(motivo.strip()) < 5:
        raise ErrorNegocio("Escriba el motivo de la anulación.")
    with db.transaccion():
        f = _anular(factura_id, motivo.strip())
        auditar("anular_factura", f"Factura {f['numero']}: {motivo}")


def abonos_de_factura(f):
    """Pagos y abonos recibidos desde la factura anterior hasta la emisión de esta.
    Devuelve (lista, deuda_anterior), donde deuda_anterior - abonos = saldo anterior de esta factura."""
    desde = db.valor(
        """SELECT MAX(f2.fecha_emision) FROM factura f2 JOIN periodo pe ON pe.id = f2.periodo_id
           WHERE f2.predio_id = %s AND f2.estado = 'emitida' AND f2.id <> %s
             AND pe.periodo < (SELECT periodo FROM periodo WHERE id = %s)""",
        (f["predio_id"], f["id"], f["periodo_id"]))
    pagos = db.todos(
        f"""SELECT pg.id, pg.fecha, pg.numero_recibo, pg.valor, pg.deuda_antes, pg.deuda_despues,
                   {SQL_TIPO_PAGO} AS tipo,
                   (SELECT COALESCE(SUM(pa.valor), 0) FROM pago_aplicacion pa
                     WHERE pa.pago_id = pg.id AND pa.factura_id <> %s) AS aplicado
            FROM pago pg
            WHERE pg.predio_id = %s AND pg.estado = 'aplicado' AND pg.fecha <= %s
              AND pg.fecha > %s
            ORDER BY pg.fecha, pg.id""",
        (f["id"], f["predio_id"], f["fecha_emision"], desde or (f["fecha_emision"] - timedelta(days=62))))
    pagos = [p for p in pagos if p["aplicado"] > 0]
    deuda_anterior = Decimal(f["saldo_anterior"]) + sum(Decimal(p["aplicado"]) for p in pagos)
    return pagos, deuda_anterior


def factura_completa(factura_id):
    f = db.uno(
        """SELECT f.*, pe.periodo, p.codigo, cu.estrato
           FROM factura f JOIN periodo pe ON pe.id = f.periodo_id
           JOIN predio p ON p.id = f.predio_id
           JOIN clase_uso cu ON cu.id = p.clase_uso_id
           WHERE f.id = %s""", (factura_id,))
    if not f:
        return None
    # Aparte y no con LEFT JOIN: MariaDB calcularía el saldo de TODAS las facturas cada vez
    f.update(db.uno("SELECT saldo, pagado FROM v_factura_saldo WHERE id = %s", (factura_id,)) or {"saldo": 0, "pagado": 0})
    f["detalle"] = db.todos("SELECT * FROM factura_detalle WHERE factura_id = %s ORDER BY orden", (factura_id,))
    f["lectura"] = db.uno("""SELECT l.consumo, l.consumo_promedio_descontado, l.consumo_retirado, l.lectura_retiro,
                                    v.numero_serie AS serie_retirado, v.fecha_retiro
                             FROM lectura l LEFT JOIN medidor v ON v.id = l.medidor_retirado_id
                             WHERE l.id = %s""", (f["lectura_id"],)) if f["lectura_id"] else None
    f["ultimo_pago"] = db.uno(
        """SELECT fecha, valor FROM pago WHERE predio_id = %s AND estado = 'aplicado' AND fecha <= %s
           ORDER BY fecha DESC, id DESC LIMIT 1""", (f["predio_id"], f["fecha_emision"]))
    f["abonos"], f["deuda_anterior"] = abonos_de_factura(f)
    f["acuerdo"] = db.uno(
        "SELECT * FROM acuerdo_pago WHERE predio_id = %s AND estado = 'vigente' ORDER BY fecha DESC LIMIT 1",
        (f["predio_id"],))
    f["historial"] = db.todos(
        """SELECT pe.periodo, f2.consumo_m3 FROM factura f2 JOIN periodo pe ON pe.id = f2.periodo_id
           WHERE f2.predio_id = %s AND f2.estado = 'emitida' AND pe.periodo <= %s
           ORDER BY pe.periodo DESC LIMIT 6""", (f["predio_id"], f["periodo"]))[::-1]
    return f

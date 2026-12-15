"""Cartera social: morosos, acuerdos de pago, cartas automáticas, suspensión/reconexión."""
from datetime import date, timedelta
from decimal import Decimal

from .. import db
from ..core.cartera import cuotas_acuerdo, cumple_reconexion
from . import ErrorNegocio
from .general import auditar, param_dec, param_int, usuario_id
from .pagos import deuda_predio


def listado_cartera(minimo_vencidas=1, ruta_id=None):
    sql = """SELECT c.predio_id, c.deuda, c.facturas_vencidas, c.vencimiento_mas_antiguo,
                    p.codigo, p.direccion, p.estado AS estado_predio, s.nombre, s.telefono, r.nombre AS ruta,
                    (SELECT COUNT(*) FROM acuerdo_pago a WHERE a.predio_id = p.id AND a.estado = 'vigente') AS acuerdos,
                    (SELECT MAX(av.fecha) FROM aviso_cobro av WHERE av.predio_id = p.id AND av.estado <> 'anulado') AS ultimo_aviso
             FROM v_cartera_predio c
             JOIN predio p ON p.id = c.predio_id
             JOIN suscriptor s ON s.id = p.suscriptor_id
             JOIN ruta r ON r.id = p.ruta_id
             WHERE c.facturas_vencidas >= %s"""
    params = [minimo_vencidas]
    if ruta_id:
        sql += " AND p.ruta_id = %s"
        params.append(ruta_id)
    return db.todos(sql + " ORDER BY c.facturas_vencidas DESC, c.deuda DESC", params)


def candidatos_aviso(hoy=None):
    """Predios con N o más facturas vencidas, SIN acuerdo vigente y sin carta en los últimos 30 días."""
    hoy = hoy or date.today()
    return db.todos(
        """SELECT c.predio_id, c.deuda, c.facturas_vencidas
           FROM v_cartera_predio c
           WHERE c.facturas_vencidas >= %s
             AND NOT EXISTS (SELECT 1 FROM acuerdo_pago a WHERE a.predio_id = c.predio_id AND a.estado = 'vigente')
             AND NOT EXISTS (SELECT 1 FROM aviso_cobro av WHERE av.predio_id = c.predio_id
                             AND av.estado IN ('generado','entregado') AND av.fecha > %s)""",
        (param_int("meses_para_aviso", 3), hoy - timedelta(days=30)))


def generar_avisos(hoy=None):
    hoy = hoy or date.today()
    candidatos = candidatos_aviso(hoy)
    with db.transaccion():
        ids = [db.ejecutar(
            """INSERT INTO aviso_cobro (predio_id, fecha, facturas_vencidas, deuda, creado_por)
               VALUES (%s, %s, %s, %s, %s)""",
            (c["predio_id"], hoy, c["facturas_vencidas"], c["deuda"], usuario_id())) for c in candidatos]
        if ids:
            auditar("generar_avisos", f"{len(ids)} cartas de cobro")
    return ids


def aviso_completo(aviso_id):
    a = db.uno(
        """SELECT av.*, p.codigo, p.direccion, s.nombre, s.tipo_documento, s.numero_documento, r.nombre AS ruta
           FROM aviso_cobro av JOIN predio p ON p.id = av.predio_id
           JOIN suscriptor s ON s.id = p.suscriptor_id JOIN ruta r ON r.id = p.ruta_id
           WHERE av.id = %s""", (aviso_id,))
    if a:
        a["facturas"] = db.todos(
            """SELECT v.numero, pe.periodo, v.fecha_vencimiento, v.total_periodo, v.saldo
               FROM v_factura_saldo v JOIN periodo pe ON pe.id = v.periodo_id
               WHERE v.predio_id = %s AND v.saldo > 0 AND v.fecha_emision <= %s
               ORDER BY v.fecha_emision""", (a["predio_id"], a["fecha"]))
    return a


def cambiar_estado_aviso(aviso_id, estado, observacion=None):
    if estado not in ("entregado", "atendido", "anulado"):
        raise ErrorNegocio("Estado no válido.")
    db.ejecutar(
        """UPDATE aviso_cobro SET estado = %s, observacion = COALESCE(%s, observacion),
               fecha_entrega = CASE WHEN %s = 'entregado' THEN CURDATE() ELSE fecha_entrega END
           WHERE id = %s""", (estado, observacion or None, estado, aviso_id))
    auditar("aviso_estado", f"Aviso {aviso_id} -> {estado}")
    db.con().commit()


def crear_acuerdo(predio_id, fecha, numero_cuotas, observacion=None, deuda_acordada=None):
    deuda = Decimal(deuda_acordada) if deuda_acordada else deuda_predio(predio_id)
    numero_cuotas = int(numero_cuotas)
    if deuda <= 0:
        raise ErrorNegocio("El predio no tiene deuda.")
    if not 1 <= numero_cuotas <= 36:
        raise ErrorNegocio("El número de cuotas debe estar entre 1 y 36.")
    cuota, ultima = cuotas_acuerdo(deuda, numero_cuotas)  # suman exactamente la deuda
    with db.transaccion():
        db.ejecutar("UPDATE acuerdo_pago SET estado = 'anulado' WHERE predio_id = %s AND estado = 'vigente'",
                    (predio_id,))
        acuerdo_id = db.ejecutar(
            """INSERT INTO acuerdo_pago (predio_id, fecha, deuda_acordada, numero_cuotas, valor_cuota,
                   observacion, creado_por) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (predio_id, fecha, deuda, numero_cuotas, cuota, observacion or None, usuario_id()))
        # Las cartas pendientes de ese predio quedan atendidas
        db.ejecutar("UPDATE aviso_cobro SET estado = 'atendido' WHERE predio_id = %s AND estado IN ('generado','entregado')",
                    (predio_id,))
        auditar("crear_acuerdo", f"Predio {predio_id}: ${deuda} en {numero_cuotas} cuotas "
                                 f"({cuota} c/u, la última {ultima})")
    return acuerdo_id


def cambiar_estado_acuerdo(acuerdo_id, estado):
    if estado not in ("cumplido", "incumplido", "anulado"):
        raise ErrorNegocio("Estado no válido.")
    db.ejecutar("UPDATE acuerdo_pago SET estado = %s WHERE id = %s", (estado, acuerdo_id))
    auditar("acuerdo_estado", f"Acuerdo {acuerdo_id} -> {estado}")
    db.con().commit()


def registrar_suspension(predio_id, observacion=None):
    if param_int("suspension_habilitada", 0) != 1:
        raise ErrorNegocio("Las suspensiones están desactivadas (parámetro suspension_habilitada).")
    p = db.uno("SELECT * FROM predio WHERE id = %s", (predio_id,))
    if p["estado"] != "activo":
        raise ErrorNegocio("Solo se puede suspender un predio activo.")
    deuda = deuda_predio(predio_id)
    with db.transaccion():
        db.ejecutar("UPDATE predio SET estado = 'suspendido' WHERE id = %s", (predio_id,))
        db.ejecutar("""INSERT INTO novedad_servicio (predio_id, tipo, fecha, deuda, observacion, autorizado_por)
                       VALUES (%s, 'suspension', CURDATE(), %s, %s, %s)""",
                    (predio_id, deuda, observacion or None, usuario_id()))
        auditar("suspension", f"Predio {predio_id} deuda ${deuda}")


def registrar_reconexion(predio_id, cobrar=True, observacion=None):
    p = db.uno("SELECT * FROM predio WHERE id = %s", (predio_id,))
    if p["estado"] != "suspendido":
        raise ErrorNegocio("El predio no está suspendido.")
    susp = db.uno("""SELECT * FROM novedad_servicio WHERE predio_id = %s AND tipo = 'suspension'
                     ORDER BY fecha DESC, id DESC LIMIT 1""", (predio_id,))
    deuda_inicial = Decimal(susp["deuda"]) if susp else Decimal(0)
    deuda_actual = deuda_predio(predio_id)
    pct = param_dec("porcentaje_minimo_reconexion", "50")
    if not cumple_reconexion(deuda_inicial, deuda_actual, pct):
        falta = deuda_inicial * pct / 100 - (deuda_inicial - deuda_actual)
        raise ErrorNegocio(f"Debe pagar al menos el {pct}% de la deuda. Le faltan ${falta:,.0f}.")
    valor = param_dec("valor_reconexion", "0") if cobrar else Decimal(0)
    with db.transaccion():
        db.ejecutar("UPDATE predio SET estado = 'activo' WHERE id = %s", (predio_id,))
        db.ejecutar("""INSERT INTO novedad_servicio (predio_id, tipo, fecha, deuda, valor_pagado, valor_cobrado,
                       observacion, autorizado_por) VALUES (%s, 'reconexion', CURDATE(), %s, %s, %s, %s, %s)""",
                    (predio_id, deuda_actual, deuda_inicial - deuda_actual, valor, observacion or None, usuario_id()))
        if valor > 0:
            db.ejecutar("""INSERT INTO cargo_adicional (predio_id, concepto, descripcion, valor, creado_por)
                           VALUES (%s, 'reconexion', 'Reconexión del servicio', %s, %s)""",
                        (predio_id, valor, usuario_id()))
        auditar("reconexion", f"Predio {predio_id} cobro ${valor}")

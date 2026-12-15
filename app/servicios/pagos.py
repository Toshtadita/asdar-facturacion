"""Caja: registrar pagos (abonos), aplicarlos a la factura más vieja y anularlos."""
from decimal import Decimal

import pymysql

from .. import db
from ..core.cartera import aplicar_fifo
from . import ErrorNegocio
from .general import auditar, siguiente_consecutivo, usuario_id

MEDIOS = {
    "efectivo_oficina": "Efectivo en oficina",
    "banco": "Consignación en banco",
    "transferencia": "Transferencia",
    "otro": "Otro",
}


def facturas_pendientes(predio_id):
    return db.todos(
        """SELECT * FROM v_factura_saldo WHERE predio_id = %s AND saldo > 0
           ORDER BY fecha_emision, numero""", (predio_id,))


def deuda_predio(predio_id):
    return Decimal(db.valor("SELECT COALESCE(SUM(saldo), 0) FROM v_factura_saldo WHERE predio_id = %s AND saldo > 0",
                            (predio_id,)))


def saldo_a_favor(predio_id):
    """Plata pagada que todavía no se ha aplicado a ninguna factura."""
    return Decimal(db.valor(
        """SELECT COALESCE(SUM(p.valor - COALESCE(a.aplicado, 0)), 0)
           FROM pago p
           LEFT JOIN (SELECT pago_id, SUM(valor) AS aplicado FROM pago_aplicacion GROUP BY pago_id) a
                  ON a.pago_id = p.id
           WHERE p.predio_id = %s AND p.estado = 'aplicado'""", (predio_id,)))


def aplicar_saldo_a_favor(predio_id):
    """Usa los sobrantes de pagos anteriores para cubrir facturas pendientes. Devuelve cuánto aplicó."""
    pagos = db.todos(
        """SELECT p.id, p.valor - COALESCE(SUM(pa.valor), 0) AS disponible
           FROM pago p LEFT JOIN pago_aplicacion pa ON pa.pago_id = p.id
           WHERE p.predio_id = %s AND p.estado = 'aplicado'
           GROUP BY p.id, p.valor, p.fecha
           HAVING disponible > 0
           ORDER BY p.fecha, p.id""", (predio_id,))
    total = Decimal(0)
    for pago in pagos:
        pendientes = [(f["id"], f["saldo"]) for f in facturas_pendientes(predio_id)]
        if not pendientes:
            break
        aplicaciones, _ = aplicar_fifo(Decimal(pago["disponible"]), pendientes)
        db.ejecutar_varios("INSERT INTO pago_aplicacion (pago_id, factura_id, valor) VALUES (%s, %s, %s)",
                           [(pago["id"], fid, v) for fid, v in aplicaciones])
        total += sum(v for _, v in aplicaciones)
    return total


def _fecha_pago(fecha):
    """Un pago no puede tener fecha futura: bajaría la deuda y sumaría al recaudo antes de recibir el dinero."""
    from datetime import date
    if not fecha:
        return date.today()
    if isinstance(fecha, str):
        try:
            fecha = date.fromisoformat(fecha.strip())
        except ValueError:
            raise ErrorNegocio(f"La fecha del pago no es válida: {fecha}.")
    if hasattr(fecha, "date") and callable(fecha.date):
        fecha = fecha.date()
    if fecha > date.today():
        raise ErrorNegocio(f"La fecha del pago ({fecha:%d/%m/%Y}) es posterior a hoy. Registre el pago el día "
                           "en que se recibe el dinero (para un cheque o consignación futura, espere a que se haga efectiva).")
    return fecha


def registrar_pago(predio_id, fecha, valor, medio, referencia=None, observacion=None):
    valor = Decimal(str(valor))
    if valor <= 0:
        raise ErrorNegocio("El valor del pago debe ser mayor que cero.")
    if medio not in MEDIOS:
        raise ErrorNegocio("Medio de pago no válido.")
    fecha = _fecha_pago(fecha)
    referencia = (referencia or "").strip() or None
    if medio in ("banco", "transferencia") and not referencia:
        raise ErrorNegocio("Para consignaciones y transferencias escriba el número del comprobante.")
    if referencia and medio in ("banco", "transferencia"):
        # Evita registrar dos veces el mismo comprobante (por error o por un pantallazo reenviado)
        repetido = db.uno("""SELECT numero_recibo FROM pago WHERE referencia = %s AND medio = %s
                             AND estado = 'aplicado'""", (referencia, medio))
        if repetido:
            raise ErrorNegocio(f"Ese comprobante ya se registró en el recibo {repetido['numero_recibo']}.")
    if not db.uno("SELECT id FROM predio WHERE id = %s", (predio_id,)):
        raise ErrorNegocio("El predio no existe.")
    try:
        return _registrar(predio_id, fecha, valor, medio, referencia, observacion)
    except pymysql.err.IntegrityError as e:
        if "uq_pago_referencia_activa" in str(e) or "referencia_activa" in str(e):
            raise ErrorNegocio("Ese comprobante ya se registró en otro recibo (lo registraron al mismo tiempo).")
        raise


def bloquear_predio(predio_id):
    """Los cobros de un mismo predio se hacen uno por uno: si dos cajeros cobran a la vez, el segundo espera
    a que termine el primero y ve la deuda ya actualizada (así nunca se cobra dos veces la misma factura)."""
    db.uno("SELECT id FROM predio WHERE id = %s FOR UPDATE", (predio_id,))


def _registrar(predio_id, fecha, valor, medio, referencia, observacion):
    db.con().commit()  # empieza limpio: lo que se lea después del bloqueo es lo último guardado
    with db.transaccion():
        bloquear_predio(predio_id)
        deuda_antes = deuda_predio(predio_id)
        numero = siguiente_consecutivo("siguiente_numero_recibo")
        pago_id = db.ejecutar(
            """INSERT INTO pago (numero_recibo, predio_id, fecha, valor, medio, referencia, observacion, creado_por)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (numero, predio_id, fecha, valor, medio, referencia or None, observacion or None, usuario_id()))
        aplicaciones, sobrante = aplicar_fifo(valor, [(f["id"], f["saldo"]) for f in facturas_pendientes(predio_id)])
        db.ejecutar_varios("INSERT INTO pago_aplicacion (pago_id, factura_id, valor) VALUES (%s, %s, %s)",
                           [(pago_id, fid, v) for fid, v in aplicaciones])
        db.ejecutar("UPDATE pago SET deuda_antes = %s, deuda_despues = %s WHERE id = %s",
                    (deuda_antes, max(deuda_antes - sum(v for _, v in aplicaciones), Decimal(0)), pago_id))
        actualizar_acuerdos(predio_id, pago_id)
        auditar("registrar_pago", f"Recibo {numero} predio {predio_id} ${valor}")
    return pago_id, numero, sobrante


def anular_pago(pago_id, motivo):
    p = db.uno("SELECT * FROM pago WHERE id = %s", (pago_id,))
    if not p or p["estado"] == "anulado":
        raise ErrorNegocio("El pago no existe o ya está anulado.")
    if not motivo or len(motivo.strip()) < 5:
        raise ErrorNegocio("Escriba el motivo de la anulación.")
    with db.transaccion():
        bloquear_predio(p["predio_id"])
        db.ejecutar("UPDATE pago SET estado = 'anulado', motivo_anulacion = %s, anulado_en = NOW() WHERE id = %s",
                    (motivo.strip(), pago_id))
        # Las aplicaciones de un pago anulado dejan de contar (la vista filtra por estado),
        # y si otros pagos tenían sobrante, cubren lo que quedó al descubierto.
        aplicar_saldo_a_favor(p["predio_id"])
        # Si este pago había dejado cumplido un acuerdo y ahora vuelve a haber deuda, el acuerdo sigue vigente
        if deuda_predio(p["predio_id"]) > 0:
            db.ejecutar("""UPDATE acuerdo_pago SET estado = 'vigente', cumplido_por_pago = NULL
                           WHERE cumplido_por_pago = %s AND estado = 'cumplido'""", (pago_id,))
        auditar("anular_pago", f"Recibo {p['numero_recibo']}: {motivo}")


def actualizar_acuerdos(predio_id, pago_id=None):
    """Si el predio ya quedó a paz y salvo, sus acuerdos vigentes pasan a 'cumplido' (y se anota con qué pago)."""
    if deuda_predio(predio_id) <= 0:
        db.ejecutar("""UPDATE acuerdo_pago SET estado = 'cumplido', cumplido_por_pago = %s
                       WHERE predio_id = %s AND estado = 'vigente'""", (pago_id, predio_id))


TIPOS_PAGO = {"abono": "Abono", "total": "Pago total", "anticipado": "Pago anticipado"}

# Para usar en consultas SQL sobre la tabla pago (alias pg)
SQL_TIPO_PAGO = """CASE WHEN pg.deuda_antes IS NULL THEN NULL
                        WHEN pg.deuda_antes <= 0 THEN 'anticipado'
                        WHEN pg.deuda_despues > 0 THEN 'abono' ELSE 'total' END"""


def tipo_pago(p):
    """Abono: quedó debiendo. Pago total: quedó a paz y salvo. Anticipado: no debía nada."""
    if p.get("deuda_antes") is None:
        return None
    if Decimal(p["deuda_antes"]) <= 0:
        return "anticipado"
    return "abono" if Decimal(p["deuda_despues"] or 0) > 0 else "total"


def pago_completo(pago_id):
    p = db.uno(
        """SELECT pg.*, pr.codigo, pr.direccion, s.nombre AS suscriptor, s.numero_documento,
                  u.nombre AS cajero
           FROM pago pg JOIN predio pr ON pr.id = pg.predio_id
           JOIN suscriptor s ON s.id = pr.suscriptor_id
           LEFT JOIN usuario u ON u.id = pg.creado_por
           WHERE pg.id = %s""", (pago_id,))
    if p:
        p["aplicaciones"] = db.todos(
            """SELECT pa.valor, f.numero, f.total_periodo, pe.periodo,
                      f.total_periodo - (SELECT COALESCE(SUM(pa2.valor), 0) FROM pago_aplicacion pa2
                                         JOIN pago p2 ON p2.id = pa2.pago_id
                                         WHERE pa2.factura_id = f.id AND p2.estado = 'aplicado'
                                           AND p2.id <= pa.pago_id) AS queda
               FROM pago_aplicacion pa
               JOIN factura f ON f.id = pa.factura_id JOIN periodo pe ON pe.id = f.periodo_id
               WHERE pa.pago_id = %s ORDER BY f.fecha_emision""", (pago_id,))
        p["tipo"] = tipo_pago(p)
        p["deuda_actual"] = deuda_predio(p["predio_id"])
        p["a_favor"] = saldo_a_favor(p["predio_id"])
    return p

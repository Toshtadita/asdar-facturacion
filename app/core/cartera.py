"""Reglas de cartera: aplicación de pagos y fechas de la factura."""
import calendar
from datetime import date, timedelta
from decimal import Decimal


def aplicar_fifo(valor_disponible: Decimal, facturas_pendientes):
    """Reparte un pago entre facturas pendientes, la MÁS ANTIGUA primero.

    facturas_pendientes: lista de (factura_id, saldo) ya ordenada de vieja a nueva.
    Devuelve (aplicaciones, sobrante) donde aplicaciones = [(factura_id, valor), ...].
    """
    restante = Decimal(valor_disponible)
    aplicaciones = []
    for factura_id, saldo in facturas_pendientes:
        if restante <= 0:
            break
        saldo = Decimal(saldo)
        if saldo <= 0:
            continue
        abono = min(saldo, restante)
        aplicaciones.append((factura_id, abono))
        restante -= abono
    return aplicaciones, restante


def ultimo_dia(periodo: str) -> date:
    anio, mes = map(int, periodo.split("-"))
    return date(anio, mes, calendar.monthrange(anio, mes)[1])


def fechas_factura(periodo: str, dia_vencimiento: int, dias_recargo: int, emision: date | None = None):
    """Fechas como en ASDAR: emisión el último día del mes, vence el día 15 del mes
    siguiente y el pago con recargo 15 días después."""
    emision = emision or ultimo_dia(periodo)
    anio, mes = emision.year + (emision.month // 12), (emision.month % 12) + 1
    dia = min(dia_vencimiento, calendar.monthrange(anio, mes)[1])
    vencimiento = date(anio, mes, dia)
    return emision, vencimiento, vencimiento + timedelta(days=dias_recargo)


def periodo_siguiente(periodo: str) -> str:
    anio, mes = map(int, periodo.split("-"))
    return f"{anio + mes // 12}-{mes % 12 + 1:02d}"


def periodo_anterior(periodo: str) -> str:
    anio, mes = map(int, periodo.split("-"))
    return f"{anio}-{mes - 1:02d}" if mes > 1 else f"{anio - 1}-12"


def cumple_reconexion(deuda_al_suspender: Decimal, deuda_actual: Decimal, porcentaje_minimo: Decimal) -> bool:
    """Para reconectar debe pagar el total o al menos el % mínimo de la deuda."""
    if deuda_actual <= 0:
        return True
    pagado = Decimal(deuda_al_suspender) - Decimal(deuda_actual)
    return pagado >= Decimal(deuda_al_suspender) * Decimal(porcentaje_minimo) / 100

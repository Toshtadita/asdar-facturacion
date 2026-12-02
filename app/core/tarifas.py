"""Cálculo de la factura de un mes según la tarifa por rangos de consumo.

Ejemplo real de ASDAR (estrato 1, sep-2026): básico 0-20 m³ a $1.600,
complementario 21-40 m³ a $1.600, suntuario más de 40 m³ a $1.700, cargo fijo $7.000.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


def pesos(valor) -> Decimal:
    """Redondea a pesos enteros (en Colombia no se cobran centavos)."""
    return Decimal(valor).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Tarifa:
    cargo_fijo: Decimal
    limite_basico_m3: int
    limite_complementario_m3: int
    valor_m3_basico: Decimal
    valor_m3_complementario: Decimal
    valor_m3_suntuario: Decimal

    @classmethod
    def desde_fila(cls, fila):
        return cls(
            cargo_fijo=Decimal(fila["cargo_fijo"]),
            limite_basico_m3=int(fila["limite_basico_m3"]),
            limite_complementario_m3=int(fila["limite_complementario_m3"]),
            valor_m3_basico=Decimal(fila["valor_m3_basico"]),
            valor_m3_complementario=Decimal(fila["valor_m3_complementario"]),
            valor_m3_suntuario=Decimal(fila["valor_m3_suntuario"]),
        )


@dataclass(frozen=True)
class Renglon:
    concepto: str
    descripcion: str
    cantidad: Decimal
    valor_unitario: Decimal
    valor: Decimal


def repartir_consumo(consumo_m3: int, tarifa: Tarifa):
    """Divide el consumo en los tres rangos. Devuelve (basico, complementario, suntuario)."""
    if consumo_m3 < 0:
        raise ValueError("El consumo no puede ser negativo")
    lb, lc = tarifa.limite_basico_m3, tarifa.limite_complementario_m3
    basico = min(consumo_m3, lb)
    complementario = min(max(consumo_m3 - lb, 0), lc - lb)
    suntuario = max(consumo_m3 - lc, 0)
    return basico, complementario, suntuario


def liquidar_consumo(consumo_m3: int, tarifa: Tarifa) -> list[Renglon]:
    """Renglones de cargo fijo y consumos. Siempre devuelve los 4 renglones,
    para que la factura muestre los tres rangos aunque alguno esté en 0."""
    b, c, s = repartir_consumo(consumo_m3, tarifa)
    renglones = [Renglon("cargo_fijo", "Cargo fijo", Decimal(1), tarifa.cargo_fijo, pesos(tarifa.cargo_fijo))]
    for concepto, nombre, m3, precio in (
        ("consumo_basico", "Consumo básico", b, tarifa.valor_m3_basico),
        ("consumo_complementario", "Consumo complementario", c, tarifa.valor_m3_complementario),
        ("consumo_suntuario", "Consumo suntuario", s, tarifa.valor_m3_suntuario),
    ):
        renglones.append(Renglon(concepto, nombre, Decimal(m3), precio, pesos(Decimal(m3) * precio)))
    return renglones


def interes_mora(saldo_vencido: Decimal, tasa_mensual_pct: Decimal) -> Decimal:
    """Interés de un mes sobre lo vencido. Con tasa 0 (ASDAR) da 0."""
    if tasa_mensual_pct <= 0 or saldo_vencido <= 0:
        return Decimal(0)
    return pesos(Decimal(saldo_vencido) * Decimal(tasa_mensual_pct) / 100)


def total(renglones) -> Decimal:
    return sum((r.valor for r in renglones), Decimal(0))

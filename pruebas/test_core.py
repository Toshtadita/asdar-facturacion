"""Pruebas de la lógica pura, con casos REALES de las facturas de sep-2026.

Ejecutar:  python -m pytest pruebas -q
"""
from datetime import date
from decimal import Decimal

import pytest

from app.core.cartera import (aplicar_fifo, cumple_reconexion, fechas_factura,
                              periodo_anterior, periodo_siguiente)
from app.core.lecturas import evaluar_lectura, promedio_consumo
from app.core.tarifas import Tarifa, interes_mora, liquidar_consumo, repartir_consumo, total

ESTRATO_1 = Tarifa(Decimal(7000), 20, 40, Decimal(1600), Decimal(1600), Decimal(1700))
PROVISIONAL_8 = Tarifa(Decimal(120000), 20, 40, Decimal(4000), Decimal(4000), Decimal(4000))


@pytest.mark.parametrize("consumo, esperado", [
    (0, 7000),        # solo cargo fijo
    (8, 19800),       # factura real: 8 m³ -> $19.800
    (10, 23000),      # factura real: 10 m³ -> $23.000
    (20, 39000),      # justo el límite del básico
    (21, 40600),      # 20 básico + 1 complementario
    (42, 74400),      # 20 + 20 + 2 suntuario (el sistema viejo mostraba "3,400 m³")
    (121, 208700),    # 20 + 20 + 81 suntuario (el viejo mostraba "137,700" en la columna m³)
])
def test_estrato_1_casos_reales(consumo, esperado):
    assert total(liquidar_consumo(consumo, ESTRATO_1)) == Decimal(esperado)


def test_suntuario_muestra_metros_no_pesos():
    renglones = liquidar_consumo(121, ESTRATO_1)
    suntuario = renglones[3]
    assert suntuario.cantidad == 81          # m³, no $137.700
    assert suntuario.valor == Decimal(137700)


def test_provisional_contex_caso_real():
    # Factura real: 235 m³ -> $1.060.000
    assert total(liquidar_consumo(235, PROVISIONAL_8)) == Decimal(1060000)


def test_repartir_rangos():
    assert repartir_consumo(45, ESTRATO_1) == (20, 20, 5)
    with pytest.raises(ValueError):
        repartir_consumo(-1, ESTRATO_1)


def test_interes_mora_apagado_en_asdar():
    assert interes_mora(Decimal(156400), Decimal(0)) == 0
    assert interes_mora(Decimal(100000), Decimal("1.5")) == Decimal(1500)


def test_fechas_como_asdar():
    emision, vence, recargo = fechas_factura("2026-09", 15, 15)
    assert (emision, vence, recargo) == (date(2026, 9, 30), date(2026, 10, 15), date(2026, 10, 30))
    # Diciembre pasa al año siguiente
    assert fechas_factura("2026-12", 15, 15)[1] == date(2027, 1, 15)


def test_periodos():
    assert periodo_siguiente("2026-12") == "2027-01"
    assert periodo_anterior("2027-01") == "2026-12"
    assert periodo_siguiente("2026-09") == "2026-10"


def test_fifo_paga_lo_mas_viejo_primero():
    pendientes = [(1, Decimal(19800)), (2, Decimal(23000)), (3, Decimal(19800))]
    aplic, sobra = aplicar_fifo(Decimal(30000), pendientes)
    assert aplic == [(1, Decimal(19800)), (2, Decimal(10200))]
    assert sobra == 0


def test_fifo_sobrante_queda_a_favor():
    aplic, sobra = aplicar_fifo(Decimal(50000), [(1, Decimal(19800))])
    assert aplic == [(1, Decimal(19800))] and sobra == Decimal(30200)


def test_reconexion_50_por_ciento():
    assert cumple_reconexion(Decimal(156400), Decimal(78200), Decimal(50))
    assert not cumple_reconexion(Decimal(156400), Decimal(100000), Decimal(50))
    assert cumple_reconexion(Decimal(156400), Decimal(0), Decimal(50))


def test_critica_lecturas():
    assert evaluar_lectura(157, 165, "ninguna", 9) == (8, None)
    assert evaluar_lectura(165, 157, "ninguna", 9)[1] == "Lectura menor que la anterior"
    assert evaluar_lectura(100, 100, "ninguna", 9)[1] == "Consumo 0"
    assert "Consumo de más" in evaluar_lectura(100, 140, "ninguna", 10)[1]
    assert evaluar_lectura(100, None, "predio_cerrado", 10)[0] is None
    assert "Fuga visible" in evaluar_lectura(100, 110, "fuga_visible", 10)[1]


def test_promedio():
    assert promedio_consumo([8, 10, 12]) == 10
    assert promedio_consumo([]) == 0


def test_cuotas_del_medidor_suman_exacto():
    from app.servicios.medidores import repartir_cuotas
    cuotas = repartir_cuotas(240000, 12)
    assert cuotas == [Decimal(20000)] * 12
    cuotas = repartir_cuotas(250000, 6)
    assert cuotas[:5] == [Decimal(41600)] * 5 and cuotas[5] == Decimal(42000) and sum(cuotas) == 250000

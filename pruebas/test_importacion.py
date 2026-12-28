"""Carga desde ZoftKrates: enlace de predios mes a mes y pagos deducidos de las facturas (sin base de datos)."""
from datetime import date

from scripts.importar_zoftkrates import armar_predios, pagos_y_ajustes, renglones


def fila(periodo, factura, nombre, medidor, deuda, total_mes, direccion="CL 1", ant="10", act="20", pago_fecha=""):
    return {"periodo": periodo, "factura": str(factura), "suscriptor": nombre, "medidor": medidor, "direccion": direccion,
            "estrato": "1", "lectura_anterior": ant, "lectura_actual": act, "consumo": str(int(act) - int(ant)),
            "precio_basico": "1600", "precio_complementario": "1600", "precio_suntuario": "1700",
            "total_mes": str(total_mes), "deuda_anterior": str(deuda), "total_a_pagar": str(deuda + total_mes),
            "cuotas_vencidas": "0", "ultimo_pago_fecha": pago_fecha}


def test_enlaza_por_medidor_y_por_nombre_al_cambiar_medidor():
    filas = [
        fila("2026-01", 1, "ANA PEREZ", "111", 0, 23000),
        fila("2026-01", 2, "LUIS GOMEZ", "222", 0, 23000),
        fila("2026-02", 3, "ANA PEREZ", "999", 0, 7000, direccion="CALLE 1"),  # medidor nuevo y dirección escrita distinta
        fila("2026-02", 4, "LUIS GOMEZ", "0222", 0, 7000),                     # mismo medidor con un cero adelante
        fila("2026-02", 5, "NUEVA", "333", 0, 7000),
    ]
    predios = armar_predios(filas)
    assert sorted([f["factura"] for f in p] for p in predios) == [["1", "3"], ["2", "4"], ["5"]]


def test_pagos_salen_de_lo_que_se_debia_menos_lo_que_se_arrastro():
    p = [fila("2026-01", 1, "ANA", "1", 10000, 20000),                          # debía 30.000
         fila("2026-02", 2, "ANA", "1", 5000, 20000, pago_fecha="2026-02-10"),  # pagó 25.000 el 10-feb
         fila("2026-03", 3, "ANA", "1", 28000, 20000)]                          # debía 25.000 y arrastró 28.000
    pagos, ajustes = pagos_y_ajustes(p)
    assert pagos == [(1, date(2026, 2, 10), 25000)]
    assert ajustes == {2: 3000}  # ZoftKrates sumó 3.000 que no están en la factura


def test_pago_con_fecha_fuera_del_mes_queda_al_cierre():
    p = [fila("2026-01", 1, "ANA", "1", 0, 20000), fila("2026-02", 2, "ANA", "1", 0, 20000, pago_fecha="2025-12-01")]
    assert pagos_y_ajustes(p)[0] == [(1, date(2026, 2, 28), 20000)]


def test_renglones_suman_lo_cobrado():
    f = fila("2026-11", 1, "ANA", "1", 0, 7000 + 20 * 1600 + 20 * 1600 + 5 * 1700, ant="0", act="45")
    r = renglones(f, 1000, 0)
    assert [x[2] for x in r[1:4]] == [20, 20, 5]
    assert r[0][4] == 7000 and sum(x[4] for x in r) == int(f["total_mes"]) + 1000


def test_sin_precio_suntuario_impreso_no_se_suma_al_cargo_fijo():
    f = fila("2026-11", "1", "A", "M1", 0, 261400)
    f.update(consumo="152", precio_suntuario="")
    r = {x[0]: x[4] for x in renglones(f, 0, 0)}
    assert r["cargo_fijo"] == 7000 and r["consumo_suntuario"] == 112 * 1700

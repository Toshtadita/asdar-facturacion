"""Carga en la base la historia de 2026 sacada de las facturas de ZoftKrates.

    python scripts/importar_zoftkrates.py datos/importacion/facturas2026.csv

Primero se pasa el PDF a CSV con scripts/leer_facturas_zoftkrates.py. La base debe estar migrada y SIN predios
ni facturas (es una carga inicial, se hace una sola vez). Crea:
  - un predio por cada predio facturado (enlazando mes a mes por medidor, nombre y dirección),
  - suscriptores con documento provisional "PEND-0001" (la oficina pone la cédula real),
  - la ruta "Sin asignar" (la oficina reparte los predios en Mansión, Retén y Villada),
  - medidores, lecturas y facturas de cada mes con el número original de ZoftKrates,
  - los pagos de cada mes, deducidos de las facturas: lo que debía en una factura menos lo que pasó a la siguiente.
Al final comprueba que la deuda de cada predio quede igual a la de la última factura de ZoftKrates,
y escribe el Excel de datos que debe completar la oficina (scripts/completar_datos_oficina.py lo vuelve a leer).
"""
import csv
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.core.cartera import fechas_factura, ultimo_dia  # noqa: E402

LIMITE_BASICO, LIMITE_COMPLEMENTARIO = 20, 40
# Tarifas reales leídas de las facturas: (clase, vigente_desde, cargo fijo, básico, complementario, suntuario)
TARIFAS = [
    (1, "2026-01-01", 7000, 1400, 1500, 1700),
    (1, "2026-02-01", 7000, 1600, 1500, 1700),
    (1, "2026-04-01", 7000, 1600, 1600, 1700),
    (8, "2026-01-01", 100000, 4000, 4000, 4000),
    (8, "2026-02-01", 120000, 4000, 4000, 4000),
    (9, "2026-01-01", 70000, 4500, 4500, 4500),
    (9, "2026-02-01", 90000, 4500, 4500, 4500),
]
RUTA_PENDIENTE = "Sin asignar"
PRECIO_SUNTUARIO = Decimal(1700)  # estrato 1, igual todo 2026
OBS_PAGO = "Pago(s) registrado(s) en ZoftKrates; valor deducido de las facturas"


# ---------------------------------------------------------------- lectura y enlace de predios (sin base de datos)

def normal(texto):
    """Para comparar: sin tildes, sin espacios ni signos ("SALIN AS" = "SALINAS", "145-455" = "145 455")."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]", "", t)


def medidor_clave(m):
    return (m or "").lstrip("0")  # "065079943" y "65079943" son el mismo


def entero(v):
    return int(v) if v not in (None, "") else None


def leer_csv(ruta):
    with open(ruta, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def nombre_corto(f):
    return [normal(p) for p in f["suscriptor"].split()[:2]]


def deuda_continua(antes, ahora):
    """La deuda con que arranca una factura es justo el total de la anterior (nadie pagó en medio)."""
    d = entero(ahora["deuda_anterior"])
    return bool(d and d > 0 and d == entero(antes["total_a_pagar"]))


def armar_predios(filas):
    """Agrupa las facturas de todos los meses en predios. Devuelve una lista de listas de filas (una por mes).

    Un mes se pega a un predio ya visto si coincide, en este orden: el medidor; el nombre y la dirección;
    o el nombre, cuando ese nombre aparece una sola vez en los dos meses (cambio de medidor y de dirección escrita)."""
    predios = []
    for periodo in sorted({f["periodo"] for f in filas}):
        del_mes = [f for f in filas if f["periodo"] == periodo]
        abiertos = [p for p in predios if p[-1]["periodo"] < periodo]
        nombres_mes = defaultdict(int)
        for f in del_mes:
            nombres_mes[normal(f["suscriptor"])] += 1
        nombres_antes = defaultdict(int)
        for p in abiertos:
            nombres_antes[normal(p[-1]["suscriptor"])] += 1
        reglas = [
            lambda f, u: medidor_clave(f["medidor"]) and medidor_clave(f["medidor"]) == medidor_clave(u["medidor"]),
            lambda f, u: normal(f["suscriptor"]) and normal(f["suscriptor"]) == normal(u["suscriptor"])
            and normal(f["direccion"]) == normal(u["direccion"]),
            lambda f, u: normal(f["suscriptor"]) and normal(f["suscriptor"]) == normal(u["suscriptor"])
            and nombres_mes[normal(f["suscriptor"])] == 1 and nombres_antes[normal(u["suscriptor"])] == 1,
            # "ANA MARIA LOPEZ G" -> "ANA MARIA LOPEZ GOMEZ": mismos dos primeros nombres y la deuda continúa
            lambda f, u: f["suscriptor"] and nombre_corto(f) == nombre_corto(u)
            and (deuda_continua(u, f) or normal(f["direccion"]) == normal(u["direccion"])),
            # Facturas sin nombre: la lectura o la deuda siguen donde quedó el mes anterior
            lambda f, u: not f["suscriptor"] and not u["suscriptor"] and (deuda_continua(u, f) or (
                u["lectura_actual"] not in ("", "0") and u["lectura_actual"] == f["lectura_anterior"])),
        ]
        sin_predio = list(del_mes)
        for regla in reglas:
            for f in list(sin_predio):
                # El más reciente primero: un predio que faltó un mes se busca después de los del mes anterior
                for p in sorted(abiertos, key=lambda p: p[-1]["periodo"], reverse=True):
                    if regla(f, p[-1]):
                        p.append(f)
                        abiertos.remove(p)
                        sin_predio.remove(f)
                        break
        predios += [[f] for f in sin_predio]
    # Orden de ZoftKrates (el de la última factura), que sigue el recorrido; los que ya no se facturan al final
    ultimo = max(f["periodo"] for f in filas)
    return sorted(predios, key=lambda p: (p[-1]["periodo"] != ultimo, int(p[-1]["factura"])))


def total_a_pagar(f):
    return entero(f["total_a_pagar"])


def pagos_y_ajustes(predio):
    """Pagos hechos entre una factura y la siguiente: lo que debía pagar menos lo que se arrastró.

    Devuelve (pagos, ajustes): pagos = [(indice_mes_siguiente, fecha, valor)], ajustes = {indice: valor} cuando
    la deuda creció más de lo facturado (ZoftKrates sumó algo que no se ve en la factura)."""
    pagos, ajustes = [], {}
    for i in range(1, len(predio)):
        antes, ahora = predio[i - 1], predio[i]
        debia = total_a_pagar(antes)
        arrastro = entero(ahora["deuda_anterior"])
        if debia is None or arrastro is None:
            continue
        valor = debia - arrastro
        if valor > 0:
            desde, hasta = ultimo_dia(antes["periodo"]), ultimo_dia(ahora["periodo"])
            fecha = date.fromisoformat(ahora["ultimo_pago_fecha"]) if ahora["ultimo_pago_fecha"] else hasta
            if not desde < fecha <= hasta:
                fecha = hasta
            pagos.append((i, fecha, valor))
        elif valor < 0:
            ajustes[i] = -valor
    return pagos, ajustes


def clase(predio):
    for f in reversed(predio):
        if f["estrato"] in ("8", "9"):
            return int(f["estrato"])
    return 1


def ultimo_no_vacio(predio, campo):
    for f in reversed(predio):
        if f[campo]:
            return f[campo]
    return ""


def renglones(f, saldo_inicial, ajuste):
    """Detalle de la factura con los precios que de verdad cobró ZoftKrates. El cargo fijo es lo que queda."""
    consumo = entero(f["consumo"]) or 0
    precios = [Decimal(f[k] or 0) for k in ("precio_basico", "precio_complementario", "precio_suntuario")]
    m3 = [min(consumo, LIMITE_BASICO), min(max(consumo - LIMITE_BASICO, 0), LIMITE_COMPLEMENTARIO - LIMITE_BASICO),
          max(consumo - LIMITE_COMPLEMENTARIO, 0)]
    if m3[2] and not precios[2]:
        precios[2] = PRECIO_SUNTUARIO  # el formato nuevo no lo imprime y quedaba sumado al cargo fijo
    consumos = [Decimal(c) * p for c, p in zip(m3, precios)]
    cargo = Decimal(f["total_mes"]) - sum(consumos)
    r = [("cargo_fijo", "Cargo fijo", 1, cargo, cargo)]
    for concepto, nombre, c, p, v in zip(("consumo_basico", "consumo_complementario", "consumo_suntuario"),
                                         ("Consumo básico", "Consumo complementario", "Consumo suntuario"),
                                         m3, precios, consumos):
        r.append((concepto, nombre, c, p, v))
    if saldo_inicial:
        r.append(("otro", "Saldo pendiente anterior (ZoftKrates)", 1, saldo_inicial, saldo_inicial))
    if ajuste:
        r.append(("otro", "Ajuste de deuda hecho en ZoftKrates", 1, ajuste, ajuste))
    return r


# ---------------------------------------------------------------- carga en la base

def preparar_base(db):
    if db.valor("SELECT COUNT(*) FROM predio") or db.valor("SELECT COUNT(*) FROM factura"):
        sys.exit("La base ya tiene predios o facturas: esta carga es solo para una base nueva.")
    db.ejecutar("DELETE FROM tarifa")
    for t in TARIFAS:
        db.ejecutar("""INSERT INTO tarifa (clase_uso_id, vigente_desde, cargo_fijo, limite_basico_m3,
                       limite_complementario_m3, valor_m3_basico, valor_m3_complementario, valor_m3_suntuario)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (t[0], t[1], t[2], LIMITE_BASICO, LIMITE_COMPLEMENTARIO, t[3], t[4], t[5]))
    ruta = db.valor("SELECT id FROM ruta WHERE nombre = %s", (RUTA_PENDIENTE,))
    return ruta or db.ejecutar("""INSERT INTO ruta (ciclo_id, nombre, descripcion) VALUES (1, %s,
                                 'Predios traídos de ZoftKrates: falta asignarles su sector')""", (RUTA_PENDIENTE,))


def tarifa_id(db, clase_uso, periodo):
    return db.valor("""SELECT id FROM tarifa WHERE clase_uso_id = %s AND vigente_desde <= %s
                       ORDER BY vigente_desde DESC LIMIT 1""", (clase_uso, f"{periodo}-01"))


def cargar(db, predios, P):
    from app.servicios.pagos import aplicar_saldo_a_favor, deuda_predio, facturas_pendientes
    from app.core.cartera import aplicar_fifo

    ruta_id = preparar_base(db)
    ultimo = max(f["periodo"] for p in predios for f in p)
    periodos = {}
    for per in sorted({f["periodo"] for p in predios for f in p}):
        periodos[per] = db.ejecutar("""INSERT INTO periodo (ciclo_id, periodo, fecha_lectura, estado, liquidado_en)
                                       VALUES (1, %s, %s, 'liquidado', %s)""", (per, ultimo_dia(per), ultimo_dia(per)))
    suscriptores, recibo, resumen = {}, 0, []
    clases = {c["id"]: c["descripcion"] for c in db.todos("SELECT id, descripcion FROM clase_uso")}
    for n, predio in enumerate(predios, start=1):
        codigo = f"{n:04d}"
        nombre = ultimo_no_vacio(predio, "suscriptor") or f"SIN NOMBRE (predio {codigo})"
        clave = normal(nombre)
        if clave not in suscriptores:
            suscriptores[clave] = db.ejecutar(
                "INSERT INTO suscriptor (tipo_documento, numero_documento, nombre) VALUES ('CC', %s, %s)",
                (f"PEND-{len(suscriptores) + 1:04d}", nombre))
        direccion = ultimo_no_vacio(predio, "direccion") or "SIN DIRECCIÓN"
        cl = clase(predio)
        estado = "activo" if predio[-1]["periodo"] == ultimo else "retirado"
        predio_id = db.ejecutar(
            """INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, estado, fecha_alta)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (codigo, suscriptores[clave], cl, ruta_id, n, direccion, estado, f"{predio[0]['periodo']}-01"))
        documento = db.valor("SELECT numero_documento FROM suscriptor WHERE id = %s", (suscriptores[clave],))

        # Medidores: uno por cada número distinto, en orden; el último queda activo
        medidor_id, medidor_num, medidor_por_mes = None, None, {}
        for f in predio:
            if f["medidor"] and medidor_clave(f["medidor"]) != medidor_clave(medidor_num):
                fecha = date.fromisoformat(f"{f['periodo']}-01")
                if medidor_id:
                    db.ejecutar("""UPDATE medidor SET fecha_retiro = %s, motivo_retiro = 'Cambio de medidor (ZoftKrates)'
                                   WHERE id = %s""", (fecha, medidor_id))
                existente = db.uno("SELECT id, predio_id FROM medidor WHERE numero_serie = %s", (f["medidor"],))
                if existente:  # mismo número en dos predios: se deja anotado y se sigue sin medidor
                    resumen.append((codigo, f"El medidor {f['medidor']} ya está en otro predio"))
                    medidor_id, medidor_num = None, f["medidor"]
                else:
                    medidor_id = db.ejecutar(
                        """INSERT INTO medidor (predio_id, numero_serie, lectura_inicial, fecha_instalacion)
                           VALUES (%s,%s,%s,%s)""",
                        (predio_id, f["medidor"], entero(f["lectura_anterior"]) or 0, fecha))
                    medidor_num = f["medidor"]
            medidor_por_mes[f["periodo"]] = (medidor_id, medidor_num)
        if estado == "retirado" and medidor_id:
            db.ejecutar("UPDATE medidor SET fecha_retiro = %s, motivo_retiro = 'Predio sin factura en ZoftKrates' "
                        "WHERE id = %s AND fecha_retiro IS NULL", (ultimo_dia(predio[-1]["periodo"]), medidor_id))

        pagos, ajustes = pagos_y_ajustes(predio)
        primero = entero(predio[0]["deuda_anterior"]) or 0
        for i, f in enumerate(predio):
            per = f["periodo"]
            med_id, med_num = medidor_por_mes[per]
            lectura_id = None
            # Sin medidor impreso la lectura de ZoftKrates sale en 0: no sirve como punto de partida
            if med_id and f["medidor"] and f["lectura_actual"] != "":
                consumo = entero(f["consumo"]) or 0
                lectura_id = db.ejecutar(
                    """INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior, lectura_actual, consumo,
                       consumo_facturado, metodo, origen, estado, observacion)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,'medido','oficina','aprobada',%s)""",
                    (periodos[per], predio_id, med_id, entero(f["lectura_anterior"]) or 0,
                     entero(f["lectura_actual"]) or 0, consumo, consumo, f"Factura ZoftKrates {f['factura']}"))
            saldo_inicial = max(primero, 0) if i == 0 else 0
            detalle = renglones(f, saldo_inicial, ajustes.get(i, 0))
            total_periodo = sum(r[4] for r in detalle)
            deuda = entero(f["deuda_anterior"]) or 0
            emision, vence, recargo = fechas_factura(per, int(P["dia_vencimiento"]), int(P["dias_recargo"]))
            factura_id = db.ejecutar(
                """INSERT INTO factura (numero, predio_id, periodo_id, lectura_id, tarifa_id, suscriptor_nombre,
                   suscriptor_documento, direccion, ruta_nombre, numero_medidor, clase_uso_texto, lectura_anterior,
                   lectura_actual, consumo_m3, metodo_consumo, dias_consumo, fecha_emision, fecha_vencimiento,
                   fecha_limite_recargo, total_periodo, saldo_anterior, anticipo_aplicado, facturas_vencidas, total_a_pagar)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'medido',%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (int(f["factura"]), predio_id, periodos[per], lectura_id, tarifa_id(db, cl, per),
                 f["suscriptor"] or nombre, documento, f["direccion"] or direccion, RUTA_PENDIENTE, med_num,
                 clases[cl], entero(f["lectura_anterior"]), entero(f["lectura_actual"]), entero(f["consumo"]) or 0,
                 ultimo_dia(per).day, emision, vence, recargo, total_periodo, max(deuda, 0) if i else 0,
                 max(-deuda, 0) if i else 0, min(entero(f["cuotas_vencidas"]) or 0, 255),
                 max(total_a_pagar(f) or 0, 0)))
            db.ejecutar_varios(
                """INSERT INTO factura_detalle (factura_id, orden, concepto, descripcion, cantidad, valor_unitario, valor)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                [(factura_id, k, *r) for k, r in enumerate(detalle, start=1)])
            if i == 0 and primero < 0:  # empezó el año con saldo a favor
                recibo += 1
                db.ejecutar("""INSERT INTO pago (numero_recibo, predio_id, fecha, valor, medio, observacion)
                               VALUES (%s,%s,%s,%s,'otro','Saldo a favor que traía en ZoftKrates')""",
                            (recibo, predio_id, ultimo_dia(per) - timedelta(days=1), -primero))
            aplicar_saldo_a_favor(predio_id)  # como al emitir una factura nueva
            # Pagos hechos durante el mes siguiente, en orden
            for j, fecha, valor in pagos:
                if j == i + 1:
                    recibo += 1
                    antes = deuda_predio(predio_id)
                    pago_id = db.ejecutar(
                        """INSERT INTO pago (numero_recibo, predio_id, fecha, valor, medio, observacion)
                           VALUES (%s,%s,%s,%s,'otro',%s)""", (recibo, predio_id, fecha, valor, OBS_PAGO))
                    aplicaciones, _ = aplicar_fifo(Decimal(valor), [(x["id"], x["saldo"]) for x in facturas_pendientes(predio_id)])
                    db.ejecutar_varios("INSERT INTO pago_aplicacion (pago_id, factura_id, valor) VALUES (%s,%s,%s)",
                                       [(pago_id, fid, v) for fid, v in aplicaciones])
                    db.ejecutar("UPDATE pago SET deuda_antes = %s, deuda_despues = %s WHERE id = %s",
                                (antes, max(antes - sum(v for _, v in aplicaciones), 0), pago_id))
    return recibo, resumen


def verificar(db, predios):
    """La deuda que queda en el sistema debe ser la de la última factura de ZoftKrates."""
    from app.servicios.pagos import deuda_predio, saldo_a_favor
    diferencias = []
    for n, predio in enumerate(predios, start=1):
        pid = db.valor("SELECT id FROM predio WHERE codigo = %s", (f"{n:04d}",))
        esperado = total_a_pagar(predio[-1])
        if esperado is None:
            continue
        a_favor = saldo_a_favor(pid)
        sistema = deuda_predio(pid) - a_favor
        zk = Decimal(entero(predio[-1]["deuda_anterior"]) or 0) + Decimal(predio[-1]["total_mes"])
        if sistema != zk:
            diferencias.append((f"{n:04d}", zk, sistema))
    return diferencias


def main(ruta_csv):
    from app import create_app, db
    from app.servicios.general import parametros
    filas = leer_csv(ruta_csv)
    predios = armar_predios(filas)
    app = create_app()
    with app.app_context():
        P = parametros()
        with db.transaccion():
            recibos, avisos = cargar(db, predios, P)
            diferencias = verificar(db, predios)
            if diferencias:
                for d in diferencias[:20]:
                    print("  Diferencia predio %s: ZoftKrates %s, sistema %s" % d)
                raise SystemExit(f"{len(diferencias)} predios no cuadran: no se guardó nada.")
            # Los consecutivos siguen después de ZoftKrates
            siguiente = max(int(f["factura"]) for f in filas) + 1
            db.ejecutar("UPDATE parametro SET valor = %s WHERE clave = 'siguiente_numero_factura' AND CAST(valor AS UNSIGNED) < %s",
                        (siguiente, siguiente))
        activos = sum(1 for p in predios if p[-1]["periodo"] == max(f["periodo"] for f in filas))
        print(f"Cargados {len(predios)} predios ({activos} activos), {len(filas)} facturas y {recibos} pagos.")
        print("La deuda de cada predio cuadra con la última factura de ZoftKrates.")
        for a in avisos:
            print("  Aviso predio %s: %s" % a)
        from scripts.completar_datos_oficina import escribir_excel
        salida = Path(ruta_csv).with_name("datos_para_la_oficina.xlsx")
        escribir_excel(db, predios, salida)
        print(f"Excel para la oficina: {salida}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

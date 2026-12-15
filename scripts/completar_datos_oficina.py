"""Excel con los datos que la oficina debe completar, y su lectura de vuelta.

    python scripts/completar_datos_oficina.py datos/importacion/datos_para_la_oficina.xlsx

Lee la hoja "Completar" y guarda en la base: tipo y número de documento, nombre corregido, teléfono, correo y ruta.
Se puede ejecutar varias veces (por ejemplo, a medida que la oficina va llenando filas): las filas sin documento
ni ruta no se tocan.
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

COLUMNAS = ["Código", "Nombre", "Dirección", "Medidor", "Última lectura", "Deuda nov-2026",
            "Tipo documento", "Número documento", "Teléfono", "Correo", "Ruta", "Observación de la oficina"]
TIPOS = ["CC", "CE", "NIT", "TI", "PAS"]


def _consumos(predio):
    return [int(f["consumo"]) for f in predio if f["consumo"] not in ("", None)]


def problemas(predio):
    """Lo que la oficina debe revisar en un predio, en palabras simples."""
    from scripts.importar_zoftkrates import medidor_clave
    ultimo, salida = predio[-1], []
    if not ultimo["suscriptor"]:
        salida.append("La última factura no tiene nombre del suscriptor.")
    if not ultimo["direccion"]:
        salida.append("La última factura no tiene dirección.")
    if not ultimo["medidor"]:
        antes = [f for f in predio if f["medidor"]]
        if antes:
            a = antes[-1]
            salida.append(f"ZoftKrates dejó de mostrar el medidor {a['medidor']} después de {a['periodo']} (lectura {a['lectura_actual']}) "
                          "y desde entonces solo cobró cargo fijo. En diciembre el sistema parte de esa lectura: "
                          "confirmar el medidor y la lectura actual (el consumo de esos meses saldría junto).")
        else:
            salida.append("No tiene medidor: confirmar si tiene y su número y lectura actual (sin medidor no sale en las lecturas).")
    for antes, ahora in zip(predio, predio[1:]):
        if (medidor_clave(antes["medidor"]) == medidor_clave(ahora["medidor"]) and ahora["medidor"]
                and antes["lectura_actual"] and ahora["lectura_anterior"]
                and antes["lectura_actual"] != ahora["lectura_anterior"]):
            salida.append(f"Factura {ahora['factura']} ({ahora['periodo']}): arrancó en {ahora['lectura_anterior']} y el mes "
                          f"anterior terminó en {antes['lectura_actual']}; cobró {ahora['consumo']} m³.")
    clases = {f["estrato"] for f in predio if f["estrato"] not in ("", "0")}
    if len(clases) > 1:
        raras = [f"{f['periodo']} (factura {f['factura']}, estrato {f['estrato']})" for f in predio
                 if f["estrato"] not in ("", "0") and f["estrato"] != max(clases, key=lambda c: sum(1 for x in predio if x["estrato"] == c))]
        salida.append("Se facturó con otra clase o estrato en: " + ", ".join(raras))
    c = _consumos(predio)
    if len(c) >= 4 and c[-1] > 30:
        promedio = sum(c[:-1]) / len(c[:-1])
        if c[-1] > 3 * max(promedio, 1):
            salida.append(f"Consumo de {ultimo['periodo']}: {c[-1]} m³, el promedio era {promedio:.0f} m³ (¿fuga o lectura mala?).")
    return salida


def escribir_excel(db, predios, salida):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    ultimo = max(f["periodo"] for p in predios for f in p)
    rutas = [r["nombre"] for r in db.todos("SELECT nombre FROM ruta WHERE activo = 1 AND nombre <> 'Sin asignar' ORDER BY id")]
    nombres = {}
    for n, p in enumerate(predios, start=1):
        nombres.setdefault(p[-1]["suscriptor"], []).append(f"{n:04d}")

    wb = Workbook()
    ws = wb.active
    ws.title = "Completar"
    ws.append(COLUMNAS)
    revisar = []
    amarillo = PatternFill("solid", fgColor="FFF2CC")
    for n, p in enumerate(predios, start=1):
        codigo, f = f"{n:04d}", p[-1]
        if f["periodo"] != ultimo:
            revisar.append((codigo, f["suscriptor"], f"No tiene factura en {ultimo} (última: {f['periodo']}). "
                                                       f"¿Se retiró? Debía ${int(f['total_a_pagar'] or 0):,}."))
            continue
        ws.append([codigo, f["suscriptor"], f["direccion"], f["medidor"], int(f["lectura_actual"] or 0) if f["medidor"] else None,
                   int(f["total_a_pagar"] or 0), "CC", None, None, None, None, None])
        revisar += [(codigo, f["suscriptor"], t) for t in problemas(p)]
        if f["suscriptor"] and len(nombres[f["suscriptor"]]) > 1:
            revisar.append((codigo, f["suscriptor"], "El mismo nombre está en los predios " + ", ".join(nombres[f["suscriptor"]])
                            + ": se cargaron como una sola persona; si son personas distintas, ponga la cédula de cada una."))
    for celda in ws[1]:
        celda.font = Font(bold=True)
    for fila in ws.iter_rows(min_row=2, min_col=7, max_col=12):
        for celda in fila:
            celda.fill = amarillo
    for col, ancho in zip("ABCDEFGHIJKL", (8, 36, 34, 13, 10, 12, 10, 16, 14, 26, 12, 30)):
        ws.column_dimensions[col].width = ancho
    ws.freeze_panes = "C2"
    tipo = DataValidation(type="list", formula1='"' + ",".join(TIPOS) + '"', allow_blank=True)
    ruta = DataValidation(type="list", formula1='"' + ",".join(rutas) + '"', allow_blank=True)
    ws.add_data_validation(tipo)
    ws.add_data_validation(ruta)
    tipo.add(f"G2:G{ws.max_row}")
    ruta.add(f"K2:K{ws.max_row}")

    wr = wb.create_sheet("Revisar")
    wr.append(["Código", "Nombre", "Qué revisar", "Respuesta de la oficina"])
    for r in revisar:
        wr.append(list(r))
    for celda in wr[1]:
        celda.font = Font(bold=True)
    for col, ancho in zip("ABCD", (8, 34, 100, 40)):
        wr.column_dimensions[col].width = ancho
    for fila in wr.iter_rows(min_row=2, min_col=3, max_col=3):
        fila[0].alignment = Alignment(wrap_text=True)

    wi = wb.create_sheet("Instrucciones")
    for linea in [
        "DATOS QUE NECESITA EL SISTEMA NUEVO DE ASDAR",
        "",
        "Hoja 'Completar' (columnas amarillas), una fila por predio:",
        "  - Tipo y número de documento del suscriptor (cédula o NIT). Es obligatorio: con él consulta su factura en internet.",
        "  - Ruta: Mansión, Retén o Villada (define a qué lector le sale el predio en el celular).",
        "  - Teléfono y correo, si los tienen (para enviar la factura por WhatsApp o correo más adelante).",
        "  - Si el nombre está mal escrito, corríjalo en la columna Nombre.",
        "Hoja 'Revisar': casos puntuales con dudas. Escriba la respuesta en la última columna.",
        "",
        "Además, para arrancar a facturar diciembre se necesita:",
        "  - Pagos recibidos desde el 30 de noviembre (no aparecen en las facturas): fecha, predio, valor y recibo.",
        "  - Acuerdos de pago vigentes y financiaciones de medidor, si hay.",
        "  - Usuarios del sistema: quién factura, quién cobra en caja y los lectores (Marisa, Alberto, Bernardo).",
        "  - Teléfono oficial: las facturas dicen 3104300821 (ene-sep) y 3117963193 (oct-nov).",
        "  - Distintivo de 'Vigilado Superservicios' en imagen (obligatorio en la factura).",
    ]:
        wi.append([linea])
    wi.column_dimensions["A"].width = 120
    wi["A1"].font = Font(bold=True, size=13)
    wb.move_sheet("Instrucciones", offset=-2)
    wb.save(salida)


def completar(db, ruta_excel):
    """Guarda lo que la oficina llenó. Devuelve (actualizados, errores)."""
    from openpyxl import load_workbook
    ws = load_workbook(ruta_excel, data_only=True)["Completar"]
    encabezado = [c.value for c in ws[1]]
    rutas = {r["nombre"].lower(): r["id"] for r in db.todos("SELECT id, nombre FROM ruta")}
    hechos, errores = 0, []
    for fila in ws.iter_rows(min_row=2, values_only=True):
        d = dict(zip(encabezado, fila))
        codigo = str(d["Código"] or "").strip().zfill(4)
        p = db.uno("""SELECT p.id, p.suscriptor_id, s.nombre, s.numero_documento FROM predio p
                      JOIN suscriptor s ON s.id = p.suscriptor_id WHERE p.codigo = %s""", (codigo,))
        if not p:
            errores.append(f"{codigo}: no existe el predio")
            continue
        numero = str(d["Número documento"] or "").strip().replace(".", "").replace(" ", "")
        if numero.endswith(".0"):  # Excel guarda la cédula como número
            numero = numero[:-2]
        tipo = str(d["Tipo documento"] or "CC").strip().upper()
        nombre = str(d["Nombre"] or "").strip() or p["nombre"]
        cambio = False
        if numero:
            if tipo not in TIPOS:
                errores.append(f"{codigo}: tipo de documento '{tipo}' no válido")
                continue
            otro = db.uno("SELECT id FROM suscriptor WHERE tipo_documento = %s AND numero_documento = %s", (tipo, numero))
            if otro and otro["id"] != p["suscriptor_id"]:
                db.ejecutar("UPDATE predio SET suscriptor_id = %s WHERE id = %s", (otro["id"], p["id"]))  # misma persona
                sid = otro["id"]
            elif otro or p["numero_documento"].startswith("PEND-"):
                sid = p["suscriptor_id"]
                db.ejecutar("UPDATE suscriptor SET tipo_documento = %s, numero_documento = %s, nombre = %s WHERE id = %s",
                            (tipo, numero, nombre, sid))
            else:  # el suscriptor ya tenía otra cédula: este predio es de otra persona con el mismo nombre
                sid = db.ejecutar("INSERT INTO suscriptor (tipo_documento, numero_documento, nombre) VALUES (%s,%s,%s)",
                                  (tipo, numero, nombre))
                db.ejecutar("UPDATE predio SET suscriptor_id = %s WHERE id = %s", (sid, p["id"]))
            if sid != p["suscriptor_id"]:  # el provisional que quedó sin predios sobra
                db.ejecutar("""DELETE FROM suscriptor WHERE id = %s AND numero_documento LIKE 'PEND-%%'
                               AND NOT EXISTS (SELECT 1 FROM predio WHERE suscriptor_id = %s)""",
                            (p["suscriptor_id"], p["suscriptor_id"]))
            telefono = str(d["Teléfono"] or "").strip().removesuffix(".0") or None
            correo = str(d["Correo"] or "").strip() or None
            db.ejecutar("UPDATE suscriptor SET telefono = COALESCE(%s, telefono), correo = COALESCE(%s, correo) WHERE id = %s",
                        (telefono, correo, sid))
            cambio = True
        if d["Ruta"]:
            ruta_id = rutas.get(str(d["Ruta"]).strip().lower())
            if not ruta_id:
                errores.append(f"{codigo}: la ruta '{d['Ruta']}' no existe")
            else:
                db.ejecutar("UPDATE predio SET ruta_id = %s WHERE id = %s", (ruta_id, p["id"]))
                cambio = True
        hechos += cambio
    return hechos, errores


def main(ruta_excel):
    from app import create_app, db
    app = create_app()
    with app.app_context(), db.transaccion():
        hechos, errores = completar(db, ruta_excel)
    print(f"{hechos} predios actualizados.")
    for e in errores:
        print("  " + e)
    pendientes = None
    with app.app_context():
        pendientes = db.valor("SELECT COUNT(*) FROM suscriptor WHERE numero_documento LIKE 'PEND-%%'")
    print(f"Suscriptores todavía sin documento: {pendientes}.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

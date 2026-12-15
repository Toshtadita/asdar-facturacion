"""Lee los PDF de facturas de ZoftKrates y los pasa a un CSV (una fila por factura).

Uso:  python scripts/leer_facturas_zoftkrates.py CARPETA_PDF SALIDA.csv
Necesita pdftotext (viene con Git para Windows / poppler).
Entiende los dos formatos de ZoftKrates: el de ene-sep 2026 y el nuevo de oct-2026 en adelante.
"""
import csv
import re
import subprocess
import sys
from pathlib import Path


def num(s):
    return int(s.replace(",", "").replace("$", "")) if s else None  # "-$17,800" = saldo a favor


def buscar(patron, texto, flags=0):
    m = re.search(patron, texto, flags)
    return m.group(1).strip() if m else ""


def texto_pdf(ruta, modo):
    r = subprocess.run(["pdftotext", modo, "-enc", "UTF-8", str(ruta), "-"], capture_output=True, check=True)
    return r.stdout.decode("utf-8").replace("\r\n", "\n").split("\f")


def leer_pagina(raw, lay):
    nuevo = "DATOS DEL SUSCRIPTOR" in raw
    if nuevo:
        # Formato oct-2026: nombre, medidor y dirección vienen en las tres líneas siguientes.
        datos = raw.split("DATOS DEL SUSCRIPTOR\n", 1)[1].split("\n")
        # Si el predio no tiene nombre o medidor, esas líneas traen los rótulos siguientes ("Pago sin recargo:").
        suscriptor, medidor, direccion = ("" if d.endswith(":") else d for d in datos[:3])
        estrato = buscar(r"ESTRATO\n(\d+)", raw)
        actual = buscar(r"LECTURA ACTUAL\n(\d+)", raw)
        anterior = buscar(r"LECTURA ANTERIOR\n(\d+)", raw)
        consumo = buscar(r"CONSUMO TOTAL\n(\d+)", raw)
        precios = [p for _, p in re.findall(r"(\d+) m³ \$([\d,]+)", raw)]
    else:
        suscriptor = buscar(r"SUBSCRIPTOR: *(.*)", raw)
        medidor = buscar(r"MEDIDOR *(\S*)", raw)
        direccion = buscar(r"DIRECCIÓN: *(.*)", raw)
        estrato = buscar(r"Estrato (\d+)", raw)
        actual = buscar(r"Lec\. Actual \(m3\) (\d+)", raw)
        anterior = buscar(r"Lec\. Anterior \(m3\) (\d+)", raw)
        consumo = buscar(r"Consumo Total m3 (\d+)", raw)
        precios = [p for _, p in re.findall(r"\((\d+) \* (\d+)\)", raw)]
    precios = (precios + ["", "", ""])[:3]
    documento = num(buscar(r"ACUEDUCTO \$([\d,]+)", raw))
    total = num(buscar(r"TOTAL A PAGAR:?\n(-?\$[\d,]+)", raw) or buscar(r"TOTAL A PAGAR:\s+(-?\$[\d,]+)", lay))
    return {
        "factura": buscar(r"Factura N\S*:\s*(\d+)", lay),
        "formato": "nuevo" if nuevo else "viejo",
        "periodo": buscar(r"Peri\S*do Facturado:?\s+(\d{4}-\d{2})", raw, re.I),
        "suscriptor": suscriptor,
        "medidor": medidor,
        "direccion": direccion,
        "estrato": estrato,
        "lectura_anterior": anterior,
        "lectura_actual": actual,
        "consumo": consumo,
        "precio_basico": precios[0].replace(",", ""),
        "precio_complementario": precios[1].replace(",", ""),
        "precio_suntuario": precios[2].replace(",", ""),
        "total_mes": documento,
        "deuda_anterior": total - documento if total is not None and documento is not None else None,
        "total_a_pagar": total,
        "cuotas_vencidas": buscar(r"Cuotas Vencidas (\d+)", raw),
        "ultimo_pago_valor": num(buscar(r"ltimo Pago: \$([\d,]+)", raw)),
        "ultimo_pago_fecha": buscar(r"ltimo Pago: \$[\d,]+\n(\d{4}-\d{2}-\d{2})", raw),
    }


def leer_pdf(ruta):
    raws, lays = texto_pdf(ruta, "-raw"), texto_pdf(ruta, "-layout")
    assert len(raws) == len(lays), ruta
    return [leer_pagina(r, l) for r, l in zip(raws, lays) if "Factura N" in l]


def main(carpeta, salida):
    filas = []
    for pdf in sorted(Path(carpeta).glob("*.pdf")):
        mes = "2026-" + re.search(r"FACTURA (\d+)", pdf.name).group(1)  # "FACTURA 03 DE 2026.pdf"
        # Las facturas de solo cargo fijo no imprimen el período: se toma del nombre del archivo.
        filas += [dict(f, periodo=f["periodo"] or mes, archivo=pdf.name) for f in leer_pdf(pdf)]
    with open(salida, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} facturas -> {salida}")


if __name__ == "__main__":
    main(*sys.argv[1:3])

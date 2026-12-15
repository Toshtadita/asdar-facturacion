"""Medidores y su financiación: el medidor se paga en cuotas que salen en cada factura."""
from decimal import ROUND_DOWN, Decimal

from .. import db
from ..core.tarifas import Renglon
from . import ErrorNegocio
from .general import auditar, param, usuario_id


# Columnas de resumen de cuotas (subconsultas: funcionan igual en MySQL y MariaDB)
RESUMEN_CUOTAS = """
    (SELECT COUNT(*) FROM financiacion_cuota c WHERE c.financiacion_id = fi.id AND c.factura_id IS NOT NULL) AS facturadas,
    (SELECT COALESCE(SUM(c.valor), 0) FROM financiacion_cuota c
      WHERE c.financiacion_id = fi.id AND c.factura_id IS NULL) AS por_facturar,
    (SELECT c.valor FROM financiacion_cuota c WHERE c.financiacion_id = fi.id AND c.numero = 1) AS valor_cuota"""


def repartir_cuotas(valor_total, numero_cuotas):
    """Cuotas redondeadas a $100; la última ajusta la diferencia para que sumen exacto."""
    valor_total = Decimal(str(valor_total))
    if valor_total <= 0:
        raise ErrorNegocio("El valor a financiar debe ser mayor que cero.")
    if not 1 <= int(numero_cuotas) <= 36:
        raise ErrorNegocio("El número de cuotas debe estar entre 1 y 36.")
    n = int(numero_cuotas)
    base = (valor_total / n / 100).quantize(Decimal(1), rounding=ROUND_DOWN) * 100
    cuotas = [base] * (n - 1)
    cuotas.append(valor_total - base * (n - 1))
    if any(c <= 0 for c in cuotas):
        raise ErrorNegocio("El valor es muy pequeño para ese número de cuotas.")
    return cuotas


def plazos_permitidos():
    return [int(x) for x in str(param("cuotas_medidor", "6,12")).split(",") if x.strip().isdigit()]


def crear_financiacion(predio_id, valor_total, numero_cuotas, fecha_inicio, medidor_id=None,
                       descripcion="Cuota medidor", concepto="medidor", observacion=None):
    """Debe llamarse dentro de una transacción."""
    if concepto == "medidor" and int(numero_cuotas) not in plazos_permitidos():
        raise ErrorNegocio(f"El medidor se financia a {' o '.join(map(str, plazos_permitidos()))} meses.")
    cuotas = repartir_cuotas(valor_total, numero_cuotas)
    fid = db.ejecutar(
        """INSERT INTO financiacion (predio_id, medidor_id, concepto, descripcion, valor_total, numero_cuotas,
                                     fecha_inicio, observacion, creado_por)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (predio_id, medidor_id, concepto, descripcion[:60], Decimal(str(valor_total)), int(numero_cuotas),
         fecha_inicio, observacion, usuario_id()))
    db.ejecutar_varios("INSERT INTO financiacion_cuota (financiacion_id, numero, valor) VALUES (%s, %s, %s)",
                       [(fid, i + 1, v) for i, v in enumerate(cuotas)])
    auditar("crear_financiacion", f"Predio {predio_id}: {descripcion} {valor_total} en {numero_cuotas} cuotas")
    return fid


def anular_financiacion(financiacion_id, motivo):
    """Anula lo que falta por facturar. Las cuotas que ya salieron en facturas se quedan."""
    fi = db.uno("SELECT * FROM financiacion WHERE id = %s", (financiacion_id,))
    if not fi or fi["estado"] == "anulada":
        raise ErrorNegocio("La financiación no existe o ya está anulada.")
    if not motivo or len(motivo.strip()) < 5:
        raise ErrorNegocio("Escriba el motivo de la anulación.")
    with db.transaccion():
        db.ejecutar("DELETE FROM financiacion_cuota WHERE financiacion_id = %s AND factura_id IS NULL", (financiacion_id,))
        db.ejecutar("UPDATE financiacion SET estado = 'anulada', observacion = %s WHERE id = %s",
                    (motivo.strip()[:200], financiacion_id))
        auditar("anular_financiacion", f"Financiación {financiacion_id}: {motivo}")
    return fi


def cuotas_para_factura(predio_id, fecha_emision):
    """La siguiente cuota de cada financiación vigente del predio (una por factura)."""
    filas = db.todos(
        """SELECT fc.id, fc.numero, fc.valor, fi.id AS financiacion_id, fi.descripcion, fi.numero_cuotas
           FROM financiacion fi
           JOIN financiacion_cuota fc ON fc.financiacion_id = fi.id
           WHERE fi.predio_id = %s AND fi.estado = 'vigente' AND fi.fecha_inicio <= %s
             AND fc.factura_id IS NULL
             AND fc.numero = (SELECT MIN(x.numero) FROM financiacion_cuota x
                              WHERE x.financiacion_id = fi.id AND x.factura_id IS NULL)
           ORDER BY fi.id""", (predio_id, fecha_emision))
    return filas, renglones_de_cuotas(filas)


def renglones_de_cuotas(filas):
    return [Renglon("cuota_medidor" if "medidor" in f["descripcion"].lower() else "otro",
                    f"{f['descripcion']} {f['numero']} de {f['numero_cuotas']}",
                    Decimal(1), Decimal(f["valor"]), Decimal(f["valor"])) for f in filas]


def marcar_cuotas(filas, factura_id):
    for f in filas:
        db.ejecutar("UPDATE financiacion_cuota SET factura_id = %s WHERE id = %s", (factura_id, f["id"]))
        if f["numero"] == f["numero_cuotas"]:
            db.ejecutar("UPDATE financiacion SET estado = 'terminada' WHERE id = %s", (f["financiacion_id"],))


def liberar_cuotas(factura_id):
    """Si se anula una factura, sus cuotas vuelven a quedar pendientes para la siguiente."""
    for f in db.todos("SELECT financiacion_id FROM financiacion_cuota WHERE factura_id = %s", (factura_id,)):
        db.ejecutar("UPDATE financiacion SET estado = 'vigente' WHERE id = %s AND estado = 'terminada'",
                    (f["financiacion_id"],))
    db.ejecutar("UPDATE financiacion_cuota SET factura_id = NULL WHERE factura_id = %s", (factura_id,))


def financiaciones_predio(predio_id):
    return db.todos(
        f"""SELECT fi.*, m.numero_serie, {RESUMEN_CUOTAS}
           FROM financiacion fi LEFT JOIN medidor m ON m.id = fi.medidor_id
           WHERE fi.predio_id = %s ORDER BY fi.creado_en DESC, fi.id DESC""", (predio_id,))

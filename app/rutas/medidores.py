"""Inventario de medidores: todos los medidores instalados y retirados, con su cobro en cuotas."""
from flask import Blueprint, render_template, request

from .. import db
from . import entero, paginar

bp = Blueprint("medidores", __name__, url_prefix="/medidores")


@bp.route("/")
def lista():
    ver = request.args.get("ver", "activos")
    ruta = entero(request.args.get("ruta"))
    q = request.args.get("q", "").strip()
    pagina, desde, cuantos = paginar(request.args.get("pagina"))
    filtros, params = [], []
    if ver == "activos":
        filtros.append("m.fecha_retiro IS NULL")
    elif ver == "retirados":
        filtros.append("m.fecha_retiro IS NOT NULL")
    elif ver == "con_cuotas":
        filtros.append("EXISTS (SELECT 1 FROM financiacion fi WHERE fi.medidor_id = m.id AND fi.estado = 'vigente')")
    elif ver == "sin_cobro":
        filtros.append("m.fecha_retiro IS NULL AND NOT EXISTS (SELECT 1 FROM financiacion fi WHERE fi.medidor_id = m.id"
                       " AND fi.estado <> 'anulada')")
    if ruta:
        filtros.append("p.ruta_id = %s")
        params.append(ruta)
    if q:
        filtros.append("(m.numero_serie LIKE %s OR s.nombre LIKE %s OR p.codigo = %s OR p.direccion LIKE %s)")
        params += [f"%{q}%", f"%{q}%", q, f"%{q}%"]
    where = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    base = f"""FROM medidor m JOIN predio p ON p.id = m.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
               JOIN ruta r ON r.id = p.ruta_id {where}"""
    total = db.valor(f"SELECT COUNT(*) {base}", params)
    medidores = db.todos(
        f"""SELECT m.*, p.codigo, p.direccion, s.nombre, r.nombre AS ruta,
                   (SELECT l.lectura_actual FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                     WHERE l.medidor_id = m.id AND l.lectura_actual IS NOT NULL
                     ORDER BY pe.periodo DESC LIMIT 1) AS ultima_lectura,
                   (SELECT fi.id FROM financiacion fi WHERE fi.medidor_id = m.id AND fi.estado <> 'anulada'
                     ORDER BY fi.id DESC LIMIT 1) AS financiacion_id
            {base} ORDER BY m.fecha_retiro IS NOT NULL, r.id, p.orden_ruta, m.fecha_instalacion DESC
            LIMIT %s OFFSET %s""", params + [cuantos, desde])
    ids = [m["financiacion_id"] for m in medidores if m["financiacion_id"]]
    cobros = {}
    if ids:
        for fi in db.todos(
                f"""SELECT fi.id, fi.numero_cuotas, fi.estado, fi.valor_total,
                       (SELECT COUNT(*) FROM financiacion_cuota c WHERE c.financiacion_id = fi.id
                         AND c.factura_id IS NOT NULL) AS facturadas,
                       (SELECT COALESCE(SUM(c.valor), 0) FROM financiacion_cuota c WHERE c.financiacion_id = fi.id
                         AND c.factura_id IS NULL) AS por_facturar
                    FROM financiacion fi WHERE fi.id IN ({','.join(['%s'] * len(ids))})""", ids):
            cobros[fi["id"]] = fi
    resumen = db.uno(
        """SELECT (SELECT COUNT(*) FROM medidor WHERE fecha_retiro IS NULL) AS activos,
                  (SELECT COUNT(*) FROM predio p WHERE p.estado = 'activo' AND NOT EXISTS
                     (SELECT 1 FROM medidor m WHERE m.predio_id = p.id AND m.fecha_retiro IS NULL)) AS sin_medidor,
                  (SELECT COUNT(*) FROM financiacion WHERE estado = 'vigente') AS cobros_vigentes,
                  (SELECT COALESCE(SUM(c.valor), 0) FROM financiacion_cuota c JOIN financiacion fi
                     ON fi.id = c.financiacion_id WHERE fi.estado = 'vigente' AND c.factura_id IS NULL) AS por_facturar""")
    rutas = db.todos("SELECT id, nombre FROM ruta ORDER BY id")
    return render_template("medidores/lista.html", medidores=medidores, cobros=cobros, resumen=resumen, rutas=rutas,
                           ver=ver, ruta=ruta, q=q, total=total, pagina=pagina,
                           paginas=max(1, -(-total // cuantos)))

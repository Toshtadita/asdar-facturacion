"""Tablero de inicio con los números clave."""
from datetime import date

from flask import Blueprint, render_template

from .. import db
from ..servicios.general import param_int
from ..servicios.lecturas import periodo_abierto, resumen_periodo

bp = Blueprint("inicio", __name__)


@bp.route("/")
def tablero():
    hoy = date.today()
    inicio_mes = hoy.replace(day=1)
    abierto = periodo_abierto()
    ultimo_liquidado = db.uno("SELECT * FROM periodo WHERE estado = 'liquidado' ORDER BY periodo DESC LIMIT 1")
    datos = {
        "predios_activos": db.valor("SELECT COUNT(*) FROM predio WHERE estado = 'activo'"),
        "suscriptores": db.valor("SELECT COUNT(*) FROM suscriptor"),
        "recaudo_mes": db.valor("""SELECT COALESCE(SUM(valor), 0) FROM pago WHERE estado = 'aplicado'
                                   AND fecha BETWEEN %s AND %s""", (inicio_mes, hoy)),
        "pagos_mes": db.valor("SELECT COUNT(*) FROM pago WHERE estado = 'aplicado' AND fecha BETWEEN %s AND %s",
                              (inicio_mes, hoy)),
        "cartera": db.valor("SELECT COALESCE(SUM(deuda), 0) FROM v_cartera_predio"),
        "morosos": db.valor("SELECT COUNT(*) FROM v_cartera_predio WHERE facturas_vencidas >= %s",
                            (param_int("meses_para_aviso", 3),)),
        "avisos_pendientes": db.valor("SELECT COUNT(*) FROM aviso_cobro WHERE estado = 'generado'"),
        "acuerdos": db.valor("SELECT COUNT(*) FROM acuerdo_pago WHERE estado = 'vigente'"),
    }
    facturado = None
    if ultimo_liquidado:
        facturado = db.uno(
            """SELECT COUNT(*) AS facturas, COALESCE(SUM(total_periodo), 0) AS valor,
                      COALESCE(SUM(consumo_m3), 0) AS m3
               FROM factura WHERE periodo_id = %s AND estado = 'emitida'""", (ultimo_liquidado["id"],))
    historico = db.todos(
        """SELECT pe.periodo, COALESCE(SUM(f.total_periodo), 0) AS facturado, COALESCE(SUM(f.consumo_m3), 0) AS m3
           FROM periodo pe LEFT JOIN factura f ON f.periodo_id = pe.id AND f.estado = 'emitida'
           WHERE pe.estado = 'liquidado'
           GROUP BY pe.periodo ORDER BY pe.periodo DESC LIMIT 6""")[::-1]
    recaudo_hist = {f["mes"]: f["valor"] for f in db.todos(
        """SELECT DATE_FORMAT(fecha, '%Y-%m') AS mes, SUM(valor) AS valor FROM pago
           WHERE estado = 'aplicado' AND fecha <= CURDATE() GROUP BY DATE_FORMAT(fecha, '%Y-%m')""")}
    for h in historico:
        h["recaudado"] = recaudo_hist.get(h["periodo"], 0)
    maximo = max([max(h["facturado"], h["recaudado"]) for h in historico] or [1]) or 1
    resumen = resumen_periodo(abierto["id"]) if abierto else None
    recaudo_ultimo = None
    if ultimo_liquidado:
        recaudo_ultimo = db.uno(
            """SELECT COUNT(*) AS facturas, COALESCE(SUM(saldo <= 0), 0) AS pagadas
               FROM v_factura_saldo WHERE periodo_id = %s""", (ultimo_liquidado["id"],))
    fugas = 0
    if abierto:
        fugas = db.valor(
            """SELECT COUNT(*) FROM lectura WHERE periodo_id = %s AND estado <> 'pendiente'
               AND (novedad = 'fuga_visible' OR (alerta LIKE 'Consumo de más%%' OR alerta LIKE 'Consumo alto%%'))""", (abierto["id"],))
    return render_template("inicio/tablero.html", d=datos, abierto=abierto, resumen=resumen,
                           ultimo=ultimo_liquidado, facturado=facturado, historico=historico, maximo=maximo,
                           sectores=_sectores(abierto or ultimo_liquidado), fugas=fugas,
                           pasos=_pasos(abierto, resumen, ultimo_liquidado, recaudo_ultimo),
                           recaudo_ultimo=recaudo_ultimo)


def _sectores(periodo):
    """Avance de lecturas por sector (ruta) del periodo: cuántas ya se tomaron y quién las lee."""
    if not periodo:
        return []
    filas = db.todos(
        """SELECT r.id, r.nombre, COUNT(l.id) AS total,
                  COALESCE(SUM(l.estado <> 'pendiente'), 0) AS tomadas,
                  COALESCE(SUM(l.estado = 'aprobada'), 0) AS aprobadas
           FROM ruta r JOIN predio p ON p.ruta_id = r.id
           JOIN lectura l ON l.predio_id = p.id AND l.periodo_id = %s
           GROUP BY r.id, r.nombre ORDER BY r.id""", (periodo["id"],))
    lectores = {}
    for f in db.todos("""SELECT rl.ruta_id, u.nombre FROM ruta_lector rl JOIN usuario u ON u.id = rl.usuario_id
                         WHERE u.activo = 1 ORDER BY u.nombre"""):
        lectores.setdefault(f["ruta_id"], []).append(f["nombre"])
    for f in filas:
        f["pct"] = round(100 * f["tomadas"] / f["total"]) if f["total"] else 0
        f["nombre_corto"] = f["nombre"].replace("Sector ", "")
        f["lectores"] = lectores.get(f["id"], [])
    return filas


def _pasos(abierto, resumen, ultimo, recaudo):
    """Los cinco pasos del mes en el acueducto, con su estado: hecho, ahora o pendiente."""
    nombres = ["Abrir el periodo", "Tomar las lecturas", "Revisar alertas", "Pre-facturar y liquidar", "Recaudar"]
    pasos = [{"nombre": n, "estado": "pendiente", "detalle": "", "cifra": ""} for n in nombres]
    if abierto:
        r = resumen or {}
        total, pend = int(r.get("total") or 0), int(r.get("pendientes") or 0)
        alertas, aprob = int(r.get("con_alerta") or 0), int(r.get("aprobadas") or 0)
        pasos[0].update(estado="hecho", detalle="Los lectores ya pueden descargar su ruta")
        pasos[1].update(estado="ahora" if pend else "hecho", cifra=f"{total - pend} de {total}",
                        detalle=f"Faltan {pend} predios" if pend else "Todas tomadas")
        if not pend:
            pasos[2].update(estado="ahora" if aprob < total else "hecho",
                            cifra=str(alertas) if alertas else "",
                            detalle=f"{alertas} con consumo extraño" if alertas else f"{aprob} de {total} aprobadas")
        else:
            pasos[2]["detalle"] = f"{alertas} por revisar hasta ahora" if alertas else "Cuando terminen las lecturas"
        if total and aprob == total:
            pasos[2].update(estado="hecho")
            pasos[3].update(estado="ahora", detalle="Revise y confirme la pre-facturación")
        else:
            pasos[3]["detalle"] = "Cuando todas estén aprobadas"
        pasos[4]["detalle"] = "Después de entregar las facturas"
    elif ultimo:
        for p in pasos[:4]:
            p["estado"] = "hecho"
        pasos[0]["detalle"] = "Periodo cerrado"
        pasos[1]["detalle"] = pasos[2]["detalle"] = "Completo"
        pasos[3]["detalle"] = "Facturas emitidas"
        if recaudo and recaudo["facturas"]:
            pasos[4].update(estado="ahora", cifra=f"{int(recaudo['pagadas'])} de {recaudo['facturas']}",
                            detalle="Facturas de este periodo ya pagadas")
    else:
        pasos[0].update(estado="ahora", detalle="Empiece por aquí")
    return pasos

"""Periodos y lecturas: abrir el mes, digitar en la oficina y revisar (crítica)."""
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import db
from ..core.cartera import periodo_siguiente
from ..core.lecturas import NOVEDADES
from ..servicios import ErrorNegocio
from ..servicios.lecturas import (abrir_periodo, aprobar_lectura, aprobar_sin_alerta, periodo_abierto,
                                  promedio_predio, registrar_lectura, resumen_periodo, sincronizar_predios_nuevos,
                                  ultimo_periodo, lecturas_fuera_de_tiempo, sacar_del_mes)
from . import entero, rol

bp = Blueprint("lecturas", __name__, url_prefix="/lecturas")


@bp.route("/")
def inicio():
    ciclos = db.todos("SELECT * FROM ciclo WHERE activo = 1 ORDER BY id")
    periodos = db.todos("""SELECT pe.*, c.nombre AS ciclo,
                                  (SELECT COUNT(*) FROM lectura l WHERE l.periodo_id = pe.id) AS lecturas,
                                  (SELECT COUNT(*) FROM lectura l WHERE l.periodo_id = pe.id AND l.estado <> 'pendiente') AS hechas
                           FROM periodo pe JOIN ciclo c ON c.id = pe.ciclo_id
                           ORDER BY pe.periodo DESC LIMIT 24""")
    sugerencias = {}
    for c in ciclos:
        ult = ultimo_periodo(c["id"])
        sugerencias[c["id"]] = periodo_siguiente(ult["periodo"]) if ult else date.today().strftime("%Y-%m")
    abiertos = {p["ciclo_id"]: p for p in periodos if p["estado"] == "abierto"}
    return render_template("lecturas/inicio.html", ciclos=ciclos, periodos=periodos, sugerencias=sugerencias,
                           abiertos=abiertos)


@bp.route("/abrir", methods=["POST"])
@rol("admin", "facturacion")
def abrir():
    f = request.form
    _, n = abrir_periodo(entero(f["ciclo_id"]), f["periodo"], f.get("fecha_lectura") or date.today())
    flash(f"Periodo abierto con {n} lecturas por tomar. Los lectores ya pueden descargar su ruta en el celular.", "ok")
    return redirect(url_for(".periodo", periodo_id=db.valor(
        "SELECT id FROM periodo WHERE ciclo_id = %s AND periodo = %s", (entero(f["ciclo_id"]), f["periodo"]))))


@bp.route("/periodo/<int:periodo_id>")
def periodo(periodo_id):
    pe = db.uno("SELECT pe.*, c.nombre AS ciclo FROM periodo pe JOIN ciclo c ON c.id = pe.ciclo_id WHERE pe.id = %s",
                (periodo_id,))
    if not pe:
        flash("El periodo no existe.", "error")
        return redirect(url_for(".inicio"))
    if pe["estado"] == "abierto":
        nuevos = sincronizar_predios_nuevos(periodo_id)
        if nuevos:
            flash(f"Se agregaron {nuevos} predios nuevos a este periodo.", "ok")
    filtro = request.args.get("ver", "todas")
    ruta = entero(request.args.get("ruta"))
    q = request.args.get("q", "").strip()
    condiciones, params = ["l.periodo_id = %s"], [periodo_id]
    if filtro == "alertas":
        condiciones.append("l.estado = 'registrada' AND l.alerta IS NOT NULL")
    elif filtro in ("pendiente", "registrada", "aprobada"):
        condiciones.append("l.estado = %s")
        params.append(filtro)
    if ruta:
        condiciones.append("p.ruta_id = %s")
        params.append(ruta)
    if q:
        condiciones.append("(m.numero_serie LIKE %s OR s.nombre LIKE %s OR p.codigo = %s OR p.direccion LIKE %s)")
        params += [f"%{q}%", f"%{q}%", q, f"%{q}%"]
    lecturas = db.todos(
        f"""SELECT l.*, p.codigo, p.direccion, p.orden_ruta, s.nombre, r.nombre AS ruta, m.numero_serie,
                   u.nombre AS lector
            FROM lectura l
            JOIN predio p ON p.id = l.predio_id
            JOIN suscriptor s ON s.id = p.suscriptor_id
            JOIN ruta r ON r.id = p.ruta_id
            JOIN medidor m ON m.id = l.medidor_id
            LEFT JOIN usuario u ON u.id = l.lector_id
            WHERE {' AND '.join(condiciones)}
            ORDER BY r.id, p.orden_ruta""", params)
    fuera = {x["id"]: x["inicio"] for x in lecturas_fuera_de_tiempo(periodo_id)} if pe["estado"] == "abierto" else {}
    for l in lecturas:
        l["promedio"] = promedio_predio(l["predio_id"], pe["periodo"])
        l["fuera_desde"] = fuera.get(l["id"])
    return render_template("lecturas/periodo.html", pe=pe, lecturas=lecturas, filtro=filtro, ruta=ruta, q=q,
                           resumen=resumen_periodo(periodo_id), novedades=NOVEDADES,
                           rutas=db.todos("SELECT * FROM ruta WHERE ciclo_id = %s ORDER BY id", (pe["ciclo_id"],)))


@bp.route("/registrar", methods=["POST"])
@rol("admin", "facturacion")
def registrar():
    """Digitación en la oficina (por si el lector trae la planilla en papel)."""
    f = request.form
    lectura_id = entero(f["lectura_id"])
    actual = entero(f.get("lectura_actual"))
    with db.transaccion():
        consumo, alerta = registrar_lectura(lectura_id, actual, f.get("novedad") or "ninguna",
                                            f.get("observacion") or None, origen="oficina")
        if f.get("aprobar") and not alerta:
            aprobar_lectura(lectura_id)
    if alerta:
        flash(f"Lectura guardada con alerta: {alerta}. Revísela antes de aprobar.", "aviso")
    return redirect(request.referrer or url_for(".inicio"))


@bp.route("/aprobar/<int:lectura_id>", methods=["POST"])
@rol("admin", "facturacion")
def aprobar(lectura_id):
    ajuste = request.form.get("consumo_ajustado", "").strip()
    with db.transaccion():
        facturado, metodo = aprobar_lectura(lectura_id, int(ajuste) if ajuste.isdigit() else None)
    flash(f"Lectura aprobada: se facturarán {facturado} m³ ({metodo}).", "ok")
    return redirect(request.referrer or url_for(".inicio"))


@bp.route("/sacar/<int:lectura_id>", methods=["POST"])
@rol("admin", "facturacion")
def sacar(lectura_id):
    with db.transaccion():
        sacar_del_mes(lectura_id, request.form.get("motivo", ""))
    flash("Lectura sacada del mes: el predio entra al mes siguiente.", "ok")
    return redirect(request.referrer or url_for(".inicio"))


@bp.route("/periodo/<int:periodo_id>/aprobar-todas", methods=["POST"])
@rol("admin", "facturacion")
def aprobar_todas(periodo_id):
    n = aprobar_sin_alerta(periodo_id)
    flash(f"{n} lecturas sin alerta aprobadas.", "ok")
    return redirect(url_for(".periodo", periodo_id=periodo_id))


@bp.route("/periodo/<int:periodo_id>/planilla")
def planilla(periodo_id):
    """Planilla imprimible por ruta, por si un día falla el celular."""
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (periodo_id,))
    if not pe:
        raise ErrorNegocio("El periodo no existe.")
    filas = db.todos(
        """SELECT l.lectura_anterior, p.codigo, p.direccion, p.orden_ruta, s.nombre, r.nombre AS ruta, m.numero_serie
           FROM lectura l JOIN predio p ON p.id = l.predio_id JOIN suscriptor s ON s.id = p.suscriptor_id
           JOIN ruta r ON r.id = p.ruta_id JOIN medidor m ON m.id = l.medidor_id
           WHERE l.periodo_id = %s ORDER BY r.id, p.orden_ruta""", (periodo_id,))
    rutas = {}
    for f in filas:
        rutas.setdefault(f["ruta"], []).append(f)
    return render_template("lecturas/planilla.html", pe=pe, rutas=rutas)


@bp.route("/foto/<int:lectura_id>")
def foto(lectura_id):
    from flask import current_app, send_from_directory
    nombre = db.valor("SELECT foto FROM lectura WHERE id = %s", (lectura_id,))
    if not nombre:
        return ("Sin foto", 404)
    return send_from_directory(current_app.config["CARPETA_DATOS"] / "fotos", nombre)


@bp.app_template_global()
def periodo_abierto_global():
    return periodo_abierto()

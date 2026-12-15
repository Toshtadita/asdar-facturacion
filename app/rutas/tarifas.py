"""Tarifas con historial: una tarifa nueva NO borra la anterior."""
from decimal import Decimal

import pymysql
from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import db
from ..core.numeros import leer_numero
from ..core.tarifas import Tarifa, liquidar_consumo, total
from ..servicios import ErrorNegocio
from ..servicios.general import auditar
from . import entero, rol

bp = Blueprint("tarifas", __name__, url_prefix="/tarifas")


def _dinero(texto, campo):
    v = leer_numero(texto)
    if v is None or v < 0:
        raise ErrorNegocio(f"{campo}: no se entiende el valor «{texto}». Escríbalo así: 1600, 1.600 o 1.600,50.")
    return v.quantize(Decimal("0.01"))


@bp.route("/")
def lista():
    tarifas = db.todos("""SELECT t.*, cu.descripcion AS clase, cu.codigo,
                                 (t.vigente_desde = (SELECT MAX(t2.vigente_desde) FROM tarifa t2
                                                     WHERE t2.clase_uso_id = t.clase_uso_id
                                                       AND t2.vigente_desde <= CURDATE())) AS actual
                          FROM tarifa t JOIN clase_uso cu ON cu.id = t.clase_uso_id
                          ORDER BY cu.id, t.vigente_desde DESC""")
    # Simulador: cuánto paga un usuario según el consumo
    simulacion = None
    m3 = entero(request.args.get("m3"))
    tid = entero(request.args.get("tarifa"))
    if m3 is not None and tid:
        t = next((x for x in tarifas if x["id"] == tid), None)
        if t:
            renglones = liquidar_consumo(m3, Tarifa.desde_fila(t))
            simulacion = {"m3": m3, "tarifa": t, "renglones": renglones, "total": total(renglones)}
    return render_template("tarifas/lista.html", tarifas=tarifas, simulacion=simulacion,
                           clases=db.todos("SELECT * FROM clase_uso ORDER BY id"))


@bp.route("/nueva", methods=["POST"])
@rol("admin")
def nueva():
    f = request.form
    try:
        db.ejecutar(
            """INSERT INTO tarifa (clase_uso_id, vigente_desde, cargo_fijo, limite_basico_m3, limite_complementario_m3,
                   valor_m3_basico, valor_m3_complementario, valor_m3_suntuario)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (entero(f["clase_uso_id"]), f["vigente_desde"], _dinero(f["cargo_fijo"], "Cargo fijo"),
             entero(f["limite_basico_m3"]), entero(f["limite_complementario_m3"]),
             _dinero(f["valor_m3_basico"], "Valor m³ básico"),
             _dinero(f["valor_m3_complementario"], "Valor m³ complementario"),
             _dinero(f["valor_m3_suntuario"], "Valor m³ suntuario")))
        auditar("nueva_tarifa", f.to_dict())
        db.con().commit()
        flash("Tarifa guardada. Las facturas emitidas desde esa fecha la usarán.", "ok")
    except pymysql.err.IntegrityError:
        flash("Ya existe una tarifa para esa clase de uso con esa misma fecha.", "error")
    except pymysql.err.OperationalError as e:
        flash("Datos no válidos (revise que el límite complementario sea mayor que el básico). " + str(e), "error")
    return redirect(url_for(".lista"))


@bp.route("/<int:tarifa_id>/eliminar", methods=["POST"])
@rol("admin")
def eliminar(tarifa_id):
    if db.valor("SELECT COUNT(*) FROM factura WHERE tarifa_id = %s", (tarifa_id,)):
        raise ErrorNegocio("Esta tarifa ya se usó en facturas: no se puede borrar (cree una nueva con otra fecha).")
    db.ejecutar("DELETE FROM tarifa WHERE id = %s", (tarifa_id,))
    auditar("eliminar_tarifa", tarifa_id)
    db.con().commit()
    flash("Tarifa eliminada.", "ok")
    return redirect(url_for(".lista"))

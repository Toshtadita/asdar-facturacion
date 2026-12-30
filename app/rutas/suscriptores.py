"""Suscriptores, predios y medidores."""
from datetime import date

import pymysql
from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import db
from ..servicios import ErrorNegocio
from ..servicios.general import auditar, usuario_id
from ..servicios.lecturas import lectura_de_partida
from ..servicios.medidores import anular_financiacion, crear_financiacion, financiaciones_predio
from ..servicios.pagos import deuda_predio, saldo_a_favor
from ..core.numeros import leer_pesos
from . import entero, paginar, rol

bp = Blueprint("suscriptores", __name__, url_prefix="/suscriptores")

TIPOS_DOC = ["CC", "CE", "NIT", "TI", "PAS"]


def catalogos():
    return {
        "rutas": db.todos("SELECT r.*, c.nombre AS ciclo FROM ruta r JOIN ciclo c ON c.id = r.ciclo_id WHERE r.activo = 1 ORDER BY r.id"),
        "clases": db.todos("SELECT * FROM clase_uso ORDER BY id"),
        "tipos_doc": TIPOS_DOC,
    }


@bp.route("/")
def lista():
    q = request.args.get("q", "").strip()
    ruta = entero(request.args.get("ruta"))
    pagina, desde, cuantos = paginar(request.args.get("pagina"))
    filtros, params = ["1=1"], []
    if q:
        filtros.append("(s.nombre LIKE %s OR s.numero_documento LIKE %s OR p.codigo LIKE %s OR p.direccion LIKE %s OR m.numero_serie LIKE %s)")
        params += [f"%{q}%"] * 5
    if ruta:
        filtros.append("p.ruta_id = %s")
        params.append(ruta)
    where = " AND ".join(filtros)
    base = f"""FROM predio p
               JOIN suscriptor s ON s.id = p.suscriptor_id
               JOIN ruta r ON r.id = p.ruta_id
               JOIN clase_uso cu ON cu.id = p.clase_uso_id
               LEFT JOIN medidor m ON m.predio_id = p.id AND m.fecha_retiro IS NULL
               LEFT JOIN v_cartera_predio c ON c.predio_id = p.id
               WHERE {where}"""
    total = db.valor(f"SELECT COUNT(*) {base}", params)
    filas = db.todos(f"""SELECT p.*, s.nombre, s.tipo_documento, s.numero_documento, r.nombre AS ruta,
                                cu.descripcion AS clase, m.numero_serie, COALESCE(c.deuda, 0) AS deuda,
                                COALESCE(c.facturas_vencidas, 0) AS vencidas
                         {base} ORDER BY r.id, p.orden_ruta LIMIT %s OFFSET %s""", params + [cuantos, desde])
    return render_template("suscriptores/lista.html", filas=filas, q=q, ruta=ruta, total=total,
                           pagina=pagina, paginas=max(1, -(-total // cuantos)), **catalogos())


@bp.route("/predio/<int:predio_id>")
def ver_predio(predio_id):
    p = db.uno("""SELECT p.*, s.nombre, s.tipo_documento, s.numero_documento, s.telefono, s.correo,
                         r.nombre AS ruta, cu.descripcion AS clase
                  FROM predio p JOIN suscriptor s ON s.id = p.suscriptor_id
                  JOIN ruta r ON r.id = p.ruta_id JOIN clase_uso cu ON cu.id = p.clase_uso_id
                  WHERE p.id = %s""", (predio_id,))
    if not p:
        flash("El predio no existe.", "error")
        return redirect(url_for(".lista"))
    consumos = db.todos("""SELECT pe.periodo, l.id, l.consumo, l.consumo_facturado, l.estado, l.alerta, l.novedad,
                                  l.foto, l.tomada_en
                           FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                           WHERE l.predio_id = %s ORDER BY pe.periodo DESC LIMIT 12""", (predio_id,))[::-1]
    for c in consumos:
        c["v"] = c["consumo_facturado"] if c["consumo_facturado"] is not None else max(c["consumo"] or 0, 0)
    facturados = [c["v"] for c in consumos if c["estado"] == "aprobada"]
    grafica = {"max": max([c["v"] for c in consumos] + [1]),
               "promedio": round(sum(facturados) / len(facturados)) if facturados else 0}
    return render_template(
        "suscriptores/predio.html", p=p, consumos=consumos, grafica=grafica,
        medidores=db.todos("SELECT * FROM medidor WHERE predio_id = %s ORDER BY fecha_instalacion DESC", (predio_id,)),
        financiaciones=financiaciones_predio(predio_id),
        facturas=db.todos("""SELECT f.*, pe.periodo, COALESCE(v.saldo, 0) AS saldo FROM factura f
                             JOIN periodo pe ON pe.id = f.periodo_id LEFT JOIN v_factura_saldo v ON v.id = f.id
                             WHERE f.predio_id = %s ORDER BY f.fecha_emision DESC, f.numero DESC LIMIT 24""", (predio_id,)),
        pagos=db.todos("SELECT * FROM pago WHERE predio_id = %s ORDER BY fecha DESC, id DESC LIMIT 24", (predio_id,)),
        acuerdos=db.todos("SELECT * FROM acuerdo_pago WHERE predio_id = %s ORDER BY fecha DESC", (predio_id,)),
        avisos=db.todos("SELECT * FROM aviso_cobro WHERE predio_id = %s ORDER BY fecha DESC", (predio_id,)),
        cargos=db.todos("SELECT * FROM cargo_adicional WHERE predio_id = %s AND factura_id IS NULL", (predio_id,)),
        novedades=db.todos("SELECT * FROM novedad_servicio WHERE predio_id = %s ORDER BY fecha DESC", (predio_id,)),
        otros=db.todos("SELECT id, codigo, direccion FROM predio WHERE suscriptor_id = %s AND id <> %s",
                       (p["suscriptor_id"], predio_id)),
        deuda=deuda_predio(predio_id), a_favor=saldo_a_favor(predio_id))


def _siguiente_codigo():
    ultimo = db.valor("SELECT MAX(CAST(codigo AS UNSIGNED)) FROM predio WHERE codigo REGEXP '^[0-9]+$'") or 0
    return f"{int(ultimo) + 1:04d}"


@bp.route("/nuevo", methods=["GET", "POST"])
@rol("admin", "facturacion")
def nuevo():
    """Crea suscriptor (o usa uno existente por documento), predio y medidor en un solo paso."""
    f = request.form
    if request.method == "POST":
        try:
            with db.transaccion():
                tipo, doc = f["tipo_documento"], f["numero_documento"].strip()
                nombre = f["nombre"].strip()
                if not doc or not nombre:
                    raise ErrorNegocio("Documento y nombre son obligatorios.")
                existente = db.uno("SELECT id FROM suscriptor WHERE tipo_documento = %s AND numero_documento = %s",
                                   (tipo, doc))
                if existente:
                    suscriptor_id = existente["id"]
                else:
                    suscriptor_id = db.ejecutar(
                        """INSERT INTO suscriptor (tipo_documento, numero_documento, nombre, telefono, correo)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (tipo, doc, nombre, f.get("telefono") or None, f.get("correo") or None))
                ruta_id = entero(f.get("ruta_id"))
                orden = entero(f.get("orden_ruta")) or (db.valor(
                    "SELECT COALESCE(MAX(orden_ruta), 0) + 1 FROM predio WHERE ruta_id = %s", (ruta_id,)))
                predio_id = db.ejecutar(
                    """INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (f.get("codigo", "").strip() or _siguiente_codigo(), suscriptor_id, entero(f.get("clase_uso_id")),
                     ruta_id, orden, f["direccion"].strip(), f.get("fecha_alta") or date.today()))
                if f.get("numero_serie", "").strip():
                    medidor_id = db.ejecutar(
                        """INSERT INTO medidor (predio_id, numero_serie, marca, lectura_inicial, fecha_instalacion)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (predio_id, f["numero_serie"].strip(), f.get("marca") or None,
                         entero(f.get("lectura_inicial"), 0), f.get("fecha_instalacion") or date.today()))
                    _financiar_medidor(predio_id, medidor_id, f, f.get("fecha_instalacion") or date.today())
                auditar("crear_predio", f"Predio {predio_id} de {nombre}")
            _incorporar_a_periodos_abiertos()
            flash("Predio creado." + (" Se usó el suscriptor existente con ese documento." if existente else ""), "ok")
            return redirect(url_for(".ver_predio", predio_id=predio_id))
        except pymysql.err.IntegrityError as e:
            flash(_mensaje_integridad(e), "error")
    return render_template("suscriptores/nuevo.html", f=f.to_dict(), codigo=_siguiente_codigo(), **catalogos())


def _incorporar_a_periodos_abiertos():
    """Un predio nuevo (o que recibe medidor) entra de una vez al periodo abierto para que no quede sin factura."""
    from ..servicios.lecturas import sincronizar_predios_nuevos
    for pe in db.todos("SELECT id FROM periodo WHERE estado = 'abierto'"):
        sincronizar_predios_nuevos(pe["id"])


def _financiar_medidor(predio_id, medidor_id, f, fecha):
    """Si se pidió, crea el cobro del medidor en cuotas (dentro de la misma transacción)."""
    cuotas = entero(f.get("financiar_cuotas"))
    if not cuotas:
        return None
    valor = leer_pesos(f.get("financiar_valor"))
    if not valor or valor <= 0:
        raise ErrorNegocio("Escriba el valor del medidor para cobrarlo en cuotas.")
    serie = f.get("numero_serie", "").strip()
    return crear_financiacion(predio_id, valor, cuotas, fecha, medidor_id=medidor_id,
                              observacion=f"Medidor {serie}" if serie else None)


def _mensaje_integridad(e):
    texto = str(e)
    if "uq_predio_codigo" in texto:
        return "Ya existe un predio con ese código."
    if "uq_medidor_serie" in texto:
        return "Ya existe un medidor con ese número de serie."
    if "uq_suscriptor_documento" in texto:
        return "Ya existe un suscriptor con ese documento."
    return "No se pudo guardar: " + texto


@bp.route("/predio/<int:predio_id>/editar", methods=["GET", "POST"])
@rol("admin", "facturacion")
def editar_predio(predio_id):
    p = db.uno("SELECT p.*, s.tipo_documento, s.numero_documento, s.nombre, s.telefono, s.correo "
               "FROM predio p JOIN suscriptor s ON s.id = p.suscriptor_id WHERE p.id = %s", (predio_id,))
    if request.method == "POST":
        f = request.form
        try:
            with db.transaccion():
                db.ejecutar("""UPDATE suscriptor SET tipo_documento = %s, numero_documento = %s, nombre = %s,
                               telefono = %s, correo = %s WHERE id = %s""",
                            (f["tipo_documento"], f["numero_documento"].strip(), f["nombre"].strip(),
                             f.get("telefono") or None, f.get("correo") or None, p["suscriptor_id"]))
                db.ejecutar("""UPDATE predio SET codigo = %s, clase_uso_id = %s, ruta_id = %s, orden_ruta = %s,
                               direccion = %s, estado = %s WHERE id = %s""",
                            (f["codigo"].strip(), entero(f["clase_uso_id"]), entero(f["ruta_id"]),
                             entero(f["orden_ruta"], 1), f["direccion"].strip(), f["estado"], predio_id))
                auditar("editar_predio", f"Predio {predio_id}")
            flash("Cambios guardados.", "ok")
            return redirect(url_for(".ver_predio", predio_id=predio_id))
        except pymysql.err.IntegrityError as e:
            flash(_mensaje_integridad(e), "error")
            p.update(f.to_dict())
    return render_template("suscriptores/editar.html", p=p, **catalogos())


@bp.route("/predio/<int:predio_id>/medidor", methods=["POST"])
@rol("admin", "facturacion")
def cambiar_medidor(predio_id):
    """Retira el medidor activo (si hay) e instala uno nuevo, en una sola transacción."""
    f = request.form
    fecha = f.get("fecha") or date.today().isoformat()
    viejo = db.uno("SELECT * FROM medidor WHERE predio_id = %s AND fecha_retiro IS NULL", (predio_id,))
    abierta = db.uno("""SELECT l.* FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                        WHERE l.predio_id = %s AND pe.estado = 'abierto'""", (predio_id,))
    if abierta and abierta["estado"] == "aprobada":
        raise ErrorNegocio("La lectura de este mes ya está aprobada. Cambie el medidor después de liquidar el periodo, "
                           "o pida que la reabran.")
    # Lectura con la que se retira el medidor viejo: la que se escriba, o la que ya había tomado el lector
    retiro = entero(f.get("lectura_retiro"))
    if retiro is None and abierta and abierta["medidor_id"] == (viejo or {}).get("id"):
        retiro = abierta["lectura_actual"]
    if viejo:
        anterior = abierta["lectura_anterior"] if abierta else lectura_de_partida(predio_id, viejo)
        if retiro is not None and retiro < anterior:
            raise ErrorNegocio(f"La lectura de retiro ({retiro}) es menor que la lectura anterior "
                               f"({anterior}) del medidor viejo.")
    try:
        with db.transaccion():
            if viejo:
                db.ejecutar("""UPDATE medidor SET fecha_retiro = %s, motivo_retiro = %s, lectura_retiro = %s
                               WHERE id = %s""", (fecha, f.get("motivo") or "Cambio de medidor", retiro, viejo["id"]))
            nuevo_id = db.ejecutar(
                """INSERT INTO medidor (predio_id, numero_serie, marca, lectura_inicial, fecha_instalacion)
                   VALUES (%s, %s, %s, %s, %s)""",
                (predio_id, f["numero_serie"].strip(), f.get("marca") or None, entero(f.get("lectura_inicial"), 0), fecha))
            if abierta and abierta["medidor_id"] == (viejo or {}).get("id"):
                # La lectura del mes pasa al medidor nuevo, pero se conserva lo que marcó el viejo este mes
                consumo_viejo = (retiro - abierta["lectura_anterior"]) if retiro is not None else 0
                db.ejecutar("""UPDATE lectura SET medidor_retirado_id = %s, lectura_retiro = %s, consumo_retirado = %s,
                                   medidor_id = %s, lectura_anterior = %s, lectura_actual = NULL, consumo = NULL,
                                   estado = 'pendiente', alerta = NULL
                               WHERE id = %s""",
                            (viejo["id"], retiro, consumo_viejo, nuevo_id, entero(f.get("lectura_inicial"), 0),
                             abierta["id"]))
                db.ejecutar("DELETE FROM revision_prefactura WHERE periodo_id = %s AND predio_id = %s",
                            (abierta["periodo_id"], predio_id))
                db.ejecutar("DELETE FROM prefactura_confirmacion WHERE periodo_id = %s", (abierta["periodo_id"],))
            financiado = _financiar_medidor(predio_id, nuevo_id, f, fecha)
            auditar("cambiar_medidor", f"Predio {predio_id}: nuevo {f['numero_serie']}"
                                       + (f", el viejo se retiró en {retiro}" if retiro is not None else ""))
        if not viejo:
            _incorporar_a_periodos_abiertos()
        extra = ""
        if viejo:
            mes = "Este mes" if abierta else "El próximo mes"
            extra = (f" {mes} se cobrarán {retiro - anterior} m³ del medidor viejo más lo que marque "
                     "el nuevo." if retiro is not None else
                     f" No se escribió la lectura de retiro: {mes.lower()} solo se cobrará lo que marque el medidor nuevo.")
        flash("Medidor instalado. El anterior quedó en el historial." + extra
              + (f" Se cobrará en {f['financiar_cuotas']} cuotas." if financiado else ""), "ok")
    except pymysql.err.IntegrityError as e:
        flash(_mensaje_integridad(e), "error")
    return redirect(url_for(".ver_predio", predio_id=predio_id))


@bp.route("/predio/<int:predio_id>/financiar", methods=["POST"])
@rol("admin", "facturacion")
def financiar(predio_id):
    """Cobro en cuotas de un medidor ya instalado (o de otro concepto)."""
    f = request.form
    medidor = db.uno("SELECT id, numero_serie FROM medidor WHERE predio_id = %s AND fecha_retiro IS NULL", (predio_id,))
    with db.transaccion():
        if f.get("concepto") == "otro":
            crear_financiacion(predio_id, leer_pesos(f.get("financiar_valor")) or 0, entero(f.get("financiar_cuotas"), 0),
                               f.get("fecha_inicio") or date.today(), concepto="otro",
                               descripcion=(f.get("descripcion") or "Cuota").strip())
        else:
            datos = dict(f.items())
            datos["numero_serie"] = medidor["numero_serie"] if medidor else ""
            if not _financiar_medidor(predio_id, medidor["id"] if medidor else None, datos,
                                      f.get("fecha_inicio") or date.today()):
                raise ErrorNegocio("Elija en cuántas cuotas se cobra.")
    flash("Listo: las cuotas saldrán en las próximas facturas.", "ok")
    return redirect(url_for(".ver_predio", predio_id=predio_id))


@bp.route("/financiacion/<int:financiacion_id>/anular", methods=["POST"])
@rol("admin")
def anular_cobro(financiacion_id):
    fi = anular_financiacion(financiacion_id, request.form.get("motivo", ""))
    flash("Se anularon las cuotas que faltaban por facturar.", "ok")
    return redirect(url_for(".ver_predio", predio_id=fi["predio_id"]))


@bp.route("/predio/<int:predio_id>/cargo", methods=["POST"])
@rol("admin", "facturacion")
def agregar_cargo(predio_id):
    texto = request.form.get("valor", "")
    valor = leer_pesos(texto)
    if not request.form.get("descripcion", "").strip():
        raise ErrorNegocio("Escriba la descripción del cargo.")
    if valor is None or valor <= 0:
        raise ErrorNegocio(f"No se entiende el valor «{texto}». Escríbalo en pesos, por ejemplo 19800 o 19.800.")
    db.ejecutar("""INSERT INTO cargo_adicional (predio_id, concepto, descripcion, valor, creado_por)
                   VALUES (%s, 'otro', %s, %s, %s)""",
                (predio_id, request.form["descripcion"].strip()[:100], valor, usuario_id()))
    auditar("cargo_adicional", f"Predio {predio_id}: {request.form['descripcion']} ${valor:,}".replace(",", "."))
    db.con().commit()
    flash("Cargo agregado: saldrá en la próxima factura.", "ok")
    return redirect(url_for(".ver_predio", predio_id=predio_id))


@bp.route("/cargo/<int:cargo_id>/eliminar", methods=["POST"])
@rol("admin", "facturacion")
def eliminar_cargo(cargo_id):
    c = db.uno("SELECT * FROM cargo_adicional WHERE id = %s AND factura_id IS NULL", (cargo_id,))
    if c:
        db.ejecutar("DELETE FROM cargo_adicional WHERE id = %s", (cargo_id,))
        auditar("eliminar_cargo", f"Cargo {cargo_id} predio {c['predio_id']}")
        db.con().commit()
        flash("Cargo eliminado.", "ok")
        return redirect(url_for(".ver_predio", predio_id=c["predio_id"]))
    return redirect(url_for(".lista"))

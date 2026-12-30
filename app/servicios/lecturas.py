"""Periodos y lecturas: abrir el mes, registrar lecturas, revisarlas (crítica)."""
from datetime import date, datetime

from .. import db
from ..core.lecturas import evaluar_lectura, promedio_consumo
from . import ErrorNegocio
from .general import auditar, param_dec, param_int, usuario_id


def periodo_abierto(ciclo_id=None):
    sql = "SELECT * FROM periodo WHERE estado = 'abierto'"
    if ciclo_id:
        return db.uno(sql + " AND ciclo_id = %s ORDER BY periodo LIMIT 1", (ciclo_id,))
    return db.uno(sql + " ORDER BY periodo LIMIT 1")


def ultimo_periodo(ciclo_id):
    return db.uno("SELECT * FROM periodo WHERE ciclo_id = %s ORDER BY periodo DESC LIMIT 1", (ciclo_id,))


def promedio_predio(predio_id, antes_de_periodo):
    filas = db.todos(
        """SELECT f.consumo_m3 FROM factura f JOIN periodo pe ON pe.id = f.periodo_id
           WHERE f.predio_id = %s AND f.estado = 'emitida' AND f.metodo_consumo = 'medido'
             AND pe.periodo < %s
           ORDER BY pe.periodo DESC LIMIT 6""", (predio_id, antes_de_periodo))
    return promedio_consumo([f["consumo_m3"] for f in filas])


def borrar_foto(nombre):
    """Borra del disco una foto que ya no está vinculada a ninguna lectura."""
    from flask import current_app
    if not nombre or db.valor("SELECT COUNT(*) FROM lectura WHERE foto = %s", (nombre,)):
        return
    try:
        (current_app.config["CARPETA_DATOS"] / "fotos" / nombre).unlink(missing_ok=True)
    except OSError:
        pass


def promedio_ya_cobrado(l):
    """m³ que se cobraron por promedio (sin lectura) en meses anteriores con ESTE medidor, desde su última
    lectura real. Cuando vuelve a haber lectura, el consumo medido los incluye y hay que descontarlos."""
    return int(db.valor(
        """SELECT COALESCE(SUM(lx.consumo_facturado), 0) FROM lectura lx JOIN periodo px ON px.id = lx.periodo_id
           WHERE lx.medidor_id = %(m)s AND lx.estado = 'aprobada' AND lx.metodo = 'promedio'
             AND lx.lectura_actual IS NULL AND px.periodo < %(p)s
             AND px.periodo > COALESCE((SELECT MAX(py.periodo) FROM lectura ly JOIN periodo py ON py.id = ly.periodo_id
                                        WHERE ly.medidor_id = %(m)s AND ly.estado = 'aprobada'
                                          AND ly.lectura_actual IS NOT NULL AND py.periodo < %(p)s), '0000-00')""",
        {"m": l["medidor_id"], "p": l["periodo"]}) or 0)


def consumo_a_cobrar(l):
    """(m³ a cobrar, m³ descontados por promedio ya cobrado) para una lectura con consumo medido."""
    medido = int(l["consumo"])
    ya_cobrado = promedio_ya_cobrado(l)
    if l["medidor_retirado_id"]:  # el medidor viejo también pudo tener meses cobrados por promedio
        ya_cobrado += min(promedio_ya_cobrado({"medidor_id": l["medidor_retirado_id"], "periodo": l["periodo"]}),
                          int(l["consumo_retirado"]))
    descontado = min(ya_cobrado, medido)
    return medido - descontado, descontado


def lectura_de_partida(predio_id, medidor):
    """La lectura anterior: la última lectura real de ESTE medidor, o su lectura inicial
    si es nuevo (así un cambio de medidor nunca resta números de aparatos distintos)."""
    ultima = db.valor(
        """SELECT l.lectura_actual FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
           WHERE l.medidor_id = %s AND l.lectura_actual IS NOT NULL AND l.estado = 'aprobada'
           ORDER BY pe.periodo DESC LIMIT 1""", (medidor["id"],))
    return int(ultima) if ultima is not None else int(medidor["lectura_inicial"])


# Un predio entra a un mes solo si su servicio ya había empezado en la fecha de corte de ese mes:
# el día de la lectura, sin pasar del último día del mes facturado. Así un predio que empieza el
# 2 de diciembre no recibe la factura de noviembre (fechada el 30 de noviembre).
# CAST(... AS DATE): MySQL 8 devuelve LEAST/GREATEST con parámetros como texto; así siempre es fecha.
SQL_CORTE = "CAST(LEAST(%s, LAST_DAY(CONCAT(%s, '-01'))) AS DATE)"
SQL_INICIO_SERVICIO = """CAST(GREATEST(p.fecha_alta,
       COALESCE((SELECT MIN(m0.fecha_instalacion) FROM medidor m0 WHERE m0.predio_id = p.id), p.fecha_alta)) AS DATE)"""


def corte_periodo(pe):
    """Fecha de corte del mes como date (MySQL 8 puede devolver LEAST(...) como texto)."""
    v = db.valor(f"SELECT {SQL_CORTE}", (pe["fecha_lectura"], pe["periodo"]))
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def lecturas_fuera_de_tiempo(periodo_id):
    """Lecturas de este mes de predios cuyo servicio empezó después del corte (quedaron metidas por una
    versión anterior). No se pueden aprobar ni facturar: hay que sacarlas del mes."""
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (periodo_id,))
    return db.todos(
        """SELECT l.id, l.estado, p.codigo, """ + SQL_INICIO_SERVICIO + """ AS inicio
           FROM lectura l JOIN predio p ON p.id = l.predio_id
           WHERE l.periodo_id = %s AND """ + SQL_INICIO_SERVICIO + " > " + SQL_CORTE + """
             AND NOT EXISTS (SELECT 1 FROM factura f WHERE f.lectura_id = l.id AND f.estado = 'emitida')
           ORDER BY p.codigo""", (periodo_id, pe["fecha_lectura"], pe["periodo"]))


def sacar_del_mes(lectura_id, motivo):
    """Quita del mes la lectura de un predio que empezó después del corte. Entra al mes siguiente."""
    l = db.uno("""SELECT l.*, pe.periodo, pe.estado AS estado_periodo, p.codigo FROM lectura l
                  JOIN periodo pe ON pe.id = l.periodo_id JOIN predio p ON p.id = l.predio_id
                  WHERE l.id = %s""", (lectura_id,))
    if not l or l["estado_periodo"] != "abierto":
        raise ErrorNegocio("La lectura no existe o el periodo ya está liquidado.")
    if lectura_id not in {x["id"] for x in lecturas_fuera_de_tiempo(l["periodo_id"])}:
        raise ErrorNegocio("Solo se puede sacar del mes la lectura de un predio que empezó después del corte.")
    if not motivo or len(motivo.strip()) < 4:
        motivo = "El servicio empezó después del corte del mes"
    _quitar_revision(l)
    db.ejecutar("DELETE FROM lectura WHERE id = %s", (lectura_id,))
    if l["foto"]:
        borrar_foto(l["foto"])
    auditar("sacar_del_mes", f"Predio {l['codigo']}, periodo {l['periodo']}: lectura {l['lectura_actual']} "
                             f"({l['estado']}) quitada. {motivo.strip()[:150]}")


def abrir_periodo(ciclo_id, periodo, fecha_lectura):
    """Crea el periodo y una lectura 'pendiente' por cada predio activo con medidor."""
    if db.uno("SELECT id FROM periodo WHERE ciclo_id = %s AND estado = 'abierto'", (ciclo_id,)):
        raise ErrorNegocio("Ya hay un periodo abierto en este ciclo. Liquídelo antes de abrir otro.")
    if db.uno("SELECT id FROM periodo WHERE ciclo_id = %s AND periodo = %s", (ciclo_id, periodo)):
        raise ErrorNegocio(f"El periodo {periodo} ya existe.")
    ultimo = ultimo_periodo(ciclo_id)
    if ultimo and periodo <= ultimo["periodo"]:
        raise ErrorNegocio(f"El periodo debe ser posterior a {ultimo['periodo']}.")

    with db.transaccion():
        periodo_id = db.ejecutar(
            "INSERT INTO periodo (ciclo_id, periodo, fecha_lectura) VALUES (%s, %s, %s)",
            (ciclo_id, periodo, fecha_lectura))
        predios = db.todos(
            """SELECT p.id AS predio_id, m.id, m.lectura_inicial
               FROM predio p
               JOIN ruta r ON r.id = p.ruta_id
               JOIN medidor m ON m.predio_id = p.id AND m.fecha_retiro IS NULL
               WHERE r.ciclo_id = %s AND p.estado <> 'retirado'
                 AND """ + SQL_INICIO_SERVICIO + " <= " + SQL_CORTE, (ciclo_id, fecha_lectura, periodo))
        filas = [(periodo_id, pr["predio_id"], pr["id"], lectura_de_partida(pr["predio_id"], pr))
                 for pr in predios]
        if filas:
            db.ejecutar_varios(
                """INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior)
                   VALUES (%s, %s, %s, %s)""", filas)
        _traer_consumo_medidor_viejo(periodo_id)
        auditar("abrir_periodo", f"Periodo {periodo} ciclo {ciclo_id}: {len(filas)} lecturas")
    return periodo_id, len(filas)


def _traer_consumo_medidor_viejo(periodo_id):
    """Si el medidor se cambió después de liquidar un mes y antes de abrir el siguiente, lo que marcó el viejo
    desde su última lectura se cobra en el mes que se abre. Solo si el nuevo aún no tiene ninguna otra lectura."""
    # shortcut: solo el último medidor retirado; sumar varios si algún día cambian dos entre un mes y otro
    for x in db.todos(
            """SELECT l.id AS lectura_id, v.id, v.lectura_inicial, v.lectura_retiro, l.predio_id
               FROM lectura l
               JOIN medidor v ON v.id = (SELECT MAX(m.id) FROM medidor m WHERE m.predio_id = l.predio_id
                                         AND m.fecha_retiro IS NOT NULL)
               WHERE l.periodo_id = %s AND v.lectura_retiro IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM lectura o WHERE o.medidor_id = l.medidor_id AND o.id <> l.id)
                 AND NOT EXISTS (SELECT 1 FROM lectura o WHERE o.medidor_retirado_id = v.id)""", (periodo_id,)):
        consumo = max(int(x["lectura_retiro"]) - lectura_de_partida(x["predio_id"], x), 0)
        db.ejecutar("UPDATE lectura SET medidor_retirado_id = %s, lectura_retiro = %s, consumo_retirado = %s WHERE id = %s",
                    (x["id"], x["lectura_retiro"], consumo, x["lectura_id"]))


def recalcular_lectura(lectura_id, motivo):
    """La lectura anterior cambió (corrección de la factura del mes pasado): se recalcula el consumo y,
    si ya estaba registrada o aprobada, vuelve a 'registrada' con una alerta para que la oficina la revise."""
    l = db.uno("""SELECT l.*, pe.periodo FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                  WHERE l.id = %s""", (lectura_id,))
    if l["estado"] == "pendiente" or l["lectura_actual"] is None:
        return
    consumo = int(l["lectura_actual"]) - int(l["lectura_anterior"]) + int(l["consumo_retirado"] or 0)
    db.ejecutar("""UPDATE lectura SET consumo = %s, alerta = %s, estado = 'registrada', consumo_facturado = NULL,
                       metodo = NULL, consumo_promedio_descontado = 0 WHERE id = %s""",
                (consumo, motivo[:200], lectura_id))
    _quitar_revision(l)


def sincronizar_predios_nuevos(periodo_id):
    """Agrega al periodo abierto los predios creados después de abrirlo."""
    pe = db.uno("SELECT * FROM periodo WHERE id = %s", (periodo_id,))
    if not pe or pe["estado"] != "abierto":
        return 0
    faltan = db.todos(
        """SELECT p.id AS predio_id, m.id, m.lectura_inicial
           FROM predio p JOIN ruta r ON r.id = p.ruta_id
           JOIN medidor m ON m.predio_id = p.id AND m.fecha_retiro IS NULL
           LEFT JOIN lectura l ON l.predio_id = p.id AND l.periodo_id = %s
           WHERE r.ciclo_id = %s AND p.estado <> 'retirado' AND l.id IS NULL
             AND """ + SQL_INICIO_SERVICIO + " <= " + SQL_CORTE,
        (periodo_id, pe["ciclo_id"], pe["fecha_lectura"], pe["periodo"]))
    # Si un predio quedó metido en este mes aunque su servicio empieza después del corte (pasaba antes
    # de esta corrección) y todavía no tiene lectura, se saca: entra al mes siguiente.
    db.ejecutar(
        """DELETE l FROM lectura l JOIN predio p ON p.id = l.predio_id
           WHERE l.periodo_id = %s AND l.estado = 'pendiente' AND l.lectura_actual IS NULL
             AND """ + SQL_INICIO_SERVICIO + " > " + SQL_CORTE,
        (periodo_id, pe["fecha_lectura"], pe["periodo"]))
    for pr in faltan:
        db.ejecutar("INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior) VALUES (%s,%s,%s,%s)",
                    (periodo_id, pr["predio_id"], pr["id"], lectura_de_partida(pr["predio_id"], pr)))
    db.con().commit()
    return len(faltan)


def registrar_lectura(lectura_id, lectura_actual, novedad="ninguna", observacion=None, origen="oficina",
                      foto=None, latitud=None, longitud=None, tomada_en=None, lector_id=None, motivo_correccion=None,
                      permitir_otros=False):
    """Guarda lo que tomó el lector y calcula la alerta. No la aprueba todavía.

    Una lectura nunca se duplica: si ya estaba registrada, desde el celular solo se puede CORREGIR
    (con motivo y por el mismo lector); en la oficina la corrección queda en la auditoría."""
    l = db.uno("""SELECT l.*, pe.estado AS estado_periodo, pe.periodo
                  FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id WHERE l.id = %s""", (lectura_id,))
    if not l:
        raise ErrorNegocio("La lectura no existe.")
    if (origen == "app" and (l["estado"] == "aprobada" or l["estado_periodo"] != "abierto") and l["estado"] != "pendiente"
            and l["lectura_actual"] == (int(lectura_actual) if lectura_actual is not None else None)
            and l["novedad"] == (novedad or "ninguna") and (l["observacion"] or None) == (observacion or None)
            and (l["foto"] or not foto)):
        return l["consumo"], l["alerta"]  # la entregó la nube y ya se aprobó: el celular solo está confirmando
    if l["estado_periodo"] != "abierto":
        raise ErrorNegocio("El periodo ya fue liquidado; la lectura no se puede cambiar.")
    if l["estado"] == "aprobada":
        raise ErrorNegocio("La lectura ya fue aprobada en la oficina.")
    if lectura_actual is not None and int(lectura_actual) < 0:
        raise ErrorNegocio("La lectura no puede ser negativa.")
    if lectura_actual is None and (novedad or "ninguna") == "ninguna":
        raise ErrorNegocio("Si no hay lectura, indique la novedad (predio cerrado, sin acceso, etc.).")
    if lectura_actual is not None and int(lectura_actual) < l["lectura_anterior"]:
        raise ErrorNegocio(
            f"La lectura {int(lectura_actual)} es menor que la lectura anterior ({l['lectura_anterior']} m³). "
            "Revise el número del medidor. Si el medidor se cambió, regístrelo primero en la ficha del predio.")
    correccion = None
    nuevo_valor = int(lectura_actual) if lectura_actual is not None else None
    cambia = l["estado"] == "registrada" and (l["lectura_actual"] != nuevo_valor or l["novedad"] != (novedad or "ninguna"))
    if l["estado"] == "registrada" and origen == "app" and not cambia:
        # Mismos m³ y novedad: o es un reenvío idéntico (no se toca nada) o solo cambia la nota o la foto
        nota = (observacion or None)
        if nota == (l["observacion"] or None) and not foto:
            return l["consumo"], l["alerta"]  # el celular la reenvió: ya estaba guardada, no se duplica
        quien_registro = l["lector_id"]
        if quien_registro and lector_id and quien_registro != lector_id and not permitir_otros:
            raise ErrorNegocio("Esta lectura la registró otro lector. Solo esa persona o la oficina pueden cambiar "
                               "la nota o la foto.")
        db.ejecutar("UPDATE lectura SET observacion = %s, foto = COALESCE(%s, foto) WHERE id = %s",
                    (nota, foto, lectura_id))
        if foto and l["foto"] and l["foto"] != foto:
            borrar_foto(l["foto"])  # la foto anterior se reemplaza: no quedan archivos sueltos
        auditar("actualizar_nota_foto", f"Lectura {lectura_id} (predio {l['predio_id']})"
                                        + (": nueva foto" if foto else "") + (": nota cambiada" if nota != l["observacion"] else ""))
        return l["consumo"], l["alerta"]
    if l["estado"] == "registrada" and origen == "app":
        quien = db.valor("SELECT nombre FROM usuario WHERE id = %s", (l["lector_id"],)) or "otro usuario"
        registrada = l["lectura_actual"] if l["lectura_actual"] is not None else "sin lectura"
        if not motivo_correccion or len(motivo_correccion.strip()) < 4:
            raise ErrorNegocio(
                f"Esta lectura ya fue registrada ({registrada}) por {quien}. No se puede registrar dos veces: "
                "use el botón Editar y escriba el motivo de la corrección.")
        if l["lector_id"] and lector_id and l["lector_id"] != lector_id and not permitir_otros:
            raise ErrorNegocio(f"Esta lectura la registró {quien}. Solo esa persona o la oficina pueden corregirla.")
        correccion = motivo_correccion.strip()[:200]
    elif cambia:
        correccion = (motivo_correccion or "Corregida en la oficina").strip()[:200]
    if correccion:
        auditar("corregir_lectura", f"Lectura {lectura_id} (predio {l['predio_id']}): "
                                    f"{l['lectura_actual']} -> {lectura_actual}. Motivo: {correccion}")

    promedio = promedio_predio(l["predio_id"], l["periodo"])
    consumo, alerta = evaluar_lectura(l["lectura_anterior"], lectura_actual, novedad, promedio,
                                      param_dec("factor_consumo_alto", "2"),
                                      param_int("consumo_minimo_alerta", 10))
    if consumo is not None and l.get("consumo_retirado"):
        consumo += int(l["consumo_retirado"])  # lo que marcó el medidor retirado este mes
    db.ejecutar(
        """UPDATE lectura SET lectura_actual = %s, consumo = %s, novedad = %s, observacion = %s,
               foto = COALESCE(%s, foto), latitud = %s, longitud = %s, tomada_en = %s,
               lector_id = %s, origen = %s, alerta = %s, estado = 'registrada'
           WHERE id = %s""",
        (lectura_actual, consumo, novedad or "ninguna", observacion, foto, latitud, longitud,
         tomada_en or datetime.now(), (l["lector_id"] if correccion and origen == "oficina" else None)
         or lector_id or usuario_id(), origen, alerta, lectura_id))
    if foto and l["foto"] and l["foto"] != foto:
        borrar_foto(l["foto"])
    if correccion:
        db.ejecutar("""UPDATE lectura SET correcciones = correcciones + 1, motivo_correccion = %s,
                          valor_original = COALESCE(valor_original, %s) WHERE id = %s""",
                    (correccion, l["lectura_actual"], lectura_id))
    _quitar_revision(l)
    return consumo, alerta


def aprobar_lectura(lectura_id, consumo_ajustado=None):
    """Aprueba la lectura y fija lo que se va a cobrar: medido, promedio o ajustado."""
    l = db.uno("""SELECT l.*, pe.periodo, pe.estado AS estado_periodo FROM lectura l
                  JOIN periodo pe ON pe.id = l.periodo_id WHERE l.id = %s""", (lectura_id,))
    if not l or l["estado_periodo"] != "abierto":
        raise ErrorNegocio("La lectura no existe o el periodo ya está liquidado.")
    if lectura_id in {x["id"] for x in lecturas_fuera_de_tiempo(l["periodo_id"])}:
        raise ErrorNegocio("Este predio empezó el servicio después del corte del mes: no se puede aprobar ni "
                           "facturar aquí. Use «Sacar del mes»; entrará al mes siguiente.")
    if consumo_ajustado is not None:
        if int(consumo_ajustado) < 0:
            raise ErrorNegocio("El consumo ajustado no puede ser negativo.")
        facturado, metodo = int(consumo_ajustado), "ajustado"
    elif l["lectura_actual"] is None:
        facturado, metodo = promedio_predio(l["predio_id"], l["periodo"]), "promedio"
    elif l["consumo"] is not None and l["consumo"] < 0:
        raise ErrorNegocio("La lectura es menor que la anterior: corríjala o ingrese un consumo ajustado.")
    else:
        (facturado, descontado), metodo = consumo_a_cobrar(l), "medido"
    if metodo != "medido":
        descontado = 0
    db.ejecutar("""UPDATE lectura SET consumo_facturado = %s, metodo = %s, estado = 'aprobada',
                   consumo_promedio_descontado = %s, revisada_por = %s WHERE id = %s""",
                (facturado, metodo, descontado, usuario_id(), lectura_id))
    _quitar_revision(l)
    return facturado, metodo


def _quitar_revision(l):
    """Si la lectura cambia, la revisión de su pre-factura y la confirmación del periodo ya no valen."""
    db.ejecutar("DELETE FROM revision_prefactura WHERE periodo_id = %s AND predio_id = %s",
                (l["periodo_id"], l["predio_id"]))
    db.ejecutar("DELETE FROM prefactura_confirmacion WHERE periodo_id = %s", (l["periodo_id"],))


def aprobar_sin_alerta(periodo_id):
    """Aprueba de una vez todas las lecturas registradas que no tienen alerta."""
    fuera = {x["id"] for x in lecturas_fuera_de_tiempo(periodo_id)}
    ids = [f["id"] for f in db.todos(
        "SELECT id FROM lectura WHERE periodo_id = %s AND estado = 'registrada' AND alerta IS NULL", (periodo_id,))
        if f["id"] not in fuera]
    with db.transaccion():
        for i in ids:
            aprobar_lectura(i)
        if ids:
            auditar("aprobar_lecturas", f"{len(ids)} lecturas sin alerta del periodo {periodo_id}")
    return len(ids)


def resumen_periodo(periodo_id):
    return db.uno(
        """SELECT COUNT(*) AS total,
                  SUM(estado = 'pendiente') AS pendientes,
                  SUM(estado = 'registrada') AS registradas,
                  SUM(estado = 'aprobada') AS aprobadas,
                  SUM(estado = 'registrada' AND alerta IS NOT NULL) AS con_alerta
           FROM lectura WHERE periodo_id = %s""", (periodo_id,))


def fecha_hoy():
    return date.today()

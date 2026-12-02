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


def lectura_de_partida(predio_id, medidor):
    """La lectura anterior: la última lectura real de ESTE medidor, o su lectura inicial
    si es nuevo (así un cambio de medidor nunca resta números de aparatos distintos)."""
    ultima = db.valor(
        """SELECT l.lectura_actual FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
           WHERE l.medidor_id = %s AND l.lectura_actual IS NOT NULL AND l.estado = 'aprobada'
           ORDER BY pe.periodo DESC LIMIT 1""", (medidor["id"],))
    return int(ultima) if ultima is not None else int(medidor["lectura_inicial"])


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
               WHERE r.ciclo_id = %s AND p.estado <> 'retirado'""", (ciclo_id,))
        filas = [(periodo_id, pr["predio_id"], pr["id"], lectura_de_partida(pr["predio_id"], pr))
                 for pr in predios]
        if filas:
            db.ejecutar_varios(
                """INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior)
                   VALUES (%s, %s, %s, %s)""", filas)
        auditar("abrir_periodo", f"Periodo {periodo} ciclo {ciclo_id}: {len(filas)} lecturas")
    return periodo_id, len(filas)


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
           WHERE r.ciclo_id = %s AND p.estado <> 'retirado' AND l.id IS NULL""",
        (periodo_id, pe["ciclo_id"]))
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
    if l["estado"] == "registrada" and origen == "app":
        if not cambia:
            return l["consumo"], l["alerta"]  # el celular la reenvió: ya estaba guardada, no se duplica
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
    db.ejecutar(
        """UPDATE lectura SET lectura_actual = %s, consumo = %s, novedad = %s, observacion = %s,
               foto = COALESCE(%s, foto), latitud = %s, longitud = %s, tomada_en = %s,
               lector_id = %s, origen = %s, alerta = %s, estado = 'registrada'
           WHERE id = %s""",
        (lectura_actual, consumo, novedad or "ninguna", observacion, foto, latitud, longitud,
         tomada_en or datetime.now(), (l["lector_id"] if correccion and origen == "oficina" else None)
         or lector_id or usuario_id(), origen, alerta, lectura_id))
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
    if consumo_ajustado is not None:
        if int(consumo_ajustado) < 0:
            raise ErrorNegocio("El consumo ajustado no puede ser negativo.")
        facturado, metodo = int(consumo_ajustado), "ajustado"
    elif l["lectura_actual"] is None:
        facturado, metodo = promedio_predio(l["predio_id"], l["periodo"]), "promedio"
    elif l["consumo"] is not None and l["consumo"] < 0:
        raise ErrorNegocio("La lectura es menor que la anterior: corríjala o ingrese un consumo ajustado.")
    else:
        facturado, metodo = int(l["consumo"]), "medido"
    db.ejecutar("""UPDATE lectura SET consumo_facturado = %s, metodo = %s, estado = 'aprobada',
                   revisada_por = %s WHERE id = %s""", (facturado, metodo, usuario_id(), lectura_id))
    _quitar_revision(l)
    return facturado, metodo


def _quitar_revision(l):
    """Si la lectura cambia, la revisión de su pre-factura y la confirmación del periodo ya no valen."""
    db.ejecutar("DELETE FROM revision_prefactura WHERE periodo_id = %s AND predio_id = %s",
                (l["periodo_id"], l["predio_id"]))
    db.ejecutar("DELETE FROM prefactura_confirmacion WHERE periodo_id = %s", (l["periodo_id"],))


def aprobar_sin_alerta(periodo_id):
    """Aprueba de una vez todas las lecturas registradas que no tienen alerta."""
    ids = [f["id"] for f in db.todos(
        "SELECT id FROM lectura WHERE periodo_id = %s AND estado = 'registrada' AND alerta IS NULL", (periodo_id,))]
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

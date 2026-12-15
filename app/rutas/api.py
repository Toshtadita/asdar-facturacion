"""API para la app de lecturas del celular.

El celular inicia sesión y recibe un "token" firmado (no se guarda la contraseña en el teléfono).
Con ese token descarga la ruta y luego envía las lecturas tomadas, aunque hayan pasado horas sin señal.
"""
import base64
import binascii
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from .. import db
from ..servicios import ErrorNegocio
from ..seguridad import iguales
from ..servicios.general import auditar
from ..servicios.lecturas import borrar_foto, periodo_abierto, promedio_predio, registrar_lectura

bp = Blueprint("api", __name__, url_prefix="/api")
DURACION_TOKEN = 30 * 24 * 3600  # 30 días


def _firmador():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="api-lecturas")


def _huella(clave_hash):
    """Parte del hash de la contraseña dentro del token: si la contraseña cambia,
    todos los tokens viejos dejan de servir (ej. celular perdido)."""
    return clave_hash[-16:]


def _usuario_del_token():
    cabecera = request.headers.get("Authorization", "")
    if not cabecera.startswith("Bearer "):
        return None
    try:
        datos = _firmador().loads(cabecera[7:], max_age=DURACION_TOKEN)
        uid, huella = datos["u"], datos["h"]
    except (BadSignature, SignatureExpired, KeyError, TypeError):
        return None
    u = db.uno("SELECT id, nombre, usuario, rol, clave_hash FROM usuario WHERE id = %s AND activo = 1", (uid,))
    if not u or not iguales(_huella(u["clave_hash"]), huella):
        return None
    u.pop("clave_hash")
    return u


@bp.before_request
def autenticar():
    if request.endpoint == "api.login":
        return None
    g.usuario_api = _usuario_del_token()
    if not g.usuario_api:
        return jsonify(error="Sesión vencida. Vuelva a iniciar sesión."), 401
    g.usuario_api_id = g.usuario_api["id"]
    return None


@bp.post("/login")
def login():
    from .auth import verificar_credenciales
    datos = request.get_json(silent=True) or {}
    u, error = verificar_credenciales(datos.get("usuario"), datos.get("clave"), origen="app")
    if not u:
        return jsonify(error=error), 401
    g.usuario_api_id = u["id"]
    auditar("entrar_app", u["usuario"])
    db.con().commit()
    return jsonify(token=_firmador().dumps({"u": u["id"], "h": _huella(u["clave_hash"])}),
                   nombre=u["nombre"], rol=u["rol"])


@bp.get("/ruta")
def ruta():
    """Lecturas del periodo abierto en las rutas asignadas al lector (el admin ve todas)."""
    pe = periodo_abierto()
    if not pe:
        return jsonify(periodo=None, lecturas=[], mensaje="No hay periodo abierto. Pida a la oficina que lo abra.")
    sql = """SELECT l.id, l.lectura_anterior, l.lectura_actual, l.novedad, l.observacion, l.estado,
                    l.lector_id, l.correcciones,
                    p.codigo, p.direccion, p.orden_ruta, s.nombre, r.id AS ruta_id, r.nombre AS ruta,
                    m.numero_serie, p.id AS predio_id
             FROM lectura l
             JOIN predio p ON p.id = l.predio_id
             JOIN suscriptor s ON s.id = p.suscriptor_id
             JOIN ruta r ON r.id = p.ruta_id
             JOIN medidor m ON m.id = l.medidor_id
             WHERE l.periodo_id = %s"""
    params = [pe["id"]]
    if g.usuario_api["rol"] == "lector":
        sql += " AND p.ruta_id IN (SELECT ruta_id FROM ruta_lector WHERE usuario_id = %s)"
        params.append(g.usuario_api["id"])
    filas = db.todos(sql + " ORDER BY r.id, p.orden_ruta", params)
    for f in filas:
        f["promedio"] = promedio_predio(f.pop("predio_id"), pe["periodo"])
    ajustes = {f["clave"]: f["valor"] for f in db.todos(
        "SELECT clave, valor FROM parametro WHERE clave IN ('factor_consumo_alto', 'consumo_minimo_alerta')")}
    return jsonify(periodo={"id": pe["id"], "periodo": pe["periodo"]}, lecturas=filas, ajustes=ajustes,
                   usuario={"id": g.usuario_api["id"], "rol": g.usuario_api["rol"]},
                   descargado=datetime.now().isoformat(timespec="seconds"))


BOGOTA = timezone(timedelta(hours=-5))  # Colombia no tiene horario de verano


def hora_bogota(texto):
    """El celular manda la hora en UTC (…Z). Se guarda en hora de Colombia, que es la que se ve en la oficina."""
    if not texto:
        return None
    t = datetime.fromisoformat(str(texto).strip().replace("Z", "+00:00"))
    if t.tzinfo is not None:
        t = t.astimezone(BOGOTA).replace(tzinfo=None)
    return t.replace(microsecond=0)


def _guardar_foto(dato):
    if not dato:
        return None
    if "," in dato:
        dato = dato.split(",", 1)[1]
    try:
        contenido = base64.b64decode(dato, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not contenido.startswith(b"\xff\xd8") or len(contenido) > 5 * 1024 * 1024:
        return None  # solo JPEG de hasta 5 MB
    nombre = f"{datetime.now():%Y%m}_{uuid.uuid4().hex}.jpg"
    (current_app.config["CARPETA_DATOS"] / "fotos" / nombre).write_bytes(contenido)
    return nombre


@bp.post("/lecturas")
def recibir_lecturas():
    """Recibe un lote de lecturas. Cada una se procesa por separado: si una falla, las demás se guardan."""
    datos = request.get_json(silent=True) or {}
    resultados = []
    for item in datos.get("lecturas", [])[:500]:
        lid = item.get("id")
        foto = None
        try:
            if g.usuario_api["rol"] == "lector" and not db.uno(
                    """SELECT 1 FROM lectura l JOIN predio p ON p.id = l.predio_id
                       JOIN ruta_lector rl ON rl.ruta_id = p.ruta_id AND rl.usuario_id = %s
                       WHERE l.id = %s""", (g.usuario_api["id"], lid)):
                raise ErrorNegocio("Esta lectura no pertenece a sus rutas.")
            actual = item.get("lectura_actual")
            actual = int(actual) if actual not in (None, "") else None
            tomada = hora_bogota(item.get("tomada_en"))
            foto = _guardar_foto(item.get("foto"))
            consumo, alerta = registrar_lectura(
                lid, actual, item.get("novedad") or "ninguna", (item.get("observacion") or "")[:300] or None,
                origen="app", foto=foto, latitud=item.get("latitud"), longitud=item.get("longitud"),
                tomada_en=tomada, lector_id=g.usuario_api["id"],
                motivo_correccion=(item.get("motivo_correccion") or "")[:200] or None,
                permitir_otros=g.usuario_api["rol"] in ("admin", "facturacion"))
            db.con().commit()
            if foto and not db.valor("SELECT COUNT(*) FROM lectura WHERE foto = %s", (foto,)):
                borrar_foto(foto)  # no se usó (reenvío idéntico): no se deja el archivo suelto
            resultados.append({"id": lid, "ok": True, "consumo": consumo, "alerta": alerta})
        except (ErrorNegocio, ValueError, TypeError) as e:
            db.con().rollback()
            if foto:
                borrar_foto(foto)
            resultados.append({"id": lid, "ok": False, "error": str(e)})
    if resultados:
        auditar("sincronizar_app", f"{sum(r['ok'] for r in resultados)}/{len(resultados)} lecturas")
        db.con().commit()
    return jsonify(resultados=resultados)

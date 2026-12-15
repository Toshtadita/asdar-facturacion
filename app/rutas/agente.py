"""Factura para el agente de WhatsApp (Worker de la web de ASDAR).

El Worker envía código de predio + documento que el suscriptor escribió en el chat, y su número de WhatsApp.
Solo responde si trae la clave AGENTE_TOKEN del .env; sin esa clave configurada, la ruta no existe (404).
"""
from flask import Blueprint, Response, abort, current_app, jsonify, request

from .. import db
from ..pdf.factura import pdf_facturas
from ..seguridad import PORTAL_POR_CODIGO, iguales, intento_bloqueado, limitador
from ..servicios.facturacion import factura_completa
from ..servicios.general import parametros
from ..servicios.pagos import deuda_predio

bp = Blueprint("agente", __name__, url_prefix="/api/agente")
POR_TELEFONO = (5, 60 * 60)  # 5 datos equivocados desde un mismo WhatsApp -> 1 hora


@bp.before_request
def autenticar():
    clave = current_app.config.get("AGENTE_TOKEN")
    if not clave:
        abort(404)
    if not iguales(request.headers.get("Authorization", "")[7:], clave):
        return jsonify(error="No autorizado"), 401
    return None


@bp.post("/factura")
def factura():
    datos = request.get_json(silent=True) or {}
    codigo = str(datos.get("codigo", "")).strip()[:10]
    documento = str(datos.get("documento", "")).strip()[:20]
    telefono = str(datos.get("telefono", "")).strip()[:20]
    # Todas las peticiones llegan desde la misma IP (Cloudflare): el freno va por WhatsApp y por predio
    if intento_bloqueado((f"wa:{telefono}", POR_TELEFONO), (f"pcod:{codigo}", PORTAL_POR_CODIGO)):
        return jsonify(error="bloqueado"), 429
    p = db.uno("""SELECT p.id FROM predio p JOIN suscriptor s ON s.id = p.suscriptor_id
                  WHERE p.codigo = %s AND s.numero_documento = %s""", (codigo, documento))
    if not p:
        limitador.fallo(f"wa:{telefono}")
        limitador.fallo(f"pcod:{codigo}")
        return jsonify(error="no_coincide"), 404
    fid = db.valor("""SELECT f.id FROM factura f JOIN periodo pe ON pe.id = f.periodo_id
                      WHERE f.predio_id = %s AND f.estado = 'emitida' ORDER BY pe.periodo DESC LIMIT 1""", (p["id"],))
    if not fid:
        return jsonify(error="sin_factura"), 404
    f = factura_completa(fid)
    return Response(pdf_facturas([f], parametros()), mimetype="application/pdf", headers={
        "X-Factura-Numero": str(f["numero"]),
        "X-Factura-Periodo": str(f["periodo"]),
        "X-Factura-Total": str(f["total_a_pagar"]),
        "X-Factura-Vence": str(f["fecha_vencimiento"]),
        "X-Deuda": str(deuda_predio(p["id"])),
    })

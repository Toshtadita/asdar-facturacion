"""Sirve la app de lecturas (PWA) para el celular en /app-lecturas/."""
from flask import Blueprint, current_app, send_from_directory

bp = Blueprint("pwa", __name__, url_prefix="/app-lecturas")


def _carpeta():
    return current_app.static_folder + "/lecturas"


@bp.route("/")
def inicio():
    return send_from_directory(_carpeta(), "index.html", max_age=0)


@bp.route("/sw.js")
def service_worker():
    # El service worker debe servirse desde /app-lecturas/ para controlar esa carpeta
    resp = send_from_directory(_carpeta(), "sw.js", max_age=0)
    resp.headers["Service-Worker-Allowed"] = "/app-lecturas/"
    return resp


@bp.route("/<path:archivo>")
def archivo(archivo):
    return send_from_directory(_carpeta(), archivo, max_age=0)

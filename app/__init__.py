"""ASDAR Facturación - fábrica de la aplicación Flask."""
import secrets
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

from . import db, seguridad
from .core.cartera import texto_acuerdo
from .config import Config, carpeta_datos_para
from .servicios import ErrorNegocio

VERSION = "1.3.0"


def pesos(valor):
    """$ 19.800 (formato colombiano, sin centavos)."""
    if valor is None:
        return "$ 0"
    v = Decimal(valor).quantize(Decimal("1"))
    return "$ " + f"{v:,.0f}".replace(",", ".")


def numero(valor):
    return "" if valor is None else f"{int(valor):,}".replace(",", ".")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(valor):
    if not valor:
        return ""
    if isinstance(valor, str):
        valor = date.fromisoformat(valor[:10])
    return f"{valor.day} de {MESES[valor.month - 1]} de {valor.year}"


def fecha_corta(valor):
    if not valor:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, str):
        return valor
    return valor.strftime("%d/%m/%Y")


def nombre_periodo(periodo):
    if not periodo:
        return ""
    anio, mes = periodo.split("-")
    return f"{MESES[int(mes) - 1].capitalize()} {anio}"


def create_app(config_extra=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_extra:
        app.config.update(config_extra)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("Falta SECRET_KEY en el archivo .env (ver configuracion_ejemplo.txt).")
    if not (config_extra or {}).get("CARPETA_DATOS"):
        app.config["CARPETA_DATOS"] = carpeta_datos_para(app.config["DB_NOMBRE"])
    app.config["CARPETA_DATOS"].mkdir(parents=True, exist_ok=True)
    (app.config["CARPETA_DATOS"] / "fotos").mkdir(exist_ok=True)
    marcar_carpeta_datos(app.config["CARPETA_DATOS"], app.config["DB_NOMBRE"])

    app.teardown_appcontext(db.cerrar)
    app.jinja_env.filters.update(pesos=pesos, numero=numero, fecha_larga=fecha_larga,
                                 fecha=fecha_corta, periodo=nombre_periodo, acuerdo=texto_acuerdo)
    app.jinja_env.globals["csrf_token"] = token_csrf  # visible también dentro de las macros
    app.jinja_env.globals["csp_nonce"] = seguridad.nonce
    app.after_request(seguridad.cabeceras)

    @app.context_processor
    def globales():
        from .servicios.general import parametros
        datos = {"VERSION": VERSION, "hoy": date.today()}
        if session.get("usuario_id"):
            datos["P"] = parametros()
        return datos

    @app.before_request
    def proteger():
        g.usuario = None
        seguridad.restringir_acceso_publico()
        if request.endpoint in (None, "static") or request.blueprint in ("api", "agente", "portal", "pwa"):
            return None
        # Primer arranque: si no hay usuarios, crear el administrador
        if request.endpoint != "auth.configuracion_inicial":
            if not db.valor("SELECT COUNT(*) FROM usuario"):
                return redirect(url_for("auth.configuracion_inicial"))
        if request.method == "POST":
            enviado = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not seguridad.iguales(enviado, session.get("csrf")):
                abort(400, "El formulario expiró. Vuelva a cargar la página e intente de nuevo.")
        if session.get("usuario_id"):
            g.usuario = db.uno("SELECT id, nombre, usuario, rol FROM usuario WHERE id = %s AND activo = 1",
                               (session["usuario_id"],))
            if not g.usuario:
                session.clear()
        abiertas = ("auth.login", "auth.configuracion_inicial", "auth.salir")
        if not g.usuario and request.endpoint not in abiertas:
            return redirect(url_for("auth.login", siguiente=request.path))
        if g.usuario and g.usuario["rol"] == "lector" and request.endpoint not in abiertas:
            return redirect(url_for("pwa.inicio"))
        return None

    @app.errorhandler(ErrorNegocio)
    def error_negocio(e):
        db.con().rollback()
        flash(str(e), "error")
        return redirect(request.referrer or url_for("inicio.tablero"))

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(429)
    def error_http(e):
        return render_template("error.html", error=e), e.code

    @app.errorhandler(500)
    def error_interno(e):
        # Nunca se muestran detalles técnicos al usuario; quedan en la consola
        app.logger.exception("Error interno: %s", e)
        try:
            db.con().rollback()
        except Exception:  # noqa: BLE001
            pass
        return render_template("error.html", error=e), 500

    from .rutas import (agente, api, auth, caja, cartera, configuracion, facturacion, inicio, lecturas, medidores, portal,
                        pwa, reportes, suscriptores, tarifas)
    for bp in (auth.bp, inicio.bp, suscriptores.bp, medidores.bp, tarifas.bp, lecturas.bp, facturacion.bp, caja.bp,
               cartera.bp, reportes.bp, configuracion.bp, api.bp, agente.bp, portal.bp, pwa.bp):
        app.register_blueprint(bp)
    return app


def token_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def marcar_carpeta_datos(carpeta, db_nombre):
    """Anota en la carpeta de archivos a qué base pertenece. Si otra base intenta usarla (por ejemplo la demo
    con la carpeta de la oficina), el programa no arranca: así las fotos, el logo y el QR nunca se mezclan."""
    marca = carpeta / "BASE_DE_DATOS.txt"
    if marca.exists():
        duena = marca.read_text(encoding="utf-8").strip()
        if duena and duena != db_nombre:
            raise RuntimeError(f"La carpeta {carpeta} es de la base «{duena}» y se intentó abrir con «{db_nombre}». "
                               "Revise CARPETA_DATOS en el archivo .env: cada base debe tener su propia carpeta.")
    else:
        marca.write_text(db_nombre + "\n", encoding="utf-8")


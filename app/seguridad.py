"""Medidas de seguridad del sistema.

- Bloqueo temporal por intentos fallidos (contraseñas y portal).
- Cabeceras de seguridad y Política de Seguridad de Contenido (CSP) con "nonce".
- Restricción de qué rutas se pueden usar desde internet (Cloudflare) aunque el túnel se configure mal.
- IP real del cliente cuando llega por Cloudflare Tunnel.
- Reglas de contraseñas.
"""
import hmac
import re
import secrets
import threading
import time

from flask import abort, current_app, g, request

# ---------------------------------------------------------------- Intentos fallidos


class Limitador:
    """Cuenta fallos por clave (usuario, IP, código de predio) en una ventana de tiempo.
    Vive en memoria: el programa corre en un solo proceso (Waitress con hilos)."""

    def __init__(self):
        self._fallos = {}
        self._candado = threading.Lock()

    def _limpiar(self, clave, ventana):
        ahora = time.time()
        lista = [t for t in self._fallos.get(clave, []) if ahora - t < ventana]
        self._fallos[clave] = lista
        return lista

    def bloqueado(self, clave, maximo, ventana):
        with self._candado:
            return len(self._limpiar(clave, ventana)) >= maximo

    def fallo(self, clave):
        with self._candado:
            self._fallos.setdefault(clave, []).append(time.time())

    def limpiar(self, clave):
        with self._candado:
            self._fallos.pop(clave, None)

    def reiniciar(self):
        with self._candado:
            self._fallos.clear()


limitador = Limitador()

# Reglas: (máximo de fallos, ventana en segundos)
LOGIN_POR_USUARIO = (5, 15 * 60)     # 5 claves malas para un usuario -> 15 min bloqueado
LOGIN_POR_IP = (20, 15 * 60)         # 20 intentos fallidos desde una IP -> 15 min
PORTAL_POR_IP = (10, 10 * 60)
PORTAL_POR_CODIGO = (5, 60 * 60)     # 5 documentos equivocados para un predio -> 1 hora


def ip_cliente():
    """IP real. Si la petición viene por Cloudflare Tunnel (conexión local + cabecera de Cloudflare)
    se usa CF-Connecting-IP; en cualquier otro caso, la IP de la conexión."""
    directa = request.remote_addr or ""
    cf = request.headers.get("CF-Connecting-IP")
    if cf and directa in ("127.0.0.1", "::1"):
        return cf
    return directa


def intento_bloqueado(*reglas):
    """reglas: tuplas (clave, (maximo, ventana))."""
    return any(limitador.bloqueado(clave, *regla) for clave, regla in reglas)


# ---------------------------------------------------------------- Contraseñas

COMUNES = {"12345678", "123456789", "1234567890", "contraseña", "password", "asdar123", "acueducto",
           "qwertyui", "abcd1234", "00000000", "11111111", "asdar2026", "colombia"}


def validar_clave(clave, usuario=""):
    clave = clave or ""
    if len(clave) < 10:
        return "La contraseña debe tener al menos 10 caracteres."
    if not re.search(r"[A-Za-zÁÉÍÓÚáéíóúÑñ]", clave) or not re.search(r"\d", clave):
        return "La contraseña debe tener letras y números."
    if clave.lower() in COMUNES or (usuario and usuario.lower() in clave.lower()):
        return "Esa contraseña es muy fácil de adivinar. Use otra."
    return None


def iguales(a, b):
    """Compara secretos en tiempo constante (evita ataques por tiempo de respuesta)."""
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


# ---------------------------------------------------------------- Acceso desde internet

RUTAS_PUBLICAS = ("/api/", "/app-lecturas", "/portal", "/static/", "/favicon.ico")


def es_peticion_publica():
    """True si la petición llega desde internet (por Cloudflare) o a un dominio público."""
    hosts = {h.strip().lower() for h in current_app.config.get("HOSTS_PUBLICOS", "").split(",") if h.strip()}
    host = (request.host or "").split(":")[0].lower()
    return bool(request.headers.get("CF-Connecting-IP")) or host in hosts


def restringir_acceso_publico():
    """Las pantallas de la oficina NUNCA se sirven a internet, aunque el túnel se configure mal."""
    if es_peticion_publica() and not request.path.startswith(RUTAS_PUBLICAS):
        abort(404)


# ---------------------------------------------------------------- Cabeceras


def nonce():
    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


def cabeceras(resp):
    n = g.get("csp_nonce") or nonce()
    if resp.mimetype in ("application/pdf", "text/csv"):
        # El visor de PDF del navegador falla con una CSP estricta; los PDF no ejecutan scripts nuestros
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "no-store"
        return resp
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        f"script-src 'self' 'nonce-{n}'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; font-src 'self'; manifest-src 'self'; worker-src 'self'; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=(), payment=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.is_secure:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    # Datos personales: que el navegador no guarde copias de páginas ni respuestas de la API
    if not request.path.startswith(("/static/", "/app-lecturas")):
        resp.headers["Cache-Control"] = "no-store"
    resp.headers.pop("Server", None)
    return resp

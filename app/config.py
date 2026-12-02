"""Configuración leída del archivo .env (que NUNCA se sube a GitHub)."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
except ImportError:  # python-dotenv es opcional
    pass


class Config:
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USUARIO = os.getenv("DB_USUARIO", "asdar_app")
    DB_CLAVE = os.getenv("DB_CLAVE", "")
    DB_NOMBRE = os.getenv("DB_NOMBRE", "asdar_facturacion")

    SECRET_KEY = os.getenv("SECRET_KEY", "")
    PUERTO = int(os.getenv("PUERTO", "8000"))

    # Dominios por los que se entra desde internet (Cloudflare Tunnel). En ellos solo se
    # permiten la app de lecturas, la API y el portal: nunca las pantallas de la oficina.
    HOSTS_PUBLICOS = os.getenv("HOSTS_PUBLICOS", "lecturas.acueducto-asdar.com,app.acueducto-asdar.com")
    ESCUCHAR_EN = os.getenv("ESCUCHAR_EN", "0.0.0.0")  # 127.0.0.1 = solo este PC

    # Sesiones: la cookie no es accesible desde JavaScript, no viaja en peticiones de otros
    # sitios y vence a las 8 horas.
    SESSION_COOKIE_NAME = "asdar_sesion"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIES_SOLO_HTTPS", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 8 * 3600

    # Carpeta para fotos de medidores y respaldos (fuera de Git)
    CARPETA_DATOS = Path(os.getenv("CARPETA_DATOS", str(RAIZ / "datos")))
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024  # 20 MB por petición (fotos)

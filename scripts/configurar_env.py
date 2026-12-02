"""Crea el archivo .env a partir de configuracion_ejemplo.txt con una SECRET_KEY aleatoria (lo usa instalar.bat)."""
import secrets
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
env = RAIZ / ".env"
if env.exists():
    print(".env ya existe: no se modifica.")
else:
    texto = (RAIZ / "configuracion_ejemplo.txt").read_text(encoding="utf-8")
    texto = texto.replace("SECRET_KEY=\n", f"SECRET_KEY={secrets.token_hex(32)}\n")
    env.write_text(texto, encoding="utf-8")
    print("Se creó .env. Escriba la clave de la base de datos en DB_CLAVE.")

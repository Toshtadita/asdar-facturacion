"""Arranca ASDAR Facturación como programa de escritorio.

    python iniciar.py              -> abre el programa en su propia ventana
    python iniciar.py --servidor   -> solo el servidor (para el PC de la oficina como servicio)

1. Revisa la conexión con la base de datos.
2. Aplica las migraciones pendientes (base_de_datos/NN_*.sql).
3. Inicia el servidor (Waitress) para esta PC, otros PCs de la red y los celulares.
4. Abre una ventana propia: pywebview si está instalado; si no, Microsoft Edge en "modo aplicación".
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))


def ip_local():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def revisar_base():
    from app.config import Config
    from app.db import conectar
    try:
        conectar(vars(Config)).close()
    except Exception as e:  # noqa: BLE001
        print("\n[ERROR] No se pudo conectar a la base de datos.")
        print(f"        {e}")
        print("        Revise que MySQL/MariaDB esté encendido y los datos del archivo .env.\n")
        input("Presione Enter para salir...")
        sys.exit(1)
    from scripts.migrar import migrar
    migrar(mostrar=lambda m: print("   ", m))


def servidor(puerto):
    from waitress import serve

    from app import create_app
    from app.config import Config
    # Cloudflare Tunnel llega desde este mismo PC (127.0.0.1): solo a él se le cree la cabecera
    # X-Forwarded-Proto, para saber que el usuario entró por HTTPS.
    serve(create_app(), host=Config.ESCUCHAR_EN, port=puerto, threads=8, _quiet=True,
          trusted_proxy="127.0.0.1", trusted_proxy_headers={"x-forwarded-proto"},
          clear_untrusted_proxy_headers=True)


def esperar_servidor(puerto, segundos=20):
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            with socket.create_connection(("127.0.0.1", puerto), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.3)
    return False


def abrir_ventana(url):
    """Ventana propia. Devuelve True si la ventana bloquea hasta cerrarse (pywebview)."""
    try:
        import webview  # pip install pywebview (opcional)
        webview.create_window("ASDAR Facturación", url, width=1360, height=860, min_size=(1000, 640))
        webview.start()
        return True
    except ImportError:
        pass
    for edge in (os.environ.get("ProgramFiles(x86)", "") + r"\Microsoft\Edge\Application\msedge.exe",
                 os.environ.get("ProgramFiles", "") + r"\Microsoft\Edge\Application\msedge.exe",
                 shutil.which("msedge") or "", shutil.which("chrome") or "", shutil.which("google-chrome") or ""):
        if edge and Path(edge).exists():
            subprocess.Popen([edge, f"--app={url}", "--window-size=1360,860"])
            return False
    webbrowser.open(url)
    return False


def main():
    from app.config import Config
    if not (RAIZ / ".env").exists():
        print("[ERROR] Falta el archivo .env. Ejecute primero instalar.bat (o copie configuracion_ejemplo.txt como .env).")
        input("Presione Enter para salir...")
        sys.exit(1)
    puerto = Config.PUERTO
    print("=" * 60)
    print("  ASDAR Facturación")
    print("=" * 60)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prueba:
            prueba.bind((Config.ESCUCHAR_EN, puerto))
    except OSError:
        print(f"[AVISO] El puerto {puerto} ya está en uso: el programa probablemente ya está abierto.")
        abrir_ventana(f"http://127.0.0.1:{puerto}")
        return
    print("Revisando la base de datos...")
    revisar_base()

    hilo = threading.Thread(target=servidor, args=(puerto,), daemon=True)
    hilo.start()
    if not esperar_servidor(puerto):
        print(f"[ERROR] El servidor no arrancó. ¿El puerto {puerto} está ocupado por otro programa?")
        input("Presione Enter para salir...")
        sys.exit(1)

    ip = ip_local()
    print(f"\n  Este PC:            http://127.0.0.1:{puerto}")
    print(f"  Otros PCs de la red: http://{ip}:{puerto}")
    print(f"  App de lecturas:     http://{ip}:{puerto}/app-lecturas/")
    print(f"  Portal de usuarios:  http://{ip}:{puerto}/portal/")
    print("\n  No cierre esta ventana mientras use el programa.\n")

    if "--servidor" in sys.argv:
        hilo.join()
        return
    if abrir_ventana(f"http://127.0.0.1:{puerto}"):
        return  # se cerró la ventana de pywebview: termina el programa
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

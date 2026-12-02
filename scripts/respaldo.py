"""Copia de seguridad de la base de datos con mysqldump.

    python scripts/respaldo.py                 -> guarda en datos/respaldos/
    python scripts/respaldo.py D:\\USB\\ASDAR   -> guarda en otra carpeta (ej. memoria USB)

Conserva los últimos 30 respaldos. Para programarlo cada noche use el Programador de tareas
de Windows (ver docs/INSTALACION_OFICINA.md).
"""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from app.config import Config  # noqa: E402


def main():
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else Config.CARPETA_DATOS / "respaldos"
    destino.mkdir(parents=True, exist_ok=True)
    dump = shutil.which("mysqldump") or shutil.which("mariadb-dump")
    if not dump:
        sys.exit("No se encontró mysqldump. Agregue la carpeta bin de MySQL/MariaDB al PATH.")
    archivo = destino / f"asdar_{datetime.now():%Y%m%d_%H%M%S}.sql"
    entorno = dict(os.environ, MYSQL_PWD=Config.DB_CLAVE)  # la clave no queda visible en la línea de comandos
    with open(archivo, "wb") as salida:
        r = subprocess.run([dump, "-h", Config.DB_HOST, "-P", str(Config.DB_PORT), "-u", Config.DB_USUARIO,
                            "--single-transaction", "--routines", "--default-character-set=utf8mb4",
                            Config.DB_NOMBRE], stdout=salida, env=entorno)
    if r.returncode != 0:
        archivo.unlink(missing_ok=True)
        sys.exit("El respaldo falló.")
    viejos = sorted(destino.glob("asdar_*.sql"))[:-30]
    for v in viejos:
        v.unlink()
    print(f"Respaldo guardado: {archivo}")


if __name__ == "__main__":
    main()

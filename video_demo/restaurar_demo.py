"""Deja la base asdar_demo exactamente como en un respaldo .sql (borra TODAS sus tablas y lo carga).

    python restaurar_demo.py                                   # respaldos/asdar_demo_listo.sql
    python restaurar_demo.py respaldos/asdar_demo_original.sql

Solo toca asdar_demo, nunca la base real. Lee el usuario y la clave del .env del proyecto.
"""
import os
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
BASE = "asdar_demo"
MYSQL = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe")


def leer_env():
    datos = {}
    for linea in (AQUI.parent / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            k, v = linea.split("=", 1)
            datos[k.strip()] = v.strip().strip("\"'")
    return datos


def mysql(env, *args, entrada=None):
    return subprocess.run([str(MYSQL), "-u", env["DB_USUARIO"], *args], input=entrada, capture_output=True,
                          text=True, encoding="utf-8", check=True,
                          env={**os.environ, "MYSQL_PWD": env["DB_CLAVE"]}).stdout


def restaurar(archivo=AQUI / "respaldos" / "asdar_demo_listo.sql"):
    env = leer_env()
    tablas = mysql(env, "-N", "-e", f"SELECT table_name, table_type FROM information_schema.tables "
                                    f"WHERE table_schema = '{BASE}'").split("\n")
    vistas = [t.split("\t")[0] for t in tablas if t.endswith("VIEW")]
    normales = [t.split("\t")[0] for t in tablas if t.endswith("BASE TABLE")]
    sql = "SET FOREIGN_KEY_CHECKS=0;\n"
    if vistas:
        sql += "DROP VIEW IF EXISTS " + ",".join(f"`{v}`" for v in vistas) + ";\n"
    if normales:
        sql += "DROP TABLE IF EXISTS " + ",".join(f"`{t}`" for t in normales) + ";\n"
    sql += "SET FOREIGN_KEY_CHECKS=1;\n"
    mysql(env, BASE, entrada=sql)
    mysql(env, BASE, entrada=Path(archivo).read_text(encoding="utf-8"))
    print(f"asdar_demo restaurada desde {Path(archivo).name}")


if __name__ == "__main__":
    restaurar(sys.argv[1] if len(sys.argv) > 1 else AQUI / "respaldos" / "asdar_demo_listo.sql")

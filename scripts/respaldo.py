"""Copia de seguridad COMPLETA: la base de datos y los archivos (fotos de medidores, logo y QR de pago).

    python scripts/respaldo.py                  -> guarda en datos/respaldos/
    python scripts/respaldo.py D:\\USB\\ASDAR    -> guarda en otra carpeta (ej. memoria USB)
    python scripts/respaldo.py --restaurar ARCHIVO.zip   -> recupera base y archivos desde un respaldo
    python scripts/respaldo.py --solo-datos [CARPETA]    -> solo los datos, para llevarlos a una base nueva
                                                            (creada con migrar.py) y vacía

Cada respaldo es un solo .zip con:
    base_de_datos.sql      la base completa (mysqldump)
    archivos/...           todo lo de la carpeta de datos (fotos, logo.png, qr_pago.png), menos los respaldos
    RESPALDO.txt           de qué base es, cuándo se hizo y cuántos archivos tiene

Conserva los últimos 30. Para programarlo cada noche use el Programador de tareas de Windows
(ver docs/INSTALACION_OFICINA.md).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from app.config import Config, carpeta_datos_para  # noqa: E402

CARPETA_RESPALDOS = "respaldos"


def _herramienta(*nombres):
    for n in nombres:
        ruta = shutil.which(n)
        if ruta:
            return ruta
    # El instalador de MariaDB no la agrega al PATH: se busca en su carpeta de siempre
    for carpeta in sorted(Path("C:/Program Files").glob("MariaDB*/bin"), reverse=True):
        for n in nombres:
            if (carpeta / f"{n}.exe").exists():
                return str(carpeta / f"{n}.exe")
    sys.exit(f"No se encontró {nombres[0]}. Agregue la carpeta bin de MySQL/MariaDB al PATH.")


def _conexion():
    return (["-h", Config.DB_HOST, "-P", str(Config.DB_PORT), "-u", Config.DB_USUARIO],
            dict(os.environ, MYSQL_PWD=Config.DB_CLAVE))  # la clave no queda visible en la línea de comandos


def archivos_a_respaldar(carpeta):
    """Todo lo de la carpeta de datos menos los respaldos mismos."""
    for ruta in sorted(carpeta.rglob("*")):
        if ruta.is_file() and CARPETA_RESPALDOS not in ruta.relative_to(carpeta).parts:
            yield ruta


SOLO_DATOS = "Tipo: solo datos"


def _consulta(sql):
    import pymysql
    con = pymysql.connect(host=Config.DB_HOST, port=int(Config.DB_PORT), user=Config.DB_USUARIO,
                          password=Config.DB_CLAVE, database=Config.DB_NOMBRE)
    try:
        with con.cursor() as c:
            c.execute(sql)
            return c.fetchall()
    finally:
        con.close()


def _tablas():
    return [f[0] for f in _consulta("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")]


def _hay_predios():
    return _consulta("SELECT COUNT(*) FROM predio")[0][0] > 0


def respaldar(destino=None, solo_datos=False):
    """solo_datos: sin estructura, para cargar en una base nueva que ya creó migrar.py
    (así se pasa de MySQL 8 a MariaDB, que no entiende algunas definiciones de MySQL 8)."""
    carpeta = carpeta_datos_para(Config.DB_NOMBRE)
    destino = Path(destino) if destino else carpeta / CARPETA_RESPALDOS
    destino.mkdir(parents=True, exist_ok=True)
    args, entorno = _conexion()
    dump = _herramienta("mysqldump", "mariadb-dump")
    extra = ["--no-create-info", "--skip-triggers", "--complete-insert",
             f"--ignore-table={Config.DB_NOMBRE}.schema_migracion"] if solo_datos else ["--routines", "--triggers"]
    prefijo = "datos" if solo_datos else "asdar"
    zip_final = destino / f"{prefijo}_{datetime.now():%Y%m%d_%H%M%S}.zip"
    n = 2
    while zip_final.exists():  # dos respaldos en el mismo segundo nunca se pisan
        zip_final = destino / f"{prefijo}_{datetime.now():%Y%m%d_%H%M%S}_{n}.zip"
        n += 1
    with tempfile.TemporaryDirectory() as tmp:
        sql = Path(tmp) / "base_de_datos.sql"
        with open(sql, "wb") as salida:
            if solo_datos:
                # La base nueva ya trae los catálogos que siembran las migraciones: se vacía antes de cargar
                salida.write(b"SET FOREIGN_KEY_CHECKS=0;\n" + b"".join(
                    f"DELETE FROM `{t}`;\n".encode() for t in _tablas() if t != "schema_migracion"))
                salida.flush()
            r = subprocess.run([dump, *args, "--single-transaction", "--no-tablespaces", *extra,
                                "--default-character-set=utf8mb4", Config.DB_NOMBRE], stdout=salida, env=entorno)
        if r.returncode != 0:
            sys.exit("El respaldo de la base de datos falló: no se guardó nada.")
        archivos = list(archivos_a_respaldar(carpeta)) if carpeta.exists() else []
        parcial = zip_final.with_suffix(".parcial")
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(sql, "base_de_datos.sql")
            for a in archivos:
                z.write(a, "archivos/" + a.relative_to(carpeta).as_posix())
            z.writestr("RESPALDO.txt", f"Base: {Config.DB_NOMBRE}\nFecha: {datetime.now():%Y-%m-%d %H:%M:%S}\n"
                                       f"Archivos: {len(archivos)}\nCarpeta de origen: {carpeta}\n"
                                       + (f"{SOLO_DATOS}\n" if solo_datos else ""))
        parcial.replace(zip_final)  # solo queda el .zip si se escribió completo
    for viejo in sorted(destino.glob("asdar_*.zip"))[:-30]:
        viejo.unlink()
    print(f"Respaldo guardado: {zip_final} (base de datos + {len(archivos)} archivos)")
    return zip_final


def restaurar(archivo_zip):
    """Recupera la base y los archivos. Antes guarda un respaldo de lo actual, por si acaso."""
    import io
    contenido = Path(archivo_zip).read_bytes()  # se lee completo antes de hacer el respaldo de seguridad
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        nombres = z.namelist()
        if "base_de_datos.sql" not in nombres:
            sys.exit("Ese archivo no es un respaldo de ASDAR (no trae base_de_datos.sql).")
        if "RESPALDO.txt" in nombres and SOLO_DATOS in z.read("RESPALDO.txt").decode("utf-8") and _hay_predios():
            sys.exit("Ese archivo es de 'solo datos' y vacía la base antes de cargar: solo se usa en una base nueva, "
                     "y esta ya tiene predios. Para recuperar un respaldo normal use un archivo asdar_*.zip.")
        print("Primero se guarda un respaldo de lo que hay ahora...")
        respaldar()
        carpeta = carpeta_datos_para(Config.DB_NOMBRE)
        args, entorno = _conexion()
        cliente = _herramienta("mysql", "mariadb")
        r = subprocess.run([cliente, *args, "--default-character-set=utf8mb4", Config.DB_NOMBRE],
                           input=z.read("base_de_datos.sql"), env=entorno)
        if r.returncode != 0:
            sys.exit("No se pudo restaurar la base de datos. Los archivos no se tocaron.")
        n = 0
        for nombre in nombres:
            if not nombre.startswith("archivos/") or nombre.endswith("/"):
                continue
            relativo = Path(nombre[len("archivos/"):])
            if relativo.is_absolute() or ".." in relativo.parts:
                continue  # nunca se escribe fuera de la carpeta de datos
            destino = carpeta / relativo
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(z.read(nombre))
            n += 1
    print(f"Restaurado: base {Config.DB_NOMBRE} y {n} archivos en {carpeta}")
    predios, facturas, deuda = _consulta("""SELECT (SELECT COUNT(*) FROM predio), (SELECT COUNT(*) FROM factura),
                                                   (SELECT COALESCE(SUM(saldo), 0) FROM v_factura_saldo)""")[0]
    print(f"Quedaron {predios} predios, {facturas} facturas y una deuda total de ${f'{deuda:,.0f}'.replace(',', '.')}")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--restaurar":
        restaurar(sys.argv[2])
    elif len(sys.argv) > 1 and sys.argv[1] == "--solo-datos":
        respaldar(sys.argv[2] if len(sys.argv) > 2 else None, solo_datos=True)
    else:
        respaldar(sys.argv[1] if len(sys.argv) > 1 else None)

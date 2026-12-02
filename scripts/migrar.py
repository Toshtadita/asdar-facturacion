"""Aplica en orden los archivos base_de_datos/NN_*.sql que falten.

Lleva el registro en la tabla schema_migracion, así cada archivo se ejecuta
UNA sola vez (lo que aprendiste: un archivo ejecutado no se vuelve a tocar).

Uso:
    python scripts/migrar.py            -> aplica lo pendiente
    python scripts/migrar.py --estado   -> muestra qué está aplicado
"""
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import Config  # noqa: E402
from app.db import conectar  # noqa: E402

CARPETA = RAIZ / "base_de_datos"


def dividir_sentencias(texto):
    """Separa un archivo .sql en sentencias por ';', respetando comillas y comentarios."""
    sentencias, actual = [], []
    en_comilla = None
    i = 0
    while i < len(texto):
        c = texto[i]
        if en_comilla:
            actual.append(c)
            if c == en_comilla:
                en_comilla = None
        elif c in ("'", '"', "`"):
            en_comilla = c
            actual.append(c)
        elif texto.startswith("--", i):
            fin = texto.find("\n", i)
            i = len(texto) if fin == -1 else fin
            continue
        elif c == ";":
            s = "".join(actual).strip()
            if s:
                sentencias.append(s)
            actual = []
        else:
            actual.append(c)
        i += 1
    s = "".join(actual).strip()
    if s:
        sentencias.append(s)
    return sentencias


def existe_tabla(cur, tabla):
    cur.execute("SELECT COUNT(*) AS n FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name = %s", (tabla,))
    return cur.fetchone()["n"] > 0


def ya_aplicado_a_mano(cur, archivo):
    """Detecta los archivos 01-04 que se ejecutaron a mano con 'source' antes de existir este script."""
    if archivo.startswith("01_"):
        return existe_tabla(cur, "tarifa")
    if archivo.startswith("02_"):
        if not existe_tabla(cur, "tarifa"):
            return False
        cur.execute("SELECT COUNT(*) AS n FROM tarifa")
        return cur.fetchone()["n"] > 0
    if archivo.startswith("03_"):
        return existe_tabla(cur, "medidor")
    if archivo.startswith("04_"):
        if not existe_tabla(cur, "ruta"):
            return False
        cur.execute("SELECT COUNT(*) AS n FROM ruta WHERE nombre = 'Villada'")
        return cur.fetchone()["n"] > 0
    return False


def migrar(config=None, mostrar=print):
    db = conectar(config or vars(Config))
    try:
        with db.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS schema_migracion (
                               archivo    VARCHAR(100) PRIMARY KEY,
                               aplicado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                           ) ENGINE = InnoDB""")
            cur.execute("SELECT archivo FROM schema_migracion")
            aplicados = {f["archivo"] for f in cur.fetchall()}
        db.commit()

        archivos = sorted(p for p in CARPETA.glob("*.sql") if re.match(r"^\d{2}_", p.name))
        nuevos = 0
        for ruta in archivos:
            if ruta.name in aplicados:
                continue
            with db.cursor() as cur:
                if ya_aplicado_a_mano(cur, ruta.name):
                    cur.execute("INSERT INTO schema_migracion (archivo) VALUES (%s)", (ruta.name,))
                    db.commit()
                    mostrar(f"  = {ruta.name} (ya estaba aplicado a mano, se registra)")
                    continue
                mostrar(f"  + Aplicando {ruta.name} ...")
                for sentencia in dividir_sentencias(ruta.read_text(encoding="utf-8")):
                    cur.execute(sentencia)
                cur.execute("INSERT INTO schema_migracion (archivo) VALUES (%s)", (ruta.name,))
            db.commit()
            nuevos += 1
        mostrar(f"Listo. Migraciones nuevas aplicadas: {nuevos}")
        return nuevos
    finally:
        db.close()


def estado():
    db = conectar(vars(Config))
    with db.cursor() as cur:
        cur.execute("SELECT archivo, aplicado_en FROM schema_migracion ORDER BY archivo")
        for f in cur.fetchall():
            print(f"  {f['archivo']:35} {f['aplicado_en']}")
    db.close()


if __name__ == "__main__":
    if "--estado" in sys.argv:
        estado()
    else:
        migrar()

"""Llena una base de datos con datos INVENTADOS para la presentación.

Simula varios meses de operación: lecturas, facturas, pagos, morosos, un acuerdo de pago,
cartas de cobro y un periodo abierto con lecturas por revisar.

    python scripts/cargar_demo.py                 -> pregunta antes de cargar
    python scripts/cargar_demo.py --si --predios 80

⚠️ Úselo en una base SOLO para demostración (ej. asdar_demo), nunca en la base real.
"""
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app, db  # noqa: E402
from app.core.cartera import fechas_factura, periodo_anterior  # noqa: E402
from scripts.migrar import migrar  # noqa: E402

NOMBRES = ["María", "Luz Elena", "Gloria", "Ana Lucía", "Martha", "Claudia", "Diana", "Paula", "Sandra", "Beatriz",
           "José", "Carlos", "Luis Fernando", "Jorge", "Andrés", "Juan David", "Óscar", "Gustavo", "Hernán", "Mauricio"]
APELLIDOS = ["Restrepo", "Gómez", "Zapata", "Ríos", "Cardona", "Muñoz", "Arango", "Ochoa", "Álvarez", "Henao",
             "Valencia", "Correa", "Londoño", "Montoya", "Quintero", "Hincapié", "Betancur", "Osorio", "Mejía", "Salazar"]
CALLES = ["Calle", "Carrera", "Diagonal", "Transversal"]
CLAVE_DEMO = "asdar2026"


def nombre_inventado(r):
    return f"{r.choice(NOMBRES)} {r.choice(APELLIDOS)} {r.choice(APELLIDOS)}"


def crear_usuarios():
    if db.valor("SELECT COUNT(*) FROM usuario"):
        return db.valor("SELECT id FROM usuario WHERE rol = 'admin' ORDER BY id LIMIT 1")
    h = generate_password_hash(CLAVE_DEMO)
    admin = db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES ('Administrador Demo','admin',%s,'admin')", (h,))
    db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES ('Oficina Demo','oficina',%s,'facturacion')", (h,))
    l1 = db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES ('Lector Uno','lector1',%s,'lector')", (h,))
    l2 = db.ejecutar("INSERT INTO usuario (nombre, usuario, clave_hash, rol) VALUES ('Lector Dos','lector2',%s,'lector')", (h,))
    rutas = {r["nombre"]: r["id"] for r in db.todos("SELECT id, nombre FROM ruta")}
    asign = [(rutas.get("Mansión"), l1), (rutas.get("Retén"), l1), (rutas.get("Villada"), l2)]
    db.ejecutar_varios("INSERT INTO ruta_lector (ruta_id, usuario_id) VALUES (%s, %s)", [a for a in asign if a[0]])
    db.con().commit()
    print(f"  Usuarios demo: admin / oficina / lector1 / lector2  (clave: {CLAVE_DEMO})")
    return admin


def crear_predios(r, total):
    actuales = db.valor("SELECT COUNT(*) FROM predio")
    rutas = [f["id"] for f in db.todos("SELECT id FROM ruta WHERE activo = 1 ORDER BY id")]
    for i in range(actuales, total):
        doc = str(1_000_000_100 + i)
        sid = db.ejecutar("INSERT INTO suscriptor (tipo_documento, numero_documento, nombre, telefono) VALUES ('CC',%s,%s,%s)",
                          (doc, nombre_inventado(r), f"300{r.randint(1000000, 9999999)}"))
        ruta = rutas[i % len(rutas)]
        orden = db.valor("SELECT COALESCE(MAX(orden_ruta), 0) + 1 FROM predio WHERE ruta_id = %s", (ruta,))
        pid = db.ejecutar("""INSERT INTO predio (codigo, suscriptor_id, clase_uso_id, ruta_id, orden_ruta, direccion, fecha_alta)
                             VALUES (%s, %s, 1, %s, %s, %s, '2015-01-01')""",
                          (f"{i + 1:04d}", sid, ruta, orden,
                           f"{r.choice(CALLES)} {r.randint(1, 60)} # {r.randint(1, 90)}-{r.randint(1, 99):02d}"))
        db.ejecutar("INSERT INTO medidor (predio_id, numero_serie, marca, lectura_inicial, fecha_instalacion) VALUES (%s,%s,'Demo',%s,'2015-01-01')",
                    (pid, f"DEMO-{i + 1:04d}X", r.randint(50, 900)))
    db.con().commit()


def simular(r, meses=4):
    from app.servicios.cartera import crear_acuerdo, generar_avisos
    from app.servicios.facturacion import liquidar_periodo
    from app.servicios.lecturas import abrir_periodo, aprobar_lectura, registrar_lectura
    from app.servicios.pagos import registrar_pago

    hoy = date.today()
    actual = hoy.strftime("%Y-%m")
    periodos = [actual]
    for _ in range(meses):
        periodos.insert(0, periodo_anterior(periodos[0]))
    predios = db.todos("SELECT id, clase_uso_id FROM predio WHERE estado = 'activo'")
    perfil = {p["id"]: r.choices(["cumple", "atrasado", "moroso", "abona"], [70, 15, 10, 5])[0] for p in predios}
    base = {p["id"]: (r.randint(150, 260) if p["clase_uso_id"] == 8 else r.randint(30, 60) if p["clase_uso_id"] == 9
                      else r.randint(5, 18)) for p in predios}
    lector_de_ruta = {f["ruta_id"]: f["usuario_id"] for f in db.todos("SELECT ruta_id, usuario_id FROM ruta_lector")}
    ruta_de_predio = {f["id"]: f["ruta_id"] for f in db.todos("SELECT id, ruta_id FROM predio")}

    # Medidores nuevos que se están pagando en cuotas (valor inventado para la demostración)
    from app.servicios.medidores import crear_financiacion
    db.ejecutar("UPDATE parametro SET valor = '240000' WHERE clave = 'valor_medidor'")
    inicio_cuotas = date(*map(int, periodos[0].split("-")), 1)
    for p in r.sample(predios, min(8, len(predios))):
        medidor = db.uno("SELECT id, numero_serie FROM medidor WHERE predio_id = %s AND fecha_retiro IS NULL", (p["id"],))
        crear_financiacion(p["id"], 240000, r.choice([6, 12]), inicio_cuotas, medidor_id=medidor["id"],
                           observacion=f"Medidor {medidor['numero_serie']}")
    db.con().commit()

    for n, periodo in enumerate(periodos):
        anio, mes = map(int, periodo.split("-"))
        fecha_lectura = date(anio, mes, 28)
        ultimo = n == len(periodos) - 1
        pid, _ = abrir_periodo(1, periodo, fecha_lectura)
        for l in db.todos("SELECT * FROM lectura WHERE periodo_id = %s", (pid,)):
            if ultimo and r.random() < 0.35:
                continue  # en el mes actual quedan lecturas sin tomar
            consumo = max(0, base[l["predio_id"]] + r.randint(-3, 4))
            novedad, actual_l = "ninguna", l["lectura_anterior"] + consumo
            dado = r.random()
            if dado < 0.04:
                novedad, actual_l = "predio_cerrado", None
            elif dado < 0.07:
                actual_l = l["lectura_anterior"] + consumo * 3 + 10  # consumo alto: posible fuga
            elif ultimo and dado < 0.09:
                actual_l = l["lectura_anterior"]  # consumo 0: ¿casa sola o medidor parado?
            registrar_lectura(l["id"], actual_l, novedad, origen="app", lector_id=lector_de_ruta.get(ruta_de_predio[l["predio_id"]]),
                              tomada_en=datetime.combine(fecha_lectura, datetime.min.time()) + timedelta(hours=r.randint(7, 15)))
            if not ultimo:
                fila = db.uno("SELECT consumo FROM lectura WHERE id = %s", (l["id"],))
                aprobar_lectura(l["id"], consumo if fila["consumo"] is not None and fila["consumo"] < 0 else None)
        db.con().commit()
        if ultimo:
            break
        liquidar_periodo(pid)
        _, vence, _ = fechas_factura(periodo, 15, 15)
        emision = fechas_factura(periodo, 15, 15)[0]
        for f in db.todos("SELECT * FROM factura WHERE periodo_id = %s AND estado = 'emitida'", (pid,)):
            p = perfil[f["predio_id"]]
            fecha_pago = emision + timedelta(days=r.randint(3, 25))
            if fecha_pago > hoy:
                continue
            medio = r.choices(["efectivo_oficina", "banco", "transferencia"], [70, 20, 10])[0]
            ref = f"COMP-{f['numero']}-{r.randint(1000, 9999)}" if medio in ("banco", "transferencia") else None
            if p == "cumple" or (p == "atrasado" and n % 2 == 1):
                registrar_pago(f["predio_id"], fecha_pago, int(f["total_a_pagar"]), medio, ref)
            elif p == "abona":
                registrar_pago(f["predio_id"], fecha_pago, int(f["total_periodo"]) // 2, medio, ref)
        print(f"  {periodo}: liquidado y con pagos")

    morosos = [p for p, t in perfil.items() if t == "moroso"]
    if morosos:
        crear_acuerdo(morosos[0], hoy - timedelta(days=5), 6, "Acuerdo de demostración")
    cartas = generar_avisos(hoy)
    print(f"  Cartas de cobro generadas: {len(cartas)}")


def main():
    total = int(sys.argv[sys.argv.index("--predios") + 1]) if "--predios" in sys.argv else 60
    app = create_app()
    with app.test_request_context():
        print(f"Base de datos: {app.config['DB_NOMBRE']}")
        if "--si" not in sys.argv:
            if input("Se cargarán datos INVENTADOS en esta base. Escriba SI para continuar: ").strip().upper() != "SI":
                return
        migrar(mostrar=lambda m: print("  ", m))
        if db.valor("SELECT COUNT(*) FROM factura"):
            sys.exit("Esta base ya tiene facturas: use una base vacía (ej. asdar_demo).")
        from flask import session
        session["usuario_id"] = crear_usuarios()
        r = random.Random(2026)
        crear_predios(r, total)
        simular(r)
        print("Listo. Abra el programa y entre con admin / " + CLAVE_DEMO)


if __name__ == "__main__":
    main()

"""Deja la base de DEMOSTRACIÓN lista para grabar el video.

Simula el trabajo del mes que no sale en cámara: toma las lecturas que faltan del periodo abierto,
las aprueba y marca como revisadas las pre-facturas con alerta roja. Así, en el video solo queda
pendiente el suscriptor nuevo que se registra en vivo.

Solo funciona sobre la base asdar_demo (datos inventados). Uso, desde la raíz del proyecto:

    $env:DB_NOMBRE="asdar_demo"; .venv\\Scripts\\python.exe video_demo\\preparar_demo.py
"""
import random
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from flask import session  # noqa: E402

from app import create_app, db  # noqa: E402
from app.servicios import prefacturacion as pre  # noqa: E402
from app.servicios.lecturas import aprobar_lectura, promedio_predio, registrar_lectura  # noqa: E402


def main():
    app = create_app()
    if app.config["DB_NOMBRE"] != "asdar_demo":
        sys.exit("Por seguridad este script solo corre sobre asdar_demo. Use $env:DB_NOMBRE=\"asdar_demo\".")
    r = random.Random(11)
    with app.test_request_context():
        session["usuario_id"] = db.valor("SELECT id FROM usuario WHERE usuario = 'oficina'")
        pe = db.uno("SELECT * FROM periodo WHERE estado = 'abierto' ORDER BY periodo DESC LIMIT 1")
        if not pe:
            sys.exit("No hay periodo abierto. Restaure el respaldo original de asdar_demo.")
        print(f"Periodo abierto: {pe['periodo']} (id {pe['id']})")

        # 1. Lecturas que el lector no alcanzó a tomar: se toman con un consumo normal para el predio
        pendientes = db.todos("SELECT * FROM lectura WHERE periodo_id = %s AND estado = 'pendiente'", (pe["id"],))
        for l in pendientes:
            normal = promedio_predio(l["predio_id"], pe["periodo"]) or 12
            registrar_lectura(l["id"], l["lectura_anterior"] + max(1, int(normal) + r.randint(-2, 2)), origen="oficina")
        print(f"  Lecturas tomadas: {len(pendientes)}")

        # 2. Aprobar todo lo registrado (las de consumo negativo se cobran por promedio)
        registradas = db.todos("SELECT id, consumo FROM lectura WHERE periodo_id = %s AND estado = 'registrada'", (pe["id"],))
        for l in registradas:
            ajuste = None
            if l["consumo"] is not None and l["consumo"] < 0:  # lectura menor que la anterior: se cobra el promedio
                ajuste = int(promedio_predio(db.valor("SELECT predio_id FROM lectura WHERE id = %s", (l["id"],)),
                                             pe["periodo"]) or 0)
            aprobar_lectura(l["id"], ajuste)
        db.con().commit()
        print(f"  Lecturas aprobadas: {len(registradas)}")

        # 3. Las pre-facturas con alerta roja quedan revisadas por la oficina
        _, prefacturas, _, _ = pre.simular(pe["id"])
        rojas = [f for f in prefacturas if f["nivel"] == pre.ROJA and not f["revision"]]
        for f in rojas:
            pre.marcar_revisada(pe["id"], f["predio_id"], "Revisada para la demostración")
        db.con().commit()
        print(f"  Pre-facturas rojas marcadas como revisadas: {len(rojas)}")
        print("Listo para grabar.")


if __name__ == "__main__":
    main()

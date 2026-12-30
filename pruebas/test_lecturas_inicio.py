"""Pantalla de Lecturas: con un mes en curso muestra el avance y no ofrece abrir el siguiente."""
from pruebas.utilidades import entrar


def test_mes_en_curso_en_vez_de_abrir(app):
    from app import db
    with app.app_context():
        ciclo = db.ejecutar("INSERT INTO ciclo (nombre, dia_lectura) VALUES ('Ciclo inicio', 20)")
        db.con().commit()
    formulario = f'name="ciclo_id" value="{ciclo}"'
    c = app.test_client()
    entrar(c)
    assert formulario in c.get("/lecturas/").get_data(as_text=True)
    with app.app_context():
        pe = db.ejecutar("INSERT INTO periodo (ciclo_id, periodo, fecha_lectura) VALUES (%s, '2031-05', '2031-05-20')", (ciclo,))
        for i, p in enumerate(db.todos("SELECT predio_id, MIN(id) AS id FROM medidor GROUP BY predio_id ORDER BY predio_id LIMIT 3")):
            db.ejecutar("""INSERT INTO lectura (periodo_id, predio_id, medidor_id, lectura_anterior, estado)
                           VALUES (%s, %s, %s, 0, %s)""", (pe, p["predio_id"], p["id"], "pendiente" if i else "registrada"))
        db.con().commit()
    try:
        html = c.get("/lecturas/").get_data(as_text=True)
        assert formulario not in html
        assert "<b>1 de 3</b>" in html and f'href="/lecturas/periodo/{pe}">Seguir con las lecturas' in html
        assert '<td class="num">1 de 3</td>' in html
    finally:
        with app.app_context():
            db.ejecutar("DELETE FROM lectura WHERE periodo_id = %s", (pe,))
            db.ejecutar("DELETE FROM periodo WHERE id = %s", (pe,))
            db.ejecutar("DELETE FROM ciclo WHERE id = %s", (ciclo,))
            db.con().commit()

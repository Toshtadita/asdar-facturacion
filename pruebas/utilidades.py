"""Funciones de ayuda para las pruebas."""
import re

def entrar(cliente, usuario="admin"):
    pagina = cliente.get("/entrar").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    r = cliente.post("/entrar", data={"usuario": usuario, "clave": "asdar2026", "csrf_token": token})
    assert r.status_code == 302
    return token

"""Paso 4: graba el recorrido completo por la app con Playwright (1280x720, cursor visible, pausas naturales).

Antes de correrlo genere la narración (narrar.py): cada escena dura lo que dure su voz.

    python grabar.py                  # restaura asdar_demo, arranca el servidor si hace falta y graba
    python grabar.py --rapido         # prueba en segundos, sin video ni pausas (para revisar que todo funcione)

Salida: salida/grabacion.webm y salida/tiempos.json (inicio de cada escena y de su voz).
"""
import argparse
import json
import math
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from restaurar_demo import restaurar

AQUI = Path(__file__).resolve().parent
SALIDA = AQUI / "salida"
PROYECTO = AQUI.parent
PUERTO = 8001
URL = f"http://127.0.0.1:{PUERTO}"
ANCHO, ALTO = 1280, 720
TARJETA = 2.2        # segundos del título dorado de capítulo al empezar cada escena (unir.py lo dibuja)
TARJETA_INTRO = 3.6
COLA = 0.9           # silencio al final de cada escena, antes de la siguiente
FINAL = 4.0          # tarjeta de cierre al final del video
GPS_DEMO = {"latitude": 4.8143, "longitude": -75.6946, "accuracy": 8}  # ubicación simulada del celular

# Suscriptora INVENTADA que se registra en el video
NUEVO = {"documento": "1000000999", "nombre": "Valentina Ruiz Ejemplo", "telefono": "3000000999",
         "direccion": "Calle 12 # 5-40", "ruta": "Villada", "serie": "MED-2026-0999", "marca": "Demo",
         "lectura": "14", "lector": "lector2"}  # lector2 tiene asignada la ruta Villada

# Flecha del mouse dibujada en la página (Playwright no graba el puntero real) + onda en cada clic.
# Dentro del celular (un iframe) no se dibuja otra flecha: se le avisa a la página de afuera dónde está.
CURSOR_JS = r"""
(() => {
  if (window.__cursorDemo) return; window.__cursorDemo = true;
  if (window.top !== window) {
    const avisar = (tipo, e) => parent.postMessage({__cursor: tipo, x: e.clientX, y: e.clientY}, '*');
    addEventListener('mousemove', e => avisar('mover', e), true);
    addEventListener('mousedown', e => avisar('clic', e), true);
    return;
  }
  const crear = () => {
    const c = document.createElement('div');
    c.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2 L4 20 L9 15.2 L12.4 22 L15.6 20.5 L12.2 13.9 L19 13.9 Z" fill="#fff" stroke="#0b1b33" stroke-width="1.5" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, {position: 'fixed', left: '0', top: '0', zIndex: 2147483647, pointerEvents: 'none',
      transform: 'translate(-4px,-2px)', filter: 'drop-shadow(0 2px 3px rgba(0,0,0,.35))'});
    let p = {x: 640, y: 360};
    try { p = JSON.parse(sessionStorage.getItem('__cursorDemo')) || p; } catch (e) {}
    const poner = (x, y) => {
      c.style.left = x + 'px'; c.style.top = y + 'px';
      try { sessionStorage.setItem('__cursorDemo', JSON.stringify({x, y})); } catch (err) {}
    };
    const onda = (x, y) => {
      const o = document.createElement('div');
      Object.assign(o.style, {position: 'fixed', left: (x - 18) + 'px', top: (y - 18) + 'px',
        width: '36px', height: '36px', borderRadius: '50%', background: 'rgba(0,94,184,.30)',
        border: '2px solid rgba(0,94,184,.85)', zIndex: 2147483646, pointerEvents: 'none',
        transition: 'transform .5s ease-out, opacity .5s ease-out'});
      document.documentElement.appendChild(o);
      requestAnimationFrame(() => { o.style.transform = 'scale(1.9)'; o.style.opacity = '0'; });
      setTimeout(() => o.remove(), 600);
    };
    poner(p.x, p.y);
    document.documentElement.appendChild(c);
    addEventListener('mousemove', e => poner(e.clientX, e.clientY), true);
    addEventListener('mousedown', e => onda(e.clientX, e.clientY), true);
    addEventListener('message', e => {
      if (!e.data || !e.data.__cursor) return;
      const marco = [...document.querySelectorAll('iframe')].find(f => f.contentWindow === e.source);
      if (!marco) return;
      const r = marco.getBoundingClientRect(), x = r.left + e.data.x, y = r.top + e.data.y;
      if (e.data.__cursor === 'mover') poner(x, y); else onda(x, y);
    });
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', crear); else crear();
})();
"""

# Página que muestra la app dentro de un celular dibujado (se sirve en una ruta falsa del mismo sitio)
TELEFONO_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{titulo}</title><style>
@font-face {{ font-family: M; font-weight: 800; src: url(/static/fuentes/montserrat-latin-800-normal.woff2); }}
@font-face {{ font-family: M; font-weight: 600; src: url(/static/fuentes/montserrat-latin-600-normal.woff2); }}
* {{ box-sizing: border-box; margin: 0; }}
body {{ width: 1280px; height: 720px; overflow: hidden; font-family: M, sans-serif; color: #fff;
  background: radial-gradient(circle at 75% 40%, #0a3c86 0%, #002058 55%, #00143a 100%);
  display: flex; align-items: center; justify-content: center; gap: 110px; }}
.texto {{ width: 470px; }}
.texto small {{ color: #E5B33B; letter-spacing: .32em; font-weight: 600; font-size: 15px; text-transform: uppercase; }}
.texto h1 {{ font-weight: 800; font-size: 50px; line-height: 1.05; margin: 14px 0 26px; }}
.texto li {{ list-style: none; font-weight: 600; font-size: 21px; margin: 14px 0; padding-left: 34px; position: relative; opacity: .92; }}
.texto li::before {{ content: ''; position: absolute; left: 0; top: 9px; width: 16px; height: 3px; background: #E5B33B; }}
.cel {{ width: 374px; height: 690px; border-radius: 46px; padding: 14px; background: #0d1522;
  box-shadow: 0 30px 70px rgba(0,0,0,.55), inset 0 0 0 2px #2b3a52; position: relative; }}
.cel::before {{ content: ''; position: absolute; top: 5px; left: 50%; width: 64px; height: 5px;
  transform: translateX(-50%); background: #2b3a52; border-radius: 3px; }}
iframe {{ width: 346px; height: 662px; border: 0; border-radius: 34px; background: #fff; display: block; }}
</style></head><body>
<div class="texto"><small>{etiqueta}</small><h1>{titulo}</h1><ul>{puntos}</ul></div>
<div class="cel"><iframe src="{src}" allow="geolocation; camera"></iframe></div>
</body></html>"""

# Foto de ejemplo del medidor (se dibuja una vez y se "toma" con la cámara del celular)
MEDIDOR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480">
<defs><radialGradient id="b" cx="45%" cy="40%"><stop offset="0" stop-color="#e9c46a"/><stop offset="1" stop-color="#8a6a1f"/></radialGradient>
<linearGradient id="t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5b5b52"/><stop offset="1" stop-color="#2f302b"/></linearGradient></defs>
<rect width="640" height="480" fill="url(#t)"/><rect x="0" y="360" width="640" height="120" fill="#3b3a33"/>
<rect x="40" y="215" width="560" height="50" rx="10" fill="#6c757d"/>
<circle cx="320" cy="240" r="175" fill="url(#b)"/><circle cx="320" cy="240" r="145" fill="#f4f1e8" stroke="#555" stroke-width="4"/>
<text x="320" y="165" font-family="Arial" font-size="20" text-anchor="middle" fill="#333">m³</text>
<rect x="205" y="185" width="230" height="56" rx="6" fill="#111"/>
<g font-family="Courier New" font-weight="bold" font-size="44" fill="#fff" text-anchor="middle">
<text x="231" y="228">0</text><text x="276" y="228">0</text><text x="321" y="228">0</text><text x="366" y="228">1</text></g>
<rect x="390" y="190" width="40" height="46" fill="#b00020"/><text x="410" y="228" font-family="Courier New" font-weight="bold" font-size="44" fill="#fff" text-anchor="middle">4</text>
<circle cx="320" cy="300" r="26" fill="none" stroke="#999" stroke-width="3"/><line x1="320" y1="300" x2="338" y2="285" stroke="#b00020" stroke-width="4"/>
<text x="320" y="355" font-family="Arial" font-size="16" text-anchor="middle" fill="#666">DEMO · MED-2026-0999</text></svg>"""


class Recorrido:
    """Acciones 'humanas': mover el mouse con suavidad, hacer clic, escribir y desplazarse."""

    def __init__(self, page, narracion, rapido=False):
        self.p = page
        self.rapido = rapido
        self.x, self.y = ANCHO / 2, ALTO / 2
        self.voz = {e["id"]: e for e in narracion["escenas"]}
        self.inicio_video = time.monotonic()
        self.tiempos = {}
        self.escena_actual = None

    # ---- tiempo ----
    def ahora(self):
        return time.monotonic() - self.inicio_video

    def pausa(self, s):
        time.sleep(0 if self.rapido else s)

    def empezar(self, escena):
        """La escena arranca con su título de capítulo; la voz entra cuando el título se va."""
        self.escena_actual = escena
        t = round(self.ahora(), 3)
        tarjeta = TARJETA_INTRO if escena.startswith("01") else TARJETA
        self.tiempos[escena] = {"inicio": t, "voz": round(t + tarjeta + 0.3, 3)}
        print(f"  {t:6.1f}s  {escena}")
        self.pausa(tarjeta)

    def hasta_frase(self, n):
        """Espera a que la voz llegue a la frase n de la escena (lo que se ve coincide con lo que se oye)."""
        if self.rapido:
            return
        objetivo = self.tiempos[self.escena_actual]["voz"] + self.voz[self.escena_actual]["frases"][n]["inicio"]
        if (falta := objetivo - self.ahora()) > 0:
            time.sleep(falta)

    def terminar(self, extra=0.0):
        """La escena dura al menos lo que dura su narración."""
        if self.rapido:
            return
        e = self.escena_actual
        fin = self.tiempos[e]["voz"] + self.voz[e]["duracion"] + COLA + extra
        if (falta := fin - self.ahora()) > 0:
            time.sleep(falta)

    # ---- mouse y teclado ----
    def mover(self, x, y, duracion=None):
        if self.rapido:
            self.p.mouse.move(x, y); self.x, self.y = x, y
            return
        distancia = math.hypot(x - self.x, y - self.y)
        duracion = duracion or min(1.1, 0.35 + distancia / 1400)
        pasos = max(10, int(duracion * 60))
        x0, y0 = self.x, self.y
        for i in range(1, pasos + 1):
            t = i / pasos
            k = t * t * (3 - 2 * t)  # ease-in-out: arranca y frena suave
            self.p.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k)
            time.sleep(duracion / pasos)
        self.x, self.y = x, y

    def apuntar(self, loc):
        loc = loc.first
        loc.wait_for(state="visible", timeout=10000)
        if not loc.evaluate("el => { const r = el.getBoundingClientRect(); return r.top > 70 && r.bottom < innerHeight - 20; }"):
            loc.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'smooth'})")
            time.sleep(0.6)
        caja = loc.bounding_box()
        self.mover(caja["x"] + caja["width"] / 2, caja["y"] + caja["height"] / 2)
        self.pausa(0.2)
        return loc

    def clic(self, loc, navega=False):
        self.apuntar(loc)
        if navega:
            with self.p.expect_navigation():
                self.p.mouse.click(self.x, self.y)
            self.p.wait_for_load_state("networkidle")
        else:
            self.p.mouse.click(self.x, self.y)
        self.pausa(0.4)

    def escribir(self, loc, texto, retardo=0.045):
        self.clic(loc)
        self.p.keyboard.type(texto, delay=0 if self.rapido else retardo * 1000)
        self.pausa(0.3)

    def elegir(self, loc, etiqueta):
        """Lista desplegable: se apunta y se elige (la lista nativa no sale en la grabación)."""
        self.apuntar(loc)
        loc.first.select_option(label=etiqueta)
        self.pausa(0.5)

    def bajar(self, y, espera=1.2):
        self.p.evaluate("y => window.scrollTo({top: y, behavior: 'smooth'})", y)
        self.pausa(espera)

    def rueda(self, total, pasos=12, espera=0.06):
        for _ in range(pasos):
            self.p.mouse.wheel(0, total / pasos)
            self.pausa(espera)

    def abrir_aqui(self, loc):
        """Enlace que abre en otra pestaña (PDF): se abre en esta para que quede en la grabación."""
        loc.first.evaluate("a => a.removeAttribute('target')")
        self.clic(loc, navega=True)


def link(page, texto):
    return page.get_by_role("link", name=texto, exact=True)


def menu(page, texto):
    return page.locator("nav").get_by_role("link", name=texto, exact=True)


def dejar_enmarcar(ruta):
    """Solo en la grabación: la app prohíbe mostrarse dentro de otra página (X-Frame-Options / frame-ancestors);
    a la copia que ve el celular dibujado se le quitan esos dos encabezados. La app no se modifica."""
    if ruta.request.resource_type != "document" or ruta.request.frame.parent_frame is None:
        return ruta.continue_()
    resp = ruta.fetch()
    enc = {k: v for k, v in resp.headers.items() if k.lower() != "x-frame-options"}
    if "content-security-policy" in enc:
        enc["content-security-policy"] = re.sub(r"frame-ancestors[^;]*;?", "", enc["content-security-policy"])
    ruta.fulfill(response=resp, headers=enc)


def telefono(page, src, etiqueta, titulo, puntos):
    """Muestra `src` de la app dentro del celular dibujado."""
    html = TELEFONO_HTML.format(src=src, etiqueta=etiqueta, titulo=titulo,
                                puntos="".join(f"<li>{x}</li>" for x in puntos))
    page.route(URL + "/__telefono", lambda ruta: ruta.fulfill(content_type="text/html; charset=utf-8", body=html))
    page.goto(URL + "/__telefono")
    page.wait_for_load_state("networkidle")
    return page.frame_locator("iframe")


def recorrido(r, foto):
    p = r.p
    ctx = p.context

    # 01 · Portada y pantalla de entrada
    p.goto(URL + "/entrar"); p.wait_for_load_state("networkidle")
    r.empezar("01_intro")
    r.mover(820, 300, 1.0)
    r.hasta_frase(1)
    r.mover(700, 330)
    r.terminar()

    # 02 · Iniciar sesión (como administrador, para poder mostrar también la Configuración)
    r.empezar("02_entrar")
    r.escribir(p.locator("#usuario"), "admin")
    r.escribir(p.locator("#clave"), "asdar2026", retardo=0.06)
    r.hasta_frase(1)
    r.clic(p.get_by_role("button", name="Entrar"), navega=True)
    r.terminar()

    # 03 · Tablero
    r.empezar("03_tablero")
    r.mover(420, 300)
    r.pausa(2.5)
    r.apuntar(p.get_by_text("Lecturas por sector"))
    r.hasta_frase(1)
    r.bajar(500, 2.0)
    r.bajar(1200, 2.5)
    r.mover(700, 450)
    r.pausa(1.5)
    r.bajar(0, 1.5)
    r.terminar()

    # 04 · Suscriptores: lista, búsqueda y ficha de un predio existente
    r.empezar("04_suscriptores")
    r.clic(menu(p, "Suscriptores"), navega=True)
    r.mover(640, 420); r.pausa(1.0)
    r.escribir(p.locator("input[name=q]"), "Ana")
    r.clic(p.get_by_role("button", name="Buscar"), navega=True)
    r.hasta_frase(2)
    r.clic(p.locator("tbody tr a").first, navega=True)
    r.pausa(1.5)
    r.bajar(400, 2.0)
    r.bajar(900, 2.0)
    r.terminar()

    # 05 · Nuevo suscriptor: persona + predio + medidor en un solo formulario
    r.empezar("05_nuevo")
    r.clic(menu(p, "Suscriptores"), navega=True)
    r.clic(link(p, "+ Nuevo predio"), navega=True)
    r.hasta_frase(1)
    r.escribir(p.locator("input[name=numero_documento]"), NUEVO["documento"])
    r.escribir(p.locator("input[name=nombre]"), NUEVO["nombre"])
    r.escribir(p.locator("input[name=telefono]"), NUEVO["telefono"])
    r.escribir(p.locator("input[name=direccion]"), NUEVO["direccion"])
    r.apuntar(p.locator("select[name=clase_uso_id]")); r.pausa(0.5)
    r.elegir(p.locator("select[name=ruta_id]"), NUEVO["ruta"])
    r.hasta_frase(2)
    r.escribir(p.locator("input[name=numero_serie]"), NUEVO["serie"])
    r.escribir(p.locator("input[name=marca]"), NUEVO["marca"])
    r.apuntar(p.locator("input[name=lectura_inicial]"))
    r.elegir(p.locator("select[name=financiar_cuotas]"), "No cobrar")  # el medidor no se cobra en cuotas
    ruta = p.locator("select[name=ruta_id] option:checked").inner_text()
    assert ruta == NUEVO["ruta"], f"La ruta quedó en {ruta}"
    r.hasta_frase(3)
    r.clic(p.get_by_role("button", name="Guardar predio"), navega=True)
    NUEVO["codigo"] = re.search(r"Predio (\S+)", p.locator("p.sub").first.inner_text())[1]
    r.mover(300, 160)
    r.terminar()

    # 06 · Medidores
    r.empezar("06_medidores")
    r.clic(menu(p, "Medidores"), navega=True)
    r.mover(500, 250); r.pausa(1.2)
    r.clic(link(p, "Sin cobro registrado"), navega=True)
    r.pausa(1.0)
    r.clic(link(p, "Pagando en cuotas"), navega=True)
    r.terminar()

    # 07 · Tarifas y simulador
    r.empezar("07_tarifas")
    r.clic(menu(p, "Tarifas"), navega=True)
    r.mover(500, 260); r.pausa(1.5)
    r.hasta_frase(1)
    m3 = p.locator("input[name=m3]")
    r.apuntar(m3); m3.fill("")
    r.escribir(m3, "18", retardo=0.2)
    r.clic(p.get_by_role("button", name="Calcular"), navega=True)
    r.apuntar(p.get_by_text("Total del mes"))
    r.terminar()

    # 08 · Lecturas: periodos, avance por ruta y planilla de papel
    r.empezar("08_periodo")
    r.clic(menu(p, "Lecturas"), navega=True)
    r.mover(600, 300); r.pausa(1.0)
    r.clic(link(p, "Ver lecturas").first, navega=True)
    periodo_url = p.url
    r.mover(640, 330); r.pausa(1.0)
    r.hasta_frase(1)
    r.abrir_aqui(link(p, "Planilla en papel"))
    r.pausa(1.5)
    r.rueda(300, pasos=10, espera=0.08)
    r.terminar()

    # 09 · App del lector: entra y descarga su ruta (dentro del celular dibujado)
    r.empezar("09_celular")
    f = telefono(p, "/app-lecturas/", "Para los lectores", "App del lector",
                 ["Funciona sin señal", "Foto del medidor", "Ubicación GPS", "Envío a la oficina"])
    r.mover(860, 300)
    r.hasta_frase(1)
    r.escribir(f.locator("#l-usuario"), NUEVO["lector"])
    r.escribir(f.locator("#l-clave"), "asdar2026", retardo=0.06)
    r.clic(f.locator("#b-entrar"))
    f.locator("#v-lista").wait_for(state="visible")
    r.clic(f.locator("#b-descargar"))
    f.locator("#lista li").first.wait_for()
    r.terminar()

    # 10 · Toma de lectura: buscar el predio, escribir el número, novedad, foto y ubicación
    r.empezar("10_toma")
    r.escribir(f.locator("#f-buscar"), "Valentina")
    time.sleep(0.5)  # la lista se vuelve a dibujar al escribir
    r.clic(f.locator("#lista li", has_text=NUEVO["nombre"]))
    r.escribir(f.locator("#d-actual"), NUEVO["lectura"], retardo=0.25)
    r.hasta_frase(1)
    r.apuntar(f.locator("#d-novedad")); r.pausa(1.2)
    r.hasta_frase(2)
    with p.expect_file_chooser() as eleccion:
        r.clic(f.locator("#b-foto"))
    eleccion.value.set_files(str(foto))
    f.locator("#d-prev").wait_for(state="visible")
    r.pausa(0.8)
    r.apuntar(f.locator("#d-gps"))
    r.terminar()

    # 11 · Sin señal: se guarda en el celular y se envía cuando vuelve la conexión
    r.empezar("11_sin_senal")
    ctx.set_offline(True)  # el indicador de red se pone rojo
    r.apuntar(f.locator("#red")); r.pausa(0.8)
    r.clic(f.locator("#b-guardar"))
    f.locator("#v-lista").wait_for(state="visible")
    r.clic(f.locator("#f-estado"))
    f.locator("#f-estado").select_option("todas")
    r.pausa(0.6)
    r.clic(f.locator("#b-enviar"))  # "Sin conexión. Se enviarán cuando haya señal."
    r.hasta_frase(1)
    ctx.set_offline(False)  # vuelve la señal: la app envía sola lo pendiente
    r.apuntar(f.locator("#r-pend"))
    f.locator("#r-pend", has_text="0").wait_for(timeout=15000)
    r.terminar()

    # 12 · En la oficina: la lectura llegó con su foto; se revisa y se aprueba
    r.empezar("12_revision")
    p.unroute(URL + "/__telefono")
    p.goto(periodo_url); p.wait_for_load_state("networkidle")
    r.clic(link(p, NUEVO["ruta"]), navega=True)
    fila = p.locator("tr", has_text=NUEVO["nombre"])
    r.apuntar(fila.locator("img.foto-mini"))
    r.hasta_frase(1)
    r.apuntar(fila.locator("td").nth(5))  # consumo
    r.hasta_frase(3)
    if fila.get_by_role("button", name="Aprobar").count():
        r.clic(fila.get_by_role("button", name="Aprobar"), navega=True)
    r.apuntar(p.locator("tr", has_text=NUEVO["nombre"]).locator("td").nth(-2))
    r.terminar()

    # 13 · Pre-facturación
    r.empezar("13_prefacturacion")
    r.bajar(0, 1.0)
    r.clic(link(p, "Pre-facturación"), navega=True)
    r.mover(620, 330)
    r.bajar(400, 1.5); r.bajar(0, 1.0)
    r.hasta_frase(1)
    r.clic(p.get_by_role("button", name="Confirmar pre-facturación"), navega=True)
    r.terminar()

    # 14 · Liquidar el periodo
    r.empezar("14_liquidar")
    r.clic(link(p, "Generar las facturas"), navega=True)
    r.pausa(1.0)
    r.clic(p.get_by_role("button", name="Liquidar y generar facturas"), navega=True)
    r.mover(500, 260)
    r.terminar()

    # 15 · Facturas: buscar la de la suscriptora nueva, el PDF y "Imprimir todas"
    r.empezar("15_facturas")
    r.apuntar(link(p, "Imprimir todas (PDF)")); r.pausa(0.6)
    r.escribir(p.locator("input[name=q]"), "Valentina")
    r.clic(p.get_by_role("button", name="Buscar"), navega=True)
    r.clic(p.locator("tr", has_text=NUEVO["nombre"]).locator("a").first, navega=True)
    r.mover(500, 300)
    r.hasta_frase(1)
    r.abrir_aqui(p.get_by_role("link", name="Ver / imprimir PDF"))
    r.pausa(2.5)
    r.mover(640, 420)
    r.rueda(420, pasos=12, espera=0.08)
    r.hasta_frase(2)
    r.rueda(520, pasos=14, espera=0.08)
    r.terminar()

    # 16 · Caja: cobrar y entregar recibo
    r.empezar("16_caja")
    p.goto(URL + "/"); p.wait_for_load_state("networkidle")
    r.clic(menu(p, "Caja"), navega=True)
    r.escribir(p.locator("input[name=q]"), "Valentina")
    r.clic(p.get_by_role("button", name="Buscar"), navega=True)
    cobrar = p.locator("tr", has_text=NUEVO["nombre"]).get_by_role("link", name="Cobrar")
    if cobrar.count():  # con un solo resultado la caja abre el cobro directamente
        r.clic(cobrar, navega=True)
    r.hasta_frase(2)
    r.clic(p.locator("button[data-llenar]").first)  # "Todo"
    r.elegir(p.locator("select[name=medio]"), "Efectivo en oficina")
    r.hasta_frase(3)
    r.clic(p.locator("#b-registrar"), navega=True)
    r.pausa(1.5)
    r.abrir_aqui(link(p, "Imprimir recibo"))
    r.pausa(2.0)
    r.terminar()

    # 17 · Cartera: deudores, cartas de cobro y acuerdo de pago
    r.empezar("17_cartera")
    p.goto(URL + "/"); p.wait_for_load_state("networkidle")
    r.clic(menu(p, "Cartera"), navega=True)
    r.mover(640, 380); r.pausa(1.0)
    r.hasta_frase(1)
    r.clic(p.locator("a.btn", has_text="Cartas de cobro"), navega=True)
    generar = p.get_by_role("button", name=re.compile(r"^Generar cartas"))
    if generar.is_enabled():
        r.clic(generar, navega=True)
    r.apuntar(link(p, "Imprimir cartas generadas")); r.pausa(0.8)
    r.hasta_frase(2)
    r.clic(menu(p, "Cartera"), navega=True)
    r.clic(p.locator("tbody").get_by_role("link", name="Acuerdo", exact=True).first, navega=True)
    cuotas = p.locator("#cuotas")
    r.apuntar(cuotas); cuotas.fill("")
    r.escribir(cuotas, "6", retardo=0.2)
    r.clic(p.get_by_role("button", name="Registrar acuerdo"), navega=True)
    r.terminar()

    # 18 · Reportes e informe para la contadora
    r.empezar("18_reportes")
    r.clic(menu(p, "Reportes"), navega=True)
    for t in ("Facturación", "Recaudo", "Cartera"):
        loc = p.locator("a.tarjeta h3", has_text=t)
        if loc.count():
            r.apuntar(loc)
    r.hasta_frase(1)
    r.clic(p.locator("a.tarjeta", has_text="Informe para la contadora"), navega=True)
    r.mover(640, 360); r.pausa(1.0)
    r.apuntar(link(p, "Descargar en Excel")); r.pausa(0.8)
    r.bajar(450, 2.0)
    r.bajar(1000, 2.0)
    r.terminar()

    # 19 · Configuración
    r.empezar("19_configuracion")
    r.clic(menu(p, "Configuración"), navega=True)
    r.mover(500, 300); r.pausa(1.0)
    r.apuntar(p.get_by_text("Lectores por ruta"))
    r.apuntar(p.get_by_text("Parámetros del sistema"))
    r.hasta_frase(1)
    r.apuntar(p.get_by_text("Imágenes de la factura"))
    r.terminar()

    # 20 · Portal del usuario (en el celular)
    r.empezar("20_portal")
    f = telefono(p, "/portal/", "Para los usuarios", "Portal del usuario",
                 ["Consulta su saldo", "Descarga su factura", "Sin ir a la oficina"])
    r.escribir(f.locator("#codigo"), NUEVO["codigo"], retardo=0.12)
    r.escribir(f.locator("#documento"), NUEVO["documento"], retardo=0.08)
    r.clic(f.get_by_role("button", name="Consultar"))
    f.locator("h1", has_text=NUEVO["nombre"]).wait_for()
    r.pausa(1.5)
    r.rueda(350, pasos=10, espera=0.1)
    r.terminar()

    # 21 · Cierre en el tablero
    r.empezar("21_cierre")
    p.unroute(URL + "/__telefono")
    p.goto(URL + "/"); p.wait_for_load_state("networkidle")
    r.mover(640, 300)
    r.pausa(1.5)
    r.bajar(300, 2.0)
    r.terminar(extra=FINAL)


def servidor_activo():
    try:
        with socket.create_connection(("127.0.0.1", PUERTO), timeout=0.5):
            return True
    except OSError:
        return False


def arrancar_servidor():
    """Arranca la app sobre asdar_demo, solo para este PC (127.0.0.1)."""
    env = {**os.environ, "DB_NOMBRE": "asdar_demo", "PUERTO": str(PUERTO), "ESCUCHAR_EN": "127.0.0.1"}
    proc = subprocess.Popen([str(PROYECTO / ".venv" / "Scripts" / "python.exe"), "iniciar.py", "--servidor"],
                            cwd=PROYECTO, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if servidor_activo():
            return proc
        time.sleep(0.5)
    proc.terminate()
    raise SystemExit("No arrancó el servidor de la app en el puerto 8001.")


def foto_medidor(navegador):
    destino = SALIDA / "medidor_demo.png"
    if not destino.exists():
        pg = navegador.new_page(viewport={"width": 640, "height": 480})
        pg.set_content(f"<body style='margin:0'>{MEDIDOR_SVG}</body>")
        pg.screenshot(path=str(destino))
        pg.close()
    return destino


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-restaurar", action="store_true")
    ap.add_argument("--rapido", action="store_true", help="prueba sin video ni pausas")
    a = ap.parse_args()
    narracion = json.loads((SALIDA / "audio" / "narracion.json").read_text(encoding="utf-8"))
    if not a.sin_restaurar:
        restaurar()
    proc = None if servidor_activo() else arrancar_servidor()
    carpeta = SALIDA / "video_crudo"
    shutil.rmtree(carpeta, ignore_errors=True)
    SALIDA.mkdir(exist_ok=True)
    try:
        with sync_playwright() as pw:
            navegador = pw.chromium.launch(channel="msedge", headless=a.rapido,
                                           args=[f"--window-size={ANCHO + 16},{ALTO + 140}"])
            foto = foto_medidor(navegador)
            video = {} if a.rapido else {"record_video_dir": str(carpeta),
                                         "record_video_size": {"width": ANCHO, "height": ALTO}}
            ctx = navegador.new_context(viewport={"width": ANCHO, "height": ALTO}, locale="es-CO",
                                        geolocation=GPS_DEMO, permissions=["geolocation"],
                                        service_workers="block", **video)  # sin SW, para que las rutas apliquen
            ctx.add_init_script(CURSOR_JS)
            ctx.route(re.compile(r".*/(app-lecturas|portal)/.*"), dejar_enmarcar)
            page = ctx.new_page()
            r = Recorrido(page, narracion, rapido=a.rapido)  # el reloj arranca junto con la grabación
            page.on("dialog", lambda d: d.accept())  # los "¿Seguro?" de la app se aceptan
            print("Probando..." if a.rapido else "Grabando...")
            try:
                recorrido(r, foto)
            except Exception:
                page.screenshot(path=str(SALIDA / "error.png"))
                print(f"Falló en {r.escena_actual}; pantalla en salida/error.png")
                raise
            grabado = None if a.rapido else page.video
            ctx.close()
            navegador.close()
            if grabado:
                shutil.copy(grabado.path(), SALIDA / "grabacion.webm")
    finally:
        if proc:
            proc.terminate()
    if a.rapido:
        print("Prueba completa: todas las escenas funcionan.")
        return
    (SALIDA / "tiempos.json").write_text(json.dumps(r.tiempos, indent=2), encoding="utf-8")
    print(f"Grabación lista: {SALIDA / 'grabacion.webm'}  ({r.ahora():.0f} s)")


if __name__ == "__main__":
    main()

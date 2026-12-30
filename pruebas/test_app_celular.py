"""La app del celular y el buzón de la nube cuando el PC de la oficina está apagado."""
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
SW = RAIZ / "app" / "static" / "lecturas" / "sw.js"
BUZON = RAIZ / "nube" / "buzon.mjs"

SIMULACION = r"""
const fs = require('fs'), assert = require('assert');
global.importScripts = () => {};
const manejadores = {}, guardado = new Map();
global.self = { addEventListener: (n, f) => { manejadores[n] = f; } };
const clave = (r) => typeof r === 'string' ? r : r.url;
global.caches = { open: async () => ({ put: async (r, v) => guardado.set(clave(r), v) }),
                  match: async (r) => guardado.get(clave(r)) };
new Function(fs.readFileSync(process.argv[1], 'utf8'))();
const url = 'https://x.test/app-lecturas/';
async function abrir(red) {
  global.fetch = red;
  let r;
  manejadores.fetch({ request: { url, method: 'GET' }, respondWith: (p) => { r = p; } });
  const texto = await (await r).clone().text();
  await new Promise((ok) => setTimeout(ok, 5));
  return texto;
}
(async () => {
  assert.equal(await abrir(async () => new Response('app')), 'app');
  assert.equal(await abrir(async () => new Response('error 530', { status: 530 })), 'app');  // PC apagado
  assert.equal(await abrir(async () => { throw new Error('sin red'); }), 'app');             // sin señal, después
  assert.equal(await abrir(async () => new Response('app nueva')), 'app nueva');
})().catch((e) => { console.error(e); process.exit(1); });
"""


SIMULACION_BUZON = r"""
const assert = require('assert');
(async () => {
  const { default: buzon } = await import(require('url').pathToFileURL(process.argv[1]));
  const m = new Map(), espera = [];
  const env = { OFICINA: 'https://x.test', BUZON: {
    get: async (k) => m.get(k)?.value ?? null,
    getWithMetadata: async (k) => m.get(k) || { value: null, metadata: null },
    put: async (k, value, o = {}) => { m.set(k, { value, metadata: o.metadata }); },
    delete: async (k) => { m.delete(k); },
    list: async ({ prefix, limit }) => ({ keys: [...m.keys()].filter((k) => k.startsWith(prefix)).slice(0, limit).map((name) => ({ name })) }) } };
  const ctx = { waitUntil: (p) => espera.push(p) };
  const pedir = async (ruta, token, id, valor) => {
    const r = await buzon.fetch(new Request('https://x.test' + ruta, { method: valor ? 'POST' : 'GET', body: valor,
      headers: { Authorization: 'Bearer ' + token, 'X-Lectura': id || '' } }), env, ctx);
    await Promise.all(espera); return r;
  };
  const lecturas = () => [...m.keys()].filter((k) => k.startsWith('lectura:'));
  let recibidas = [], respuesta = { ok: true };
  const prendido = async (a, b) => {
    const q = new Request(a, b);
    if (q.headers.get('Authorization') !== 'Bearer ana') return Response.json({}, { status: 401 });
    if (q.method === 'GET') return Response.json({ lecturas: [] });
    recibidas.push(await q.text()); return Response.json({ resultados: [respuesta] });
  };
  const apagado = async () => new Response('error 530', { status: 530 });

  global.fetch = prendido;
  assert.equal((await pedir('/api/ruta', 'ana')).status, 200);
  assert.equal((await pedir('/api/ruta', 'intruso')).status, 401);
  global.fetch = apagado;
  assert.equal((await pedir('/api/lecturas', 'intruso', '7', 'x')).status, 503);  // desconocido: no se guarda
  assert.equal((await pedir('/api/ruta', 'ana')).status, 503);
  const r = await pedir('/api/lecturas', 'ana', '7', 'vieja');
  assert.equal(r.status, 202); assert.equal((await r.json()).en_nube, true);
  await pedir('/api/lecturas', 'ana', '7', 'corregida');
  await pedir('/api/lecturas', 'ana', '8', 'otra');
  await buzon.scheduled({}, env);
  assert.equal(lecturas().length, 2);  // sigue apagado: no se pierde nada
  global.fetch = prendido;
  await buzon.scheduled({}, env);
  assert.deepEqual(recibidas, ['corregida', 'otra']); assert.equal(lecturas().length, 0);
  global.fetch = apagado; await pedir('/api/lecturas', 'ana', '9', 'mala');
  global.fetch = prendido; respuesta = { ok: false }; await buzon.scheduled({}, env);
  assert.equal(lecturas().length, 0); assert([...m.keys()].some((k) => k.startsWith('rechazada:')));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(not shutil.which("node"), reason="necesita node")
@pytest.mark.parametrize("simulacion, archivo", [(SIMULACION, SW), (SIMULACION_BUZON, BUZON)],
                         ids=["app_guardada", "buzon_nube"])
def test_pc_apagado(simulacion, archivo):
    r = subprocess.run(["node", "-e", simulacion, str(archivo)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_celular_confirma_lectura_ya_aprobada(app):
    """La nube la entregó y la oficina la aprobó antes de que el celular se enterara."""
    from app import db
    from app.servicios import ErrorNegocio
    from app.servicios.lecturas import registrar_lectura
    with app.test_request_context():
        l = db.uno("""SELECT l.* FROM lectura l JOIN periodo pe ON pe.id = l.periodo_id
                      WHERE l.estado = 'aprobada' AND l.lectura_actual IS NOT NULL LIMIT 1""")
        igual = dict(novedad=l["novedad"], observacion=l["observacion"], origen="app")
        assert registrar_lectura(l["id"], l["lectura_actual"], **igual)[0] == l["consumo"]
        with pytest.raises(ErrorNegocio):
            registrar_lectura(l["id"], l["lectura_actual"] + 1, **igual)
        assert db.uno("SELECT * FROM lectura WHERE id = %s", (l["id"],)) == l

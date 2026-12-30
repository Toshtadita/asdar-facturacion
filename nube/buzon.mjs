/* Buzón de lecturas (Cloudflare Worker): va entre el celular y el PC de la oficina.
 * PC prendido: pasa todo derecho. PC apagado: guarda la lectura y cada 2 minutos intenta entregarla.
 * El celular conserva su copia hasta que la oficina confirme, así que el buzón nunca es la única copia. */
const DIA = 86400;
const MAXIMO = 7 * 1024 * 1024; // la oficina acepta fotos de hasta 5 MB (en base64 pesan un tercio más)

const json = (datos, status) => Response.json(datos, { status, headers: { 'Cache-Control': 'no-store' } });

async function huella(token) {
  const h = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export default {
  async fetch(req, env, ctx) {
    if (Number(req.headers.get('Content-Length')) > MAXIMO) return json({ error: 'La foto es muy pesada.' }, 413);
    const cuerpo = req.method === 'POST' ? await req.arrayBuffer() : undefined;
    let r = null;
    try { r = await fetch(new Request(req, { body: cuerpo })); } catch { /* sin conexión con la oficina */ }

    const { pathname } = new URL(req.url);
    const token = (req.headers.get('Authorization') || '').replace(/^Bearer /, '');
    const sesion = token && 'sesion:' + await huella(token);
    if (r && r.status < 500) {
      // Solo se le recibe al buzón a quien la oficina ya reconoció: así nadie más puede llenarlo
      if (sesion && r.status === 401) ctx.waitUntil(env.BUZON.delete(sesion));
      else if (sesion && r.ok && pathname === '/api/ruta' && !(await env.BUZON.get(sesion)))
        ctx.waitUntil(env.BUZON.put(sesion, '1', { expirationTtl: 30 * DIA }));
      return r;
    }
    const id = req.headers.get('X-Lectura') || '';
    if (req.method === 'POST' && pathname === '/api/lecturas' && /^\d{1,12}$/.test(id) && cuerpo.byteLength <= MAXIMO
        && sesion && await env.BUZON.get(sesion)) {
      // Una llave por lectura: si el lector la corrige antes de entregarla, queda solo la última
      await env.BUZON.put(`lectura:${sesion.slice(7, 23)}:${id}`, cuerpo, { metadata: { token }, expirationTtl: 60 * DIA });
      return json({ en_nube: true }, 202);
    }
    return json({ error: 'El PC de la oficina está apagado o sin internet. Lo que haya guardado sigue en el celular.' }, 503);
  },

  async scheduled(_evento, env) {
    // shortcut: 40 por vuelta (el plan gratis permite 50 conexiones); subir si pasan de unas 1.000 lecturas al día
    const { keys } = await env.BUZON.list({ prefix: 'lectura:', limit: 40 });
    for (const { name } of keys) {
      const { value, metadata } = await env.BUZON.getWithMetadata(name, 'arrayBuffer');
      if (!value) continue; // ya se entregó
      let r;
      try {
        r = await fetch(env.OFICINA + '/api/lecturas', {
          method: 'POST', body: value,
          headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + metadata.token },
        });
      } catch { return; }
      if (r.status >= 500) return; // sigue apagado: se intenta en la próxima vuelta
      const ok = r.ok && (await r.json()).resultados?.[0]?.ok;
      // La que la oficina rechaza no se bota ni traba la fila: el celular le muestra el motivo al lector
      if (!ok) await env.BUZON.put(name.replace('lectura:', 'rechazada:'), value, { expirationTtl: 60 * DIA });
      await env.BUZON.delete(name);
    }
  },
};

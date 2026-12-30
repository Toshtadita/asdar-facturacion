/* Service worker: guarda la app en el celular para que abra SIN internet.
 * Requiere HTTPS (o localhost). Por eso en la oficina se publica con Cloudflare Tunnel. */
importScripts('envio.js');

const VERSION = 'asdar-lecturas-v8';
const ARCHIVOS = ['./', 'index.html', 'envio.js', 'app.js', 'app.css', 'manifest.json', 'simbolo.png', 'icono-192.png',
  'montserrat-latin-700-normal.woff2', 'montserrat-latin-800-normal.woff2'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(ARCHIVOS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith('/api/') || e.request.method !== 'GET') return; // los datos nunca se cachean
  // Primero la red (para tener la versión nueva) y si no hay señal, lo guardado
  const guardado = () => caches.match(e.request).then((r) => r || caches.match('index.html'));
  e.respondWith(
    fetch(e.request).then((r) => {
      // PC de la oficina apagado: Cloudflare responde su página de error. No se guarda ni se muestra.
      if (!r.ok) return guardado().then((g) => g || r);
      const copia = r.clone();
      caches.open(VERSION).then((c) => c.put(e.request, copia));
      return r;
    }).catch(guardado)
  );
});

// Volvió la señal y la app está cerrada: envía lo que quedó pendiente. Si falla, el celular lo reintenta después.
self.addEventListener('sync', (e) => { if (e.tag === 'enviar-lecturas') e.waitUntil(enviarPendientes()); });

async function enviarPendientes() {
  const token = await BD.leer('token'), usuario = await BD.leer('usuario');
  if (!token) return;
  for (const l of (await BD.todas()).filter((x) => x.pendiente && !x.en_nube)) {
    const res = await enviarUna(l, token);
    const ahora = (await BD.todas()).find((x) => x.id === l.id);
    if (!ahora?.pendiente || ahora.tomada_en !== l.tomada_en) continue; // cambió mientras se enviaba
    marcarEnviada(ahora, res, usuario?.id);
    await BD.guardar(ahora);
  }
}

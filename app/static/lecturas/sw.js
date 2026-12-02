/* Service worker: guarda la app en el celular para que abra SIN internet.
 * Requiere HTTPS (o localhost). Por eso en la oficina se publica con Cloudflare Tunnel. */
const VERSION = 'asdar-lecturas-v5';
const ARCHIVOS = ['./', 'index.html', 'app.js', 'app.css', 'manifest.json', 'simbolo.png', 'icono-192.png',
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
  e.respondWith(
    fetch(e.request).then((r) => {
      const copia = r.clone();
      caches.open(VERSION).then((c) => c.put(e.request, copia));
      return r;
    }).catch(() => caches.match(e.request).then((r) => r || caches.match('index.html')))
  );
});

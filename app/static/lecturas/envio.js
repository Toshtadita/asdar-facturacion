/* Lo que comparten la app (app.js) y el envío en segundo plano (sw.js): la base del celular y cómo se envía una lectura. */
'use strict';

const API = '/api';

// ---------- Base de datos local (IndexedDB) ----------
const BD = {
  abrir() {
    return new Promise((ok, mal) => {
      const r = indexedDB.open('asdar-lecturas', 1);
      r.onupgradeneeded = () => {
        const db = r.result;
        db.createObjectStore('lecturas', { keyPath: 'id' });
        db.createObjectStore('config');
      };
      r.onsuccess = () => ok(r.result);
      r.onerror = () => mal(r.error);
    });
  },
  async tx(tienda, modo, fn) {
    const db = await this.abrir();
    return new Promise((ok, mal) => {
      const t = db.transaction(tienda, modo);
      const res = fn(t.objectStore(tienda));
      t.oncomplete = () => ok(res instanceof IDBRequest ? res.result : res);
      t.onerror = () => mal(t.error);
    });
  },
  todas() { return this.tx('lecturas', 'readonly', (s) => s.getAll()); },
  guardar(l) { return this.tx('lecturas', 'readwrite', (s) => s.put(l)); },
  async reemplazar(lista) {
    return this.tx('lecturas', 'readwrite', (s) => { s.clear(); lista.forEach((l) => s.put(l)); });
  },
  leer(k) { return this.tx('config', 'readonly', (s) => s.get(k)); },
  escribir(k, v) { return this.tx('config', 'readwrite', (s) => s.put(v, k)); },
};

// ---------- Enviar una lectura ----------
async function enviarUna(l, token) {
  const r = await fetch(API + '/lecturas', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token, 'X-Lectura': String(l.id) },
    body: JSON.stringify({ lecturas: [{
      id: l.id, lectura_actual: l.lectura_actual, novedad: l.novedad, observacion: l.observacion,
      foto: l.foto, latitud: l.latitud, longitud: l.longitud, tomada_en: l.tomada_en,
      motivo_correccion: l.editar ? l.motivo_correccion : null,
    }] }),
  });
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) throw Object.assign(new Error(datos.error || 'Sesión vencida'), { sesion: true });
  if (datos.en_nube) return datos;
  if (!r.ok || !datos.resultados) throw new Error(datos.error || 'Error del servidor');
  return datos.resultados[0];
}
// En la nube: sigue pendiente en el celular (con su foto) hasta que la oficina confirme que la tiene
function marcarEnviada(l, res, usuarioId) {
  if (res.en_nube) l.en_nube = true;
  else if (res.ok) Object.assign(l, { pendiente: false, en_nube: false, estado: 'registrada', foto: null, lector_id: l.lector_id || usuarioId,
                                      correcciones: (l.correcciones || 0) + (l.editar ? 1 : 0), editar: false });
  else l.en_nube = false; // la oficina la rechazó: vuelve a verse como "sin enviar"
}

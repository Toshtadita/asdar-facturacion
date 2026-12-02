/* ASDAR Lecturas — app para el celular que funciona SIN señal.
 *
 * Cómo funciona:
 *  1. Con internet: el lector entra y descarga su ruta (se guarda en el celular, en IndexedDB).
 *  2. Sin internet: toma lecturas, fotos y GPS; todo queda guardado en el celular.
 *  3. Cuando vuelve la señal: "Enviar lecturas" las sube al sistema de la oficina.
 */
'use strict';

const API = '/api';
const $ = (id) => document.getElementById(id);
let estado = { lecturas: [], ajustes: { factor_consumo_alto: 2, consumo_minimo_alerta: 10 }, periodo: null, actual: null, foto: null, gps: null };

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

// ---------- Utilidades ----------
function aviso(texto, ms = 2600) {
  const a = $('aviso'); a.textContent = texto; a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => (a.hidden = true), ms);
}
function mostrar(vista) {
  ['v-login', 'v-lista', 'v-detalle'].forEach((v) => ($(v).hidden = v !== vista));
  window.scrollTo(0, 0);
}
async function llamar(ruta, opciones = {}) {
  const token = await BD.leer('token');
  const r = await fetch(API + ruta, {
    ...opciones,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) },
  });
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) throw Object.assign(new Error(datos.error || 'Sesión vencida'), { sesion: true });
  if (!r.ok) throw new Error(datos.error || 'Error del servidor');
  return datos;
}
function actualizarRed() { $('red').classList.toggle('sin', !navigator.onLine); $('red').title = navigator.onLine ? 'Con conexión' : 'Sin conexión'; }

// Mismas reglas que el sistema de la oficina (app/core/lecturas.py)
function evaluar(l, actual, novedad) {
  if (actual === null) return { consumo: null, alerta: 'Sin lectura: se facturará por promedio' };
  const consumo = actual - l.lectura_anterior;
  const factor = Number(estado.ajustes.factor_consumo_alto || 2);
  const minimo = Number(estado.ajustes.consumo_minimo_alerta || 10);
  const alertas = [];
  if (consumo < 0) alertas.push(`Error: es menor que la lectura anterior (${l.lectura_anterior} m³). Revise el número.`);
  else if (consumo === 0) alertas.push('Consumo 0. ¿Predio desocupado?');
  else if (l.promedio && consumo >= minimo && consumo > factor * l.promedio) alertas.push(`Consumo muy alto (promedio ${l.promedio} m³). ¿Posible fuga? Tome foto.`);
  else if (!l.promedio && consumo >= minimo * 4) alertas.push('Consumo muy alto. Tome foto.');
  if (novedad && novedad !== 'ninguna') alertas.push('Con novedad');
  return { consumo, alerta: alertas.join(' ') || null };
}

// ---------- Inicio de sesión ----------
async function entrar() {
  $('l-error').textContent = '';
  $('b-entrar').disabled = true;
  try {
    const r = await llamar('/login', { method: 'POST', body: JSON.stringify({ usuario: $('l-usuario').value, clave: $('l-clave').value }) });
    await BD.escribir('token', r.token);
    await BD.escribir('nombre', r.nombre);
    $('l-clave').value = '';
    await descargar();
    await iniciarLista();
  } catch (e) {
    $('l-error').textContent = navigator.onLine ? e.message : 'Necesita internet para entrar la primera vez.';
  } finally { $('b-entrar').disabled = false; }
}

// ---------- Descargar ruta ----------
async function descargar() {
  const locales = await BD.todas();
  const pendientes = locales.filter((l) => l.pendiente);
  if (pendientes.length && !confirm(`Tiene ${pendientes.length} lecturas sin enviar. Se conservarán. ¿Descargar la ruta de nuevo?`)) return;
  const r = await llamar('/ruta');
  if (!r.periodo) { aviso(r.mensaje || 'No hay periodo abierto', 4000); }
  const porId = Object.fromEntries(pendientes.map((l) => [l.id, l]));
  const nuevas = (r.lecturas || []).map((l) => porId[l.id] ? { ...l, ...porId[l.id], pendiente: true } : l);
  await BD.reemplazar(nuevas);
  await BD.escribir('periodo', r.periodo);
  await BD.escribir('ajustes', r.ajustes || {});
  await BD.escribir('descargado', r.descargado);
  await BD.escribir('usuario', r.usuario || null);
  aviso(`Ruta descargada: ${nuevas.length} predios`);
}

// ---------- Lista ----------
async function iniciarLista() {
  estado.lecturas = (await BD.todas()).sort((a, b) => a.ruta_id - b.ruta_id || a.orden_ruta - b.orden_ruta);
  estado.periodo = await BD.leer('periodo');
  estado.ajustes = (await BD.leer('ajustes')) || estado.ajustes;
  estado.usuario = (await BD.leer('usuario')) || null;
  const nombre = await BD.leer('nombre');
  $('subtitulo').textContent = nombre ? `Lector: ${nombre}` : 'Toma de lecturas';
  const rutas = [...new Map(estado.lecturas.map((l) => [l.ruta_id, l.ruta])).entries()];
  const sel = $('f-ruta'); const previa = sel.value;
  sel.innerHTML = '<option value="">Todas las rutas</option>' + rutas.map(([id, n]) => `<option value="${id}">${n}</option>`).join('');
  sel.value = previa;
  const descargado = await BD.leer('descargado');
  $('r-periodo').textContent = estado.periodo ? 'Periodo ' + estado.periodo.periodo : 'Sin periodo abierto';
  $('r-descarga').textContent = descargado ? 'Descargada ' + new Date(descargado).toLocaleString('es-CO') : '';
  pintarLista();
  mostrar('v-lista');
}

function hecha(l) { return l.estado !== 'pendiente' || l.pendiente; }

function pintarLista() {
  const ruta = $('f-ruta').value, filtro = $('f-estado').value, q = $('f-buscar').value.trim().toLowerCase();
  const total = estado.lecturas.length, hechas = estado.lecturas.filter(hecha).length;
  $('r-total').textContent = total; $('r-hechas').textContent = hechas;
  $('r-pend').textContent = estado.lecturas.filter((l) => l.pendiente).length;
  $('r-barra').style.width = total ? (100 * hechas / total) + '%' : '0';
  const items = estado.lecturas.filter((l) =>
    (!ruta || String(l.ruta_id) === ruta) &&
    (filtro === 'todas' || (filtro === 'faltan' ? !hecha(l) : hecha(l))) &&
    (!q || [l.codigo, l.nombre, l.direccion, l.numero_serie].join(' ').toLowerCase().includes(q)));
  $('lista').innerHTML = items.map((l) => {
    let est = '<span class="pend">Falta</span>';
    if (l.pendiente) est = `<span class="${l.alerta_local ? 'alerta' : 'pend'}">${l.lectura_actual ?? '—'}<br>sin enviar</span>`;
    else if (l.estado === 'aprobada') est = `<span class="ok">✓ ${l.lectura_actual ?? '—'}<br>aprobada</span>`;
    else if (l.estado !== 'pendiente') est = `<span class="ok">✓ ${l.lectura_actual ?? '—'}${l.correcciones ? '<br>corregida' : ''}</span>`;
    return `<li data-id="${l.id}"><span class="orden">${l.orden_ruta}</span>
      <span class="info"><b>${esc(l.codigo)} · ${esc(l.nombre)}</b><small>${esc(l.direccion)} · Med. ${esc(l.numero_serie)}</small></span>
      <span class="estado">${est}</span></li>`;
  }).join('') || '<li class="suave">No hay predios con este filtro.</li>';
}
function esc(t) { return String(t ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

// ---------- Detalle ----------
function abrir(id) {
  const l = estado.lecturas.find((x) => x.id === id);
  if (!l) return;
  estado.actual = l; estado.foto = l.foto || null; estado.gps = null;
  $('d-ruta').textContent = `${l.ruta} · #${l.orden_ruta}`;
  $('d-nombre').textContent = l.nombre; $('d-direccion').textContent = l.direccion;
  $('d-codigo').textContent = l.codigo; $('d-medidor').textContent = l.numero_serie;
  $('d-anterior').textContent = l.lectura_anterior + ' m³'; $('d-promedio').textContent = (l.promedio || '—') + ' m³';
  $('d-actual').value = l.lectura_actual ?? ''; $('d-novedad').value = l.novedad || 'ninguna'; $('d-obs').value = l.observacion || '';
  $('d-prev').hidden = !estado.foto; if (estado.foto) $('d-prev').src = estado.foto;
  $('d-error').textContent = ''; $('d-gps').textContent = 'Buscando ubicación…';
  $('d-motivo').value = l.motivo_correccion || '';
  // Lectura ya enviada: se ve bloqueada. Se corrige con "Editar" (nunca se registra dos veces)
  const enviada = l.estado !== 'pendiente' && !l.pendiente;
  const puedeEditar = l.estado === 'registrada' && (!estado.usuario || !l.lector_id || l.lector_id === estado.usuario.id
                                                    || estado.usuario.rol !== 'lector');
  estado.editando = !!l.editar;
  $('d-bloqueo').hidden = !enviada;
  $('d-bloqueo').className = 'bloqueo' + (l.estado === 'aprobada' ? ' aprobada' : '');
  $('d-bloqueo-texto').textContent = l.estado === 'aprobada'
    ? `Lectura aprobada en la oficina (${l.lectura_actual ?? 'sin lectura'}). Si hay un error, avise a la oficina.`
    : puedeEditar ? `Ya enviada: ${l.lectura_actual ?? 'sin lectura'} m³. Si se equivocó, puede corregirla.`
                  : `Esta lectura ya la registró otro lector (${l.lectura_actual ?? 'sin lectura'}). Si hay un error, avise a la oficina.`;
  $('b-editar').hidden = !puedeEditar;
  bloquearFormulario(enviada);
  $('d-motivo-caja').hidden = !l.editar;
  $('b-guardar').textContent = l.editar ? 'Guardar corrección' : 'Guardar lectura';
  revisar();
  mostrar('v-detalle');
  if (!enviada) $('d-actual').focus();
  if (navigator.geolocation) {
    navigator.geolocation.getCurrentPosition(
      (p) => { estado.gps = { lat: +p.coords.latitude.toFixed(6), lng: +p.coords.longitude.toFixed(6) }; $('d-gps').textContent = `📍 Ubicación registrada (±${Math.round(p.coords.accuracy)} m)`; },
      () => { $('d-gps').textContent = 'Sin ubicación (active el GPS si es posible)'; },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
  } else $('d-gps').textContent = '';
}

function bloquearFormulario(bloquear) {
  for (const id of ['d-actual', 'd-novedad', 'd-obs', 'd-foto']) $(id).disabled = bloquear;
  $('b-guardar').hidden = bloquear;
  $('b-foto').classList.toggle('apagado', bloquear);
}

function empezarEdicion() {
  estado.editando = true;
  $('d-bloqueo').hidden = true;
  bloquearFormulario(false);
  $('d-motivo-caja').hidden = false;
  $('b-guardar').textContent = 'Guardar corrección';
  $('d-actual').focus(); $('d-actual').select();
}

function revisar() {
  const l = estado.actual; const v = $('d-actual').value.trim();
  const actual = v === '' ? null : parseInt(v, 10);
  const { consumo, alerta } = evaluar(l, actual, $('d-novedad').value);
  const c = $('d-consumo');
  if (actual === null) { c.className = 'consumo'; return { actual, consumo, alerta }; }
  c.className = 'consumo ' + (alerta ? 'raro' : 'normal');
  c.textContent = `Consumo: ${consumo} m³` + (alerta ? ' — ' + alerta : ' ✓');
  return { actual, consumo, alerta };
}

// Reduce la foto a ~1280 px para que pese poco y se envíe rápido
function comprimir(archivo) {
  return new Promise((ok, mal) => {
    const img = new Image();
    img.onload = () => {
      const max = 1280, k = Math.min(1, max / Math.max(img.width, img.height));
      const cv = document.createElement('canvas'); cv.width = img.width * k; cv.height = img.height * k;
      cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
      URL.revokeObjectURL(img.src);
      ok(cv.toDataURL('image/jpeg', 0.7));
    };
    img.onerror = mal;
    img.src = URL.createObjectURL(archivo);
  });
}

async function guardar() {
  const l = estado.actual; const { actual, alerta } = revisar(); const novedad = $('d-novedad').value;
  $('d-error').textContent = '';
  if (actual === null && novedad === 'ninguna') { $('d-error').textContent = 'Escriba la lectura o indique la novedad.'; return; }
  const motivo = $('d-motivo').value.trim();
  const corrigiendo = estado.editando || l.editar;
  if (corrigiendo && motivo.length < 4) { $('d-error').textContent = 'Escriba el motivo de la corrección.'; $('d-motivo').focus(); return; }
  if (actual !== null && actual < l.lectura_anterior) {
    $('d-error').textContent = `La lectura ${actual} es menor que la lectura anterior (${l.lectura_anterior} m³). Revise el número del medidor.`;
    return;
  }
  if (alerta && !estado.foto && actual !== null && !confirm('Esta lectura tiene una alerta y no tiene foto. ¿Guardar sin foto?')) return;
  Object.assign(l, {
    lectura_actual: actual, novedad, observacion: $('d-obs').value.trim(), foto: estado.foto,
    latitud: estado.gps?.lat ?? l.latitud ?? null, longitud: estado.gps?.lng ?? l.longitud ?? null,
    tomada_en: new Date().toISOString(), pendiente: true, alerta_local: alerta,
    editar: corrigiendo || false, motivo_correccion: corrigiendo ? motivo : null,
  });
  estado.editando = false; $('b-guardar').textContent = 'Guardar lectura';
  await BD.guardar(l);
  aviso(corrigiendo ? 'Corrección guardada ✓' : 'Lectura guardada en el celular ✓');
  // Pasa al siguiente predio de la misma ruta que falte
  const siguiente = estado.lecturas.find((x) => x.ruta_id === l.ruta_id && x.orden_ruta > l.orden_ruta && !hecha(x));
  if (siguiente) abrir(siguiente.id); else { pintarLista(); mostrar('v-lista'); }
  if (navigator.onLine) enviar(true);
}

// ---------- Enviar ----------
let enviando = false;
async function enviar(silencioso = false) {
  if (enviando) return;
  const pendientes = estado.lecturas.filter((l) => l.pendiente);
  if (!pendientes.length) { if (!silencioso) aviso('No hay lecturas por enviar'); return; }
  if (!navigator.onLine) { if (!silencioso) aviso('Sin conexión. Se enviarán cuando haya señal.'); return; }
  enviando = true; $('b-enviar').disabled = true;
  let ok = 0, fallas = [];
  try {
    for (let i = 0; i < pendientes.length; i += 10) { // de a 10 para no enviar paquetes muy pesados
      const lote = pendientes.slice(i, i + 10).map((l) => ({
        id: l.id, lectura_actual: l.lectura_actual, novedad: l.novedad, observacion: l.observacion,
        foto: l.foto, latitud: l.latitud, longitud: l.longitud, tomada_en: l.tomada_en,
        motivo_correccion: l.editar ? l.motivo_correccion : null,
      }));
      const r = await llamar('/lecturas', { method: 'POST', body: JSON.stringify({ lecturas: lote }) });
      for (const res of r.resultados) {
        const l = estado.lecturas.find((x) => x.id === res.id);
        if (res.ok) {
          ok++;
          Object.assign(l, { pendiente: false, estado: 'registrada', foto: null, lector_id: l.lector_id || estado.usuario?.id,
                             correcciones: (l.correcciones || 0) + (l.editar ? 1 : 0), editar: false });
          await BD.guardar(l);
        }
        else fallas.push(`${l?.codigo}: ${res.error}`);
      }
    }
    if (!silencioso || fallas.length) aviso(`Enviadas ${ok} lecturas` + (fallas.length ? `. No se pudieron enviar ${fallas.length}: ${fallas[0]}` : ' ✓'), 5000);
  } catch (e) {
    if (e.sesion) { aviso('Su sesión venció. Entre de nuevo (las lecturas siguen guardadas).', 5000); mostrar('v-login'); }
    else if (!silencioso) aviso('No se pudo enviar: ' + e.message, 4000);
  } finally { enviando = false; $('b-enviar').disabled = false; pintarLista(); }
}

// ---------- Eventos ----------
$('b-entrar').onclick = entrar;
$('b-editar').onclick = empezarEdicion;
$('l-clave').addEventListener('keydown', (e) => e.key === 'Enter' && entrar());
$('b-descargar').onclick = async () => { try { await descargar(); await iniciarLista(); } catch (e) { if (e.sesion) mostrar('v-login'); aviso(navigator.onLine ? e.message : 'Necesita señal para descargar la ruta', 4000); } };
$('b-enviar').onclick = () => enviar(false);
$('f-ruta').onchange = $('f-estado').onchange = pintarLista;
$('f-buscar').oninput = pintarLista;
$('lista').onclick = (e) => { const li = e.target.closest('li[data-id]'); if (li) abrir(Number(li.dataset.id)); };
$('b-volver').onclick = () => { pintarLista(); mostrar('v-lista'); };
$('d-actual').oninput = revisar; $('d-novedad').onchange = revisar;
$('b-foto').onclick = () => $('d-foto').click();
$('d-foto').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  try { estado.foto = await comprimir(f); $('d-prev').src = estado.foto; $('d-prev').hidden = false; } catch { aviso('No se pudo leer la foto'); }
};
$('b-guardar').onclick = guardar;
$('b-salir').onclick = async (e) => {
  e.preventDefault();
  if (estado.lecturas.some((l) => l.pendiente) && !confirm('Hay lecturas sin enviar. Si cierra sesión seguirán guardadas, pero envíelas pronto. ¿Salir?')) return;
  await BD.escribir('token', null); mostrar('v-login');
};
window.addEventListener('online', () => { actualizarRed(); enviar(true); });
window.addEventListener('offline', actualizarRed);

// ---------- Arranque ----------
(async function () {
  actualizarRed();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js', { scope: './' }).catch(() => {});
  const token = await BD.leer('token');
  if (token) await iniciarLista(); else mostrar('v-login');
})();

# Video demo de ASDAR Facturación

Genera `demo-asdar.mp4` (1280x720, ~8 min): un recorrido por **cada pestaña** de la app, incluida la
app del lector en el celular y el portal del usuario. Usa **solo la base `asdar_demo`** (datos
inventados); nunca toca `asdar_facturacion`.

| Archivo | Qué hace |
|---|---|
| `GUION.md` | El guion: 21 capítulos. `Título:` es el título dorado de cada capítulo; las líneas `>` son la narración y los subtítulos. |
| `preparar_demo.py` | Simula el trabajo del mes que no sale en cámara (lecturas tomadas y aprobadas). Ya se corrió; su resultado está en `respaldos/asdar_demo_listo.sql`. |
| `restaurar_demo.py` | Deja `asdar_demo` igual que un respaldo, para repetir la toma. |
| `narrar.py` | Paso 5: voz de cada escena + tiempos de cada frase. Si falta un audio, estima su duración para poder grabar igual. |
| `grabar.py` | Paso 4: restaura la base, arranca la app en el puerto 8001 (solo este PC) y graba con Playwright. La app del celular se muestra dentro de un teléfono dibujado (con GPS simulado y una foto de ejemplo del medidor). |
| `unir.py` | Paso 6: FFmpeg mezcla voz, títulos de capítulo, subtítulos y video en `demo-asdar.mp4`. |
| `fuentes/` | Montserrat y Source Sans 3 (las mismas de la app, licencia OFL) en TTF para los títulos y subtítulos. |

## Volver a generar el video (PowerShell, desde esta carpeta)

```powershell
.venv\Scripts\python.exe narrar.py --motor archivos
.venv\Scripts\python.exe grabar.py --rapido
.venv\Scripts\python.exe grabar.py
.venv\Scripts\python.exe unir.py
```

`--rapido` prueba todo el recorrido en un minuto, sin video: si algo de la app cambió, falla ahí y deja
la pantalla en `salida/error.png`. Mientras graba de verdad se abre una ventana de Edge: no la toque.
Al terminar, si quiere dejar `asdar_demo` como estaba, corra
`.venv\Scripts\python.exe restaurar_demo.py respaldos\asdar_demo_original.sql`.

## Voz: ElevenLabs

La voz es "Claudia Isabel – Warm Colombian Narrator" (modelo eleven_multilingual_v2): un audio por
escena en `salida/elevenlabs2/`, con el nombre de la escena (`01_intro.mp3`, `05_nuevo.mp3`...).
Si cambia una frase del guion hay que generar de nuevo ese audio, reemplazar el archivo y volver a
correr los cuatro pasos (la grabación se ajusta al largo de cada voz).

Si falta algún audio, `narrar.py` lo estima y el video sale con subtítulos pero sin voz en esa escena.

## Voz: Azure (Salomé, Colombia)

`narrar.py --motor azure` usa Azure Speech, voz `es-CO-SalomeNeural`. El plan gratis (F0) da 500.000
caracteres al mes y el guion completo usa unos 6.000. Hay que poner la clave y la región en el `.env`
del proyecto (ese archivo no se sube a git):

```
AZURE_VOZ_CLAVE=...
AZURE_VOZ_REGION=eastus
```

## Nota sobre edge-tts

En la red donde se hizo, un filtro de contenido (FlashStart "WebFilter") intercepta
`speech.platform.bing.com`; por eso se usa ElevenLabs. `narrar.py --motor edge` sigue disponible para otra red.

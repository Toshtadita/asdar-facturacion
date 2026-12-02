"""Paso 5: genera la narración (una pista WAV por escena) a partir de GUION.md.

Cada frase se sintetiza por separado y luego se unen con una pausa corta. Así se sabe el instante
exacto en que empieza y termina cada frase, y los subtítulos quedan sincronizados.

    python narrar.py                                   # edge-tts, voz es-CO-SalomeNeural (necesita internet)
    python narrar.py --voz es-CO-GonzaloNeural
    python narrar.py --motor windows                   # voz de Windows sin internet (provisional)

Salida: salida/audio/<escena>.wav y salida/audio/narracion.json (duraciones y tiempos de cada frase).
"""
import argparse
import asyncio
import json
import re
import ssl
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg

AQUI = Path(__file__).resolve().parent
AUDIO = AQUI / "salida" / "audio"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
PAUSA_ENTRE_FRASES = 0.35  # segundos de silencio entre una frase y la siguiente
TASA = 48000               # todo el audio se lleva a 48 kHz mono, 16 bits
CARACTERES_POR_SEGUNDO = 12.5  # ritmo medido de la voz de ElevenLabs, para estimar audios que faltan


def leer_guion():
    """Devuelve [{'id': '01_intro', 'frases': [...]}, ...] leyendo las líneas '> ' de cada '## NN nombre'."""
    escenas, actual = [], None
    for linea in (AQUI / "GUION.md").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^##\s+(\d+)\s+(\w+)", linea):
            actual = {"id": f"{m[1]}_{m[2]}", "frases": [], "titulo": "", "bajada": ""}
            escenas.append(actual)
        elif actual and linea.startswith("Título:"):
            actual["titulo"], _, actual["bajada"] = (x.strip() for x in linea[7:].partition("|"))
        elif actual and linea.startswith(">"):
            texto = linea[1:].strip()
            # Una línea puede tener varias oraciones: se separan para que cada subtítulo sea corto
            actual["frases"] += [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto) if f.strip()]
    return escenas


def a_wav(origen, destino):
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(origen),
                    "-ac", "1", "-ar", str(TASA), "-sample_fmt", "s16", str(destino)], check=True)


def duracion(ruta):
    with wave.open(str(ruta)) as w:
        return w.getnframes() / w.getframerate()


# ---------- Motores de voz ----------

def contexto_ssl():
    """Verifica HTTPS con el almacén de certificados de Windows (si hay truststore); si no, con certifi."""
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return None


async def frase_edge(texto, destino, voz, velocidad):
    import edge_tts
    import edge_tts.communicate
    ctx = contexto_ssl()
    if ctx:
        edge_tts.communicate.SSL_CTX = ctx
    mp3 = destino.with_suffix(".mp3")
    await edge_tts.Communicate(texto, voz, rate=velocidad).save(str(mp3))
    a_wav(mp3, destino)
    mp3.unlink()


def frase_azure(texto, destino, voz, velocidad):
    """Azure Speech (REST). La clave y la región van en el .env del proyecto: AZURE_VOZ_CLAVE y AZURE_VOZ_REGION."""
    import urllib.error
    import urllib.request
    from xml.sax.saxutils import escape
    from restaurar_demo import leer_env
    env = leer_env()
    if not env.get("AZURE_VOZ_CLAVE") or not env.get("AZURE_VOZ_REGION"):
        raise SystemExit("Falta AZURE_VOZ_CLAVE o AZURE_VOZ_REGION en el archivo .env del proyecto.")
    ssml = (f"<speak version='1.0' xml:lang='es-CO'><voice name='{voz}'><prosody rate='{velocidad}'>"
            f"{escape(texto)}</prosody></voice></speak>")
    pedido = urllib.request.Request(
        f"https://{env['AZURE_VOZ_REGION']}.tts.speech.microsoft.com/cognitiveservices/v1",
        data=ssml.encode("utf-8"), method="POST",
        headers={"Ocp-Apim-Subscription-Key": env["AZURE_VOZ_CLAVE"], "Content-Type": "application/ssml+xml",
                 "X-Microsoft-OutputFormat": "riff-48khz-16bit-mono-pcm", "User-Agent": "narrar-demo"})
    try:
        with urllib.request.urlopen(pedido, timeout=60, context=contexto_ssl()) as r:
            destino.write_bytes(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Azure respondió {e.code}: " + {401: "la clave o la región no coinciden.",
                                                          429: "demasiadas peticiones; espere un minuto."}
                         .get(e.code, "revise la cuenta de Azure.")) from None


def frase_windows(texto, destino, voz, velocidad):
    """Voz instalada en Windows (System.Speech). No usa internet."""
    rate = {"-10%": -1, "-5%": 0, "+0%": 0}.get(velocidad, 0)
    crudo = destino.with_suffix(".sapi.wav")
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.SelectVoice('{voz}'); $s.Rate = {rate}; $s.SetOutputToWaveFile($env:DESTINO); "
          "$s.Speak([IO.File]::ReadAllText($env:TEXTO, [Text.Encoding]::UTF8)); $s.Dispose()")
    txt = destino.with_suffix(".txt")
    txt.write_text(texto, encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                   env={**__import__("os").environ, "DESTINO": str(crudo), "TEXTO": str(txt)})
    a_wav(crudo, destino)
    crudo.unlink(); txt.unlink()


# ---------- Unir frases de una escena ----------

def unir_frases(partes, destino):
    """Concatena los WAV de las frases con un silencio entre ellas. Devuelve [(inicio, fin), ...]."""
    silencio = b"\x00\x00" * int(TASA * PAUSA_ENTRE_FRASES)
    tiempos, t = [], 0.0
    with wave.open(str(destino), "wb") as salida:
        salida.setnchannels(1); salida.setsampwidth(2); salida.setframerate(TASA)
        for i, parte in enumerate(partes):
            with wave.open(str(parte)) as w:
                datos = w.readframes(w.getnframes())
            d = len(datos) / 2 / TASA
            tiempos.append((round(t, 3), round(t + d, 3)))
            salida.writeframes(datos)
            t += d
            if i < len(partes) - 1:
                salida.writeframes(silencio)
                t += PAUSA_ENTRE_FRASES
    return tiempos


def tiempos_por_silencios(wav, frases):
    """Audio de una escena completa (ej. ElevenLabs): las frases se separan en los n-1 silencios más largos."""
    log = subprocess.run([FFMPEG, "-hide_banner", "-i", str(wav), "-af", "silencedetect=noise=-35dB:d=0.15",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    inicios = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", log)]
    fines = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", log)]
    total = duracion(wav)
    huecos = [(a, b) for a, b in zip(inicios, fines) if a > 0.3 and b < total - 0.3]  # sin los de los bordes
    # Fin esperado de cada frase según su largo; se toma el silencio más cercano (no el más largo:
    # una pausa en "dos puntos" puede durar más que la de un punto).
    letras = sum(len(f) for f in frases)
    esperados = [total * sum(len(f) for f in frases[:i + 1]) / letras for i in range(len(frases) - 1)]
    cortes, libres = [], list(huecos)
    for t in esperados:
        if not libres:
            break
        h = min(libres, key=lambda h: abs((h[0] + h[1]) / 2 - t))
        cortes.append(h)
        libres.remove(h)
    cortes.sort()
    if len(cortes) < len(frases) - 1 or len(set(cortes)) != len(cortes):  # shortcut: si no hay silencios claros, reparte por longitud del texto
        letras, t, res = sum(len(f) for f in frases), 0.0, []
        for f in frases:
            d = total * len(f) / letras
            res.append((round(t, 3), round(t + d, 3)))
            t += d
        return res
    limites = [0.0] + [x for h in cortes for x in h] + [total]
    return [(round(limites[2 * i], 3), round(limites[2 * i + 1], 3)) for i in range(len(frases))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", choices=["edge", "azure", "windows", "archivos"], default="edge")
    ap.add_argument("--carpeta", default="salida/elevenlabs2",
                    help="archivos: carpeta con un audio por escena, llamado como la escena (01_intro.mp3, ...)")
    ap.add_argument("--voz", help="edge: es-CO-SalomeNeural o es-CO-GonzaloNeural. windows: Microsoft Sabina Desktop")
    ap.add_argument("--velocidad", default="-5%", help="Velocidad de habla (edge), ej. -5%%, +0%%")
    a = ap.parse_args()
    voz = a.voz or {"edge": "es-CO-SalomeNeural", "azure": "es-CO-SalomeNeural", "windows": "Microsoft Sabina Desktop", "archivos": "ElevenLabs Claudia Isabel"}[a.motor]

    AUDIO.mkdir(parents=True, exist_ok=True)
    resultado = {"motor": a.motor, "voz": voz, "escenas": []}
    for escena in leer_guion():
        if a.motor == "archivos":
            origen = next((AQUI / a.carpeta).glob(f"{escena['id']}.*"), None)
            if not origen:
                # shortcut: sin audio todavía (ej. sin créditos) se estima el largo para poder grabar; luego se reemplaza
                letras = sum(len(f) for f in escena["frases"])
                total, t, frases = letras / CARACTERES_POR_SEGUNDO, 0.0, []
                for f in escena["frases"]:
                    d = total * len(f) / letras
                    frases.append({"texto": f, "inicio": round(t, 3), "fin": round(t + d, 3)})
                    t += d
                resultado["escenas"].append({"id": escena["id"], "archivo": None, "duracion": round(total, 3),
                                             "frases": frases, "estimado": True})
                print(f"  {escena['id']:<20} {total:5.1f} s  (ESTIMADO: falta el audio)")
                continue
            archivo = AUDIO / f"{escena['id']}.wav"
            a_wav(origen, archivo)
            tiempos = tiempos_por_silencios(archivo, escena["frases"])
            resultado["escenas"].append({
                "id": escena["id"], "archivo": archivo.name, "duracion": round(duracion(archivo), 3),
                "frases": [{"texto": f, "inicio": i, "fin": fin} for f, (i, fin) in zip(escena["frases"], tiempos)],
            })
            print(f"  {escena['id']:<20} {resultado['escenas'][-1]['duracion']:5.1f} s")
            continue
        partes = []
        for n, frase in enumerate(escena["frases"]):
            destino = AUDIO / f"{escena['id']}_{n:02d}.wav"
            if a.motor == "edge":
                try:
                    asyncio.run(frase_edge(frase, destino, voz, a.velocidad))
                except Exception as e:  # noqa: BLE001
                    destino.with_suffix(".mp3").unlink(missing_ok=True)
                    import aiohttp
                    if isinstance(e, (aiohttp.ClientError, asyncio.TimeoutError, OSError)):
                        raise SystemExit("No se pudo conectar con speech.platform.bing.com (en esta red lo bloquea un "
                                         "filtro de contenido). "
                                         "Pruebe en otra red o use --motor windows. No se cambió la narración anterior.")
                    raise
            elif a.motor == "azure":
                frase_azure(frase, destino, voz, a.velocidad)
            else:
                frase_windows(frase, destino, voz, a.velocidad)
            partes.append(destino)
        archivo = AUDIO / f"{escena['id']}.wav"
        tiempos = unir_frases(partes, archivo)
        for p in partes:
            p.unlink()
        resultado["escenas"].append({
            "id": escena["id"], "archivo": archivo.name, "duracion": round(duracion(archivo), 3),
            "frases": [{"texto": f, "inicio": i, "fin": fin} for f, (i, fin) in zip(escena["frases"], tiempos)],
        })
        print(f"  {escena['id']:<20} {resultado['escenas'][-1]['duracion']:5.1f} s")
    total = sum(e["duracion"] for e in resultado["escenas"])
    (AUDIO / "narracion.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Narración lista ({voz}): {total:.0f} s de voz en {len(resultado['escenas'])} escenas.")


if __name__ == "__main__":
    main()

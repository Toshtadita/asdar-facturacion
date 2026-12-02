"""Paso 6: une la grabación, la narración y los subtítulos con FFmpeg y guarda demo-asdar.mp4.

    python unir.py

Usa salida/grabacion.webm, salida/tiempos.json y salida/audio/ (de grabar.py y narrar.py), y los
títulos de capítulo de GUION.md. Las letras (Montserrat y Source Sans 3) están en fuentes/.
"""
import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

from narrar import leer_guion

AQUI = Path(__file__).resolve().parent
SALIDA = AQUI / "salida"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
MAX_CARACTERES = 70     # un subtítulo más largo se parte en dos, con el tiempo repartido por longitud
FINAL = 4.0             # igual que en grabar.py: tarjeta de cierre al final

# Colores ASS en &HBBGGRR: dorado #E5B33B, carbón #1B2422, blanco.
DORADO, CARBON = "&H3BB3E5&", "&H22241B&"
# Nombres de familia tal como vienen en los archivos de fuentes/ (subconjuntos "latin").
TITULO, LIGERA, SEMI = "Montserrat Thin ExtraBold", "Source Sans 3 ExtraLight", "Montserrat Thin SemiBold"
CABECERA_ASS = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{SEMI},29,&H00FFFFFF,&H00FFFFFF,&H2022241B,&H00000000,0,0,0,0,100,100,0.4,0,3,13,0,2,100,100,30,1
Style: Fondo,Arial,20,&H0022241B,&H0022241B,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Titulo,{TITULO},70,&H003BB3E5,&H003BB3E5,&H00000000,&H00000000,0,0,0,0,100,100,3,0,1,0,0,5,60,60,0,1
Style: Bajada,{LIGERA},30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,9,0,1,0,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def tiempo_ass(s):
    cs = int(round(max(s, 0) * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def partir(texto):
    """Parte una frase larga por la coma (o el espacio) más cercana a la mitad."""
    if len(texto) <= MAX_CARACTERES:
        return [texto]
    mitad = len(texto) // 2
    cortes = [m.end() for m in re.finditer(r"[,:;]\s", texto)] or [m.end() for m in re.finditer(r"\s", texto)]
    corte = min(cortes, key=lambda c: abs(c - mitad))
    return partir(texto[:corte].strip()) + partir(texto[corte:].strip())


def tarjeta(a, b, titulo, bajada):
    """Título de capítulo: fondo carbón, título dorado que sube, raya dorada que crece y bajada blanca."""
    ms = int((b - a) * 1000)
    ev = lambda capa, estilo, texto: f"Dialogue: {capa},{tiempo_ass(a)},{tiempo_ass(b)},{estilo},,0,0,0,,{texto}\n"
    return (ev(0, "Fondo", "{\\fad(220,320)\\p1}m 0 0 l 1280 0 1280 720 0 720{\\p0}")
            + ev(1, "Titulo", f"{{\\fad(350,280)\\move(640,348,640,332,0,450)}}{titulo.upper()}")
            + ev(1, "Fondo", f"{{\\fad(0,280)\\an5\\pos(640,384)\\1c{DORADO}\\fscx0\\t(150,650,\\fscx100)\\p1}}"
                             "m 0 0 l 90 0 90 4 0 4{\\p0}")
            + ev(1, "Bajada", f"{{\\fad(0,280)\\alpha&HFF&\\t(300,750,\\alpha&H00&)\\pos(640,424)}}{bajada.upper()}")
            if ms > 0 else "")


def main():
    narracion = json.loads((SALIDA / "audio" / "narracion.json").read_text(encoding="utf-8"))
    tiempos = json.loads((SALIDA / "tiempos.json").read_text(encoding="utf-8"))
    guion = {e["id"]: e for e in leer_guion()}
    escenas = narracion["escenas"]
    recorte = tiempos[escenas[0]["id"]]["inicio"]  # se quita lo que hay antes de la primera escena
    _, largo = imageio_ffmpeg.count_frames_and_secs(str(SALIDA / "grabacion.webm"))
    largo -= recorte

    # 1. Subtítulos y títulos de capítulo
    eventos, n_sub = [], 0
    for e in escenas:
        t = tiempos[e["id"]]
        g = guion[e["id"]]
        eventos.append(tarjeta(t["inicio"] - recorte, t["voz"] - recorte - 0.25, g["titulo"], g["bajada"]))
        base = t["voz"] - recorte
        for f in e["frases"]:
            trozos = partir(f["texto"])
            a, dur = base + f["inicio"], f["fin"] - f["inicio"]
            total = sum(len(x) for x in trozos)
            for x in trozos:
                d = dur * len(x) / total
                eventos.append(f"Dialogue: 2,{tiempo_ass(a)},{tiempo_ass(a + d)},Sub,,0,0,0,,{{\\fad(150,150)}}{x}\n")
                a += d
                n_sub += 1
    portada = guion[escenas[0]["id"]]
    eventos.append(tarjeta(largo - FINAL, largo + 1, portada["titulo"], "Hecho para nuestra comunidad"))
    (SALIDA / "subtitulos.ass").write_text(CABECERA_ASS + "".join(eventos), encoding="utf-8")

    # 2. Audio: cada escena con su retraso (adelay) y todas mezcladas (amix)
    entradas, filtros, etiquetas = [], [], []
    con_audio = [e for e in escenas if e.get("archivo")]
    for i, e in enumerate(con_audio, start=1):
        entradas += ["-i", str(SALIDA / "audio" / e["archivo"])]
        ms = int((tiempos[e["id"]]["voz"] - recorte) * 1000)
        filtros.append(f"[{i}:a]adelay={ms}:all=1[a{i}]")
        etiquetas.append(f"[a{i}]")
    filtros.append(f"{''.join(etiquetas)}amix=inputs={len(etiquetas)}:normalize=0,"
                   f"apad,atrim=0:{largo:.3f},afade=t=out:st={largo - 1.2:.3f}:d=1.2[voz]")

    # 3. Video: 30 fps, subtítulos y títulos quemados con las fuentes de fuentes/, aparición y cierre suaves
    filtros.append(f"[0:v]fps=30,subtitles=subtitulos.ass:fontsdir=../fuentes,"
                   f"fade=t=in:st=0:d=0.6,fade=t=out:st={largo - 1.0:.3f}:d=1.0,format=yuv420p[v]")

    destino = AQUI / "demo-asdar.mp4"
    comando = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{recorte:.3f}", "-i", "grabacion.webm", *entradas,
               "-filter_complex", ";".join(filtros), "-map", "[v]", "-map", "[voz]",
               "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-c:a", "aac", "-b:a", "160k",
               "-t", f"{largo:.3f}", "-movflags", "+faststart", str(destino)]
    subprocess.run(comando, check=True, cwd=SALIDA)  # cwd: así el filtro subtitles recibe rutas simples
    faltan = [e["id"] for e in escenas if not e.get("archivo")]
    print(f"Video listo: {destino}  ({largo // 60:.0f}:{largo % 60:04.1f}, {n_sub} subtítulos)")
    if faltan:
        print(f"OJO: sin voz todavía en {len(faltan)} escenas (solo subtítulos): {', '.join(faltan)}")


if __name__ == "__main__":
    main()

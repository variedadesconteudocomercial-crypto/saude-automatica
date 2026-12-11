# video.py — monta o Short vertical 1080x1920: várias imagens com zoom lento, legenda grande,
# aviso fixo no topo e música de fundo opcional
import subprocess

FPS = 30
FONTE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
ESTILO_LEGENDA = (
    "FontName=DejaVu Sans,FontSize=12,Bold=1,PrimaryColour=&H00FFFFFF,"
    "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV=70"
)


def duracao(arquivo):
    saida = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", arquivo],
        capture_output=True, text=True, check=True,
    )
    return float(saida.stdout.strip())


def montar_video(imagens, audio, legenda, aviso_txt, saida, musica=None):
    total = duracao(audio) + 0.6
    por_imagem = total / len(imagens)
    quadros = int(por_imagem * FPS) + 1

    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for img in imagens:
        cmd += ["-i", img]
    i_audio = len(imagens)
    cmd += ["-i", audio]
    if musica:
        cmd += ["-stream_loop", "-1", "-i", musica]

    filtros = []
    for i in range(len(imagens)):
        filtros.append(
            f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
            f"zoompan=z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={quadros}:s=1080x1920:fps={FPS},trim=duration={por_imagem:.3f},setpts=PTS-STARTPTS[v{i}]"
        )
    juntar = "".join(f"[v{i}]" for i in range(len(imagens)))
    filtros.append(f"{juntar}concat=n={len(imagens)}:v=1:a=0,format=yuv420p[base]")
    filtros.append(f"[base]subtitles=filename='{legenda}':force_style='{ESTILO_LEGENDA}'[leg]")
    filtros.append(
        f"[leg]drawtext=fontfile={FONTE}:textfile='{aviso_txt}':fontsize=30:fontcolor=white@0.9:"
        f"box=1:boxcolor=black@0.45:boxborderw=14:x=(w-text_w)/2:y=120[v]"
    )
    if musica:
        filtros.append(f"[{i_audio + 1}:a]volume=0.07[m]")
        filtros.append(f"[{i_audio}:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
        mapa_audio = "[a]"
    else:
        mapa_audio = f"{i_audio}:a"

    cmd += [
        "-filter_complex", ";".join(filtros),
        "-map", "[v]", "-map", mapa_audio,
        "-t", f"{total:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        saida,
    ]
    subprocess.run(cmd, check=True)
    print(f"✅ Vídeo pronto: {saida} ({total:.1f}s)")

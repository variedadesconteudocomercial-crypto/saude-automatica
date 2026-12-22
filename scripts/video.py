# video.py — monta o Short vertical 1080x1920: vídeos de fundo em movimento, legenda grande,
# aviso fixo no topo e música de fundo opcional
import os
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


def _duracoes(inicios, n, total):
    """Quanto tempo cada imagem fica na tela: do começo da sua fala até o começo da próxima."""
    if not inicios or len(inicios) != n:
        return [total / n] * n  # sem marcações: divide igual (comportamento antigo)
    marcas = [0.0] + [min(max(t, 0.0), total) for t in inicios[1:]] + [total]
    duracoes = [max(marcas[i + 1] - marcas[i], 0.0) for i in range(n)]
    # nenhuma imagem com menos de 0,8 s: o tempo que falta sai da imagem mais longa
    for i in range(n):
        if duracoes[i] < 0.8:
            maior = max(range(n), key=lambda k: duracoes[k])
            falta = 0.8 - duracoes[i]
            duracoes[maior] -= falta
            duracoes[i] = 0.8
    return duracoes


def _segmentos(clipes, duracoes):
    """[(arquivo, duração)]: a cena com 2 vídeos troca no meio, se cada metade tiver pelo menos 2,5 s."""
    saida = []
    for lista, d in zip(clipes, duracoes):
        usar = lista if d >= 2.5 * len(lista) else lista[:1]
        saida += [(c, d / len(usar)) for c in usar]
    return saida


def _preparar(origem, destino, inicio, dur, i):
    """Corta em 1080x1920 com zoom lento (entra nos pares, sai nos ímpares), como no Curiosidades."""
    z = f"1+0.06*t/{dur:.2f}" if i % 2 == 0 else f"1.06-0.06*t/{dur:.2f}"
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{inicio:.2f}", "-i", origem,
        "-t", f"{dur:.3f}", "-an", "-vf",
        f"fps={FPS},scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        f"scale=w='trunc(1080*max(1,{z})/2+0.5)*2':h='trunc(1920*max(1,{z})/2+0.5)*2':eval=frame,crop=1080:1920,"
        "eq=contrast=1.05:saturation=1.03,setsar=1,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", destino,
    ], check=True)


def montar_video(clipes, audio, legenda, aviso_txt, saida, musica=None, inicios=None, marca=None):
    """`clipes`: para cada cena, a lista de vídeos dela. `inicios`: segundo em que cada fala começa.
    `marca`: logo do canal (PNG/WebP com transparência), fixa no canto superior direito."""
    total = duracao(audio) + 0.6
    segmentos = _segmentos(clipes, _duracoes(inicios, len(clipes), total))
    pasta = os.path.dirname(saida) or "."
    trechos, vezes = [], {}
    for i, (origem, dur) in enumerate(segmentos):
        # vídeo repetido começa de outro ponto, para não parecer o mesmo
        repetido = vezes.get(origem, 0)
        vezes[origem] = repetido + 1
        inicio = min(repetido * 5.0, max(duracao(origem) - 1.0, 0.0)) if repetido else 0.0
        trecho = os.path.join(pasta, f"trecho_{i:02d}.mp4")
        _preparar(origem, trecho, inicio, dur, i)
        trechos.append(trecho)
    lista = os.path.join(pasta, "trechos.txt")
    with open(lista, "w", encoding="utf-8") as f:
        f.writelines(f"file '{os.path.basename(t)}'\n" for t in trechos)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lista, "-i", audio]
    i_audio, proxima = 1, 2
    if musica:
        cmd += ["-stream_loop", "-1", "-i", musica]
        i_musica = proxima
        proxima += 1
    if marca:
        cmd += ["-loop", "1", "-i", marca]
        i_marca = proxima

    # segura o último quadro, para o vídeo nunca acabar antes da voz
    filtros = ["[0:v]setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=2[base]"]
    filtros.append(f"[base]subtitles=filename='{legenda}':force_style='{ESTILO_LEGENDA}'[leg]")
    filtros.append(
        f"[leg]drawtext=fontfile={FONTE}:textfile='{aviso_txt}':fontsize=30:fontcolor=white@0.9:"
        f"box=1:boxcolor=black@0.45:boxborderw=14:x=(w-text_w)/2:y=120" + ("[av]" if marca else "[v]")
    )
    if marca:
        # marca d'água: 220 px de largura, 85% opaca, logo abaixo do aviso, no canto direito
        filtros.append(f"[{i_marca}:v]format=rgba,scale=220:-1,colorchannelmixer=aa=0.85[mk]")
        filtros.append("[av][mk]overlay=x=W-w-40:y=215:shortest=1[v]")
    if musica:
        filtros.append(f"[{i_musica}:a]volume=0.07[m]")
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
    for t in trechos + [lista]:
        os.remove(t)
    print(f"✅ Vídeo pronto: {saida} ({total:.1f}s)")

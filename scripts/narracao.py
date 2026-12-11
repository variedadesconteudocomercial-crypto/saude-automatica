# narracao.py — gera a voz (Edge-TTS, grátis) e a legenda sincronizada, sem precisar do Whisper
import asyncio
import os
import re

import edge_tts

VOZES = {
    "pt": (os.getenv("VOZ_TTS") or "pt-BR-AntonioNeural").strip(),
    "en": (os.getenv("VOZ_TTS_EN") or "en-US-AndrewNeural").strip(),
}
PALAVRAS_POR_BLOCO = 3


async def _sintetizar(texto, caminho_mp3, voz):
    try:
        com = edge_tts.Communicate(texto, voz, rate="+8%", boundary="WordBoundary")
    except TypeError:  # versões antigas do edge-tts não têm o parâmetro boundary
        com = edge_tts.Communicate(texto, voz, rate="+8%")
    eventos = []
    with open(caminho_mp3, "wb") as f:
        async for c in com.stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] in ("WordBoundary", "SentenceBoundary"):
                # offset e duration vêm em unidades de 100 nanossegundos
                eventos.append((c["offset"] / 1e7, c["duration"] / 1e7, c["text"]))
    return eventos


def _tempo_srt(s):
    ms = int(round(s * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    seg, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{seg:02d},{ms:03d}"


def _palavras_com_tempo(eventos):
    """Quebra cada evento em palavras, dividindo o tempo entre elas."""
    palavras = []
    for inicio, dur, texto in eventos:
        partes = texto.split()
        if not partes:
            continue
        passo = dur / len(partes)
        for i, p in enumerate(partes):
            palavras.append((inicio + i * passo, inicio + (i + 1) * passo, p))
    return palavras


def _escrever_srt(eventos, caminho_srt):
    palavras = _palavras_com_tempo(eventos)
    blocos, atual = [], []
    for w in palavras:
        atual.append(w)
        fim_de_frase = re.search(r"[.!?,;:]$", w[2])
        if len(atual) >= PALAVRAS_POR_BLOCO or fim_de_frase:
            blocos.append(atual)
            atual = []
    if atual:
        blocos.append(atual)

    with open(caminho_srt, "w", encoding="utf-8") as f:
        for n, b in enumerate(blocos, start=1):
            inicio = b[0][0]
            fim = blocos[n][0][0] if n < len(blocos) else b[-1][1]  # emenda até o próximo bloco
            texto = " ".join(w[2] for w in b).upper()
            f.write(f"{n}\n{_tempo_srt(inicio)} --> {_tempo_srt(fim)}\n{texto}\n\n")


def gerar_narracao(texto, caminho_mp3, caminho_srt, idioma="pt"):
    voz = VOZES[idioma]
    eventos = asyncio.run(_sintetizar(texto, caminho_mp3, voz))
    if not eventos:
        raise RuntimeError("Edge-TTS não devolveu marcações de tempo para a legenda")
    _escrever_srt(eventos, caminho_srt)
    print(f"✅ [{idioma}] Áudio e legenda prontos ({len(eventos)} marcações, voz {voz})")

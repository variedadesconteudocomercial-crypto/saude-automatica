# main.py — pega o próximo tema, gera o vídeo e publica (roda sozinho no GitHub Actions)
import csv
import glob
import json
import os
import random
import sys
from datetime import datetime, timezone

from roteiro import gerar_roteiro
from narracao import gerar_narracao
from imagens import baixar_imagens
from video import montar_video
from youtube import publicar

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)

SAIDA = "saida"
AVISO = "Conteúdo informativo. Não substitui orientação médica."
RODAPE = (
    "⚠️ Conteúdo informativo e educativo. Não substitui consulta, diagnóstico ou tratamento "
    "com médico, nutricionista, psicólogo ou outro profissional de saúde."
)


def ler_temas():
    temas = []
    with open("temas.txt", encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if linha and not linha.startswith("#") and "|" in linha:
                categoria, tema = [p.strip() for p in linha.split("|", 1)]
                temas.append((categoria, tema))
    return temas


def ler_estado():
    if os.path.exists("estado.json"):
        with open("estado.json", encoding="utf-8") as f:
            return json.load(f)
    return {"proximo": 0}


def salvar_progresso(estado, indice, tema, status, video_id=""):
    estado["proximo"] = indice + 1
    with open("estado.json", "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)
    novo = not os.path.exists("historico.csv")
    with open("historico.csv", "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["data_utc", "indice", "tema", "status", "video_id"])
        w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), indice, tema, status, video_id])


def main():
    publicar_agora = (os.getenv("PUBLICAR") or "false").lower() == "true"
    temas = ler_temas()
    estado = ler_estado()
    indice = estado["proximo"]
    tema_manual = (os.getenv("TEMA_MANUAL") or "").strip()
    if tema_manual:
        # Tema digitado no "Run workflow": não mexe na fila da lista
        categoria, tema = "Saúde e bem-estar", tema_manual
    else:
        categoria, tema = temas[indice % len(temas)]
    print(f"🩺 Tema: {tema} ({categoria}) | manual={bool(tema_manual)} | publicar={publicar_agora}")

    os.makedirs(SAIDA, exist_ok=True)

    roteiro = gerar_roteiro(tema, categoria, indice)
    if roteiro is None:
        print("⏭️ Tema pulado: o roteiro não passou nas regras de segurança 3 vezes.")
        if publicar_agora and not tema_manual:
            salvar_progresso(estado, indice, tema, "pulado")
        return
    with open(f"{SAIDA}/roteiro.json", "w", encoding="utf-8") as f:
        json.dump(roteiro, f, ensure_ascii=False, indent=2)
    print(f"📜 {roteiro['titulo']} [{roteiro['formato']}]")

    gerar_narracao(roteiro["narracao"], f"{SAIDA}/audio.mp3", f"{SAIDA}/legenda.srt")
    imagens = baixar_imagens(roteiro["busca_imagens"], f"{SAIDA}/imagens")

    with open(f"{SAIDA}/aviso.txt", "w", encoding="utf-8") as f:
        f.write(AVISO)
    musicas = glob.glob("assets/musica/*.mp3")
    musica = random.choice(musicas) if musicas else None

    video = f"{SAIDA}/video.mp4"
    montar_video(imagens, f"{SAIDA}/audio.mp3", f"{SAIDA}/legenda.srt", f"{SAIDA}/aviso.txt", video, musica)

    if not publicar_agora:
        print("🧪 Modo teste: vídeo gerado, mas não publicado. Baixe em Actions > Artifacts.")
        return

    descricao = (
        f"{roteiro['descricao']}\n\n"
        f"Fonte de referência: {roteiro['fonte']}\n\n"
        f"{RODAPE}\n\n#saude #bemestar #shorts"
    )
    video_id = publicar(video, f"{roteiro['titulo']} #shorts", descricao, roteiro["tags"])
    if tema_manual:
        salvar_progresso(estado, indice - 1, tema, "publicado (manual)", video_id)  # fila continua igual
    else:
        salvar_progresso(estado, indice, tema, "publicado", video_id)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"❌ Erro: {e}")
        sys.exit(1)

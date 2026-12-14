# youtube.py — envia o vídeo para o canal certo usando o refresh token (sem bibliotecas do Google)
#   PT → secrets YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
#   EN → secrets YT_EN_CLIENT_ID, YT_EN_CLIENT_SECRET, YT_EN_REFRESH_TOKEN
#        (YT_EN_CLIENT_ID e YT_EN_CLIENT_SECRET podem ficar vazios: aí usa os mesmos do PT)
import json
import os
import re

import requests

PREFIXO = {"pt": "YT_", "en": "YT_EN_"}
LINGUA = {"pt": "pt-BR", "en": "en-US"}

# Rodapé fixo de cada vídeo: aviso de saúde + chamada para seguir + hashtags
RODAPE = {
    "pt": (
        "⚠️ Conteúdo informativo e educativo. Não substitui consulta, diagnóstico ou tratamento "
        "com médico ou outro profissional de saúde.\n\n"
        "Siga o Bioquê para aprender um pouco mais sobre o seu corpo todos os dias."
    ),
    "en": (
        "⚠️ For general information and education only. It does not replace advice, diagnosis or "
        "treatment from a doctor or other qualified health professional.\n\n"
        "Follow Bioquê Health to learn a little more about your body every day."
    ),
}
HASHTAGS = {"pt": ["#saúde", "#bemestar", "#shorts"], "en": ["#health", "#wellness", "#shorts"]}


def montar_descricao(descricao, idioma):
    """Descrição do Gemini + rodapé fixo. Não repete hashtags e respeita o limite do YouTube."""
    corpo = (descricao or "").strip()
    ja = {h.lower() for h in re.findall(r"#\w+", corpo)}
    novas = [h for h in HASHTAGS.get(idioma, []) if h.lower() not in ja]
    rodape = RODAPE.get(idioma, "") + ("\n\n" + " ".join(novas) if novas else "")
    sobra = 4900 - len(rodape) - 2
    return (corpo[:max(sobra, 0)].rstrip() + "\n\n" + rodape).strip()


def _env(nome):
    return (os.getenv(nome) or "").strip()


def _credenciais(idioma):
    p = PREFIXO[idioma]
    cid = _env(f"{p}CLIENT_ID") or _env("YT_CLIENT_ID")
    segredo = _env(f"{p}CLIENT_SECRET") or _env("YT_CLIENT_SECRET")
    token = _env(f"{p}REFRESH_TOKEN")
    achado = re.search(r"1//[0-9A-Za-z_\-]+", token)  # aproveita só o token, se o secret tiver texto a mais
    if achado:
        token = achado.group(0)
    return cid, segredo, token


def credenciais_ok(idioma):
    return all(_credenciais(idioma))


def _token_de_acesso(idioma):
    cid, segredo, refresh = _credenciais(idioma)
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cid,
            "client_secret": segredo,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Login no YouTube [{idioma}] falhou ({r.status_code}): {r.text}")
    return r.json()["access_token"]


def publicar(video, titulo, descricao, tags, idioma="pt"):
    token = _token_de_acesso(idioma)
    tamanho = os.path.getsize(video)
    metadados = {
        "snippet": {
            "title": titulo[:100],
            "description": montar_descricao(descricao, idioma),
            "tags": tags[:15],
            "categoryId": "27",  # Educação
            "defaultLanguage": LINGUA[idioma],
            "defaultAudioLanguage": LINGUA[idioma],
        },
        "status": {
            "privacyStatus": _env("PRIVACIDADE") or "public",
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": False,  # fotos reais + voz narrada, sem pessoas geradas por IA
        },
    }
    inicio = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(tamanho),
        },
        data=json.dumps(metadados),
        timeout=60,
    )
    if inicio.status_code != 200:
        raise RuntimeError(f"YouTube [{idioma}] recusou o envio ({inicio.status_code}): {inicio.text}")

    with open(video, "rb") as f:
        envio = requests.put(
            inicio.headers["Location"],
            headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
            data=f,
            timeout=600,
        )
    if envio.status_code not in (200, 201):
        raise RuntimeError(f"Falha no upload [{idioma}] ({envio.status_code}): {envio.text}")
    vid = envio.json()["id"]
    print(f"✅ [{idioma}] Publicado: https://youtube.com/shorts/{vid}")
    return vid

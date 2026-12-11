# youtube.py — envia o vídeo para o canal usando o refresh token (sem bibliotecas do Google)
import json
import os

import requests


def _token_de_acesso():
    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.environ["YT_CLIENT_ID"],
            "client_secret": os.environ["YT_CLIENT_SECRET"],
            "refresh_token": os.environ["YT_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Login no YouTube falhou ({r.status_code}): {r.text}")
    return r.json()["access_token"]


def publicar(video, titulo, descricao, tags):
    token = _token_de_acesso()
    tamanho = os.path.getsize(video)
    metadados = {
        "snippet": {
            "title": titulo[:100],
            "description": descricao[:4900],
            "tags": tags[:15],
            "categoryId": "27",  # Educação
            "defaultLanguage": "pt-BR",
            "defaultAudioLanguage": "pt-BR",
        },
        "status": {
            "privacyStatus": os.getenv("PRIVACIDADE") or "public",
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
        raise RuntimeError(f"YouTube recusou o envio ({inicio.status_code}): {inicio.text}")

    with open(video, "rb") as f:
        envio = requests.put(
            inicio.headers["Location"],
            headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
            data=f,
            timeout=600,
        )
    if envio.status_code not in (200, 201):
        raise RuntimeError(f"Falha no upload ({envio.status_code}): {envio.text}")
    vid = envio.json()["id"]
    print(f"✅ Publicado: https://youtube.com/shorts/{vid}")
    return vid

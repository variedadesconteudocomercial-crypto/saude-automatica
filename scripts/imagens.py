# imagens.py — busca fotos VERTICAIS no Pexels e no Pixabay (grátis), uma por trecho da narração
import os
import random

import requests

RESERVA = ["healthy lifestyle", "calm nature", "healthy food", "walking in park", "drinking water"]


def _pexels(termo):
    chave = os.getenv("PEXELS_KEY")
    if not chave:
        return []
    r = requests.get(
        "https://api.pexels.com/v1/search",
        headers={"Authorization": chave},
        params={"query": termo, "per_page": 15, "orientation": "portrait"},
        timeout=30,
    )
    if r.status_code != 200:
        return []
    return [p["src"]["original"] + "?auto=compress&cs=tinysrgb&h=1920" for p in r.json().get("photos", [])]


def _pixabay(termo):
    chave = os.getenv("PIXABAY_KEY")
    if not chave:
        return []
    r = requests.get(
        "https://pixabay.com/api/",
        params={"key": chave, "q": termo, "image_type": "photo", "orientation": "vertical",
                "safesearch": "true", "per_page": 15},
        timeout=30,
    )
    if r.status_code != 200:
        return []
    return [h["largeImageURL"] for h in r.json().get("hits", [])]


def _baixar(url, caminho):
    r = requests.get(url, timeout=60)
    if r.status_code == 200 and len(r.content) > 20_000:
        with open(caminho, "wb") as f:
            f.write(r.content)
        return True
    return False


def baixar_imagens(termos, pasta, minimo=4):
    os.makedirs(pasta, exist_ok=True)
    salvas, usadas = [], set()
    for termo in list(termos) + RESERVA:
        if len(salvas) >= max(minimo, len(termos)):
            break
        urls = [u for u in (_pexels(termo) + _pixabay(termo)) if u not in usadas]
        random.shuffle(urls)
        for url in urls[:3]:
            caminho = os.path.join(pasta, f"img_{len(salvas):02d}.jpg")
            if _baixar(url, caminho):
                usadas.add(url)
                salvas.append(caminho)
                break
    if not salvas:
        raise RuntimeError("Nenhuma imagem encontrada (confira PEXELS_KEY / PIXABAY_KEY)")
    print(f"✅ {len(salvas)} imagens baixadas")
    return salvas

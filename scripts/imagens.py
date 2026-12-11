# imagens.py — busca fotos VERTICAIS no Pexels e no Pixabay (grátis), uma por trecho da narração.
# Todas as buscas ficam presas ao tema: se um termo não achar nada, tenta de novo com o assunto
# central do vídeo (tema_imagem), nunca com imagens genéricas.
import os
import random
import shutil

import requests

MELHORES = 4  # sorteia só entre os 4 resultados mais relevantes de cada busca


def _chave(nome):
    return (os.getenv(nome) or "").strip()  # .strip() evita erro por espaço/quebra de linha no secret


def _pexels(termo):
    chave = _chave("PEXELS_KEY")
    if not chave:
        return []
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": chave},
            params={"query": termo, "per_page": 10, "orientation": "portrait"},
            timeout=30,
        )
    except requests.RequestException:
        return []
    if r.status_code != 200:
        print(f"   Pexels respondeu {r.status_code} para '{termo}'")
        return []
    return [p["src"]["original"] + "?auto=compress&cs=tinysrgb&h=1920" for p in r.json().get("photos", [])]


def _pixabay(termo):
    chave = _chave("PIXABAY_KEY")
    if not chave:
        return []
    try:
        r = requests.get(
            "https://pixabay.com/api/",
            params={"key": chave, "q": termo[:100], "image_type": "photo", "orientation": "vertical",
                    "safesearch": "true", "per_page": 10},
            timeout=30,
        )
    except requests.RequestException:
        return []
    if r.status_code != 200:
        print(f"   Pixabay respondeu {r.status_code} para '{termo}': {r.text[:120]}")
        return []
    return [h["largeImageURL"] for h in r.json().get("hits", [])]


def _baixar(url, caminho):
    try:
        r = requests.get(url, timeout=60)
    except requests.RequestException:
        return False
    if r.status_code == 200 and len(r.content) > 20_000:
        with open(caminho, "wb") as f:
            f.write(r.content)
        return True
    return False


def _variacoes(termo, tema):
    """Ordem de tentativas para um trecho: o termo, ele encurtado e o tema sozinho."""
    palavras = termo.split()
    opcoes = [termo]
    if len(palavras) > 3:
        opcoes.append(" ".join(palavras[-3:]))
    if tema:
        opcoes.append(tema)
    vistos, saida = set(), []
    for o in opcoes:
        if o.lower() not in vistos:
            vistos.add(o.lower())
            saida.append(o)
    return saida


def baixar_imagens(termos, pasta, tema="", minimo=6):
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta, exist_ok=True)
    tema = (tema or "").strip()
    alvo = max(minimo, len(termos))
    salvas, usadas = [], set()

    def pegar_uma(busca):
        urls = [u for u in (_pexels(busca) + _pixabay(busca)) if u not in usadas]
        melhores = urls[:MELHORES]
        random.shuffle(melhores)
        for url in melhores:
            caminho = os.path.join(pasta, f"img_{len(salvas):02d}.jpg")
            if _baixar(url, caminho):
                usadas.add(url)
                salvas.append(caminho)
                print(f"   🖼️ '{busca}'")
                return True
        return False

    # 1) uma foto por trecho da narração, na ordem
    for termo in termos:
        for busca in _variacoes(termo, tema):
            if pegar_uma(busca):
                break

    # 2) se faltou foto, completa com variações do próprio tema (nunca genéricas)
    if tema:
        extras = [tema, f"{tema} close up", f"person {tema}", f"{tema} at home", f"{tema} outdoors"]
        for busca in extras:
            if len(salvas) >= alvo:
                break
            pegar_uma(busca)

    if not salvas:
        raise RuntimeError("Nenhuma imagem encontrada (confira PEXELS_KEY / PIXABAY_KEY)")
    print(f"✅ {len(salvas)} imagens baixadas")
    return salvas

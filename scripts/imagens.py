# imagens.py — busca fotos VERTICAIS em 3 bancos grátis que trabalham juntos (Pexels, Pixabay e
# Openverse): exatamente UMA por cena, na mesma ordem das falas. A foto com a melhor nota vence.
#
# O Pixabay não entende frases: para "person with dry lips" ele devolve milhares de rostos
# quaisquer. Por isso cada foto recebe uma NOTA pelas palavras do termo que aparecem nas tags
# dela (Pixabay) ou na descrição (Pexels), e só entram fotos que mostram mesmo o assunto.
import os
import re
import shutil

import requests

from roteiro import ANIMAIS, IMAGEM_PROIBIDA

# Palavras que não dizem o que a foto mostra (não contam na nota nem vão para a busca)
VAZIAS = {
    "a", "an", "the", "of", "with", "on", "in", "at", "into", "for", "and", "or", "to", "from", "by",
    "person", "people", "man", "woman", "men", "women", "someone", "young", "adult", "holding",
    "looking", "showing", "having", "being", "his", "her", "their", "close", "up", "closeup", "photo",
}

# Resultados já pesquisados (evita repetir a mesma busca e gastar o limite das APIs)
_CACHE = {}


def _chave(nome):
    return (os.getenv(nome) or "").strip()  # .strip() evita erro por espaço/quebra de linha no secret


def _palavras(texto):
    return [w for w in re.findall(r"[a-z]+", (texto or "").lower()) if w not in VAZIAS and len(w) > 2]


def _bate(palavra, texto_tags):
    """A palavra aparece como palavra (ou começo de palavra) nas tags/descrição?"""
    if len(palavra) > 5:
        padrao = rf"\b{palavra[:5]}"  # 'drinking' → 'drink', 'drinks'
    else:
        if len(palavra) > 3 and palavra.endswith("s") and not palavra.endswith("ss"):
            palavra = palavra[:-1]  # 'lips' → 'lip'
        padrao = rf"\b{palavra}(?:s|es)?\b"  # 'ear' não bate mais com 'heart'
    return re.search(padrao, texto_tags) is not None


def _nota(palavras_termo, palavras_tema, texto_tags):
    texto_tags = (texto_tags or "").lower()
    termo = sum(1 for w in palavras_termo if _bate(w, texto_tags))
    tema = sum(1 for w in palavras_tema if _bate(w, texto_tags))
    return termo, tema


def _json(banco, busca, url, **kwargs):
    """GET que devolve o JSON, ou None se a rede ou a resposta falharem."""
    try:
        r = requests.get(url, timeout=30, **kwargs)
        if r.status_code != 200:
            print(f"   {banco} respondeu {r.status_code} para '{busca}': {r.text[:120]}")
            return None
        return r.json()
    except (requests.RequestException, ValueError) as erro:
        print(f"   {banco} falhou para '{busca}': {type(erro).__name__}")  # sem a URL, que tem a chave
        return None


def _pexels(busca):
    chave = _chave("PEXELS_KEY")
    if not chave:
        return []
    dados = _json(
        "Pexels", busca, "https://api.pexels.com/v1/search",
        headers={"Authorization": chave},
        params={"query": busca, "per_page": 30, "orientation": "portrait"},
    )
    if dados is None:
        return None
    return [(p["src"]["original"] + "?auto=compress&cs=tinysrgb&h=1920", p.get("alt") or "")
            for p in dados.get("photos", [])]


def _pixabay(busca):
    chave = _chave("PIXABAY_KEY")
    if not chave:
        return []
    dados = _json(
        "Pixabay", busca, "https://pixabay.com/api/",
        params={"key": chave, "q": busca[:100], "image_type": "photo", "orientation": "vertical",
                "safesearch": "true", "per_page": 50, "order": "popular"},
    )
    if dados is None:
        return None
    return [(h["largeImageURL"], h.get("tags") or "") for h in dados.get("hits", [])]


def _openverse(busca):
    """Openverse (banco aberto, sem chave). Só domínio público (CC0/PDM): pode usar sem dar crédito."""
    dados = _json(
        "Openverse", busca, "https://api.openverse.org/v1/images/",
        params={"q": busca[:100], "license": "cc0,pdm", "aspect_ratio": "tall", "size": "large",
                "extension": "jpg", "mature": "false", "page_size": 20},
        headers={"User-Agent": "saude-automatica/1.0"},
    )
    if dados is None:
        return None
    saida = []
    for h in dados.get("results", []):
        if h.get("source") == "wikimedia" or h.get("category") in ("illustration", "digitized_artwork"):
            continue  # obras de museu e desenhos: o canal usa só fotos
        tags = " ".join([h.get("title") or ""] + [t.get("name") or "" for t in (h.get("tags") or [])])
        if h.get("url") and (h.get("width") or 0) <= 6000 and (h.get("height") or 0) <= 8000:
            saida.append((h["url"], tags))
    return saida


FONTES = [_pexels, _pixabay, _openverse]


def _pesquisar(fonte, busca):
    """Consulta uma fonte usando o cache. Falhas não são guardadas, para tentar de novo depois."""
    chave = (fonte.__name__, busca)
    if chave not in _CACHE:
        resultado = fonte(busca)
        if resultado is None:
            return []
        _CACHE[chave] = resultado
    return _CACHE[chave]


def _baixar(url, caminho):
    try:
        r = requests.get(url, timeout=60)
    except requests.RequestException:
        return False
    # só aceita JPEG de verdade (os 3 primeiros bytes), para não salvar HTML ou PNG como .jpg
    if r.status_code == 200 and len(r.content) > 20_000 and r.content.startswith(b"\xff\xd8\xff"):
        with open(caminho, "wb") as f:
            f.write(r.content)
        return True
    return False


def _escolher(termo, tema, usadas):
    """Lista de (url, descrição) que mostram o termo, da mais fiel para a menos fiel."""
    p_termo = _palavras(termo)
    p_tema = _palavras(tema)
    if not p_termo:
        return []
    # precisa bater com pelo menos metade das palavras do termo (mínimo 1)
    minimo = max(1, (len(p_termo) + 1) // 2)
    buscas = [termo, " ".join(p_termo)]
    if len(p_termo) > 2:
        buscas.append(" ".join(p_termo[-2:]))  # o núcleo do termo costuma estar no fim ("dry lips")
    candidatos, vistos = [], set()
    for busca in dict.fromkeys(buscas):
        # todas as fontes concorrem juntas
        resultados = [item for fonte in FONTES for item in _pesquisar(fonte, busca)]
        for url, tags in resultados:
            if url in usadas or url in vistos:
                continue
            vistos.add(url)
            if ANIMAIS.search(tags) or IMAGEM_PROIBIDA.search(tags):
                continue  # foto com animal ou conteúdo proibido: descartada
            n_termo, n_tema = _nota(p_termo, p_tema, tags)
            if n_termo >= minimo:
                candidatos.append((n_termo * 2 + n_tema, url, tags))
        if len(candidatos) >= 3:
            break
    candidatos.sort(key=lambda c: -c[0])
    return [(url, tags) for _, url, tags in candidatos]


def baixar_imagens(termos, pasta, tema=""):
    """Devolve uma lista com uma imagem por cena, na ordem (mesmo tamanho de `termos`)."""
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta, exist_ok=True)
    tema = (tema or "").strip()
    usadas = set()
    por_cena = []

    for n, termo in enumerate(termos):
        caminho = os.path.join(pasta, f"cena_{n:02d}.jpg")
        achou = None
        tentativas = []
        if termo and not IMAGEM_PROIBIDA.search(termo) and not ANIMAIS.search(termo):  # termo proibido nunca é buscado
            tentativas.append(termo)
        if tema:
            tentativas.append(tema)  # plano B: o assunto central do vídeo
        for t in tentativas:
            for url, tags in _escolher(t, tema, usadas)[:4]:
                if IMAGEM_PROIBIDA.search(tags):
                    continue
                if _baixar(url, caminho):
                    usadas.add(url)
                    achou = (t, tags)
                    break
            if achou:
                break
        por_cena.append(caminho if achou else None)
        if achou:
            print(f"   🖼️ cena {n + 1}: '{achou[0]}' → tags: {achou[1][:70]}")
        else:
            print(f"   ⚠️ cena {n + 1}: nenhuma foto fiel para '{termo}'")

    # Cena sem foto repete a imagem vizinha, para a ordem das cenas não se perder
    if not any(por_cena):
        raise RuntimeError("Nenhuma imagem encontrada (confira PEXELS_KEY / PIXABAY_KEY)")
    for i in range(len(por_cena)):
        if por_cena[i] is None:
            anterior = next((por_cena[j] for j in range(i - 1, -1, -1) if por_cena[j]), None)
            seguinte = next((por_cena[j] for j in range(i + 1, len(por_cena)) if por_cena[j]), None)
            por_cena[i] = anterior or seguinte
    print(f"✅ {len(por_cena)} cenas com imagem")
    return por_cena

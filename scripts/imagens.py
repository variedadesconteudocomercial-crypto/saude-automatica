# imagens.py — busca fotos VERTICAIS no Pexels e no Pixabay (Openverse só como reserva), UMA por cena.
#
# 1) As etiquetas (tags) das fotos servem só para montar uma lista curta de candidatas.
# 2) O Gemini OLHA as candidatas e aprova apenas as que mostram mesmo o assunto da cena.
# 3) Se o Gemini não responder, vale a regra rígida: a foto precisa ter TODAS as palavras do termo.
import base64
import json
import os
import random
import re
import shutil
import subprocess
import time

import requests

from roteiro import ANIMAIS, IMAGEM_PROIBIDA

# Gente posando ou fazendo careta para a câmera: perde pontos (pessoas em ação NÃO perdem)
PESSOAS = re.compile(
    r"\b(portrait|face|faces|businesswoman|businessman|secretary|beauty|fashion|pose|posing|selfie|"
    r"scream\w*|shout\w*|angry|crying|isolated|white background|studio)\b",
    re.I,
)

# Foto de moda, modelo posando, papel de parede ou estúdio: descartada quando o termo não pede isso
MODA = re.compile(
    r"\b(fashion|model|models|beauty|glamou?r|wallpaper|pose|posing|"
    r"studio|isolated|white background)\b",
    re.I,
)

# Palavras que não dizem o que a foto mostra (não contam na nota nem vão para a busca)
VAZIAS = {
    "a", "an", "the", "of", "with", "on", "in", "at", "into", "for", "and", "or", "to", "from", "by",
    "person", "people", "man", "woman", "men", "women", "someone", "young", "adult", "holding",
    "looking", "showing", "having", "being", "his", "her", "their", "close", "up", "closeup", "photo",
}


def _chave(nome):
    return (os.getenv(nome) or "").strip()  # .strip() evita erro por espaço/quebra de linha no secret


def _palavras(texto):
    return [w for w in re.findall(r"[a-z]+", (texto or "").lower()) if w not in VAZIAS and len(w) > 2]


SUFIXOS = {"", "s", "es", "e", "ed", "d", "er", "ers", "ing", "ings", "y"}


def _radical(palavra):
    for suf in ("ing", "ed", "es", "s", "e"):
        if palavra.endswith(suf) and len(palavra) - len(suf) >= 3:
            return palavra[:-len(suf)]
    return palavra


def _bate(palavra, texto_tags):
    """A palavra aparece nas tags/descrição como PALAVRA INTEIRA (com sufixo simples)?
    'walking' bate com 'walk', 'walking', 'walks'; 'active' NÃO bate com 'activity' nem 'inactive'."""
    rad = _radical(palavra)
    for tok in re.findall(r"[a-z]+", texto_tags):
        if tok.startswith(rad) and tok[len(rad):] in SUFIXOS:
            return True
    return False


def _nota(palavras_termo, palavras_tema, texto_tags):
    texto_tags = (texto_tags or "").lower()
    termo = sum(1 for w in palavras_termo if _bate(w, texto_tags))
    tema = sum(1 for w in palavras_tema if _bate(w, texto_tags))
    return termo, tema


def _pexels(busca):
    chave = _chave("PEXELS_KEY")
    if not chave:
        return []
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": chave},
            params={"query": busca, "per_page": 30, "orientation": "portrait"},
            timeout=30,
        )
    except requests.RequestException:
        return []
    if r.status_code != 200:
        print(f"   Pexels respondeu {r.status_code} para '{busca}'")
        return []
    return [(p["src"]["original"] + "?auto=compress&cs=tinysrgb&h=1920", p.get("alt") or "",
             p["src"].get("medium") or p["src"]["original"])
            for p in r.json().get("photos", [])]


def _pixabay(busca):
    chave = _chave("PIXABAY_KEY")
    if not chave:
        return []
    try:
        r = requests.get(
            "https://pixabay.com/api/",
            params={"key": chave, "q": busca[:100], "image_type": "photo", "orientation": "vertical",
                    "safesearch": "true", "per_page": 50, "order": "popular"},
            timeout=30,
        )
    except requests.RequestException:
        return []
    if r.status_code != 200:
        print(f"   Pixabay respondeu {r.status_code} para '{busca}': {r.text[:120]}")
        return []
    return [(h["largeImageURL"], h.get("tags") or "", h.get("webformatURL") or h["largeImageURL"]) for h in r.json().get("hits", [])]


def _openverse(busca):
    """Openverse (banco aberto, sem chave). Só domínio público (CC0/PDM): pode usar sem dar crédito."""
    try:
        r = requests.get(
            "https://api.openverse.org/v1/images/",
            params={"q": busca[:100], "license": "cc0,pdm", "aspect_ratio": "tall", "size": "large",
                    "extension": "jpg", "mature": "false", "page_size": 20},
            headers={"User-Agent": "saude-automatica/1.0"},
            timeout=30,
        )
    except requests.RequestException:
        return []
    if r.status_code != 200:
        print(f"   Openverse respondeu {r.status_code} para '{busca}'")
        return []
    saida = []
    for h in r.json().get("results", []):
        if h.get("source") == "wikimedia" or h.get("category") in ("illustration", "digitized_artwork"):
            continue  # obras de museu e desenhos: o canal usa só fotos
        tags = " ".join([h.get("title") or ""] + [t.get("name", "") for t in (h.get("tags") or [])])
        if h.get("url") and (h.get("width") or 0) <= 6000 and (h.get("height") or 0) <= 8000:
            saida.append((h["url"], tags, h.get("thumbnail") or h["url"]))
    return saida


FONTES = [_pexels, _pixabay]
RESERVA = [_openverse]  # tem muita peça de museu e foto fora do assunto: só entra se faltar candidata

# ---------------------------------------------------------------------------------------------
# CONFERÊNCIA VISUAL: o Gemini olha as fotos candidatas e diz quais mostram o assunto
# ---------------------------------------------------------------------------------------------
MODELO_VISAO = (os.getenv("GEMINI_MODELO") or "gemini-3.5-flash-lite").strip()
MAX_CANDIDATAS = 8
_falhas_visao = 0  # depois de 2 falhas seguidas, para de tentar neste vídeo

PROMPT_VISAO = """You choose photos for a YouTube Shorts video about human health.
Video subject: "{tema}". This scene must show: "{termo}".
The candidate photos are numbered. Approve ONLY photos in which a viewer recognizes "{termo}" at first glance,
in a context that fits the video subject.
Reject: abstract or empty backgrounds, patterns, museum pieces, antiques, decoration, aerial views, vehicles or
buildings unrelated to the subject, animals, exaggerated posed expressions, text or logos, dark, blurry or dated photos.
Also reject urine, feces, vomit, blood, wounds, needles, surgery, medicines, cigarettes, alcohol, nudity and sick people.
Prefer bright, modern, realistic photos, with ordinary people doing the action when the scene is an action.
Answer ONLY with JSON: {{"aprovadas": [numbers of the approved photos, best first]}}. Use [] if none fits."""


def _aprovar(candidatas, termo, tema):
    """Devolve as candidatas aprovadas, da melhor para a pior ([] = nenhuma serve; None = sem resposta)."""
    global _falhas_visao
    chave = _chave("GEMINI_API_KEY")
    if not chave or _falhas_visao >= 2 or not candidatas:
        return None
    partes, enviadas = [{"text": PROMPT_VISAO.format(tema=tema or termo, termo=termo)}], []
    for c in candidatas[:MAX_CANDIDATAS]:
        try:
            r = requests.get(c[2], timeout=30)
        except requests.RequestException:
            continue
        tipo = r.headers.get("Content-Type", "").split(";")[0]
        if r.status_code != 200 or tipo not in ("image/jpeg", "image/png", "image/webp"):
            continue
        enviadas.append(c)
        partes += [{"text": f"Photo {len(enviadas)}:"},
                   {"inline_data": {"mime_type": tipo, "data": base64.b64encode(r.content).decode()}}]
    if not enviadas:
        return None
    motivo = ""
    for tentativa in range(3):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_VISAO}:generateContent",
                headers={"x-goog-api-key": chave},
                json={"contents": [{"parts": partes}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
                timeout=90,
            )
            if r.status_code == 200:
                texto = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
                numeros = json.loads(texto)["aprovadas"]
                validos = [n for n in dict.fromkeys(int(x) for x in numeros) if 1 <= n <= len(enviadas)]
                _falhas_visao = 0
                return [enviadas[n - 1] for n in validos]
            motivo = f"HTTP {r.status_code}"
            if r.status_code not in (429, 500, 503):
                break
        except requests.RequestException as e:
            motivo = type(e).__name__
        except (KeyError, IndexError, TypeError, ValueError):
            motivo = "resposta inválida"
        if tentativa < 2:
            time.sleep(15 * (tentativa + 1))
    _falhas_visao += 1
    print(f"   ⚠️ conferência visual sem resposta ({motivo}): usando a regra rígida das etiquetas")
    return None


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


def _candidatas(termo, tema, usadas):
    """Lista de (url, descrição, miniatura, bate_tudo), da nota mais alta para a mais baixa."""
    p_termo = list(dict.fromkeys(_palavras(termo)))
    p_tema = [w for w in _palavras(tema) if w not in p_termo]  # a mesma palavra não conta duas vezes
    if not p_termo:
        return []
    minimo = max(1, (len(p_termo) + 1) // 2)
    achadas, vistos = [], set()
    for fontes in (FONTES, RESERVA):
        for busca in dict.fromkeys([termo, " ".join(p_termo)]):
            for url, tags, mini in [item for fonte in fontes for item in fonte(busca)]:
                if url in usadas or url in vistos:
                    continue
                vistos.add(url)
                if ANIMAIS.search(tags) or IMAGEM_PROIBIDA.search(tags):
                    continue  # foto com animal ou conteúdo proibido: descartada
                if MODA.search(tags) and not MODA.search(termo):
                    continue  # foto de moda/estúdio: não mostra o assunto
                n_termo, n_tema = _nota(p_termo, p_tema, tags)
                if n_termo < minimo:
                    continue
                nota = n_termo * 2 + n_tema
                if PESSOAS.search(tags) and not PESSOAS.search(termo):
                    nota -= 3
                achadas.append((nota, (url, tags, mini, n_termo == len(p_termo))))
            if len(achadas) >= MAX_CANDIDATAS:
                break
        if len(achadas) >= 3:
            break
    achadas.sort(key=lambda c: -c[0])
    return [c for _, c in achadas]


def _escolher(termo, tema, usadas):
    """Fotos que mostram o termo, da melhor para a pior."""
    candidatas = _candidatas(termo, tema, usadas)
    aprovadas = _aprovar(candidatas, termo, tema)
    if aprovadas is None:  # sem conferência visual: só fotos com TODAS as palavras do termo
        aprovadas = [c for c in candidatas if c[3]]
    return [(c[0], c[1]) for c in aprovadas]


# ---------------------------------------------------------------------------------------------
# BIBLIOTECA PRÓPRIA: assets/imagens/<categoria>/<palavras-em-ingles-separadas-por-hifen>.jpg
# Ex.: assets/imagens/postura/spine-side-view-posture.jpg. O robô procura aqui ANTES dos bancos online.
# ---------------------------------------------------------------------------------------------
# Chance de a cena usar uma ilustração da biblioteca (0 a 1). O resto das cenas usa fotos dos bancos online.
# Mude pela variável IMG_LOCAL_PROB no workflow, se quiser (1 = só ilustrações, 0 = só fotos).
PROB_LOCAL = float(os.getenv("IMG_LOCAL_PROB") or 0.6)
PASTA_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "imagens")
EXT = (".jpg", ".jpeg", ".png", ".webp")


def _locais(termo, tema, usadas):
    """Imagens da biblioteca própria cujo NOME bate com o termo da cena (palavras em inglês)."""
    p_termo, p_tema = _palavras(termo), _palavras(tema)
    if not p_termo or not os.path.isdir(PASTA_LOCAL):
        return []
    minimo = len(set(p_termo))  # todas as palavras: evita ilustração que só acerta uma palavra solta
    p_termo = list(dict.fromkeys(p_termo))
    achadas = []
    for raiz, _, arquivos in os.walk(PASTA_LOCAL):
        for nome in arquivos:
            if not nome.lower().endswith(EXT):
                continue
            caminho = os.path.join(raiz, nome)
            if caminho in usadas:
                continue
            texto = re.sub(r"[^a-z]+", " ", nome.rsplit(".", 1)[0].lower())
            n_termo, n_tema = _nota(p_termo, p_tema, texto)
            if n_termo >= minimo:
                achadas.append((n_termo * 2 + n_tema, random.random(), caminho))
    achadas.sort(key=lambda a: (-a[0], a[1]))  # melhor nota primeiro; empate sorteia, para variar
    return [c for _, _, c in achadas]


def _preparar_local(origem, destino):
    """Corta no formato vertical 1080x1920 (centro da imagem), qualquer que seja o tamanho original."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", origem,
           "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
           "-frames:v", "1", "-q:v", "2", destino]
    try:
        subprocess.run(cmd, check=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        return False
    return os.path.exists(destino) and os.path.getsize(destino) > 5_000


def baixar_imagens(termos, pasta, tema=""):
    """Devolve uma lista com uma imagem por cena, na ordem (mesmo tamanho de `termos`)."""
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta, exist_ok=True)
    global _falhas_visao
    _falhas_visao = 0
    tema = (tema or "").strip()
    usadas = set()
    do_tema = None  # fotos do tema central: escolhidas uma vez só, para poupar a cota do Gemini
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
            for local in (_locais(t, tema, usadas)[:3] if random.random() < PROB_LOCAL else []):  # biblioteca própria
                if _preparar_local(local, caminho):
                    usadas.add(local)
                    achou = (t, "biblioteca própria: " + os.path.basename(local))
                    break
            if achou:
                break
            if t == tema:
                if do_tema is None:
                    do_tema = _escolher(tema, tema, usadas)
                fotos = [f for f in do_tema if f[0] not in usadas]
            else:
                fotos = _escolher(t, tema, usadas)
            for url, tags in fotos[:4]:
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

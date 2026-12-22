# clipes.py — mesmo método do canal Curiosidades no Mundo: VÍDEOS reais em movimento (Pixabay e Pexels),
# todos sobre UM assunto só, do começo ao fim. Substitui as fotos paradas do imagens.py.
#
# 1) Busca vídeos com os termos das cenas (todos giram em torno do mesmo assunto).
# 2) Só entram vídeos cujas etiquetas falam do assunto. Se vierem poucos, tenta um assunto mais amplo.
# 3) O Gemini olha as miniaturas numa única chamada e tira as que não combinam (se não responder, segue sem ele).
import base64
import json
import os
import re
import shutil
import time

import requests

from roteiro import ANIMAIS, IMAGEM_PROIBIDA

MINIMO = 4          # com menos vídeos diferentes que isto, amplia o assunto
MAX_MINIATURAS = 24
MODELO_VISAO = (os.getenv("GEMINI_MODELO") or "gemini-3.5-flash-lite").strip()

# Último recurso por categoria do temas.txt: assuntos com muitos vídeos nos bancos
ASSUNTO_DA_CATEGORIA = {
    "alimentação": "healthy food", "bem-estar": "relax", "corpo humano": "people walking", "hidratação": "drinking water",
    "movimento": "exercise", "postura": "stretching", "prevenção": "doctor", "sono": "sleeping",
}
GENERICAS = {"the", "and", "with", "for", "from", "into", "person", "people", "man", "woman", "close", "closeup",
             "view", "slow", "motion", "background", "video", "healthy"}
BLOQUEADAS = re.compile(
    r"\b(cartoon|animation|animated|3d|render|illustration|christmas|santa|halloween|logo|text|green screen|"
    r"greenscreen|chroma|alpha|loop background|abstract|particles|space|galaxy|fashion|bikini|lingerie|sexy)\b", re.I)


def _chave(nome):
    return (os.getenv(nome) or "").strip()


def _palavras(texto):
    todas = [w for w in re.findall(r"[a-z]+", (texto or "").lower()) if len(w) > 2]
    return [w for w in todas if w not in GENERICAS] or todas


def _radical(w):
    for suf in ("ing", "ed", "es", "s", "e"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            break
    return w[:-1] if len(w) > 3 and w[-1] == w[-2] else w  # running -> run


def _contem(texto, palavra):
    alvo = _radical(palavra)
    return any(_radical(t) == alvo for t in re.findall(r"[a-z]+", texto))


def _get(url, **kw):
    for n in range(3):
        try:
            r = requests.get(url, timeout=40, **kw)
        except requests.RequestException as e:
            print(f"   falha de rede: {type(e).__name__}")
            time.sleep(2 * (n + 1))
            continue
        if r.status_code == 200:
            return r
        if r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(3 * (n + 1))
    return None


def _melhor_arquivo(arquivos):
    """arquivos: [(url, largura, altura)] -> (url, é_vertical). Mesma regra do Curiosidades."""
    certos = [a for a in arquivos if a[0] and a[1] and a[2]]
    vert = sorted((a for a in certos if a[2] > a[1] and a[2] >= 1280), key=lambda a: abs(a[2] - 1920))
    hor = sorted((a for a in certos if a[1] >= a[2] and 1080 <= a[2] <= 2160), key=lambda a: -a[2])
    if vert:
        return vert[0][0], True
    return (hor[0][0], False) if hor else None


def _pixabay(termo):
    if not _chave("PIXABAY_KEY"):
        return []
    r = _get("https://pixabay.com/api/videos/", params={
        "key": _chave("PIXABAY_KEY"), "q": termo[:100], "min_height": 1080, "safesearch": "true", "per_page": 20})
    saida = []
    for h in (r.json().get("hits", []) if r else []):
        vs = [v for v in (h.get("videos") or {}).values() if v]
        arq = _melhor_arquivo([(v.get("url"), v.get("width"), v.get("height")) for v in vs])
        if arq:
            mini = next((v["thumbnail"] for v in vs if v.get("thumbnail")), None)
            saida.append((f"pixabay-{h['id']}", arq, mini, str(h.get("tags", "")).lower()))
    return saida


def _pexels(termo):
    if not _chave("PEXELS_KEY"):
        return []
    r = _get("https://api.pexels.com/v1/videos/search", headers={"Authorization": _chave("PEXELS_KEY")},
             params={"query": termo, "orientation": "portrait", "per_page": 20})
    saida = []
    for v in (r.json().get("videos", []) if r else []):
        arq = _melhor_arquivo([(f.get("link"), f.get("width"), f.get("height")) for f in v.get("video_files", [])
                               if f.get("file_type") == "video/mp4"])
        if arq:  # o Pexels não dá etiquetas: a descrição está no endereço (.../video/woman-drinking-water-123/)
            descricao = re.sub(r"[-\d]+", " ", str(v.get("url", "")).rstrip("/").rsplit("/", 1)[-1])
            saida.append((f"pexels-{v['id']}", arq, v.get("image"), descricao.lower()))
    return saida


def _buscar(termos, assunto, achados):
    """Acrescenta em `achados` {id: vídeo} o que fala do assunto."""
    p_assunto = _palavras(assunto)
    for idx, termo in termos:
        p_termo = _palavras(termo)
        for fonte in (_pixabay, _pexels):
            for pos, (vid, (url, vertical), mini, tags) in enumerate(fonte(termo)):
                if vid in achados:
                    achados[vid]["cenas"].add(idx)
                    continue
                if BLOQUEADAS.search(tags) or ANIMAIS.search(tags) or IMAGEM_PROIBIDA.search(tags):
                    continue
                if not all(_contem(tags, w) for w in p_assunto):
                    continue
                primeiras = " ".join(tags.split(",")[:3])
                nota = (3 * all(_contem(primeiras, w) for w in p_assunto)
                        + 2 * sum(_contem(tags, w) for w in p_termo) + vertical - pos * 0.05)
                achados[vid] = {"id": vid, "url": url, "mini": mini, "tags": tags, "nota": nota, "cenas": {idx}}


PROMPT_VISAO = """These numbered pictures are thumbnails of stock videos for a YouTube Short about human health.
Video subject: "{assunto}". Topic (Portuguese): "{tema}".
List the numbers of the videos to REMOVE because they clearly do not fit: a different meaning of the word, landscapes or
objects unrelated to the topic, animals, cartoons, text or logos, dark or low quality pictures, sick or injured people,
medicines, alcohol, cigarettes, nudity or underwear.
Answer ONLY with JSON: {{"remover": [numbers]}}"""


def _conferir(videos, assunto, tema):
    """Tira os vídeos que não combinam. Qualquer falha devolve a lista como veio."""
    chave = _chave("GEMINI_API_KEY")
    if not chave or not videos:
        return videos
    partes, vistos = [{"text": PROMPT_VISAO.format(assunto=assunto, tema=tema)}], []
    for v in videos[:MAX_MINIATURAS]:
        r = _get(v["mini"]) if v["mini"] else None
        tipo = r.headers.get("Content-Type", "").split(";")[0] if r else ""
        if tipo in ("image/jpeg", "image/png", "image/webp"):
            vistos.append(v)
            partes += [{"text": f"Video {len(vistos)}:"},
                       {"inline_data": {"mime_type": tipo, "data": base64.b64encode(r.content).decode()}}]
    if not vistos:
        return videos
    for n in range(2):
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_VISAO}:generateContent",
                headers={"x-goog-api-key": chave}, timeout=90,
                json={"contents": [{"parts": partes}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0}})
            if r.status_code == 200:
                texto = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
                fora = {vistos[int(x) - 1]["id"] for x in json.loads(texto)["remover"] if 1 <= int(x) <= len(vistos)}
                print(f"   👁️ conferência visual: {len(vistos)} vídeos olhados, {len(fora)} retirados")
                return [v for v in videos if v["id"] not in fora]
            motivo = f"HTTP {r.status_code}"
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as e:
            motivo = type(e).__name__
        if n == 0:
            time.sleep(15)
    print(f"   ⚠️ conferência visual sem resposta ({motivo}): seguindo só com as etiquetas")
    return videos


def _baixar(url, caminho):
    for n in range(2):
        try:
            with requests.get(url, stream=True, timeout=120, headers={"User-Agent": "Mozilla/5.0"}) as r:
                if r.status_code == 200 and "text/html" not in r.headers.get("Content-Type", ""):
                    with open(caminho, "wb") as f:
                        for parte in r.iter_content(1 << 20):
                            f.write(parte)
                    if os.path.getsize(caminho) > 50_000:
                        return True
        except requests.RequestException as e:
            print(f"   falha ao baixar: {type(e).__name__}")
        time.sleep(2 * (n + 1))
    return False


def baixar_clipes(roteiro, pasta, tema="", categoria=""):
    """Devolve, para cada cena, a lista de vídeos dela (1, ou 2 quando a fala é longa)."""
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta, exist_ok=True)
    falas, assunto = roteiro["falas"], roteiro["tema_imagem"]
    n = len(falas)
    achados, usados_assuntos = {}, []
    cenas = list(enumerate(roteiro["busca_imagens"]))
    planos = [(assunto, cenas + [(-1, assunto)])]
    for outro in (roteiro.get("assunto_amplo"), ASSUNTO_DA_CATEGORIA.get(categoria.strip().lower())):
        if outro and outro.lower() not in [p[0].lower() for p in planos]:
            planos.append((outro, [(-1, outro)]))

    bons = []
    for nivel, (tema_busca, termos) in enumerate(planos):
        novos = {}
        _buscar(termos, tema_busca, novos)
        novos = {k: v for k, v in novos.items() if k not in achados}
        lista = _conferir(sorted(novos.values(), key=lambda v: -v["nota"]), tema_busca, tema)
        for v in lista:
            v["nivel"] = nivel
        achados.update(novos)
        bons += lista
        usados_assuntos.append(tema_busca)
        print(f"   🎞️ assunto '{tema_busca}': {len(lista)} vídeos aproveitáveis")
        if len(bons) >= MINIMO:
            break

    # quantos vídeos cada cena leva: fala longa troca de imagem no meio, como no Curiosidades (~5 s cada)
    pedidos = [i for i, f in enumerate(falas) for _ in range(2 if len(f.split()) >= 17 else 1)]
    por_cena, baixados, livres = [[] for _ in range(n)], [], list(bons)
    for i in pedidos:
        caminho = None
        while livres and not caminho:
            v = max(livres, key=lambda v: (-v["nivel"], i in v["cenas"], v["nota"]))
            livres.remove(v)
            destino = os.path.join(pasta, f"clipe_{len(baixados):02d}.mp4")
            if _baixar(v["url"], destino):
                caminho = destino
                baixados.append(destino)
                print(f"   🎬 cena {i + 1}: {v['id']} → {v['tags'][:70]}")
        if caminho:
            por_cena[i].append(caminho)
    if len(baixados) < 2:
        raise RuntimeError(f"Poucos vídeos para {usados_assuntos} (confira PIXABAY_KEY / PEXELS_KEY)")
    # faltou vídeo: repete os que já apareceram, começando pelos mais antigos
    k = 0
    for i in range(n):
        if not por_cena[i]:
            anterior = por_cena[i - 1][-1] if i else None
            while baixados[k % len(baixados)] == anterior:
                k += 1
            por_cena[i].append(baixados[k % len(baixados)])
            k += 1
    print(f"✅ {len(baixados)} vídeos diferentes para {n} cenas")
    return por_cena

# banco.py — escolhe imagens do banco próprio (banco_imagens/) pelo assunto do roteiro.
# Se o banco não existir ou nada combinar, devolve lista vazia e o main.py usa Pexels/Pixabay.
import json
import os
import re
import unicodedata

PASTA = "banco_imagens"


def _norm(texto):
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def _contem(palavra, texto):
    # palavra inteira (aceita plural simples): evita "ear" casar com "early"
    return re.search(rf"(?<!\w){re.escape(palavra)}(?:s|es)?(?!\w)", texto) is not None


def escolher_do_banco(roteiro, tema="", maximo=8):
    """Devolve até `maximo` caminhos de imagens, da mais para a menos relevante."""
    caminho = os.path.join(PASTA, "indice.json")
    if not os.path.exists(caminho):
        return []
    try:
        with open(caminho, encoding="utf-8") as f:
            itens = json.load(f)
    except Exception:
        return []

    # Texto onde procurar: título/tema pesam mais que a narração inteira
    principal = _norm(" ".join([
        str(tema), str(roteiro.get("titulo", "")),
        str(roteiro.get("tema_imagem", "")), str(roteiro.get("busca_imagens", "")),
    ]))
    falas = roteiro.get("falas") or []
    resto = _norm(str(roteiro.get("narracao", "")) + " " + " ".join(map(str, falas)))

    # Agrupa por tema do banco
    grupos = {}
    for it in itens:
        arquivo = os.path.join(PASTA, it["arquivo"])
        if not os.path.exists(arquivo):
            continue
        g = grupos.setdefault(it["tema_id"], {"palavras": set(), "arquivos": []})
        g["palavras"].update(_norm(p) for p in it.get("palavras", []))
        g["palavras"].update([_norm(it.get("nome_pt")), _norm(it.get("nome_en"))])
        g["arquivos"].append((it.get("variacao", 1), arquivo))

    pontuados = []
    for tid, g in grupos.items():
        pontos = 0
        for p in g["palavras"]:
            if not p:
                continue
            if _contem(p, principal):
                pontos += 3
            elif _contem(p, resto):
                pontos += 1
        if pontos > 0:
            pontuados.append((pontos, tid))
    pontuados.sort(reverse=True)
    if not pontuados:
        return []

    # Intercala: variação 1 de cada tema relevante, depois variação 2...
    top = [tid for _, tid in pontuados[:3]]
    for tid in top:
        grupos[tid]["arquivos"].sort()
    resultado = []
    for rodada in range(3):
        for tid in top:
            arqs = grupos[tid]["arquivos"]
            if rodada < len(arqs):
                resultado.append(arqs[rodada][1])
    return resultado[:maximo]

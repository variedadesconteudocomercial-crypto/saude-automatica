# roteiro.py — gera o roteiro com o Gemini (grátis) e confere as regras de segurança
import json
import os
import re
import time

import requests

MODELO = os.getenv("GEMINI_MODELO") or "gemini-3.5-flash-lite"

# Formatos que se alternam a cada vídeo, para o canal não ficar "repetitivo"
FORMATOS = [
    "Mito ou verdade: comece apresentando uma crença popular sobre o tema e explique o que a ciência diz.",
    "O que acontece no seu corpo: explique de forma curiosa o que acontece no corpo em relação ao tema.",
    "3 hábitos simples: apresente 3 hábitos práticos e seguros ligados ao tema.",
    "Você sabia: abra com um fato curioso e confiável sobre o tema e explique o porquê.",
    "Erro comum: mostre um erro comum que as pessoas cometem sobre o tema e como fazer melhor.",
]

# Palavras/expressões que derrubam um vídeo de saúde. Se aparecerem, o roteiro é refeito.
PROIBIDOS = [
    r"\bcur(a|ar|ou|am|ará|aria)\b",
    r"milagr",
    r"detox",
    r"\d+\s?(mg|mcg|ui|g por dia)\b",
    r"\bdosage[mn]",
    r"pare de tomar",
    r"substitu\w*\s+(o |a |os |as )?(rem[eé]dio|medica\w*|tratamento)",
    r"garantid",
    r"emagre\w*\s+r[aá]pid",
]

PROMPT = """Você é roteirista de um canal educativo de saúde e bem-estar no YouTube Shorts, em português do Brasil.

Tema: {tema}
Categoria: {categoria}
Formato: {formato}

REGRAS DE SEGURANÇA (obrigatórias):
- Use apenas informação de consenso de instituições reconhecidas (OMS, Ministério da Saúde, sociedades médicas brasileiras, NHS, CDC).
- Não faça diagnóstico. Não recomende remédios, suplementos, doses nem tratamentos.
- Não prometa cura, resultado garantido nem emagrecimento.
- Não use medo nem tom alarmista para prender a atenção.
- Quando fizer sentido, diga para procurar um profissional de saúde.
- Se não houver consenso científico sobre algo, não afirme.

ESTILO:
- A primeira frase é um gancho forte e curioso (até 12 palavras), sem "Olá" e sem "Neste vídeo".
- Linguagem simples, frases curtas, tom calmo e confiante.
- Entre 110 e 140 palavras no total (cerca de 50 segundos falados).
- Sem emojis, sem hashtags, sem markdown, sem símbolos de lista: escreva do jeito que se fala.
- Termine com uma frase curta convidando a seguir o canal (sem pedir like).
- Não coloque aviso legal na narração (ele já aparece na tela e na descrição).

Responda SOMENTE com um JSON neste formato:
{{
  "titulo": "até 70 caracteres, honesto, sem caixa alta exagerada",
  "narracao": "o texto completo que será falado",
  "busca_imagens": ["4 a 6 termos curtos EM INGLÊS para buscar fotos que ilustrem a narração, na ordem em que aparecem"],
  "descricao": "2 ou 3 frases resumindo o vídeo",
  "tags": ["8 a 12 tags em português"],
  "fonte": "instituição de referência para a informação principal"
}}"""


def _chamar_gemini(prompt):
    chave = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO}:generateContent?key={chave}"
    corpo = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
    }
    for tentativa in range(5):
        r = requests.post(url, json=corpo, timeout=120)
        if r.status_code in (429, 500, 503):  # limite ou servidor ocupado: espera e tenta de novo
            time.sleep(20 * (tentativa + 1))
            continue
        r.raise_for_status()
        texto = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        texto = texto.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        return json.loads(texto)
    raise RuntimeError("Gemini não respondeu depois de 5 tentativas")


def problemas(dados):
    """Lista o que está errado no roteiro (vazio = aprovado)."""
    erros = []
    for campo in ("titulo", "narracao", "busca_imagens", "descricao", "tags", "fonte"):
        if not dados.get(campo):
            erros.append(f"campo vazio: {campo}")
    if erros:
        return erros
    palavras = len(dados["narracao"].split())
    if not 80 <= palavras <= 170:
        erros.append(f"narração com {palavras} palavras")
    texto = (dados["titulo"] + " " + dados["narracao"]).lower()
    for padrao in PROIBIDOS:
        if re.search(padrao, texto):
            erros.append(f"termo proibido: {padrao}")
    return erros


def gerar_roteiro(tema, categoria, indice):
    formato = FORMATOS[indice % len(FORMATOS)]
    prompt = PROMPT.format(tema=tema, categoria=categoria, formato=formato)
    for tentativa in range(1, 4):
        dados = _chamar_gemini(prompt)
        erros = problemas(dados)
        if not erros:
            dados["titulo"] = dados["titulo"].strip()[:90]
            dados["formato"] = formato.split(":")[0]
            return dados
        print(f"⚠️ Roteiro reprovado (tentativa {tentativa}): {erros}")
    return None  # não passou nas regras: o tema será pulado

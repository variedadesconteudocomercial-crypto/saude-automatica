# roteiro.py — gera o roteiro com o Gemini (grátis), confere as regras de segurança
# e cria a versão em inglês a partir do roteiro em português
import json
import os
import re
import time

import requests

MODELO = (os.getenv("GEMINI_MODELO") or "gemini-3.5-flash-lite").strip()

# Formatos que se alternam a cada vídeo, para o canal não ficar "repetitivo"
FORMATOS = [
    "Mito ou verdade: comece apresentando uma crença popular sobre o tema e explique o que a ciência diz.",
    "O que acontece no seu corpo: explique de forma curiosa o que acontece no corpo em relação ao tema.",
    "3 hábitos simples: apresente 3 hábitos práticos e seguros ligados ao tema.",
    "Você sabia: abra com um fato curioso e confiável sobre o tema e explique o porquê.",
    "Erro comum: mostre um erro comum que as pessoas cometem sobre o tema e como fazer melhor.",
]

# Palavras/expressões que derrubam um vídeo de saúde. Se aparecerem, o roteiro é refeito.
PROIBIDOS = {
    "pt": [
        r"\bcur(a|ar|ou|am|ará|aria)\b",
        r"milagr",
        r"detox",
        r"\d+\s?(mg|mcg|ui|g por dia)\b",
        r"\bdosage[mn]",
        r"pare de tomar",
        r"substitu\w*\s+(o |a |os |as )?(rem[eé]dio|medica\w*|tratamento)",
        r"garantid",
        r"emagre\w*\s+r[aá]pid",
    ],
    "en": [
        r"\bcur(e|es|ed|ing)\b",
        r"miracle",
        r"detox",
        r"\d+\s?(mg|mcg|iu|grams? (a|per) day)\b",
        r"\bdosage",
        r"stop taking",
        r"replac\w*\s+(your |the )?(medicine|medication|treatment)",
        r"guarantee",
        r"lose weight fast",
    ],
}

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

IMAGENS (muito importante: todas as fotos precisam mostrar o tema do vídeo):
- "tema_imagem": de 2 a 3 palavras EM INGLÊS com o assunto visual central do tema. Ex.: para hidratação, "drinking water".
- "busca_imagens": de 6 a 8 termos EM INGLÊS, um para cada trecho da narração, na ordem em que aparecem.
  Cada termo tem de 2 a 5 palavras, descreve uma cena concreta que dá para fotografar e mostra claramente o assunto do tema.
  Ex. para hidratação: "woman drinking glass of water", "water bottle on desk", "pouring water into glass", "tired person thirsty".
  Proibido termo abstrato ou genérico ("health", "body", "science", "lifestyle", "nature", "happy people").

Responda SOMENTE com um JSON neste formato:
{{
  "titulo": "até 70 caracteres, honesto, sem caixa alta exagerada",
  "narracao": "o texto completo que será falado",
  "tema_imagem": "assunto visual central em inglês",
  "busca_imagens": ["6 a 8 termos em inglês, na ordem da narração"],
  "descricao": "2 ou 3 frases resumindo o vídeo",
  "tags": ["8 a 12 tags em português"],
  "fonte": "instituição de referência para a informação principal"
}}"""

PROMPT_EN = """You adapt Brazilian YouTube Shorts health scripts into natural American English for an English-speaking audience.

Below is the approved Portuguese script (JSON). Rewrite it in English keeping the same facts, the same structure and the same order of ideas, so the same images still match each part.

RULES (mandatory):
- Keep only consensus information from recognized institutions (WHO, CDC, NHS, national medical societies). If the source is Brazilian, use an international equivalent (e.g. WHO).
- No diagnosis. Do not recommend medicines, supplements, doses or treatments.
- No promises of cure, guaranteed results or weight loss. No fear or alarmist tone.
- First sentence is a strong, curious hook (up to 12 words), no "Hi" and no "In this video".
- Simple words, short sentences, calm and confident tone. Between 110 and 140 words.
- No emojis, hashtags, markdown or list symbols: write it the way it is spoken.
- End with a short sentence inviting people to follow the channel (do not ask for likes).
- No legal disclaimer in the narration.

Portuguese script:
{original}

Respond ONLY with JSON in this format:
{{
  "titulo": "up to 70 characters, honest, no excessive caps",
  "narracao": "the full spoken text in English",
  "descricao": "2 or 3 sentences summarizing the video",
  "tags": ["8 to 12 tags in English"],
  "fonte": "reference institution for the main information"
}}"""


def _chamar_gemini(prompt):
    chave = os.environ["GEMINI_API_KEY"].strip()  # .strip() evita erro 401 por espaço/quebra de linha no secret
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


def problemas(dados, idioma="pt"):
    """Lista o que está errado no roteiro (vazio = aprovado)."""
    campos = ["titulo", "narracao", "descricao", "tags", "fonte"]
    if idioma == "pt":
        campos += ["busca_imagens", "tema_imagem"]
    erros = [f"campo vazio: {c}" for c in campos if not dados.get(c)]
    if erros:
        return erros
    palavras = len(dados["narracao"].split())
    if not 80 <= palavras <= 170:
        erros.append(f"narração com {palavras} palavras")
    if idioma == "pt" and not 4 <= len(dados["busca_imagens"]) <= 10:
        erros.append(f"{len(dados['busca_imagens'])} termos de imagem")
    texto = (dados["titulo"] + " " + dados["narracao"]).lower()
    for padrao in PROIBIDOS[idioma]:
        if re.search(padrao, texto):
            erros.append(f"termo proibido: {padrao}")
    return erros


def gerar_roteiro(tema, categoria, indice):
    """Roteiro em português (é a base: as imagens e a versão em inglês saem dele)."""
    formato = FORMATOS[indice % len(FORMATOS)]
    prompt = PROMPT.format(tema=tema, categoria=categoria, formato=formato)
    for tentativa in range(1, 4):
        dados = _chamar_gemini(prompt)
        erros = problemas(dados, "pt")
        if not erros:
            dados["titulo"] = dados["titulo"].strip()[:90]
            dados["formato"] = formato.split(":")[0]
            dados["tema_imagem"] = dados["tema_imagem"].strip()
            dados["busca_imagens"] = [t.strip() for t in dados["busca_imagens"] if t.strip()]
            return dados
        print(f"⚠️ Roteiro PT reprovado (tentativa {tentativa}): {erros}")
    return None  # não passou nas regras: o tema será pulado


def traduzir_roteiro(roteiro_pt):
    """Versão em inglês do mesmo roteiro (mesmas ideias, na mesma ordem das imagens)."""
    original = {k: roteiro_pt[k] for k in ("titulo", "narracao", "descricao", "fonte")}
    prompt = PROMPT_EN.format(original=json.dumps(original, ensure_ascii=False, indent=2))
    for tentativa in range(1, 4):
        dados = _chamar_gemini(prompt)
        erros = problemas(dados, "en")
        if not erros:
            dados["titulo"] = dados["titulo"].strip()[:90]
            dados["formato"] = roteiro_pt["formato"]
            return dados
        print(f"⚠️ Roteiro EN reprovado (tentativa {tentativa}): {erros}")
    return None  # versão em inglês pulada neste vídeo

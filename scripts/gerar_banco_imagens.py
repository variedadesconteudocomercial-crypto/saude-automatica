#!/usr/bin/env python3
"""Gera um banco de imagens (ilustração médica 3D / científica) com o Gemini.

- Salva em assets/imagens/anatomia/<palavras-em-ingles>-v<n>.jpg: é a biblioteca própria que o
  imagens.py já consulta (ele casa as palavras do nome do arquivo com a cena do vídeo)
- Mantém indice.json na mesma pasta
- Retoma de onde parou: imagens que já existem não são geradas de novo
- Para sozinho ao atingir o LIMITE da execução ou se a cota da API acabar

Provedores (usa o primeiro que tiver chave):
  1) Cloudflare Workers AI, grátis: CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN (modelo FLUX.1 schnell)
  2) Gemini (exige plano pago do Google): GEMINI_API_KEY

Variáveis de ambiente:
  CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN   (provedor grátis)
  CLOUDFLARE_MODELO  (padrão: @cf/black-forest-labs/flux-1-schnell)
  GEMINI_API_KEY     (alternativa paga)
  IMAGEM_MODELO      modelo de imagem do Gemini (padrão: gemini-2.5-flash-image)
  LIMITE           máximo de imagens novas por execução (padrão: 40)
  VARIACOES        imagens por tema (padrão: 2, máximo: 3)
  PAUSA            segundos entre chamadas (padrão: 8)
"""
import base64
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PASTA = Path("assets/imagens/anatomia")
INDICE = PASTA / "indice.json"
FALHAS = PASTA / "falhas.json"  # quantas vezes cada imagem foi recusada (ex.: filtro de conteúdo)
MAX_FALHAS = 2

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODELO = os.environ.get("IMAGEM_MODELO", "").strip() or "gemini-2.5-flash-image"
LIMITE = int(os.environ.get("LIMITE") or 40)
VARIACOES = min(int(os.environ.get("VARIACOES") or 2), 3)
PAUSA = float(os.environ.get("PAUSA") or 8)

CF_ACCOUNT = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
CF_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
CF_MODELO = os.environ.get("CLOUDFLARE_MODELO", "").strip() or "@cf/black-forest-labs/flux-1-schnell"
PROVEDOR = "cloudflare" if (CF_ACCOUNT and CF_TOKEN) else "gemini"

ESTILO = (
    "Professional 3D medical illustration of {desc}. {angulo}. "
    "Scientific illustration style, realistic and anatomically accurate, "
    "soft studio lighting, subtle rim glow, high detail, smooth materials, "
    "deep navy-blue gradient background, vertical 9:16 composition with the "
    "subject centered and empty space at the top and bottom. "
    "No text, no labels, no letters, no numbers, no arrows, no watermark, no logo."
)

# O FLUX não tem "prompt negativo": por isso o estilo é descrito só de forma positiva
ESTILO_FLUX = (
    "Professional 3D medical illustration render of {desc}. {angulo}. "
    "Realistic, anatomically accurate scientific visualization, soft studio lighting, "
    "subtle rim glow, highly detailed, smooth glossy materials, textbook quality. "
    "A single subject floating in the center of a square frame with plenty of empty "
    "space around it, on a smooth plain dark navy-blue gradient background."
)

ANGULOS = [
    "Front view, centered",
    "Three-quarter view, slightly rotated, dramatic lighting",
    "Close-up detail view, partial cross-section showing internal structure",
]

# (id, nome_pt, nome_en, descrição para o prompt, palavras-chave pt/en)
TEMAS = [
    ("coracao", "Coração", "Heart", "the human heart with coronary arteries and major vessels",
     ["coração", "cardíaco", "infarto", "pressão alta", "heart", "cardiac", "blood pressure"]),
    ("pulmoes", "Pulmões", "Lungs", "the human lungs with bronchial tree",
     ["pulmão", "respiração", "asma", "tosse", "lungs", "breathing", "asthma"]),
    ("cerebro", "Cérebro", "Brain", "the human brain with visible folds and glowing neural activity",
     ["cérebro", "memória", "mente", "avc", "brain", "memory", "stroke"]),
    ("figado", "Fígado", "Liver", "the human liver with gallbladder",
     ["fígado", "gordura no fígado", "detox", "liver", "fatty liver"]),
    ("rins", "Rins", "Kidneys", "the two human kidneys with ureters and renal vessels",
     ["rim", "rins", "urina", "kidney", "kidneys"]),
    ("estomago", "Estômago", "Stomach", "the human stomach, cutaway showing inner lining",
     ["estômago", "gastrite", "azia", "refluxo", "stomach", "acid reflux"]),
    ("intestino", "Intestino", "Intestines", "the human small and large intestine, digestive tract",
     ["intestino", "digestão", "prisão de ventre", "intestines", "digestion", "gut"]),
    ("pancreas", "Pâncreas", "Pancreas", "the human pancreas with duodenum",
     ["pâncreas", "insulina", "diabetes", "pancreas", "insulin"]),
    ("tireoide", "Tireoide", "Thyroid", "the thyroid gland on the windpipe in the neck",
     ["tireoide", "hormônio", "metabolismo", "thyroid", "hormone", "metabolism"]),
    ("bexiga", "Bexiga e sistema urinário", "Bladder and urinary system", "the human urinary system with bladder, ureters and kidneys",
     ["bexiga", "urinário", "infecção urinária", "bladder", "urinary"]),
    ("coluna", "Coluna vertebral", "Spine", "the human spine with vertebrae and intervertebral discs",
     ["coluna", "costas", "hérnia de disco", "postura", "spine", "back pain", "posture"]),
    ("esqueleto", "Esqueleto", "Skeleton", "the full human skeleton",
     ["osso", "ossos", "esqueleto", "osteoporose", "bones", "skeleton", "osteoporosis"]),
    ("joelho", "Joelho", "Knee", "the human knee joint with bones, cartilage and ligaments",
     ["joelho", "articulação", "cartilagem", "knee", "joint", "cartilage"]),
    ("ombro", "Ombro", "Shoulder", "the human shoulder joint with bones, muscles and tendons",
     ["ombro", "tendão", "shoulder", "tendon"]),
    ("mao", "Mão", "Hand", "the bones, tendons and nerves of the human hand and wrist",
     ["mão", "punho", "artrite", "túnel do carpo", "hand", "wrist", "arthritis"]),
    ("pe", "Pé", "Foot", "the bones, arch and tendons of the human foot",
     ["pé", "pés", "fascite plantar", "foot", "feet", "plantar fasciitis"]),
    ("musculos", "Músculos", "Muscles", "the human muscular system, superficial muscles",
     ["músculo", "musculação", "treino", "muscle", "muscles", "exercise"]),
    ("pele", "Pele", "Skin", "a cross-section of human skin showing epidermis, dermis, hair follicle and vessels",
     ["pele", "acne", "envelhecimento", "skin", "aging", "dermatology"]),
    ("olho", "Olho", "Eye", "the human eye in cross-section showing lens, retina and optic nerve",
     ["olho", "visão", "vista", "eye", "vision", "retina"]),
    ("ouvido", "Ouvido", "Ear", "the human ear in cross-section showing outer, middle and inner ear",
     ["ouvido", "audição", "zumbido", "ear", "hearing", "tinnitus"]),
    ("dentes", "Dentes", "Teeth", "a human tooth in cross-section showing enamel, dentin, pulp and root",
     ["dente", "dentes", "cárie", "gengiva", "tooth", "teeth", "cavity", "gums"]),
    ("neuronios", "Neurônios", "Neurons", "a network of glowing neurons with dendrites and axons",
     ["neurônio", "nervos", "sistema nervoso", "neuron", "nerves", "nervous system"]),
    ("sinapse", "Sinapse", "Synapse", "a synapse between two neurons with neurotransmitters",
     ["sinapse", "neurotransmissor", "dopamina", "serotonina", "synapse", "dopamine", "serotonin"]),
    ("arterias", "Artérias e vasos", "Arteries and vessels", "the human circulatory system, arteries and veins",
     ["artéria", "veia", "circulação", "artery", "vein", "circulation"]),
    ("aterosclerose", "Placa na artéria", "Clogged artery", "a cross-section of an artery with cholesterol plaque buildup",
     ["colesterol", "placa", "entupimento", "cholesterol", "plaque", "clogged artery"]),
    ("sangue", "Células do sangue", "Blood cells", "red blood cells, white blood cells and platelets flowing in a vessel",
     ["sangue", "hemácia", "anemia", "blood", "red blood cells", "anemia"]),
    ("imunidade", "Células de defesa", "Immune cells", "white blood cells attacking bacteria and viruses",
     ["imunidade", "defesa", "sistema imune", "gripe", "immune system", "immunity", "flu"]),
    ("bacterias", "Bactérias", "Bacteria", "colorful bacteria and microbes, microscopic scientific view",
     ["bactéria", "infecção", "microbiota", "bacteria", "infection", "microbiome"]),
    ("virus", "Vírus", "Virus", "viruses seen under a microscope, spiky surface proteins",
     ["vírus", "virose", "virus", "viral infection"]),
    ("dna", "DNA", "DNA", "a glowing DNA double helix with chromosomes",
     ["dna", "gene", "genética", "hereditário", "genes", "genetics"]),
    ("celula", "Célula", "Cell", "a human cell cutaway showing nucleus and organelles",
     ["célula", "celular", "cell", "cellular"]),
    ("mitocondria", "Mitocôndria", "Mitochondria", "a mitochondrion, a cell organelle with folded inner membranes, microscopic scientific 3D render",
     ["mitocôndria", "energia", "cansaço", "mitochondria", "energy", "fatigue"]),
    ("linfatico", "Sistema linfático", "Lymphatic system", "the human lymphatic system with lymph nodes",
     ["linfonodo", "ínguas", "sistema linfático", "lymph node", "lymphatic"]),
    ("garganta", "Garganta e laringe", "Throat and larynx", "the human larynx and windpipe with vocal cords, anatomical medical model, side view",
     ["garganta", "voz", "amígdalas", "throat", "voice", "tonsils"]),
    ("nariz_seios", "Nariz e seios da face", "Nose and sinuses", "the nasal cavity and paranasal sinuses of the human skull",
     ["nariz", "sinusite", "rinite", "nose", "sinusitis", "allergy"]),
    ("cranio", "Crânio", "Skull", "the human skull with jaw",
     ["crânio", "cabeça", "enxaqueca", "dor de cabeça", "skull", "head", "headache"]),
    ("gordura", "Gordura corporal", "Body fat", "visceral and subcutaneous fat tissue in a human torso cross-section",
     ["gordura", "obesidade", "barriga", "emagrecer", "fat", "obesity", "weight loss"]),
    ("sono", "Cérebro e sono", "Brain and sleep", "a human head profile with a glowing brain and calming moon-like light, sleep concept",
     ["sono", "insônia", "dormir", "sleep", "insomnia"]),
]


# ---------------------------------------------------------------------------------------------
# CENAS DO DIA A DIA em 2D e 3D: assets/imagens/cenas-2d e assets/imagens/cenas-3d
# Uma por linha, em inglês: "descrição | palavras extras". {p} vira mulher, homem etc. (muda a cada variação).
# Para aumentar o banco, basta acrescentar linhas aqui.
# ---------------------------------------------------------------------------------------------
PESSOAS_CENA = ["young woman", "young man", "older woman", "older man"]
CENAS = """
{p} drinking a glass of water | hydration thirsty
a clear glass of water | drinking hydration cup
a reusable water bottle | drinking hydration sport
{p} filling a water bottle at a kitchen tap | drinking filtered hydration
a water pitcher with lemon slices | drinking hydration jug
a cup of hot tea with steam | drinking mug herbal
a cup of coffee on a saucer | drinking mug caffeine
{p} drinking coffee at a table | cup mug morning
a slice of fresh watermelon | fruit hydration summer
a fresh coconut with a straw | water drinking hydration
{p} wearing a sun hat under a bright sun | hot summer heat
{p} fanning the face on a hot day | heat sweating summer
{p} wiping sweat from the forehead after exercise | sweating workout tired
a bowl of vegetable soup | food hot healthy
a plate with rice, beans, salad and grilled chicken | healthy food meal lunch
a bowl of fresh green salad | healthy food vegetables
a basket of colorful vegetables | healthy food fresh
a bowl of mixed fresh fruits | healthy food fruit
a bunch of ripe bananas | fruit healthy snack
a red apple | fruit healthy snack
an orange cut in half | fruit citrus vitamin
a bowl of oatmeal with berries | breakfast healthy fiber
slices of whole grain bread | breakfast fiber food
a bowl of mixed nuts | healthy snack food
a bowl of beans | food fiber healthy
boiled eggs on a plate | breakfast protein food
a grilled fish fillet with vegetables | healthy food protein dinner
a glass of milk and a piece of cheese | calcium dairy food
a bowl of yogurt with fruit | breakfast healthy snack
a salt shaker on a table | sodium kitchen food
a bowl of sugar cubes | sweet food
a chocolate bar broken into pieces | sweet snack food
{p} eating a healthy meal at a table | food lunch dinner
{p} eating an apple | fruit snack healthy
{p} chewing food slowly | eating meal
{p} cooking vegetables in a kitchen | healthy food cutting
{p} washing vegetables in a kitchen sink | clean food water
{p} choosing fruits at a market | shopping food grocery
{p} reading a food label | package shopping grocery
a lunch box with healthy food | meal work snack
an open refrigerator full of vegetables | kitchen food fridge
{p} holding the belly with a hungry expression | stomach hunger
{p} sleeping peacefully in a bed | sleep night bedroom
{p} yawning | sleepy tired
{p} stretching in bed in the morning | waking sunlight
{p} lying awake in bed at night | insomnia sleep
{p} using a phone in bed at night | screen light smartphone
a cozy dark bedroom with moonlight | sleep night bed
a pillow on a neat bed | sleep neck bedroom
an alarm clock on a bedside table | morning sleep time
{p} taking a short nap on a sofa | sleep rest
{p} opening curtains to morning sunlight | window waking
{p} reading a book in bed with a warm lamp | night relax sleep
{p} dreaming, with soft clouds above the head | sleep dream
{p} sitting with straight posture at a desk | back chair office
{p} slouching at a desk with a computer | bad posture back office
an ergonomic office chair | posture desk back
{p} looking down at a smartphone | neck phone posture
{p} rubbing a stiff neck | neck pain tension
{p} touching the lower back | back pain posture
{p} touching a shoulder | shoulder pain tension
{p} lifting a box with bent knees | lifting back posture
{p} carrying a backpack on both shoulders | bag posture
{p} carrying a heavy shoulder bag | shoulder posture
{p} standing with good posture | straight back
{p} stretching the neck | neck stretch
{p} stretching at the office desk | break work stretch
{p} driving a car with hands on the wheel | car seat driving
an adjustable car seat | driving posture
{p} working on a laptop at a table | computer work office
{p} resting tired eyes away from a computer | eye screen
{p} walking in a park | walk exercise trees
{p} climbing stairs | stairs climb exercise steps
{p} walking uphill on a path | walk climb exercise
a pair of walking shoes | sneakers exercise
{p} jogging in a park | running exercise
{p} riding a bicycle | bike cycling exercise
{p} swimming in a pool | swim exercise water
{p} doing squats at home | exercise workout legs
{p} doing a plank on a mat | exercise workout core
{p} lifting light dumbbells | exercise strength muscle workout
{p} doing yoga on a mat | stretch exercise relax
{p} stretching the legs before exercise | stretch warmup
{p} dancing at home | exercise fun music
{p} resting on a bench after a workout | exercise tired rest
{p} checking a sports watch | heart rate exercise
{p} gardening with potted plants | hobby outdoor
two friends walking together | walk couple exercise
a family playing in a park | children outdoor fun
{p} breathing calmly with a hand on the chest | deep breath relax
{p} meditating cross-legged | meditation calm relax
{p} looking stressed at a messy desk | stress work anxiety
{p} looking worried | stress anxiety nervous
{p} smiling with relief | happy calm mood
{p} laughing with friends | friends happy talking
two friends talking on a sofa | conversation support friends
{p} hugging a friend | hug support friends
{p} listening to music with headphones | relax music hobby
{p} painting on a canvas | hobby art
{p} writing in a notebook | journal gratitude planning
{p} turning off a smartphone | phone screen break
{p} sitting under a tree | nature relax park
{p} concentrating on a puzzle | brain focus memory
{p} trying to remember something | memory brain thinking
{p} washing hands with soap | hands clean hygiene water
a bar of soap with bubbles | hands clean hygiene
{p} brushing teeth | toothbrush teeth dental
a toothbrush with toothpaste | teeth dental brushing
{p} using dental floss | teeth dental gums
{p} applying sunscreen on the face | sun skin protection
a bottle of sunscreen and sunglasses | sun skin protection
{p} wearing sunglasses | sun eye protection
{p} sneezing into the elbow | cold flu cough
{p} using a tissue | cold allergy nose sneeze
{p} talking with a friendly doctor | medical consultation checkup
{p} having blood pressure measured | pressure doctor checkup
a doctor writing on a clipboard | medical checkup consultation
a stethoscope | doctor heart checkup
{p} fastening a seat belt | car safety driving
{p} opening a window to fresh air | ventilation home
{p} cleaning a kitchen counter | clean home hygiene
{p} with goosebumps on the arm in the cold | cold skin shiver
{p} wearing a warm coat and scarf | cold winter
{p} rubbing the eyes | eye tired itchy
{p} listening with a hand near the ear | hearing ear sound
{p} holding the forehead | headache head tension
{p} looking at hands with wrinkled fingertips | fingers skin water
{p} touching the cheek in front of a mirror | skin face
"""
# Prompt separado para PESSOAS e para OBJETOS: falar de mãos ou personagem num objeto faz a IA
# desenhar mãos soltas em volta dele, ou até um rosto.
ESTILOS_CENA = {
    ("3d", "pessoa"): ("Modern 3D cartoon render of {desc}. Friendly character with natural proportions, soft studio "
                       "lighting, bright cheerful colors. One clear action, simple composition, smooth plain light "
                       "mint background with empty space around."),
    ("2d", "pessoa"): ("Modern flat 2D vector illustration of {desc}. Clean simple shapes, natural proportions, bright "
                       "friendly colors. One clear action, simple composition, smooth plain light cream background "
                       "with empty space around."),
    ("3d", "objeto"): ("Realistic 3D product render of {desc}. Still life, the object alone resting on a smooth "
                       "surface, soft studio lighting, bright fresh colors, high detail. Centered, fully visible, "
                       "with empty space around, plain light mint background."),
    ("2d", "objeto"): ("Modern flat 2D vector icon illustration of {desc}. Still life, the object alone, clean simple "
                       "shapes, bright fresh colors, soft shadow. Centered, fully visible, with empty space around, "
                       "plain light cream background."),
}
GENTE = re.compile(r"\b(woman|man|friends?|family|doctor writing)\b")

# Imagens da primeira leva com defeito (borrão embaixo, mãos soltas, rosto em fruta): são apagadas uma única
# vez e geradas de novo com os prompts corrigidos.
REFAZER = """
bowl-fresh-green-salad-healthy-food-vegetables-2d-v1
clear-glass-water-drinking-hydration-cup-2d-v1
older-man-wearing-sun-hat-under-bright-hot-summer-heat-2d-v1
plate-rice-beans-salad-grilled-chicken-healthy-food-meal-lunch-2d-v1
red-apple-fruit-healthy-snack-2d-v1
reusable-water-bottle-drinking-hydration-sport-2d-v1
young-man-drinking-glass-water-hydration-thirsty-2d-v1
young-man-wiping-sweat-forehead-after-exercise-sweating-workout-tired-2d-v1
young-woman-fanning-face-hot-day-heat-sweating-summer-2d-v1
young-woman-filling-water-bottle-kitchen-tap-drinking-filtered-hydration-2d-v1
bowl-fresh-green-salad-healthy-food-vegetables-3d-v1
bowl-mixed-fresh-fruits-healthy-food-fruit-3d-v1
bowl-vegetable-soup-food-hot-healthy-3d-v1
fresh-coconut-straw-water-drinking-hydration-3d-v1
older-man-fanning-face-hot-day-heat-sweating-summer-3d-v1
older-woman-wearing-sun-hat-under-bright-hot-summer-heat-3d-v1
plate-rice-beans-salad-grilled-chicken-healthy-food-meal-lunch-3d-v1
reusable-water-bottle-drinking-hydration-sport-3d-v1
slice-fresh-watermelon-fruit-hydration-summer-3d-v1
young-woman-drinking-glass-water-hydration-thirsty-3d-v1
young-woman-wiping-sweat-forehead-after-exercise-sweating-workout-tired-3d-v1
""".split()


def refazer_defeituosas():
    marca = PASTA.parent / "cenas_versao.txt"
    if marca.exists():
        return
    apagadas = 0
    for nome in REFAZER:
        arq = PASTA.parent / ("cenas-3d" if "-3d-" in nome else "cenas-2d") / f"{nome}.jpg"
        if arq.exists():
            arq.unlink()
            apagadas += 1
    marca.write_text("2\n", encoding="utf-8")
    print(f"Imagens com defeito apagadas para refazer: {apagadas}")


def lista_cenas():
    """(chave, pasta, nome do arquivo, prompt): primeiro a variação 1 de todas as cenas, depois a 2..."""
    linhas = [l.strip() for l in CENAS.splitlines() if l.strip()]
    for v in range(VARIACOES):
        for i, linha in enumerate(linhas):
            desc, _, extras = (p.strip() for p in linha.partition("|"))
            for e, estilo in enumerate(("3d", "2d")):
                tipo = "pessoa" if "{p}" in desc or GENTE.search(desc) else "objeto"
                pessoa = PESSOAS_CENA[(i + 2 * v + e) % 4]
                texto = desc.replace("{p}", ("an " if pessoa[0] == "o" else "a ") + pessoa)
                palavras = []
                for w in re.findall(r"[a-z]+", f"{texto} {extras}".lower()):
                    if len(w) > 2 and w not in PARADAS and w not in palavras:
                        palavras.append(w)
                nome = "-".join(palavras) + f"-{estilo}-v{v + 1}"
                yield f"cena:{nome}", PASTA.parent / f"cenas-{estilo}", nome, ESTILOS_CENA[estilo, tipo].format(desc=texto)


def gerar_cenas(novos, falhas):
    """Completa as cenas até o LIMITE da execução. Retoma de onde parou (o arquivo existir = já feita)."""
    for chave, pasta, nome, prompt in lista_cenas():
        if any((pasta / f"{nome}{ext}").exists() for ext in (".jpg", ".png")) or falhas.get(chave, 0) >= MAX_FALHAS:
            continue
        if novos[0] >= LIMITE:
            raise StopIteration
        print(f"[{novos[0] + 1}/{LIMITE}] {nome}")
        pasta.mkdir(parents=True, exist_ok=True)
        bruto = gerar_imagem(prompt)
        if bruto:
            salvar_imagem(bruto, nome, pasta)
            novos[0] += 1
        else:
            falhas[chave] = falhas.get(chave, 0) + 1
            salvar_falhas(falhas)
        time.sleep(PAUSA)


PARADAS = {"the", "with", "and", "of", "in", "on", "a", "an", "human", "showing", "between", "from"}


def nome_arquivo(en, desc, palavras, variacao):
    """Nome só com palavras em inglês (o imagens.py casa essas palavras com o termo da cena)."""
    candidatas = re.findall(r"[a-z]+", f"{en} {desc}".lower())
    for p in palavras:
        if p.isascii():  # palavras-chave em inglês (ou comuns aos dois idiomas)
            candidatas += re.findall(r"[a-z]+", p.lower())
    candidatas += ["anatomy", "medical", "illustration"]
    usadas = []
    for w in candidatas:
        if len(w) > 2 and w not in PARADAS and w not in usadas:
            usadas.append(w)
    return "-".join(usadas[:14]) + f"-v{variacao}"


class CotaEsgotada(Exception):
    pass


def carregar_indice():
    if INDICE.exists():
        try:
            return json.loads(INDICE.read_text(encoding="utf-8"))
        except Exception:
            print("Aviso: indice.json ilegível, recriando.")
    return []


def carregar_falhas():
    if FALHAS.exists():
        try:
            return json.loads(FALHAS.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def salvar_falhas(falhas):
    FALHAS.write_text(json.dumps(falhas, ensure_ascii=False, indent=2), encoding="utf-8")


def salvar_indice(itens):
    INDICE.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")


def gerar_imagem_gemini(prompt):
    """Devolve os bytes da imagem, ou None se falhar. Levanta CotaEsgotada no 429."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO}:generateContent"
    corpo = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": "9:16"},
        },
    }
    cabecalhos = {"Content-Type": "application/json", "x-goog-api-key": API_KEY}
    dados = None
    for tentativa in range(3):
        req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers=cabecalhos)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                dados = json.load(r)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:300]
            if e.code == 429:
                if tentativa == 2:
                    raise CotaEsgotada(msg)
                espera = 20 * (tentativa + 1)
                print(f"  limite de uso (429), aguardando {espera}s...")
                time.sleep(espera)
                continue
            if e.code >= 500:
                time.sleep(10)
                continue
            print(f"  erro HTTP {e.code}: {msg}")
            return None
        except Exception as e:  # rede, timeout...
            print(f"  falha de rede: {e}")
            time.sleep(10)
    if not dados:
        return None
    try:
        partes = dados["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError):
        print(f"  sem imagem na resposta: {str(dados)[:200]}")
        return None
    for p in partes:
        inline = p.get("inlineData") or p.get("inline_data")
        if inline and inline.get("data"):
            return base64.b64decode(inline["data"])
    print("  resposta sem imagem (possível bloqueio de segurança)")
    return None


def gerar_imagem_cloudflare(prompt):
    """FLUX.1 schnell no Cloudflare Workers AI (plano gratuito: 10.000 neurônios por dia)."""
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT}/ai/run/{CF_MODELO}"
    cabecalhos = {
        "Authorization": f"Bearer {CF_TOKEN}",
        "Content-Type": "application/json",
        "User-Agent": "saude-automatica/1.0",
    }
    corpo = {"prompt": prompt, "steps": 4}
    dados = None
    for _ in range(3):
        req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers=cabecalhos)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                dados = json.load(r)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:300]
            if e.code == 429 or "neuron" in msg.lower() or "4006" in msg:
                raise CotaEsgotada(msg)
            if e.code >= 500:
                time.sleep(10)
                continue
            print(f"  erro HTTP {e.code}: {msg}")
            return None
        except Exception as e:
            print(f"  falha de rede: {e}")
            time.sleep(10)
    if not dados:
        return None
    b64 = (dados.get("result") or {}).get("image") or dados.get("image")
    if not b64:
        print(f"  sem imagem na resposta: {str(dados)[:200]}")
        return None
    return base64.b64decode(b64)


def gerar_imagem(prompt):
    if PROVEDOR == "cloudflare":
        return gerar_imagem_cloudflare(prompt)
    return gerar_imagem_gemini(prompt)


def _borda_lisa(quadrado, y):
    """True se a linha da borda é só fundo (dá para continuar); False se a figura encosta nela."""
    from PIL import ImageStat
    faixa = quadrado.crop((0, y, quadrado.width, y + 6)).resize((60, 1))
    return max(ImageStat.Stat(faixa).stddev) < 9


def _continuar(quadrado, y, altura):
    from PIL import Image, ImageFilter
    faixa = quadrado.crop((0, y, quadrado.width, y + 6)).resize((quadrado.width, altura), Image.BICUBIC)
    return faixa.filter(ImageFilter.GaussianBlur(30))


def para_vertical(img):
    """Imagem quadrada -> 1080x1920, sem esticar o que encosta na borda:
    - fundo liso em cima e embaixo: o quadrado fica inteiro no meio e o fundo continua
    - figura cortada embaixo (pessoa da cintura para cima): aproxima e encosta a figura na base do vídeo
    - figura encostando em cima: preenche a tela toda"""
    from PIL import Image
    largura, altura = 1080, 1920
    base = img.resize((largura, largura), Image.LANCZOS)
    topo_liso, fundo_liso = _borda_lisa(base, 0), _borda_lisa(base, largura - 6)
    lado = largura if topo_liso and fundo_liso else 1440 if topo_liso else altura
    quadrado = img.resize((lado, lado), Image.LANCZOS)
    x = (lado - largura) // 2
    quadrado = quadrado.crop((x, 0, x + largura, lado))
    y = (altura - lado) // 2 if lado == largura else altura - lado
    tela = Image.new("RGB", (largura, altura))
    if y:
        tela.paste(_continuar(quadrado, 0, y), (0, 0))
    tela.paste(quadrado, (0, y))
    if y + lado < altura:
        tela.paste(_continuar(quadrado, lado - 6, altura - y - lado), (0, y + lado))
    return tela


def salvar_imagem(bruto, base, pasta=None):
    """Converte para JPEG vertical (leve) se o Pillow existir; senão salva como veio."""
    pasta = pasta or PASTA
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(bruto)).convert("RGB")
        if abs(img.width / img.height - 1) < 0.1:  # quadrada (FLUX): monta o formato vertical
            img = para_vertical(img)
        destino = pasta / f"{base}.jpg"
        img.save(destino, "JPEG", quality=88, optimize=True)
    except ImportError:
        destino = pasta / f"{base}.png"
        destino.write_bytes(bruto)
    return destino.name


def main():
    if PROVEDOR == "cloudflare":
        print(f"Provedor: Cloudflare Workers AI ({CF_MODELO})")
    elif API_KEY:
        print(f"Provedor: Gemini ({MODELO})")
    else:
        print("ERRO: defina CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN (grátis) ou GEMINI_API_KEY.")
        sys.exit(1)
    PASTA.mkdir(parents=True, exist_ok=True)
    refazer_defeituosas()
    indice = carregar_indice()
    falhas = carregar_falhas()
    feitos = {(i["tema_id"], i["variacao"]) for i in indice if (PASTA / i["arquivo"]).exists()}

    novos = 0
    try:
        for v in range(VARIACOES):  # primeiro todas as variações 1, depois as 2...
            for tid, pt, en, desc, palavras in TEMAS:
                if (tid, v + 1) in feitos:
                    continue
                if falhas.get(f"{tid}_{v + 1}", 0) >= MAX_FALHAS:
                    continue  # a API já recusou esta imagem duas vezes: pula
                base = nome_arquivo(en, desc, palavras, v + 1)
                if novos >= LIMITE:
                    raise StopIteration
                print(f"[{novos + 1}/{LIMITE}] {pt} (variação {v + 1})")
                estilo = ESTILO_FLUX if PROVEDOR == "cloudflare" else ESTILO
                prompt = estilo.format(desc=desc, angulo=ANGULOS[v % len(ANGULOS)])
                bruto = gerar_imagem(prompt)
                if bruto:
                    nome = salvar_imagem(bruto, base)
                    indice.append({
                        "arquivo": nome, "tema_id": tid, "nome_pt": pt,
                        "nome_en": en, "palavras": palavras, "variacao": v + 1,
                    })
                    salvar_indice(indice)  # salva a cada imagem: nada se perde
                    novos += 1
                else:
                    falhas[f"{tid}_{v + 1}"] = falhas.get(f"{tid}_{v + 1}", 0) + 1
                    salvar_falhas(falhas)
                time.sleep(PAUSA)
        contador = [novos]
        try:
            gerar_cenas(contador, falhas)
        finally:
            novos = contador[0]
    except StopIteration:
        print("Limite da execução atingido.")
    except CotaEsgotada as e:
        print(f"Cota da API esgotada, parando por hoje. Rode de novo depois. ({e})")

    puladas = sum(1 for n in falhas.values() if n >= MAX_FALHAS)
    if puladas:
        print(f"Imagens recusadas pela API e puladas: {puladas}")
    total = len(TEMAS) * VARIACOES
    cenas = list(lista_cenas())
    prontas = sum((p / f"{n}.jpg").exists() or (p / f"{n}.png").exists() for _, p, n, _ in cenas)
    print(f"Concluído: {novos} novas imagens. Anatomia: {len(indice)} de {total}. "
          f"Cenas 2D e 3D: {prontas} de {len(cenas)}.")


if __name__ == "__main__":
    main()

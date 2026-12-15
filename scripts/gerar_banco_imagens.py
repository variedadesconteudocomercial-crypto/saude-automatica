
#!/usr/bin/env python3
"""Gera um banco de imagens (ilustração médica 3D / científica) com o Gemini.

- Salva em assets/imagens/anatomia/<palavras-em-ingles>-v<n>.jpg: é a biblioteca própria que o
  imagens.py já consulta (ele casa as palavras do nome do arquivo com a cena do vídeo)
- Mantém indice.json na mesma pasta
- Retoma de onde parou: imagens que já existem não são geradas de novo
- Para sozinho ao atingir o LIMITE da execução ou se a cota da API acabar

Variáveis de ambiente:
  GEMINI_API_KEY   (obrigatória)
  IMAGEM_MODELO    modelo de imagem (padrão: gemini-2.5-flash-image)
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

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODELO = os.environ.get("IMAGEM_MODELO", "").strip() or "gemini-2.5-flash-image"
LIMITE = int(os.environ.get("LIMITE") or 40)
VARIACOES = min(int(os.environ.get("VARIACOES") or 2), 3)
PAUSA = float(os.environ.get("PAUSA") or 8)

ESTILO = (
    "Professional 3D medical illustration of {desc}. {angulo}. "
    "Scientific illustration style, realistic and anatomically accurate, "
    "soft studio lighting, subtle rim glow, high detail, smooth materials, "
    "deep navy-blue gradient background, vertical 9:16 composition with the "
    "subject centered and empty space at the top and bottom. "
    "No text, no labels, no letters, no numbers, no arrows, no watermark, no logo."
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
    ("mitocondria", "Mitocôndria", "Mitochondria", "a mitochondrion in cross-section showing cristae",
     ["mitocôndria", "energia", "cansaço", "mitochondria", "energy", "fatigue"]),
    ("reprodutor_feminino", "Sistema reprodutor feminino", "Female reproductive system", "the female reproductive system, uterus, ovaries and fallopian tubes, anatomical",
     ["útero", "ovário", "menstruação", "gravidez", "uterus", "ovaries", "pregnancy"]),
    ("reprodutor_masculino", "Sistema reprodutor masculino", "Male reproductive system", "the male reproductive system, anatomical cross-section with prostate",
     ["próstata", "testosterona", "prostate", "testosterone"]),
    ("linfatico", "Sistema linfático", "Lymphatic system", "the human lymphatic system with lymph nodes",
     ["linfonodo", "ínguas", "sistema linfático", "lymph node", "lymphatic"]),
    ("garganta", "Garganta e laringe", "Throat and larynx", "the human throat, larynx and esophagus in cross-section",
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


def salvar_indice(itens):
    INDICE.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")


def gerar_imagem(prompt):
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
    for tentativa in range(4):
        req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers=cabecalhos)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                dados = json.load(r)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:300]
            if e.code == 429:
                if tentativa == 3:
                    raise CotaEsgotada(msg)
                espera = 30 * (tentativa + 1)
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


def salvar_imagem(bruto, base):
    """Converte para JPEG (leve) se o Pillow existir; senão salva como veio."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(bruto)).convert("RGB")
        destino = PASTA / f"{base}.jpg"
        img.save(destino, "JPEG", quality=88, optimize=True)
    except ImportError:
        destino = PASTA / f"{base}.png"
        destino.write_bytes(bruto)
    return destino.name


def main():
    if not API_KEY:
        print("ERRO: defina GEMINI_API_KEY.")
        sys.exit(1)
    PASTA.mkdir(parents=True, exist_ok=True)
    indice = carregar_indice()
    feitos = {(i["tema_id"], i["variacao"]) for i in indice if (PASTA / i["arquivo"]).exists()}

    novos = 0
    try:
        for v in range(VARIACOES):  # primeiro todas as variações 1, depois as 2...
            for tid, pt, en, desc, palavras in TEMAS:
                if (tid, v + 1) in feitos:
                    continue
                base = nome_arquivo(en, desc, palavras, v + 1)
                if novos >= LIMITE:
                    raise StopIteration
                print(f"[{novos + 1}/{LIMITE}] {pt} (variação {v + 1})")
                prompt = ESTILO.format(desc=desc, angulo=ANGULOS[v % len(ANGULOS)])
                bruto = gerar_imagem(prompt)
                if bruto:
                    nome = salvar_imagem(bruto, base)
                    indice.append({
                        "arquivo": nome, "tema_id": tid, "nome_pt": pt,
                        "nome_en": en, "palavras": palavras, "variacao": v + 1,
                    })
                    salvar_indice(indice)  # salva a cada imagem: nada se perde
                    novos += 1
                time.sleep(PAUSA)
    except StopIteration:
        print("Limite da execução atingido.")
    except CotaEsgotada as e:
        print(f"Cota da API esgotada, parando por hoje. Rode de novo depois. ({e})")

    total = len(TEMAS) * VARIACOES
    print(f"Concluído: {novos} novas imagens. Banco: {len(indice)} de {total} previstas.")


if __name__ == "__main__":
    main()

# 🩺 Saúde Automática

Canal dark de saúde e bem-estar no YouTube Shorts, 100% automático e gratuito, rodando só no GitHub Actions (sem PC, sem Docker).

## ⚠️ Aviso

Todo o conteúdo tem fins exclusivamente informativos e educativos. Ele **não substitui** consulta, diagnóstico ou tratamento com médico, nutricionista, psicólogo ou outro profissional de saúde.

## 🔁 Como funciona

1. Pega o próximo tema de `temas.txt`
2. **Gemini** escreve o roteiro, alternando 5 formatos (mito ou verdade, o que acontece no corpo, 3 hábitos, você sabia, erro comum)
3. Um **filtro de segurança** reprova roteiros com promessa de cura, doses, "milagre", "detox" etc. Ele refaz até 3 vezes e, se não passar, pula o tema
4. **Edge-TTS** gera a voz e a legenda sincronizada
5. **Pexels/Pixabay** fornecem 4 a 6 fotos verticais, uma para cada trecho
6. **FFmpeg** monta o Short 1080x1920 com zoom lento, legenda grande, aviso no topo e música opcional
7. Publica no YouTube e salva o progresso em `estado.json` e `historico.csv`

## 📂 Estrutura

```
saude-automatica/
├── .github/workflows/saude.yml   ← agenda (09h e 19h de Brasília)
├── scripts/
│   ├── main.py        ← junta tudo
│   ├── roteiro.py     ← Gemini + filtro de segurança
│   ├── narracao.py    ← voz + legenda
│   ├── imagens.py     ← fotos verticais
│   ├── video.py       ← montagem FFmpeg
│   └── youtube.py     ← publicação
├── assets/musica/     ← (opcional) coloque .mp3 sem direitos autorais
├── temas.txt          ← lista de temas: "categoria | tema"
├── estado.json        ← qual tema é o próximo
└── requirements.txt
```

## 🔑 Configuração (Settings → Secrets and variables → Actions)

| Nome | Tipo | Obrigatório |
|---|---|---|
| `GEMINI_API_KEY` | Secret | sim |
| `PIXABAY_KEY` | Secret | sim (ou PEXELS_KEY) |
| `PEXELS_KEY` | Secret | opcional |
| `YT_CLIENT_ID` | Secret | sim |
| `YT_CLIENT_SECRET` | Secret | sim |
| `YT_REFRESH_TOKEN` | Secret | sim (do canal de saúde) |
| `GEMINI_MODELO` | Variable | opcional (padrão: gemini-3.5-flash-lite) |

## ▶️ Testar

Actions → **Saúde Automática** → Run workflow → `publicar = false`.
Ao terminar, baixe o vídeo em **Artifacts** e confira. Quando estiver bom, rode com `publicar = true`; depois disso a agenda publica sozinha.

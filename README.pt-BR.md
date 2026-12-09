# FFMPEGbyLimitBreaking

> [English](README.md) · **Português (BR)**

![Antigravity Skill](https://img.shields.io/badge/Antigravity-Skill-6366f1?style=flat-square)
![FFmpeg](https://img.shields.io/badge/FFmpeg-7.0%2B%20%7C%209.x%20tested-007808?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B%20(stdlib%20only)-3776ab?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

Skill profissional de **FFmpeg & FFprobe** projetada para o **Antigravity** operar edição de vídeo, pós-produção, gerenciamento de cor/HDR, masterização de áudio e transcodificação com **máxima qualidade, zero limitações artificiais e mínimo consumo de tokens**.

---

## Por que esta skill é diferente?

A maioria das skills de FFmpeg cai em um de dois extremos:
- **Monolitos de receitas datadas:** despejam milhares de tokens fixos no contexto com flags obsoletas (`-strict experimental`, `scale=-1` quebrando x264, `setpts` sem áudio, falta de `yuv420p` e zero HDR).
- **Caixas-pretas pesadas:** substituem o FFmpeg por dezenas de scripts proprietários que engessam o agente e proíbem rodar `ffmpeg` nativo.

**`FFMPEGbyLimitBreaking`** usa uma arquitetura em **3 camadas (*Progressive Disclosure* + Micro-módulos + Scripts JSON compactos)**:
1. **Liberdade total:** o agente compõe qualquer comando ou *filtergraph* nativo do FFmpeg sem amarras.
2. **Economia real de tokens:** o núcleo (`SKILL.md`) tem apenas **85 linhas (~1.335 tokens)** e abre somente os micro-módulos necessários (0 arquivos extras em tarefas simples; 1–2 em edições complexas).
3. **Qualidade verificada na prática:** os scripts `probe.py` e `verify.py` (stdlib pura, **0 tokens de código** no contexto) substituem dumps gigantes de `ffprobe` por ~20 linhas de JSON, testam a GPU em **runtime**, validam `+faststart`, medem **VMAF/SSIM** em passo único e geram *contact sheets* 3×2 para inspeção visual pelo próprio agente.

---

## Arquitetura & Orçamento de Tokens

```text
.agents/skills/ffmpeg/
├── SKILL.md                       # Núcleo enxuto (~85 linhas / ~1.335 tokens): fluxo, invariantes e roteador
├── scripts/                       # 0 tokens no contexto (executados sob demanda)
│   ├── probe.py                   # Probe compacto de mídia (HDR, VFR, streams) + teste real de GPU e updates
│   └── verify.py                  # Validação pós-render: +faststart, decode check, VMAF/SSIM e contact sheet 3×2
└── references/                    # Micro-módulos abertos somente quando a tarefa exige
    ├── encoding.md                # (~1.490 tok) CPU (x264/x265/SVT-AV1/VP9/ProRes/FFV1) vs GPU (NVENC/CUDA/VAAPI/QSV/VideoToolbox)
    ├── color-hdr.md               # (~1.330 tok) 10-bit SDR vs HDR10/HLG/DoVi, tonemapping zscale, LUTs Log, VFR→CFR, bwdif
    ├── timeline-cuts.md           # (~1.630 tok) Seeking moderno, jump cuts, concat seguro, xfade, tempo, slideshows, reparo
    ├── compositing-fx.md          # (~1.460 tok) Scale/crop/pad, reframe 9:16, PiP, B-roll, watermark, greenscreen, Ken Burns, denoise, vidstab
    ├── subtitles.md               # (~910 tok)   Soft subs (MP4/MKV), burn-in libass (&HAABBGGRR), fontes, safe zones 9:16
    ├── audio.md                   # (~1.105 tok) loudnorm 2-pass EBU R128, libsoxr, librubberband, ducking, voz, sync/drift, ASR
    └── delivery-qa.md             # (~1.240 tok) Presets atuais, GIF 1-pass, WebP, storyboards, capítulos/metadados/capa, batch, VMAF
```

| Cenário | Arquivos lidos no contexto | Custo aproximado |
|---|---|---|
| Conversa sem mídia (descoberta) | Apenas frontmatter YAML | **~48 tokens** |
| Tarefa simples (remux, corte lossless, extração) | `SKILL.md` + saída JSON do `probe.py` | **~1.500 tokens** |
| Edição complexa (ex.: HDR + legendas + áudio) | `SKILL.md` + 1–2 micro-módulos + scripts | **~2.900–4.300 tokens** |

---

## Funcionalidades

### Edição de Vídeo & Linha do Tempo
- **Cortes sem perda e *frame-accurate*:** *input seeking* moderno (`-ss` antes de `-i`), preservando sincronismo em fontes VFR.
- **Jump cuts e silêncios:** detecção de pausas (`silencedetect`), cortes múltiplos com `setpts=PTS-STARTPTS` / `asetpts=PTS-STARTPTS`.
- **Concatenação segura e transições:** *concat demuxer* sem perda para clipes idênticos, *concat filter* normalizado para clipes heterogêneos, `xfade` + `acrossfade` com `yuv420p` garantido.
- **Velocidade & Câmera Lenta:** `setpts` sincronizado com **`librubberband`** (preservação de timbre de estúdio, com fallback para `atempo`) e `minterpolate` para *slow-motion* suave.
- **Slideshows, reparo e projetos complexos:** imagem→vídeo com `xfade`, reparo de timestamps (`-fflags +genpts`), `-filter_complex_script` e intermediários sem perda (`FFV1` / `ProRes`).

### Composição, Enquadramento & Restauração
- **Escala e Reframe 16:9 ↔ 9:16 ↔ 1:1:** `lanczos` / `scale_cuda`, dimensões pares (`-2`), `setsar=1:1`, *crop*, *pad*, fundo desfocado para Reels/Shorts/TikTok e `cropdetect`.
- **Overlays, PiP, B-roll & Greenscreen:** marcas d'água transparentes rápidas (`colorchannelmixer`, nunca `geq` lento), *Picture-in-Picture*, B-roll temporizado, tela dividida (`hstack`/`vstack`), `chromakey` + `despill` e desfoque de privacidade (`boxblur`).
- **Efeitos e Restauração:** **Ken Burns** suave sem *jitter* (`zoompan`), estabilização em 2 passos (`libvidstab`), denoise (`hqdn3d`/`nlmeans`), anti-banding (`deband`) e preservação de canal **alpha** (`ProRes 4444` / `WebM VP9`).

### Cor, HDR & Dispositivos Reais
- **10-bit ≠ HDR:** distingue 10-bit SDR (ex.: GoPro) de HDR real (iPhone Dolby Vision/HLG, HDR10) pelas tags de cor reais.
- **Preservação HDR ou Tone-Mapping HDR → SDR:** mantém HEVC 10-bit + metadados BT.2020/PQ/HLG ou converte para SDR via `zscale` + `tonemap` (`hable` / `mobius`), com proteção contra erro `code 3074`.
- **Log / LUTs & Correções:** aplicação de `.cube` (`lut3d`), conformação VFR → CFR (`-fps_mode cfr`) para celular/OBS/Zoom e desentrelaçamento (`bwdif` / `bwdif_cuda`).

### Legendas & Textos
- **Soft subs e Burn-in (`libass`):** embutir SRT/ASS (`mov_text` em MP4, `srt`/`ass` em MKV), queimar legendas sempre *após* crop/escala, `force_style` com ordem `&HAABBGGRR`, fontes customizadas (`fontsdir`) e **áreas seguras** para vídeos verticais.
- **Títulos e *Lower Thirds*:** `drawtext` via `textfile=` para evitar bugs de acentuação e escape.

### Masterização de Áudio
- **Cópia sem perda primeiro (`-c:a copy`)** e codecs ideais (`aac`, `libopus`, `flac`, `pcm_s24le`, `libmp3lame -q:a 2`).
- **Loudness EBU R128 em 2 passos (`loudnorm` linear):** alvos precisos para YouTube/Reels (`-14 LUFS`), Podcast (`-16 LUFS`) e Broadcast (`-23 LUFS`) com *true-peak* controlado e reamostragem **`libsoxr`**.
- **Mixagem, Ducking & Voz:** `amix` corrigido com `normalize=0` + `alimiter`, *sidechain ducking* de música sob narração (`sidechaincompress`), limpeza de voz (`highpass`, `afftdn`, `arnndn`, `acompressor`), correção de sync (`-itsoffset`) / *drift*, downmix 5.1 → estéreo e extração 16 kHz mono para Whisper/ASR.

### Codecs, Aceleração por Hardware & QA
- **CPU de referência:** `libx264 -preset slow`, `libx265` (`-tag:v hvc1` para Apple/QuickTime), **`libsvtav1` 10-bit**, `libvpx-vp9` (2-pass + `-row-mt 1`), `prores_ks`, `ffv1` e 2-pass ABR para limite exato de tamanho.
- **GPU testada em runtime (`probe.py --env`):**
  - **NVIDIA NVENC (Turing / Ampere / Ada+):** `h264_nvenc`, `hevc_nvenc` 8-bit & **10-bit (`p010le`)**, `av1_nvenc` (apenas GPUs com suporte real em hardware, ex.: RTX 40+) e pipeline zero-copy `scale_cuda` — sempre com tuning de qualidade (`-preset p7 -tune hq -rc vbr -cq ... -b:v 0 -multipass fullres -spatial-aq 1 -temporal-aq 1`).
  - **Portabilidade multi-GPU:** detecção automática de **Linux VAAPI** (AMD/Intel), **Intel QSV** e **macOS VideoToolbox**.
- **Entrega, Capítulos & QA:** presets atualizados (YouTube, Reels/Shorts/TikTok, Web/Discord/WhatsApp, Archival), GIF 1-pass de alta qualidade (`stats_mode=diff`), WebP animado, storyboards rápidos (`-skip_frame nokey`), capítulos (`FFMETADATA1`), limpeza de metadados de privacidade, capa embutida (`attached_pic`), batch seguro (`-nostdin`) e métricas objetivas (**VMAF** + **SSIM** em passo único imune a diferenças de timebase MKV↔MP4).

---

## Requisitos

- **FFmpeg 7.0+** (recomendado **8.x / 9.x**) + **`ffprobe`** no `PATH`
- **Python 3.10+** (apenas biblioteca padrão — zero dependências `pip`)
- *(Opcional)* GPU NVIDIA (NVENC/CUDA), AMD/Intel (VAAPI/QSV) ou Apple Silicon (VideoToolbox)

### Instalar ou atualizar o FFmpeg

```bash
# Arch Linux / CachyOS
sudo pacman -Syu ffmpeg

# Ubuntu / Debian
sudo apt update && sudo apt install ffmpeg

# Fedora
sudo dnf install ffmpeg

# macOS (Homebrew)
brew install ffmpeg
```

---

## Instalação no Antigravity

### Opção 1 — Instalação Global (recomendada: disponível em todos os projetos)

```bash
git clone https://github.com/limitbreakingofc/FFMPEGbyLimitBreaking.git /tmp/FFMPEGbyLimitBreaking
mkdir -p ~/.gemini/config/skills
cp -r /tmp/FFMPEGbyLimitBreaking/.agents/skills/ffmpeg ~/.gemini/config/skills/ffmpeg
rm -rf /tmp/FFMPEGbyLimitBreaking
```

### Opção 2 — Instalação Local em um Projeto (versionável via Git)

```bash
git clone https://github.com/limitbreakingofc/FFMPEGbyLimitBreaking.git /tmp/FFMPEGbyLimitBreaking
mkdir -p .agents/skills
cp -r /tmp/FFMPEGbyLimitBreaking/.agents/skills/ffmpeg .agents/skills/ffmpeg
rm -rf /tmp/FFMPEGbyLimitBreaking
```

### Verificar instalação e capacidades da sua máquina

```bash
# Se instalou globalmente:
python3 ~/.gemini/config/skills/ffmpeg/scripts/probe.py --env --check-update

# Se instalou localmente no projeto:
python3 .agents/skills/ffmpeg/scripts/probe.py --env --check-update
```

O comando devolve ~20 linhas de JSON confirmando a versão do FFmpeg, se existe atualização disponível no gerenciador de pacotes e quais encoders/filtros de GPU funcionam de verdade na sua placa.

---

## Exemplos de Prompts no Antigravity

Depois de instalar, basta pedir naturalmente:

- *"Corta os trechos de 0:15 a 0:45 e 1:10 a 1:50 de `raw.mp4`, junta com fade de 0.5s e normaliza o áudio para -14 LUFS."*
- *"Converte esse vídeo HDR do iPhone (`clip.mov`) para 1080p SDR sem lavar as cores, com máxima qualidade para YouTube, e confere o resultado visualmente."*
- *"Adapta `podcast.mp4` para Reels 9:16 com fundo desfocado, queima `legendas.srt` respeitando as safe zones e faz ducking de `trilha.mp3` por baixo da voz."*
- *"Comprime `gravacao.mkv` usando a GPU NVIDIA em HEVC 10-bit com qualidade quase transparente e mede o VMAF contra o original."*
- *"Estabiliza `camera_mao.mp4`, remove o ruído de fundo da voz e gera um GIF nítido de 5 segundos começando em 0:22."*
- *"Remove metadados de GPS/câmera de `video.mp4`, adiciona os capítulos de `capitulos.txt` e embute `capa.jpg` como thumbnail sem re-encodar."*

---

## Referência Rápida dos Scripts

### `scripts/probe.py`
```bash
python3 scripts/probe.py input.mp4                  # JSON compacto de mídia (codecs, HDR, VFR, faixas, alertas)
python3 scripts/probe.py --env                      # Versão do FFmpeg + teste real de GPU/filtros (cache diário em /tmp)
python3 scripts/probe.py --env --check-update       # Também verifica atualizações pendentes (pacman / checkupdates / brew)
python3 scripts/probe.py --env --no-cache           # Força reteste sem usar cache
```

### `scripts/verify.py`
```bash
python3 scripts/verify.py out.mp4 --source in.mp4                               # Compara saída vs original + checa +faststart
python3 scripts/verify.py out.mp4 --source in.mp4 --sheet /tmp/sheet.png        # Gera contact sheet 3×2 para inspeção visual
python3 scripts/verify.py out.mp4 --source in.mp4 --vmaf --ssim --check-decode  # VMAF + SSIM em passo único + checagem de bitstream
```

---

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](./LICENSE) para mais detalhes.

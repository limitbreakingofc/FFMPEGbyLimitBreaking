# FFMPEGbyLimitBreaking

> **English** · [Português (BR)](README.pt-BR.md)

![Antigravity Skill](https://img.shields.io/badge/Antigravity-Skill-6366f1?style=flat-square)
![FFmpeg](https://img.shields.io/badge/FFmpeg-7.0%2B%20%7C%209.x%20tested-007808?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.10%2B%20(stdlib%20only)-3776ab?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)

A production-grade **FFmpeg & FFprobe** skill built for **Antigravity** to handle video editing, post-production, HDR/color management, audio mastering, and transcoding with **studio quality, zero artificial limitations, and minimal token cost**.

---

## Why This Skill?

Most FFmpeg agent skills fall into one of two traps:
- **Bloated recipe monoliths:** dump thousands of static tokens into context with outdated flags (`-strict experimental`, `scale=-1` breaking x264, `setpts` without audio sync, missing `yuv420p`, and zero HDR awareness).
- **Heavy black-box wrappers:** replace FFmpeg with dozens of proprietary scripts that lock the agent out of running native `ffmpeg` commands.

**`FFMPEGbyLimitBreaking`** uses a **3-tier architecture (Progressive Disclosure + Micro-Modules + Compact JSON Scripts)**:
1. **Full native power:** the agent can compose any native `ffmpeg` / `ffprobe` command or filtergraph without restrictions.
2. **True token economy:** the core router (`SKILL.md`) is only **85 lines (~1,335 tokens)** and opens only the micro-module(s) required for the current task (0 extra files for simple jobs; 1–2 for complex edits).
3. **Verified quality, not guesswork:** two stdlib-only Python helpers (`probe.py` and `verify.py`, **0 code tokens** in context) replace verbose `ffprobe` dumps with ~20 lines of JSON, **runtime-verify** GPU encoders/filters, check `+faststart`, compute single-pass **VMAF/SSIM**, and generate 3×2 contact sheets so the agent can visually inspect rendered frames.

---

## Architecture & Token Budget

```text
.agents/skills/ffmpeg/
├── SKILL.md                       # Lean core (~85 lines / ~1,335 tokens): workflow, invariants & router
├── scripts/                       # 0 tokens in context (executed on demand)
│   ├── probe.py                   # Compact media probe (HDR, VFR, streams) + runtime GPU & update check
│   └── verify.py                  # Post-render QA: +faststart, decode scan, VMAF/SSIM & 3×2 contact sheet
└── references/                    # Micro-modules loaded only when needed
    ├── encoding.md                # (~1,490 tok) CPU (x264/x265/SVT-AV1/VP9/ProRes/FFV1) vs GPU (NVENC/CUDA/VAAPI/QSV/VideoToolbox)
    ├── color-hdr.md               # (~1,330 tok) 10-bit SDR vs HDR10/HLG/DoVi, zscale tone-mapping, Log LUTs, VFR→CFR, bwdif
    ├── timeline-cuts.md           # (~1,630 tok) Modern seeking, jump cuts, safe concat, xfade, speed/slow-mo, slideshows, repair
    ├── compositing-fx.md          # (~1,460 tok) Scale/crop/pad, 9:16 reframe, PiP, B-roll, watermarks, greenscreen, Ken Burns, denoise, vidstab
    ├── subtitles.md               # (~910 tok)   Soft subs (MP4/MKV), libass burn-in (&HAABBGGRR), fonts, 9:16 safe zones
    ├── audio.md                   # (~1,105 tok) 2-pass EBU R128 loudnorm, libsoxr, librubberband, ducking, voice cleanup, sync, ASR
    └── delivery-qa.md             # (~1,240 tok) Platform presets, 1-pass GIF, WebP, storyboards, chapters/metadata/cover, batching, VMAF
```

| Scenario | Loaded into Context | Estimated Cost |
|---|---|---|
| Non-media conversation (discovery) | Frontmatter YAML only | **~48 tokens** |
| Simple task (remux, lossless cut, extract) | `SKILL.md` + `probe.py` JSON output | **~1,500 tokens** |
| Complex edit (e.g. HDR + captions + audio) | `SKILL.md` + 1–2 micro-modules + scripts | **~2,900–4,300 tokens** |

---

## Features

### Video Editing & Timelines
- **Lossless & frame-accurate cuts:** modern input seeking (`-ss` before `-i`), keeping A/V sync on VFR footage.
- **Jump cuts & silence removal:** `silencedetect` plus multi-segment trims with proper `setpts=PTS-STARTPTS` / `asetpts=PTS-STARTPTS`.
- **Safe concatenation & transitions:** lossless concat demuxer for matching clips, normalized filtergraph concat for heterogeneous clips, and `xfade` + `acrossfade` with guaranteed `yuv420p` output.
- **Speed & slow motion:** `setpts` synced with **`librubberband`** (pitch-preserving time-stretch, fallback to `atempo`) and `minterpolate` optical-flow slow motion.
- **Slideshows, repair & multi-stage edits:** image-to-video `xfade` slideshows, broken timestamp recovery (`-fflags +genpts`), `-filter_complex_script` for large graphs, and lossless intermediates (`FFV1` / `ProRes`).

### Compositing, Reframing & Restoration
- **Scaling & 16:9 ↔ 9:16 ↔ 1:1 reframing:** `lanczos` / `scale_cuda`, even dimensions (`-2`), `setsar=1:1`, crop, pad, blurred vertical backgrounds, and `cropdetect`.
- **Overlays, PiP, B-roll & greenscreen:** fast alpha watermarks (`colorchannelmixer`, never slow `geq`), Picture-in-Picture, timed B-roll cutaways, split screens (`hstack`/`vstack`), `chromakey` + `despill`, and privacy redaction (`boxblur`).
- **Motion & restoration:** jitter-free **Ken Burns** (`zoompan`), 2-pass video stabilization (`libvidstab`), denoise (`hqdn3d`/`nlmeans`), anti-banding (`deband`), and **alpha channel** preservation (`ProRes 4444` / `WebM VP9`).

### Color, HDR & Real-World Devices
- **10-bit ≠ HDR:** distinguishes 10-bit SDR (e.g. GoPro) from true HDR (iPhone Dolby Vision/HLG, HDR10) via color tags.
- **HDR preservation or HDR → SDR tone-mapping:** keeps 10-bit HEVC + BT.2020/PQ/HLG metadata intact, or tone-maps cleanly to Rec.709 SDR via `zscale` + `tonemap` (`hable` / `mobius`), with handling for `zscale code 3074`.
- **Log LUTs & format fixes:** `.cube` LUT application (`lut3d`), VFR → CFR conforming (`-fps_mode cfr`) for phone/OBS/Zoom recordings, and deinterlacing (`bwdif` / `bwdif_cuda`).

### Subtitles & On-Screen Text
- **Soft subs & `libass` burn-in:** MP4 (`mov_text`) / MKV (`srt`/`ass`), burn-in strictly *after* crop/scale, `force_style` (`&HAABBGGRR`), custom fonts (`fontsdir`), and vertical **safe zones** for Reels/Shorts/TikTok.
- **Titles & lower thirds:** `drawtext` via `textfile=` to avoid Unicode and shell escaping pitfalls.

### Audio Mastering
- **Lossless copy first (`-c:a copy`)** and transparent target encoders (`aac`, `libopus`, `flac`, `pcm_s24le`, `libmp3lame -q:a 2`).
- **2-pass EBU R128 loudness (`loudnorm` linear):** exact targets for YouTube/Reels (`-14 LUFS`), Podcasts (`-16 LUFS`), and Broadcast (`-23 LUFS`) with true-peak limiting and **`libsoxr`** resampling.
- **Mixing, ducking & speech:** `amix` with `normalize=0` + `alimiter`, automatic music ducking under dialogue (`sidechaincompress`), voice cleanup (`highpass`, `afftdn`, `arnndn`, `acompressor`), A/V sync (`-itsoffset`) & drift correction, 5.1 → stereo downmix, and 16 kHz mono ASR extraction.

### Codecs, Hardware Acceleration & QA
- **Reference CPU encoding:** `libx264 -preset slow`, `libx265` (`-tag:v hvc1` for Apple/QuickTime), **`libsvtav1` 10-bit**, `libvpx-vp9` (2-pass + `-row-mt 1`), `prores_ks`, `ffv1`, and 2-pass ABR for strict file-size caps.
- **Runtime-verified GPU acceleration (`probe.py --env`):**
  - **NVIDIA NVENC (Turing / Ampere / Ada+):** `h264_nvenc`, `hevc_nvenc` 8-bit & **10-bit (`p010le`)**, `av1_nvenc` (only on GPUs with hardware support, e.g. RTX 40+), and zero-copy `scale_cuda`—always properly tuned (`-preset p7 -tune hq -rc vbr -cq ... -b:v 0 -multipass fullres -spatial-aq 1 -temporal-aq 1`).
  - **Multi-vendor portability:** automatic runtime probing for **Linux VAAPI** (AMD/Intel), **Intel QSV**, and **macOS VideoToolbox**.
- **Delivery, chapters & QA:** modern platform presets (YouTube, Reels/Shorts/TikTok, Web/Discord/WhatsApp, Archival), 1-pass high-quality GIF (`stats_mode=diff`), animated WebP, fast keyframe storyboards (`-skip_frame nokey`), chapters (`FFMETADATA1`), privacy metadata stripping, embedded cover art (`attached_pic`), safe batching (`-nostdin`), and single-pass **VMAF + SSIM** (immune to MKV↔MP4 timebase rounding).

---

## Requirements

- **FFmpeg 7.0+** (**8.x / 9.x** recommended) + **`ffprobe`** on `PATH`
- **Python 3.10+** (standard library only — zero `pip` dependencies)
- *(Optional)* NVIDIA GPU (NVENC/CUDA), AMD/Intel GPU (VAAPI/QSV), or Apple Silicon (VideoToolbox)

### Install or Update FFmpeg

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

## Installation in Antigravity

### Option 1 — Global Install (recommended: available across all workspaces)

```bash
git clone https://github.com/limitbreakingofc/FFMPEGbyLimitBreaking.git /tmp/FFMPEGbyLimitBreaking
mkdir -p ~/.gemini/config/skills
cp -r /tmp/FFMPEGbyLimitBreaking/.agents/skills/ffmpeg ~/.gemini/config/skills/ffmpeg
rm -rf /tmp/FFMPEGbyLimitBreaking
```

### Option 2 — Workspace-Local Install (versioned with your project)

```bash
git clone https://github.com/limitbreakingofc/FFMPEGbyLimitBreaking.git /tmp/FFMPEGbyLimitBreaking
mkdir -p .agents/skills
cp -r /tmp/FFMPEGbyLimitBreaking/.agents/skills/ffmpeg .agents/skills/ffmpeg
rm -rf /tmp/FFMPEGbyLimitBreaking
```

### Verify Your Environment & GPU Capabilities

```bash
# Global install:
python3 ~/.gemini/config/skills/ffmpeg/scripts/probe.py --env --check-update

# Local install:
python3 .agents/skills/ffmpeg/scripts/probe.py --env --check-update
```

This prints ~20 lines of JSON confirming your FFmpeg version, any pending OS package updates, and which hardware encoders/filters actually work on your GPU.

---

## Example Prompts

Once installed, simply ask Antigravity in plain language:

- *"Cut `raw.mp4` to keep 0:15–0:45 and 1:10–1:50, join them with a 0.5s crossfade, and normalize audio to -14 LUFS."*
- *"Convert this iPhone HDR video (`clip.mov`) to 1080p SDR for YouTube without washed-out colors, and visually inspect the output."*
- *"Reframe `podcast.mp4` to 9:16 with a blurred background, burn in `captions.srt` inside safe zones, and duck `bgm.mp3` under the voice."*
- *"Compress `recording.mkv` using NVIDIA HEVC 10-bit at near-transparent quality and measure VMAF against the source."*
- *"Stabilize `handheld.mp4`, clean up voice background noise, and create a sharp 5-second GIF starting at 0:22."*
- *"Strip GPS/camera metadata from `video.mp4`, inject chapters from `chapters.txt`, and embed `cover.jpg` without re-encoding."*

---

## Helper Script Reference

### `scripts/probe.py`
```bash
python3 scripts/probe.py input.mp4                  # Compact media JSON (codecs, HDR, VFR, tracks, warnings)
python3 scripts/probe.py --env                      # FFmpeg version + runtime GPU/filter probe (cached daily in /tmp)
python3 scripts/probe.py --env --check-update       # Also checks package manager updates (pacman / checkupdates / brew)
python3 scripts/probe.py --env --no-cache           # Force a fresh hardware probe
```

### `scripts/verify.py`
```bash
python3 scripts/verify.py out.mp4 --source in.mp4                               # Compare output vs source + check +faststart
python3 scripts/verify.py out.mp4 --source in.mp4 --sheet /tmp/sheet.png        # Generate 3×2 contact sheet for visual QA
python3 scripts/verify.py out.mp4 --source in.mp4 --vmaf --ssim --check-decode  # Single-pass VMAF + SSIM + bitstream scan
```

---

## License

Released under the **MIT License**. See [LICENSE](./LICENSE) for details.

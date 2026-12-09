# Delivery Presets, GIF/WebP, Storyboards, Batching & QA

## Platform Delivery Targets (Current Standards)

Always check `probe.py` first—do not upscale source resolution unnecessarily.

| Destination | Video | Audio | Loudness | Notes |
|---|---|---|---|---|
| **YouTube (SDR)** | H.264 `crf 17–18` `slow` (or HEVC/AV1), native res up to 4K, `yuv420p` | AAC `192–320k`, 48 kHz | `-14 LUFS`, `-1 dBTP` | `+faststart`; keep 4K upload for higher YT bitrate tier |
| **Reels / Shorts / TikTok** | 1080×1920 (9:16), 30/60 fps, H.264 `crf 18–20`, `yuv420p` | AAC `192k`, 48 kHz | `-14 LUFS`, `-1 dBTP` | `+faststart`; respect vertical safe zones ([subtitles.md](./subtitles.md)) |
| **Web / Discord / WhatsApp** | H.264 `crf 22–24` `slow` (or 2-pass ABR for size cap, e.g. 10 MB / 25 MB), `yuv420p` | AAC `128k` | `-14 LUFS` | `+faststart`; `scale='min(1280,iw)':-2` for tight caps |
| **Archival / Master** | `libsvtav1` (`-preset 5 -crf 24 -pix_fmt yuv420p10le`) or `libx265` (`crf 18` 10-bit) or `prores_ks` | `flac` or `libopus 192k` | Preserve original | Keep all streams (`-map 0`) and chapters |

## High-Quality GIF (1-Pass) & Modern Alternatives

Never create temporary `palette.png` files on disk. Use 1-pass `split` + `palettegen` + `paletteuse`:

```bash
ffmpeg -hide_banner -nostdin -ss 00:00:10 -t 5 -i in.mp4 \
  -vf "fps=15,scale=480:-2:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=256:stats_mode=diff[p];[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle" \
  -loop 0 out.gif
```
- `stats_mode=diff` allocates palette colors to moving regions (huge quality boost on screen recordings / talking heads). Use `stats_mode=full` for fast full-frame motion.
- **Better modern alternatives (when GIF is not strictly required):**
  - **Animated WebP** (smaller, full 24-bit color + alpha):
    `ffmpeg -hide_banner -nostdin -ss 10 -t 5 -i in.mp4 -vf "fps=15,scale=640:-2:flags=lanczos" -c:v libwebp -lossless 0 -quality 80 -loop 0 -an out.webp`
  - **Silent looping MP4** (10x smaller than GIF, crisp 60 fps): `-an -c:v libx264 -crf 22 -pix_fmt yuv420p -movflags +faststart`

## Fast Thumbnails & Storyboards

- **Single crisp frame (fast input seek):**
  `ffmpeg -hide_banner -nostdin -ss 00:00:15 -i in.mp4 -frames:v 1 -q:v 2 thumb.jpg` (or `.png` for lossless).
- **Ultra-fast keyframe storyboard on long videos** (`-skip_frame nokey` skips non-keyframes completely):
  ```bash
  ffmpeg -hide_banner -nostdin -skip_frame nokey -i long.mp4 \
    -vf "scale=480:-2:flags=lanczos,tile=4x4:padding=4:margin=4" \
    -fps_mode passthrough -frames:v 1 -q:v 2 storyboard.jpg
  ```
- **Scene-change extraction:**
  `ffmpeg -hide_banner -nostdin -i in.mp4 -vf "select='gt(scene,0.35)',scale=640:-2" -fps_mode passthrough scene_%03d.jpg`

## Chapters, Privacy Metadata & Cover Art

- **Strip device/GPS metadata losslessly:**
  `ffmpeg -hide_banner -nostdin -i in.mp4 -map 0 -map_metadata -1 -c copy -movflags +faststart clean.mp4`
- **Add chapters (`chapters.txt` in `;FFMETADATA1` format with `[CHAPTER]` blocks):**
  `ffmpeg -hide_banner -nostdin -i in.mp4 -i chapters.txt -map 0 -map_metadata 1 -c copy -movflags +faststart chaptered.mp4`
- **Embed thumbnail/cover art without breaking main video stream:**
  `ffmpeg -hide_banner -nostdin -i in.mp4 -i cover.jpg -map 0 -map 1 -c copy -disposition:v:1 attached_pic -movflags +faststart with_cover.mp4`

## Safe Batch Processing

Always pass **`-nostdin`** inside loops (without it, `ffmpeg` swallows stdin and breaks `while read` / piped loops!), quote all paths, and write into a separate output folder:

```bash
mkdir -p out_batch
for f in *.mov; do
  [ -e "$f" ] || continue
  ffmpeg -hide_banner -nostdin -i "$f" \
    -c:v h264_nvenc -preset p7 -tune hq -rc vbr -cq 19 -b:v 0 -multipass fullres \
    -pix_fmt yuv420p -c:a copy -movflags +faststart \
    "out_batch/${f%.mov}.mp4"
done
```
- On consumer NVIDIA GPUs, limit concurrent NVENC jobs (avoid exceeding the driver's parallel session cap; serialize or cap at 2–3 jobs). For CPU encodes, parallelize safely via `xargs -P 2` or let `libx264`/`libsvtav1` saturate threads one file at a time.

## Objective Quality Verification (`libvmaf`, `ssim`, `xpsnr`)

Use [verify.py](../scripts/verify.py) for 1-command verification:
```bash
python3 <skill-dir>/scripts/verify.py out.mp4 --source in.mp4 --sheet /tmp/check.png --vmaf
```
- **VMAF scale (0–100):** `≥ 95` virtually indistinguishable from source, `90–94` high quality web, `< 85` visible compression loss.
- **SSIM scale (0–1):** `≥ 0.98` very high fidelity.
- Always open `--sheet /tmp/check.png` via `read_file` after visual edits to catch framing, subtitle clipping, aspect distortion, or washed-out HDR colors.

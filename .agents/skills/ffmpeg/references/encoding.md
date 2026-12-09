# Encoding, Codecs & Hardware Acceleration

## CPU vs GPU Decision Matrix (Quality First)

| Goal | Best Encoder | Notes |
|---|---|---|
| Universal SDR max quality / archival | `libx264` (`-preset slow -crf 18`) | Sweet spot; avoid `veryslow` (5–10x slower for ~2–4% gain) |
| High-efficiency modern web / archival | `libsvtav1` (`-preset 6 -crf 28`) | Best quality/MB; use `-pix_fmt yuv420p10le` even for SDR (cuts banding) |
| Compact 4K / HDR archival | `libx265` (`-preset slow -crf 20`) | Add `-tag:v hvc1` for MP4/MOV Apple compatibility |
| Fast high-quality H.264 (NVIDIA NVENC) | `h264_nvenc` (`-preset p7 -rc vbr -cq 19 -b:v 0`) | 10–20x faster than CPU, near-x264 quality when tuned |
| Fast high-quality HEVC / 10-bit (NVENC) | `hevc_nvenc` (`-preset p7 -rc vbr -cq 21 -b:v 0`) | Supports 10-bit (`-pix_fmt p010le`); add `-tag:v hvc1` |
| Fast AV1 (NVIDIA Ada+ / Intel / AMD HW) | `av1_nvenc` / `av1_qsv` / `av1_vaapi` | Only if `probe.py --env` confirms `true` (RTX 30 Ampere lacks AV1 encode) |
| WebM transparent / legacy web | `libvpx-vp9` (2-pass + `-row-mt 1`) | Mandatory `-b:v 0` for constant quality; 1-pass is weak |
| Lossless intermediate / editing | `ffv1` (MKV) or `prores_ks` (MOV) | Zero generation loss during multi-step edits |

**Never** combine `-preset veryslow` with `-tune fastdecode` (fastdecode disables CABAC/deblocking and wrecks compression).
**Never** assume a GPU encoder works just because `-encoders` lists it (e.g., NVIDIA Ampere / RTX 30 supports `h264_nvenc`, 10-bit `hevc_nvenc`, and AV1 *decode*, but **not** `av1_nvenc`—use `libsvtav1` on CPU). Always check `hw_verified` from `probe.py --env`.

## CPU Reference Commands

**H.264 high quality (universal playback):**
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -c:a copy -movflags +faststart out.mp4
```
- CRF scale: `17–18` visually lossless, `20` high quality web, `23` balanced, `26–28` small file.

**H.265 / HEVC (10-bit or 8-bit, Apple-compatible):**
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v libx265 -preset slow -crf 20 -pix_fmt yuv420p10le -tag:v hvc1 \
  -c:a copy -movflags +faststart out_hevc.mp4
```

**SVT-AV1 (modern highest compression efficiency):**
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v libsvtav1 -preset 6 -crf 28 -pix_fmt yuv420p10le \
  -svtav1-params tune=0:film-grain=8 \
  -c:a libopus -b:a 128k -movflags +faststart out_av1.mp4
```
- Presets: `4` (archival slow), `6` (balanced high quality), `8` (fast). `tune=0` = VQ (perceptual). Drop `film-grain` for clean screen recordings/animation.

**VP9 WebM (2-pass + multi-threaded):**
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 -c:v libvpx-vp9 -b:v 0 -crf 30 -row-mt 1 -pass 1 -an -f null /dev/null
ffmpeg -hide_banner -nostdin -i in.mp4 -c:v libvpx-vp9 -b:v 0 -crf 30 -row-mt 1 -pass 2 -c:a libopus -b:a 128k out.webm
```

**ProRes / Lossless Editing Intermediates:**
- ProRes 422 HQ (editing): `-c:v prores_ks -profile:v 3 -vendor apl0 -pix_fmt yuv422p10le -c:a pcm_s24le out.mov`
- ProRes 4444 (with alpha): `-c:v prores_ks -profile:v 4444 -vendor apl0 -pix_fmt yuva444p10le -c:a pcm_s24le out.mov`
- True lossless temp file (fast & compact): `-c:v ffv1 -level 3 -g 1 -slicecrc 1 -c:a copy temp.mkv`

## NVIDIA NVENC Tuning (Turing / Ampere / Ada+)

Never run bare `-c:v h264_nvenc` (defaults to ~2 Mbps blocky VBR). Always set CQ/VBR + AQ + multipass:

```bash
# High-quality H.264 NVENC
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v h264_nvenc -preset p7 -tune hq -rc vbr -cq 19 -b:v 0 \
  -multipass fullres -rc-lookahead 32 -spatial-aq 1 -temporal-aq 1 -bf 3 \
  -pix_fmt yuv420p -c:a copy -movflags +faststart out_nvenc.mp4

# High-quality HEVC 10-bit NVENC (great for 4K / HDR)
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v hevc_nvenc -preset p7 -tune hq -rc vbr -cq 21 -b:v 0 \
  -multipass fullres -rc-lookahead 32 -spatial-aq 1 -temporal-aq 1 -bf 4 \
  -pix_fmt p010le -tag:v hvc1 -c:a copy -movflags +faststart out_hevc10.mp4
```

**Zero-copy full-CUDA transcode + scale (decode → scale → encode on GPU):**
```bash
ffmpeg -hide_banner -nostdin -hwaccel cuda -hwaccel_output_format cuda -i in.mp4 \
  -vf "scale_cuda=1920:-2:interp_algo=lanczos,setsar=1:1" \
  -c:v h264_nvenc -preset p7 -tune hq -rc vbr -cq 19 -b:v 0 -multipass fullres \
  -c:a copy -movflags +faststart out_cuda.mp4
```
- Note: if you mix CPU filters after `-hwaccel_output_format cuda`, insert `hwdownload,format=nv12` (or omit `-hwaccel_output_format cuda` so decode stays on GPU and frames land in RAM cleanly).

## Target File Size (2-Pass ABR)

CRF/CQ cannot hit an exact file size. Calculate bitrate first:
`video_kbps = (target_MB * 8192 / duration_s) - audio_kbps` (leave ~3% container overhead).

```bash
ffmpeg -hide_banner -nostdin -y -i in.mp4 -c:v libx264 -preset slow -b:v 1800k -pass 1 -an -f null /dev/null
ffmpeg -hide_banner -nostdin -i in.mp4 -c:v libx264 -preset slow -b:v 1800k -pass 2 -pix_fmt yuv420p -c:a aac -b:a 128k -movflags +faststart out_sized.mp4
```
Clean up `ffmpeg2pass-*.log*` afterward (or pass `-passlogfile /tmp/ffpass`).

## Other Hardware Encoders (VAAPI / QSV / VideoToolbox)
When `probe.py --env` reports non-NVIDIA hardware:
- **Linux AMD/Intel VAAPI:** `-vaapi_device /dev/dri/renderD128 -vf "format=nv12,hwupload" -c:v h264_vaapi -rc_mode CQP -qp 20` (or `hevc_vaapi`)
- **Intel QSV:** `-init_hw_device qsv=hw -filter_hw_device hw -c:v h264_qsv -global_quality 20` (or `hevc_qsv`)
- **macOS Apple Silicon:** `-c:v hevc_videotoolbox -q:v 65 -tag:v hvc1` (or `h264_videotoolbox`)
- Otherwise fall back cleanly to `libx264` / `libx265` / `libsvtav1`.

# Color Management, HDR, VFR & Real-World Devices

## Core Rule: 10-bit ≠ HDR

Always read `hdr` and `color` from `probe.py`:
- **`hdr: false` + `bit_depth: 10`** (e.g., GoPro 10-bit SDR, ProRes 422): **Do NOT tone-map.** Encode in 10-bit (`yuv420p10le`/`p010le`) or cleanly dither to 8-bit `yuv420p` for consumer compatibility.
- **`hdr: "HDR10" | "HDR10+" | "HLG" | "DoVi"`**: Never pass directly to `-pix_fmt yuv420p` (turns grey/washed out). Either **preserve HDR** or **tone-map to SDR**.

## Preserving HDR (10-bit HEVC)

Keep 10-bit pixel format and explicitly tag color metadata:

```bash
# Preserving HDR10 (PQ / BT.2020)
ffmpeg -hide_banner -nostdin -i hdr_in.mp4 \
  -c:v libx265 -preset slow -crf 19 -pix_fmt yuv420p10le -tag:v hvc1 \
  -color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc \
  -x265-params "hdr-opt=1:repeat-headers=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc" \
  -c:a copy -movflags +faststart hdr_out.mp4
```
- For **HLG** (iPhone / broadcast), replace `smpte2084` with `arib-std-b67`.
- With **NVIDIA NVENC** (when `hevc_nvenc_10bit: true`): `-c:v hevc_nvenc -preset p7 -tune hq -rc vbr -cq 20 -b:v 0 -pix_fmt p010le -tag:v hvc1 -color_primaries bt2020 -color_trc smpte2084 -colorspace bt2020nc`.

## HDR → SDR Tone-Mapping (High Quality via `zscale` + `tonemap`)

Use when delivering HDR footage to SDR platforms (web, Discord, X, older displays):

```bash
ffmpeg -hide_banner -nostdin -i hdr_in.mov \
  -vf "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p" \
  -c:v libx264 -preset slow -crf 18 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -c:a copy -movflags +faststart sdr_out.mp4
```
- **`hable`** (filmic): punchy contrast, great general default.
- **`mobius`**: preserves more highlight detail and midtone linearity (often better for bright iPhone HLG skies).
- **Missing input color tags (`zscale` error `code 3074`):** add explicit input hints to the first `zscale`, e.g., `zscale=pin=bt2020:min=bt2020nc:tin=smpte2084:t=linear:npl=100` (use `tin=arib-std-b67` for HLG).
- **Performance rule:** 4K 10-bit tone-mapping is heavy on CPU—always **trim first** before tone-mapping long clips.
- Verify the result visually with `verify.py --sheet /tmp/hdr_check.png` and `read_file` to confirm colors are natural, not grey or clipped.

## Log Footage & LUTs (DJI D-Log, Sony S-Log, C-Log)

Log footage is tagged as SDR in metadata (`hdr: false`), so `probe.py` will not flag HDR—it looks flat/grey visually.
Apply a `.cube` LUT cleanly (preserve color tags afterward):
```bash
ffmpeg -hide_banner -nostdin -i dlog.mp4 \
  -vf "lut3d=file='DLog_to_Rec709.cube':interp=tetrahedral,format=yuv420p" \
  -c:v libx264 -preset slow -crf 18 -c:a copy -movflags +faststart graded.mp4
```
Basic exposure/contrast/saturation adjustment without LUT:
`-vf "eq=contrast=1.08:brightness=0.02:saturation=1.15:gamma=1.0"`

## Variable Frame Rate (VFR) & Conforming to CFR

If `probe.py` reports `vfr: true` (phones, screen recordings, OBS, Zoom):
- **Never** rely on `-c copy` for tight cuts or multi-clip joins (causes A/V drift or frozen frames).
- Conform cleanly to CFR on re-encode using modern `-fps_mode` (replaces deprecated `-vsync`):
```bash
ffmpeg -hide_banner -nostdin -i vfr_screen.mp4 \
  -fps_mode cfr -r 60 \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -c:a copy -movflags +faststart cfr_60.mp4
```
- Pick `-r 30` or `-r 60` closest to `avg_fps`.

## Deinterlacing

When `probe.py` reports `interlaced` (`tt`, `bb`, `tb`, `bt`):
- **CPU (highest quality):** `-vf "bwdif=mode=send_frame:parity=auto:deint=all"` (use `mode=send_field` to double frame rate for smooth 50p/60p sports/broadcast).
- **GPU (NVIDIA CUDA):** `-vf "bwdif_cuda=mode=send_frame:parity=auto:deint=all"` (when `scale_cuda: true` / CUDA pipeline active).
- Always deinterlace **before** scaling or cropping!

## Real-Device Cheat Sheet

| Device / Source | Typical Probe Output | Required Handling |
|---|---|---|
| **iPhone (iOS 15+)** | HEVC 10-bit `DoVi`/`HLG`, `vfr: true`, `rotation: 90/-90` | Keep HDR (`hevc` 10-bit) or tone-map to SDR; conform CFR when editing; FFmpeg auto-rotates on re-encode (not on `-c copy`) |
| **GoPro HERO** | HEVC 4K 10-bit **SDR** (`hdr: false`), GPMF data track | Do **not** tone-map; drop unknown data stream with `-map 0:v -map 0:a?` if MP4 muxing complains |
| **DJI Drone** | HEVC 4K 50/60, no audio, often D-Log | Skip audio operations; apply LUT if Log |
| **Android / Desktop Screen Rec** | Odd resolutions, strong VFR, sometimes RGB/`yuv444p` | Force `-fps_mode cfr`, `scale=...:-2`, `-pix_fmt yuv420p` |
| **OBS (MKV)** | Multi-track audio, occasional VFR | Use `-map 0` to keep all audio tracks (or explicitly map mic + game tracks); remux MKV→MP4 with `-c copy` if codecs are H.264/HEVC + AAC |
| **Broadcast / ProRes** | ProRes 422/4444, PCM audio, 24p/25p/interlaced | Preserve quality (`prores_ks` or low-CRF H.264/HEVC); check `interlaced` |

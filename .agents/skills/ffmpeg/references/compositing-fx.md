# Compositing, Scaling, Reframing, Overlays & Stabilization

## High-Quality Scaling & Aspect Ratio

- **Downscale / upscale on CPU:** Use `lanczos` (or `zscale` for linear/HDR-aware scaling):
  `-vf "scale=1920:-2:flags=lanczos,setsar=1:1"`
- **Prevent accidental upscale** (shrink only if wider than 1920):
  `-vf "scale='min(1920,iw)':-2:flags=lanczos,setsar=1:1"`
- **GPU scale (NVIDIA CUDA pipeline, when `scale_cuda: true`):**
  `scale_cuda=1920:-2:interp_algo=lanczos` (see [encoding.md](./encoding.md)).
- Always use `-2` (divisible by 2) and finish resize/pad chains with `,setsar=1:1`.

## Reframing (e.g., 16:9 → 9:16 Vertical)

1. **Letterbox / pillarbox (keeps 100% of frame):**
   `-vf "scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1:1"`
2. **Center crop (fills frame; drops ~68% of width on 16:9→9:16—confirm subject framing via `verify.py --sheet`!):**
   `-vf "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,setsar=1:1"`
3. **Blurred background fill (social media favorite):**
   ```bash
   ffmpeg -hide_banner -nostdin -i in.mp4 -filter_complex \
     "[0:v]split=2[bg][fg]; \
      [bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=30[bg_blur]; \
      [fg]scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos[fg_fit]; \
      [bg_blur][fg_fit]overlay=(W-w)/2:(H-h)/2,setsar=1:1[v]" \
     -map "[v]" -map 0:a? -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy -movflags +faststart vertical_blur.mp4
   ```
- **Auto-detect black bars before cropping:**
  `ffmpeg -hide_banner -nostdin -ss 10 -t 10 -i in.mp4 -vf "cropdetect=24:16:0" -f null -`

## Overlays, Watermarks & Picture-in-Picture (PiP)

**Semi-transparent logo/watermark (FAST — never use slow `geq`!):**
```bash
ffmpeg -hide_banner -nostdin -i video.mp4 -i logo.png -filter_complex \
  "[1:v]scale=200:-1:flags=lanczos,format=rgba,colorchannelmixer=aa=0.6[wm]; \
   [0:v][wm]overlay=W-w-32:32:enable='between(t,2,15)'[v]" \
  -map "[v]" -map 0:a? -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy -movflags +faststart watermarked.mp4
```
- Positions: top-left `32:32`, top-right `W-w-32:32`, bottom-right `W-w-32:H-h-32`, centered `(W-w)/2:(H-h)/2`.

**Picture-in-Picture / B-Roll Cutaway:**
```bash
# PiP bottom-right (video 1 over video 0, with audio from 0)
ffmpeg -hide_banner -nostdin -i main.mp4 -i cam.mp4 -filter_complex \
  "[1:v]scale=480:-2:flags=lanczos,setpts=PTS-STARTPTS[pip]; \
   [0:v][pip]overlay=W-w-32:H-h-32:eof_action=pass[v]" \
  -map "[v]" -map 0:a? -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy -movflags +faststart pip.mp4
```
- For timed B-roll cutaway starting at `t=12s`: add `setpts=PTS-STARTPTS+12/TB` on `[1:v]` and `eof_action=pass` on `overlay`.

**Side-by-side / Vertical split screen:**
- Normalize heights (for `hstack`) or widths (for `vstack`) first:
  `[0:v]scale=-2:720:flags=lanczos[l];[1:v]scale=-2:720:flags=lanczos[r];[l][r]hstack=inputs=2:shortest=1[v]`

## Greenscreen (Chromakey) & Privacy Blur (Redaction)

**Chromakey (pick exact hex color from a probed frame):**
```bash
ffmpeg -hide_banner -nostdin -i bg.mp4 -i green.mp4 -filter_complex \
  "[1:v]chromakey=0x00ff00:0.18:0.08,despill=green[fg]; \
   [0:v][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[v]" \
  -map "[v]" -map 1:a? -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k keyed.mp4
```

**Blur a sensitive region (box at `x=200, y=120, w=300, h=80` during `t=5..15`):**
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 -filter_complex \
  "[0:v]split=2[base][blursrc]; \
   [blursrc]crop=300:80:200:120,boxblur=15:3[blurred]; \
   [base][blurred]overlay=200:120:enable='between(t,5,15)'[v]" \
  -map "[v]" -map 0:a? -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy redacted.mp4
```

## 2-Pass Video Stabilization (`libvidstab`)

```bash
# Pass 1: analyze motion
ffmpeg -hide_banner -nostdin -i shaky.mp4 \
  -vf "vidstabdetect=shakiness=7:accuracy=15:result=/tmp/transforms.trf" -f null -

# Pass 2: stabilize + subtle sharpening to offset interpolation softness
ffmpeg -hide_banner -nostdin -i shaky.mp4 \
  -vf "vidstabtransform=input=/tmp/transforms.trf:smoothing=20:zoom=0:optzoom=1:interpol=bicubic,unsharp=5:5:0.8:3:3:0.4" \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy -movflags +faststart stable.mp4
```

## Smooth Ken Burns Effect (Still Image Zoom/Pan)

Upscale first (`scale=4000:-2` for 1080p, `8000:-2` for 4K) to prevent FFmpeg's `zoompan` sub-pixel jitter bug; omit `-loop 1` so `d=150` emits exactly 150 frames (5s @ 30fps) cleanly:
```bash
ffmpeg -hide_banner -nostdin -i photo.jpg \
  -vf "scale=4000:-2,zoompan=z='min(zoom+0.0015,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=150:s=1920x1080:fps=30,format=yuv420p,setsar=1:1" \
  -c:v libx264 -preset slow -crf 18 -movflags +faststart kenburns.mp4
```

## Video Denoise & Anti-Banding

- **Fast denoise** (light/moderate noise): `-vf "hqdn3d=4:3:6:4.5"`
- **High-quality denoise** (heavy low-light noise — slow on CPU, cut clip first!): `-vf "nlmeans=s=3:p=7:r=15"`
- **Remove gradient/sky banding** (especially before 8-bit encode): `-vf "deband=1thr=0.02:2thr=0.02:3thr=0.02:blur=1"`

## Preserving Alpha Channels

Standard H.264/HEVC strips alpha. To keep transparency:
- **Master / NLE:** `-c:v prores_ks -profile:v 4444 -pix_fmt yuva444p10le out.mov`
- **Web:** `-c:v libvpx-vp9 -b:v 0 -crf 30 -pix_fmt yuva420p -auto-alt-ref 0 out.webm`

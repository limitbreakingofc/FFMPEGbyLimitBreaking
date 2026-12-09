# Timeline, Cuts, Concat, Transitions & Speed

## Modern Seeking & Cutting

| Need | Pattern | Trade-off |
|---|---|---|
| **Fast lossless cut** (CFR source, keyframe tolerance OK) | `-ss START -to END -i in.mp4 -c copy` | Instant, zero loss; snaps to nearest keyframe |
| **Fast frame-accurate cut** (recommended for edits) | `-ss START -i in.mp4 -t DUR -c:v ...` | Fast seek + accurate decode (modern FFmpeg 2.1+); re-encodes |

- **Critical gotcha with `-ss` before `-i`:** `-t` is duration from `START`. If you prefer an absolute end timestamp with `-ss` before `-i`, either compute `DUR = END - START` or pass `-to END` *before* `-i` too (`-ss 00:01:00 -to 00:01:45 -i in.mp4`).
- Never pair `-ss` *after* `-i` with `-c copy` (produces black/frozen opening frames).
- For **VFR sources**, always re-encode cuts with `-fps_mode cfr` to avoid A/V drift.

## Jump Cuts / Keeping Multiple Ranges

Extract segments, reset timestamps (`PTS-STARTPTS`), and concat in one pass:

```bash
ffmpeg -hide_banner -nostdin -i in.mp4 -filter_complex \
  "[0:v]trim=start=5:end=12,setpts=PTS-STARTPTS[v0]; \
   [0:a]atrim=start=5:end=12,asetpts=PTS-STARTPTS[a0]; \
   [0:v]trim=start=20:end=35,setpts=PTS-STARTPTS[v1]; \
   [0:a]atrim=start=20:end=35,asetpts=PTS-STARTPTS[a1]; \
   [v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" \
  -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart cuts.mp4
```
- **Invariant:** Every `trim`/`atrim` MUST be followed by `setpts=PTS-STARTPTS`/`asetpts=PTS-STARTPTS`.
- For silence detection before cutting dead air:
  `ffmpeg -hide_banner -nostdin -i in.mp4 -af "silencedetect=noise=-35dB:d=0.6" -f null -`

## Concatenation (Decision Tree)

1. **Identical codec, resolution, fps, pix_fmt, audio params → Concat Demuxer (lossless):**
   Write a clean list file (avoid brittle `<(printf ...)` process substitution; escape single quotes as `'\''`):
   ```text
   file '/abs/path/clip1.mp4'
   file '/abs/path/clip2.mp4'
   ```
   ```bash
   ffmpeg -hide_banner -nostdin -f concat -safe 0 -i /tmp/concat_list.txt -c copy merged.mp4
   ```
   Never use `concat:` byte-protocol on MP4/MOV/MKV or MP3 (corrupts headers/durations).

2. **Different resolutions, codecs, or fps → Concat Filter (normalize every input first):**
   ```bash
   ffmpeg -hide_banner -nostdin -i a.mp4 -i b.mov -filter_complex \
     "[0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1:1[v0]; \
      [1:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1:1[v1]; \
      [0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a0]; \
      [1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a1]; \
      [v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]" \
     -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 18 -c:a aac -b:a 192k -movflags +faststart joined.mp4
   ```

## Video & Audio Transitions (`xfade` + `acrossfade`)

Both clips **must** share identical resolution, `pix_fmt`, `sar=1:1`, and **exact constant timebase/fps** (`fps=30,settb=AVTB`).
- Formula for offset: `offset = duration_clip1 - transition_duration` (e.g., 10s clip1 with 1s fade → `offset=9`).
```bash
ffmpeg -hide_banner -nostdin -i a.mp4 -i b.mp4 -filter_complex \
  "[0:v]fps=30,format=yuv420p,setsar=1:1,settb=AVTB[v0]; \
   [1:v]fps=30,format=yuv420p,setsar=1:1,settb=AVTB[v1]; \
   [v0][v1]xfade=transition=fade:duration=1:offset=9[v]; \
   [0:a][1:a]acrossfade=d=1:c1=tri:c2=tri[a]" \
  -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart xfade.mp4
```
- Common transitions: `fade`, `fadeblack`, `wipeleft`, `slideleft`, `dissolve`, `smoothleft`.
- For chaining 3+ clips: `offset_k = sum(durations_0..k-1) - k * fade_dur`.

## Speed Changes & Slow Motion

Always keep audio synchronized (unless explicitly muted with `-an`):
- **Preferred (studio pitch preservation via `librubberband`, when listed in `probe.py --env`):**
  ```bash
  # 1.5x speed (faster)
  ffmpeg -hide_banner -nostdin -i in.mp4 \
    -filter_complex "[0:v]setpts=PTS/1.5[v];[0:a]rubberband=tempo=1.5[a]" \
    -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k fast.mp4
  ```
- **Fallback (`atempo`):** supports `0.5–100.0`; for `<0.5` chain filters (e.g., 0.25x = `atempo=0.5,atempo=0.5`).
- **Smooth slow-motion on low-fps footage:** `minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1` (very slow on CPU—only use on short trimmed clips!).

## Image → Video & Slideshows

Set `-framerate 30` before `-i` so stills match target `xfade` FPS cleanly:
```bash
ffmpeg -hide_banner -nostdin -loop 1 -framerate 30 -t 5 -i slide1.png -loop 1 -framerate 30 -t 5 -i slide2.png \
  -filter_complex "[0:v]scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p,setsar=1:1,settb=AVTB[v0]; \
   [1:v]scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p,setsar=1:1,settb=AVTB[v1]; \
   [v0][v1]xfade=transition=fade:duration=0.5:offset=4.5[v]" \
  -map "[v]" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -movflags +faststart slideshow.mp4
```

## Repairing Broken Timestamps / Interrupted Recordings

Try lossless remux with timestamp regeneration first (re-encode only if bitstream itself is corrupt):
```bash
ffmpeg -hide_banner -nostdin -fflags +genpts -err_detect ignore_err -i broken.mp4 \
  -map 0 -c copy -movflags +faststart repaired.mp4
```

## Complex Multi-Step Edits (Pro Pattern)

When combining 4+ clips, transitions, overlays, and multi-track audio:
1. Write the filtergraph cleanly with line breaks to `/tmp/edit_graph.txt` and invoke:
   `ffmpeg -hide_banner -nostdin -i ... -filter_complex_script /tmp/edit_graph.txt ...`
2. If iterating on color/captions/mix separately, render heavy stages once to a lossless intermediate (`-c:v ffv1 -level 3 -g 1 -c:a copy /tmp/stage1.mkv` or `prores_ks`) so re-runs take seconds with **zero** generation loss.

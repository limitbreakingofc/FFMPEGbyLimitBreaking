# Subtitles, Captions & Text Overlays

## Soft Subtitles (Toggleable, Lossless Video)

- **MP4 container:** Only accepts `mov_text` (TX3G) for text subtitles—**never** image-based PGS/VobSub.
  ```bash
  ffmpeg -hide_banner -nostdin -i video.mp4 -i subs.srt \
    -map 0 -map 1 -c copy -c:s mov_text -metadata:s:s:0 language=por -disposition:s:0 default out.mp4
  ```
- **MKV container (best for rich ASS styling, multiple tracks, or image-based PGS):**
  ```bash
  ffmpeg -hide_banner -nostdin -i video.mkv -i subs.ass \
    -map 0 -map 1 -c copy -c:s ass -metadata:s:s:0 language=por -disposition:s:0 default out.mkv
  ```
- **Extract text subtitles:**
  `ffmpeg -hide_banner -nostdin -i in.mkv -map 0:s:0 subs.srt`

## Hardcoded / Burned-In Subtitles (`libass`)

**Pipeline invariant:** Always burn subtitles **AFTER** `crop`, `scale`, and `pad`—burning before reframing cuts text off-frame or makes font sizes blurry.

```bash
ffmpeg -hide_banner -nostdin -i video.mp4 \
  -vf "subtitles='subs.srt':force_style='FontName=Inter,FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=36'" \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy -movflags +faststart burned.mp4
```

### Critical `libass` Gotchas
- **Color byte order is `&HAABBGGRR` (NOT RGB!):**
  - `AA`: `00` = fully opaque, `80` = 50% translucent, `FF` = fully transparent.
  - Red = `&H000000FF`, Yellow = `&H0000FFFF`, White = `&H00FFFFFF`, Black = `&H00000000`.
- **Boxed background style:** set `BorderStyle=3,Outline=6,BackColour=&H80000000` (`OutlineColour` acts as the box fill in `BorderStyle=3`).
- **Path escaping:** Inside `-vf "subtitles=..."`, colons (`:`), backslashes (`\`), quotes, and brackets (`[ ]`) in filenames must be escaped—or pass `filename='...'` / symlink to a clean path in `/tmp/subs.srt`.
- **Custom fonts:** Pass `fontsdir=/path/to/fonts` and use the font's internal **family name** (not filename). Check installed fonts with `fc-list : family | sort -u`.
- **Precision styling / karaoke / animations:** Generate an `.ass` file (explicit `PlayResX`/`PlayResY` matching output resolution) and burn with `-vf "ass='styled.ass'"`.
- **Image-based subtitles (PGS/DVD) burn-in:** Cannot use `subtitles=`; overlay them via filtergraph:
  `-filter_complex "[0:v][0:s:0]overlay[v]" -map "[v]" -map 0:a?`

## Vertical Video Safe Zones (9:16 Reels / Shorts / TikTok)

Platform UI elements cover the edges of 1080×1920 vertical video:
- **Top unsafe:** ~150–220 px (status bar, header tabs).
- **Bottom unsafe:** ~320–420 px (caption text, account handle, audio ticker).
- **Right unsafe:** ~140–180 px (like/comment/share buttons).
- Keep captions inside the safe box (e.g., `MarginV=420`, `MarginL=80`, `MarginR=180` in `PlayResX: 1080, PlayResY: 1920`) and **always inspect with `verify.py --sheet` + `read_file`**.

## `drawtext` (Titles / Timestamps / Lower Thirds)

- Prefer `textfile=/tmp/title.txt` over inline `text='...'` for non-ASCII, colons, percentages, or multi-line strings (avoids escaping bugs).
- Always verify font availability via `fontfile=` or `font=`.
```bash
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -vf "drawtext=textfile=/tmp/title.txt:font='DejaVu Sans':fontsize=48:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=14:x=(w-text_w)/2:y=h-th-80:enable='between(t,1,6)'" \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -c:a copy titled.mp4
```

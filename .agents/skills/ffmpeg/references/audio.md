# Audio Mastering, Normalization, Mixing & Sync

## Golden Rule & Codec Matrix

Never re-encode audio unless modifying it or switching to an incompatible container (`-c:a copy` first!).

| Target | Encoder & Settings | Notes |
|---|---|---|
| MP4 / MOV / YouTube | `-c:a aac -b:a 192k` (stereo) / `384k` (5.1) | Transparent stereo; `256k` for music-heavy masters |
| WebM / Modern compact | `-c:a libopus -b:a 128k` (music) / `64k` (speech) | Best lossy efficiency; 48 kHz native |
| Archival / Lossless | `-c:a flac -compression_level 8` or `pcm_s24le` | Zero loss; WAV/MOV/MKV |
| MP3 delivery | `-c:a libmp3lame -q:a 2` | High-quality VBR (~190 kbps) |
| ASR / Speech-to-Text | `-ac 1 -ar 16000 -c:a pcm_s16le` (or `flac`) | Clean 16 kHz mono for Whisper/ASR |

## Studio Resampling (`libsoxr`)

Whenever changing sample rate (e.g., 44.1 kHz → 48 kHz for video delivery), use **`libsoxr`** when `libsoxr: true` in `probe.py --env` (otherwise omit `resampler=soxr`):
`-af "aresample=48000:resampler=soxr:precision=28"`

## EBU R128 Loudness Normalization (2-Pass `loudnorm`)

Always run `loudnorm` as the **last audio step** (after mixing/ducking/EQ). 1-pass `loudnorm` uses dynamic compression and pumps audio; **2-pass linear mode** preserves dynamics transparently!

**Targets:** YouTube/Spotify/Reels/TikTok/Web: `I=-14:TP=-1.0:LRA=11` | Podcasts: `I=-16:TP=-1.5:LRA=11` | Broadcast (EBU R128): `I=-23:TP=-1.0:LRA=7`.

```bash
# Pass 1: measure true integrated loudness, true peak, LRA, threshold
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -af "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json" -vn -f null -

# Pass 2: apply exact measured values with linear=true + soxr 48kHz
ffmpeg -hide_banner -nostdin -i in.mp4 \
  -c:v copy \
  -af "loudnorm=I=-14:TP=-1.0:LRA=11:measured_I=<IN_I>:measured_TP=<IN_TP>:measured_LRA=<IN_LRA>:measured_thresh=<IN_THRESH>:offset=<OFFSET>:linear=true,aresample=48000:resampler=soxr" \
  -c:a aac -b:a 192k -movflags +faststart normalized.mp4
```
- Avoid `dynaudnorm` on music or mastered tracks (it aggressively compresses dynamic range); reserve it only for wildly uneven raw voice recordings.

## Mixing & Background Music Ducking

**CRITICAL `amix` gotcha:** By default, `amix` normalizes inputs by dividing volume by `inputs` (dropping voice by `-6 dB`!). Always pass **`normalize=0`** and control levels explicitly + protect peaks with `alimiter`:

```bash
# Automatic music ducking under dialogue (sidechain compression)
ffmpeg -hide_banner -nostdin -i talk.mp4 -i bgm.mp3 -filter_complex \
  "[0:a]asplit=2[voice][sc]; \
   [1:a]volume=-14dB[bed]; \
   [bed][sc]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=400[ducked]; \
   [voice][ducked]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -shortest -movflags +faststart ducked.mp4
```

## Voice Cleanup Chain

Clean dialogue without robotic artifacts (adjust noise floor `-nf` to taste):
```bash
-af "highpass=f=80,afftdn=nf=-25:tn=1,acompressor=threshold=-20dB:ratio=3:attack=10:release=120,alimiter=limit=0.95"
```
- For heavy stationary background noise, `arnndn=m=<model.rnnn>` is also compiled if an RNNoise model file is provided.

## Audio/Video Sync & Drift

- **Constant offset** (audio is 0.35s early → delay audio by +0.35s):
  ```bash
  ffmpeg -hide_banner -nostdin -i in.mp4 -itsoffset 0.35 -i in.mp4 \
    -map 0:v -map 1:a -c copy synced.mp4
  ```
  (Use negative `-itsoffset -0.35` if audio is late.)
- **Clock drift over long recordings** (e.g., mic runs 0.05% faster than camera):
  Use `rubberband=tempo=0.9995` or `asetrate=48000*0.9995,aresample=48000:resampler=soxr`.

## Extract / Replace / Mute / 5.1 Downmix
- **Extract lossless audio (no re-encode):** `ffmpeg -hide_banner -nostdin -i in.mp4 -vn -c:a copy out.m4a` (match extension to probed codec: `.m4a` for AAC, `.opus` for Opus, `.flac` for FLAC).
- **Mute video losslessly:** `ffmpeg -hide_banner -nostdin -i in.mp4 -c:v copy -an muted.mp4`
- **Clean 5.1 → Stereo downmix (dialogue-preserving):**
  `-af "pan=stereo|FL=0.5*FC+0.707*FL+0.707*BL+0.5*LFE|FR=0.5*FC+0.707*FR+0.707*BR+0.5*LFE,alimiter=limit=0.95"`

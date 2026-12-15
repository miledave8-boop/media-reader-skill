# Platform Notes & Troubleshooting

## 1. Persistent Login Sessions (`--profile` / `--cookies-from-browser`)

Some platforms restrict high-resolution streams, comment lists, or note details when anonymous:

- **Xiaohongshu / Douyin / Kuaishou (`agent-browser`)**:
  Pass `--profile <profile_name_or_dir>` to reuse an existing logged-in browser profile.
  Example:
  ```bash
  python scripts/media_reader.py "<url>" --all --profile Default
  ```
- **Bilibili / YouTube / TikTok (`yt-dlp`)**:
  Pass `--cookies-from-browser chrome` (or `edge`, `firefox`) or `--cookies /path/to/cookies.txt`.

> Never attempt to bypass CAPTCHAs or anti-bot gates automatically. If `info.json` warnings mention a CAPTCHA or login wall, open the page normally in your browser to verify/sign in, then re-run with `--profile` or `--cookies-from-browser`.

## 2. Long Video Strategy

- Default `--segment-sec 180 --max-sheets 6` splits videos longer than 3 minutes into up to 6 timestamped contact sheets (`sheet_01.jpg` .. `sheet_06.jpg`).
- For 30+ minute videos, combine `--subtitles` (or `--transcribe`) with `--segment-sec 300 --max-sheets 8`, then inspect `subtitles.txt` first and pull `--shots` / `--fps` only on key segments.

## 3. Offline Whisper Verification (`--verify-whisper`)

Automatic speech recognition can hallucinate repeated phrases on music or noisy clips.
Set `WHISPER_MODEL_PATH` to a local `faster-whisper` directory (optional) and pass `--transcribe --verify-whisper`:
- Pass 1: `vad_filter=True, beam_size=5`
- Pass 2: `vad_filter=False, condition_on_previous_text=False, temperature=0.0`
- Pass 3: `vad_filter=True, beam_size=1`

Compare the three passes inside `transcript.txt` and prefer segments with low `no_speech` probability that agree across passes.

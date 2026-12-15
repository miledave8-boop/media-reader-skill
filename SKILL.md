---
name: media-reader
description: "Read and understand complete media posts across Douyin (抖音), Xiaohongshu (小红书), Bilibili (B站), Kuaishou (快手), YouTube, and TikTok: auto-detects platform from share links, pasted share text, BV IDs, or numeric IDs → downloads full videos, ALL carousel images, ALL Live Photo motion clips, subtitles/danmaku, top/pinned comments, and true audio → generates adaptive multi-page timestamped contact sheets and optional local Whisper transcripts so AI agents never stop at the first frame or first image. Use whenever the user shares a video or social post link from Douyin, Xiaohongshu, Bilibili, Kuaishou, YouTube, or TikTok and asks what it shows, says, or means."
---

# media-reader

A unified, local-first skill for AI agents to **see and read the full content** of posts across **Douyin, Xiaohongshu, Bilibili, Kuaishou, YouTube, and TikTok** — including multi-image carousels, Live Photos (实况动态照片), long videos, subtitles, Bilibili danmaku, and top/pinned comments.

## Quickstart

Check dependencies once:

```bash
python scripts/media_reader.py doctor
```

Extract everything from any supported link, share text, BV ID, or numeric ID:

```bash
python scripts/media_reader.py "<url_or_share_text>" --all --out "<output_dir>"
```

## Platform Capability Matrix

| Platform | Engine | Full Video | All Carousel Images | Live Photos (`liveNN.mp4`) | Subtitles / Danmaku | Top Comments |
|---|---|---|---|---|---|---|
| **Douyin (抖音)** | `agent-browser` + Web API | Yes | Yes | Yes | Whisper fallback | Yes (`comments.json`) |
| **Xiaohongshu (小红书)** | `agent-browser` (`__INITIAL_STATE__`) | Yes | Yes | Yes | Whisper fallback | Yes (`comments.json`) |
| **Kuaishou (快手)** | `agent-browser` + `yt-dlp` | Yes | Yes (Atlas) | Best-effort | Whisper fallback | Best-effort |
| **Bilibili (B站)** | `yt-dlp` | Yes | — | — | Yes (`subtitles.txt` + `danmaku.txt`) | Yes (`comments.json`) |
| **YouTube** | `yt-dlp` | Yes | — | — | Yes (`subtitles.txt`) | Yes (`comments.json`) |
| **TikTok** | `yt-dlp` + `agent-browser` slideshow fallback | Yes | Yes (Slideshow) | — | Yes (`subtitles.txt`) | Yes (`comments.json`) |

## Key Flags

| Flag | Purpose |
|---|---|
| `--all` | Full capture: `--video --image --audio --sheet --subtitles` + top 20 `--comments` |
| `--video` / `--image` / `--audio` | Selectively download full video, all images/live photos, or extract audio |
| `--sheet` | Generate timestamped contact sheets (`sheet_01.jpg..` or `liveNN_sheet.jpg`) |
| `--subtitles` | Fetch official/auto subtitles (`subtitles.txt`) and Bilibili danmaku (`danmaku.txt`) |
| `--comments N` | Fetch up to `N` top/pinned comments (`comments.json`); set `0` to skip |
| `--shots N` / `--fps R` / `--scene T` | Extract local `ffmpeg` keyframes (`shot01.jpg..`) |
| `--segment-sec S` / `--max-sheets K` | Split long videos across up to `K` sheets (default `180s` per sheet, max `6`) |
| `--transcribe` / `--verify-whisper` | Run local `faster-whisper` when no subtitles exist (uses `WHISPER_MODEL_PATH` or `small`) |
| `--profile <name\|path>` | Reuse a persistent `agent-browser` profile for logged-in Douyin/XHS/Kuaishou sessions |
| `--cookies <file>` / `--cookies-from-browser <name>` | Pass browser cookies to `yt-dlp` |

## Unified Output Directory

Every run writes a uniform manifest `info.json` plus any applicable media:

- `info.json`: `platform`, `id`, `url`, `content_type` (`video` / `live_photo` / `images`), `author`, `title`, `desc`, `tags`, `duration_sec`, `chapters`, and `saved_files`
- `video.mp4` & `sheet_01.jpg`..`sheet_NN.jpg`: full video and adaptive timestamped contact sheets
- `image01.jpg`..`imageNN.jpg`: every image in the post (WebP/HEIC converted to real JPEG)
- `live01.mp4`..`liveNN.mp4` & `liveNN_sheet.jpg`: every Live Photo motion clip and its 6-tile overview
- `audio.mp3`, `subtitles.txt`, `danmaku.txt`, `transcript.txt`, `comments.json`

## AI Full-Inspection Rules (Mandatory)

1. **Always check `info.json` first** and tell the user the exact platform and post type (`video`, `live_photo`, or `images`) — never assume a link is a single video.
2. **Short/Medium Videos (`video.mp4`)**: inspect `video.mp4` directly (plus `sheet_01.jpg` for crisp frame details) and read `subtitles.txt` / `transcript.txt` if speech is present.
3. **Long Videos (multiple `sheet_NN.jpg`)**: read `subtitles.txt` (or `transcript.txt`) and **all** `sheet_01.jpg`..`sheet_NN.jpg` first, then extract dense frames (`--shots` / `--fps`) or inspect `video.mp4` for crucial moments.
4. **Live Photos (`live_photo`)**: inspect **ALL** `image01.jpg..imageNN.jpg` **AND ALL** `live01.mp4..liveNN.mp4` (plus `liveNN_sheet.jpg`). Never stop at the first image or static frame.
5. **Carousels (`images`)**: inspect **ALL** `image01.jpg..imageNN.jpg`.
6. **Check `comments.json`**: when present, scan pinned/author/top comments for crucial context, corrections, or plot twists.
7. **Never bypass CAPTCHAs or login gates**: if a platform shows a CAPTCHA or login wall, report it clearly and suggest `--profile` or `--cookies-from-browser` so the user can authenticate legitimately.

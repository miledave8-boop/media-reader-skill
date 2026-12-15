# media-reader-skill

[中文文档](README_ZH.md)

**Give AI coding agents full eyes and ears across Douyin, Xiaohongshu, Bilibili, Kuaishou, YouTube, and TikTok.**

Most AI web tools stop at page metadata, a single screenshot, or the first image of a carousel. `media-reader-skill` solves that by downloading the **entire post** locally and normalizing it into an agent-friendly workspace:

- **Full videos** (`video.mp4`) instead of a single frozen screenshot
- **ALL carousel images** (`image01.jpg .. imageNN.jpg`) with WebP/HEIC auto-converted to real JPEG
- **ALL Live Photo motion clips** (`live01.mp4 .. liveNN.mp4`) hidden inside Douyin and Xiaohongshu posts
- **Adaptive multi-page contact sheets** (`sheet_01.jpg .. sheet_NN.jpg`) with burned-in timestamps for long videos
- **Subtitles, Bilibili danmaku, top/pinned comments, and optional local Whisper transcription**
- **100% local, zero paid API keys** — powered by `yt-dlp`, `ffmpeg`, `agent-browser`, and optional `faster-whisper`

---

## Supported Platforms

| Platform | Videos | Multi-Image Carousels | Live Photos | Subtitles / Danmaku | Comments |
|---|---|---|---|---|---|
| **Douyin (抖音)** | Yes | Yes | Yes | Whisper fallback | Yes |
| **Xiaohongshu (小红书)** | Yes | Yes | Yes | Whisper fallback | Yes |
| **Bilibili (B站)** | Yes | — | — | Yes + Danmaku | Yes |
| **Kuaishou (快手)** | Yes | Yes | Best-effort | Whisper fallback | Best-effort |
| **YouTube** | Yes | — | — | Yes | Yes |
| **TikTok** | Yes | Yes (Slideshow) | — | Yes | Yes |

---

## Prerequisites

- **Python 3.10+**
- **`ffmpeg` & `ffprobe`** (`winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg`)
- **`yt-dlp`** (`pip install -U yt-dlp`) — handles YouTube, Bilibili, TikTok, and fallback streams
- **`agent-browser`** (`npm install -g agent-browser`) — handles Douyin, Xiaohongshu, Kuaishou, and TikTok slideshows
- **Optional**: `faster-whisper` (`pip install faster-whisper`) for offline audio transcription when subtitles are absent

Verify your setup anytime with:

```bash
python scripts/media_reader.py doctor
```

---

## Installation as an Agent Skill

Copy or symlink this repository into your agent's skills directory (works with Claude Code, Cursor, Codex, Antigravity, OpenClaw, and other `SKILL.md`-compatible agents):

```bash
git clone https://github.com/miledave8-boop/media-reader-skill.git
```

---

## Usage Examples

```bash
# Full capture from any URL, share text, BV ID, or Douyin numeric ID
python scripts/media_reader.py "<url_or_share_text>" --all --out ./out

# YouTube / Bilibili long video: subtitles + adaptive contact sheets + top 20 comments
python scripts/media_reader.py "https://www.bilibili.com/video/BV1xx411c7mD" --subtitles --sheet --comments 20

# Reuse a logged-in Chrome/agent-browser profile for Xiaohongshu or Douyin comments
python scripts/media_reader.py "https://www.xiaohongshu.com/explore/..." --all --profile Default

# Pass browser cookies to yt-dlp for high-res Bilibili or member-only streams
python scripts/media_reader.py "https://www.youtube.com/watch?v=..." --all --cookies-from-browser chrome

# Scene-change frame extraction + offline 3-pass verified Whisper transcription
python scripts/media_reader.py "<url>" --video --audio --scene 0.3 --transcribe --verify-whisper
```

---

## Output Structure

```text
out/
├── info.json            # Unified metadata, content_type, chapters, and saved_files manifest
├── video.mp4            # Complete video (when applicable)
├── image01.jpg ..       # Every carousel/note image
├── live01.mp4 ..        # Every Live Photo motion clip
├── live01_sheet.jpg ..  # 6-tile overview for each Live Photo clip
├── sheet_01.jpg ..      # Adaptive timestamped contact sheets for long videos
├── shot01.jpg ..        # Extracted keyframes (when --shots / --fps / --scene used)
├── audio.mp3            # Extracted true video audio or original soundtrack
├── subtitles.txt        # Cleaned timestamped subtitles
├── danmaku.txt          # Bilibili timestamped danmaku sample
├── transcript.txt       # Optional offline Whisper transcript
└── comments.json        # Top & pinned comments
```

---

## Authentication & Responsible Use

- Use `--profile` (`agent-browser`) or `--cookies` / `--cookies-from-browser` (`yt-dlp`) to reuse your own legitimate logged-in sessions locally.
- This tool never attempts to bypass CAPTCHAs, paywalls, or anti-bot challenges; if gated, it reports the block clearly so you can handle it manually.
- Respect copyright and each platform's Terms of Service.

## License

[MIT](LICENSE)

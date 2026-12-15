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

**Verification on 2026-12-15.** On Windows, the quick-start MP4 downloaded successfully and generated a timestamped sheet. The Douyin, Xiaohongshu, and Kuaishou extraction scripts passed offline tests with synthetic fixtures. Live platform checks, including authenticated captures, are pending.

---

## Prerequisites

- **Python 3.10+** for the reader. Use Python 3.12 for the pip installation below.
- **`ffmpeg` & `ffprobe`** (`winget install Gyan.FFmpeg` / `brew install ffmpeg` / `apt install ffmpeg`)
- **`yt-dlp`** handles YouTube, Bilibili, TikTok, and direct video URLs. Install or upgrade with `python -m pip install -U "yt-dlp[default]"`. For YouTube, also set up a supported JavaScript runtime such as Deno. [yt-dlp runtime setup](https://github.com/yt-dlp/yt-dlp/wiki/EJS)
- **`agent-browser`** handles Douyin, Xiaohongshu, Kuaishou, and TikTok slideshows. Run `npm install -g agent-browser` to install or upgrade the CLI, then run `agent-browser install` to set up Chrome. On Linux, see the browser's system dependency instructions. [agent-browser installation](https://agent-browser.dev/installation)
- **`faster-whisper`** is optional. Install with `python -m pip install faster-whisper` for local audio transcription. Set `WHISPER_MODEL_PATH` to a downloaded model directory to use it offline.

Windows environment on 2026-12-15 used Python 3.12.9, FFmpeg 9.0.2, yt-dlp 2026.10.26, and agent-browser 0.45.0. `doctor` checks which dependencies are present.

---

## Quick Start

Clone the repository, run `doctor`, and try the public MP4 sample. This example uses `yt-dlp`, `ffmpeg`, and `ffprobe`.

```bash
git clone https://github.com/miledave8-boop/media-reader-skill.git
cd media-reader-skill
python scripts/media_reader.py doctor
python scripts/media_reader.py "https://developer.mozilla.org/shared-assets/videos/flower.mp4" --video --sheet --out ./out/demo
```

Look for `video.mp4`, `sheet_01.jpg`, and `info.json` under `out/demo`. The [sample manifest](examples/info.json) shows the relevant fields from a successful run with paths made relative for sharing. [MDN sample source](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/video)

---

## Installation as an Agent Skill

Place the whole repository in the skill folder for your host, including `SKILL.md` and `scripts/`. These paths are relative to the project where you want to use the skill.

| Host | Skill folder | Guide |
|---|---|---|
| Codex | `.agents/skills/media-reader/` | [Codex skill install paths](https://developers.openai.com/api/reference/cli) |
| Claude Code | `.claude/skills/media-reader/` | [Claude Code skill locations](https://code.claude.com/docs/en/skills#choose-where-skills-load) |
| Cursor | `.cursor/skills/media-reader/` | [Cursor skill paths](https://forum.cursor.com/t/cursor-folders-in-multi-root-workspaces/158433/2) |

Open a new agent session in that project and ask it to use `media-reader` with a post URL. For Antigravity or OpenClaw, place the folder in that host's skill directory.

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

## Tests

Install FFmpeg, FFprobe, and Node.js to run the full offline suite. Node.js runs the adapter JavaScript against synthetic page state and API responses. The media tests use generated clips. The GitHub Actions workflow runs on Windows and Ubuntu with Python 3.10 and 3.12 for pushes and pull requests.

```bash
python -m unittest discover -s tests -v
```

## Authentication & Responsible Use

- Use `--profile` (`agent-browser`) or `--cookies` / `--cookies-from-browser` (`yt-dlp`) to reuse your own legitimate logged-in sessions locally. Use these options at your own risk and take responsibility for the security of your account and session.
- This tool never attempts to bypass CAPTCHAs, paywalls, or anti-bot challenges; if gated, it reports the block clearly so you can handle it manually.
- This is an independent third-party project. Use it for personal, research, or authorized tasks in line with copyright and each platform's terms.
- Keep cookie files and browser profiles private. They carry account access. Review `info.json` for private paths or signed URLs before sharing it.

## License

[MIT](LICENSE)

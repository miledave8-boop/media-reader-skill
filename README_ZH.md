# media-reader-skill

[English README](README.md)

**让 AI Agent 真正“看全、听全”抖音、小红书、B站、快手、YouTube、TikTok 作品的开源跨平台技能包。**

普通网页工具或抓包脚本往往只能截一张图、下第一张封面，遇到**实况动态照片（Live Photo）**、**多图图文**或**几十分钟的长视频**就会漏掉关键信息。`media-reader-skill` 把各平台内容统一抽成标准本地产物，让 AI 一次看全：

- **完整视频原片**（`video.mp4`），不再只靠单一截图猜内容
- **全部图文原图**（`image01.jpg .. imageNN.jpg`），WebP/HEIC 自动转真 JPG，绝不下完第一张就停
- **全部实况动态视频**（`live01.mp4 .. liveNN.mp4`），自动挖出抖音 / 小红书图集里藏着的实况 MP4
- **长视频自适应分段拼图**（`sheet_01.jpg .. sheet_NN.jpg`），自动按时长切片并烧录绝对时间戳
- **字幕、B站弹幕、置顶/热评、以及可选的本地离线 Whisper 语音转写**
- **纯本地免费运行** —— 基于 `yt-dlp`、`ffmpeg`、`agent-browser` 和可选 `faster-whisper`

---

## 平台支持矩阵

| 平台 | 完整视频 | 全部图集 | 实况动态 (`liveNN.mp4`) | 字幕 / 弹幕 | 热评 / 置顶 |
|---|---|---|---|---|---|
| **抖音** | 支持 | 支持 | 支持 | 本地 Whisper 兜底 | 支持 |
| **小红书** | 支持 | 支持 | 支持 | 本地 Whisper 兜底 | 支持 |
| **B站** | 支持 | — | — | 官方/AI 字幕 + 弹幕 | 支持 |
| **快手** | 支持 | 支持（图集） | 尽力提取 | 本地 Whisper 兜底 | 尽力提取 |
| **YouTube** | 支持 | — | — | 官方/自动字幕 | 支持 |
| **TikTok** | 支持 | 支持（图集兜底） | — | 支持 | 支持 |

**2026-12-15 验证记录。** 在 Windows 上跑通了快速开始里的 MP4 下载和时间戳拼图。抖音、小红书、快手的提取脚本通过了合成样本的离线测试。各平台的在线抓取和登录态抓取待实测。

---

## 环境依赖

- **Python 3.10+** 用于运行脚本。下面通过 pip 安装外部工具时建议使用 Python 3.12。
- **`ffmpeg` 和 `ffprobe`** 用于媒体处理。Windows 可用 `winget install Gyan.FFmpeg`，macOS 可用 `brew install ffmpeg`，Ubuntu 可用 `sudo apt install ffmpeg`。
- **`yt-dlp`** 处理 YouTube、B 站、TikTok 和直链视频。用 `python -m pip install -U "yt-dlp[default]"` 安装或升级。使用 YouTube 时还需按上游说明配置 Deno 等受支持的 JavaScript 运行时。[yt-dlp 配置说明](https://github.com/yt-dlp/yt-dlp/wiki/EJS)
- **`agent-browser`** 处理抖音、小红书、快手和 TikTok 图集。用 `npm install -g agent-browser` 安装或升级，再运行 `agent-browser install` 准备 Chrome。Linux 的浏览器系统依赖见官方说明。[agent-browser 安装文档](https://agent-browser.dev/installation)
- **`faster-whisper`** 为可选依赖。需要本地转写时运行 `python -m pip install faster-whisper`。要离线使用，可将 `WHISPER_MODEL_PATH` 指向已下载的模型目录。

2026-12-15 的 Windows 环境使用了 Python 3.12.9、FFmpeg 9.0.2、yt-dlp 2026.10.26 和 agent-browser 0.45.0。`doctor` 用于检查本机能找到哪些依赖。

---

## 快速开始

克隆仓库后先跑环境自检，再用公开的 MP4 示例试一次。这个示例需要 `yt-dlp`、`ffmpeg` 和 `ffprobe`。

```bash
git clone https://github.com/miledave8-boop/media-reader-skill.git
cd media-reader-skill
python scripts/media_reader.py doctor
python scripts/media_reader.py "https://developer.mozilla.org/shared-assets/videos/flower.mp4" --video --sheet --out ./out/demo
```

在 `out/demo` 查看 `video.mp4`、`sheet_01.jpg` 和 `info.json`。[示例清单](examples/info.json)摘录自一次成功运行，文件路径已改成便于分享的相对路径。[MDN 视频来源](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/video)

---

## 安装为 Agent 技能

把整个仓库放进对应的技能目录，保留 `SKILL.md` 和 `scripts/`。下表路径相对于你要使用此技能的项目根目录。

| 宿主 | 技能目录 | 说明 |
|---|---|---|
| Codex | `.agents/skills/media-reader/` | [Codex 安装位置](https://developers.openai.com/api/reference/cli) |
| Claude Code | `.claude/skills/media-reader/` | [Claude Code 技能目录](https://code.claude.com/docs/en/skills#choose-where-skills-load) |
| Cursor | `.cursor/skills/media-reader/` | [Cursor 技能路径](https://forum.cursor.com/t/cursor-folders-in-multi-root-workspaces/158433/2) |

在该项目中开启新会话，把作品链接发给 Agent，并请它使用 `media-reader`。Antigravity 或 OpenClaw 用户可把整个文件夹放入对应宿主的技能目录。

## 快速使用

```bash
# 全量模式：支持直接粘贴整段分享口令、短链、BV号或纯数字ID
python scripts/media_reader.py "<链接或分享文案>" --all --out ./out

# B站 / YouTube 长视频：抓字幕 + 弹幕 + 分段拼图 + 热评
python scripts/media_reader.py "https://www.bilibili.com/video/BV1xx411c7mD" --subtitles --sheet --comments 20

# 复用已登录浏览器配置（解决小红书/抖音评论登录限制）
python scripts/media_reader.py "https://www.xiaohongshu.com/explore/..." --all --profile Default

# 给 yt-dlp 传入本机浏览器 Cookie（用于 B站高清流或需登录内容）
python scripts/media_reader.py "https://www.youtube.com/watch?v=..." --all --cookies-from-browser chrome

# 按切镜抽帧 + 本地三遍复核 Whisper 转写
python scripts/media_reader.py "<链接>" --video --audio --scene 0.3 --transcribe --verify-whisper
```

---

## 统一输出目录

```text
out/
├── info.json            # 统一元数据（平台、类型、作者、标题、章节、产物清单）
├── video.mp4            # 完整视频
├── image01.jpg ..       # 图文全部原图
├── live01.mp4 ..        # 全部实况动态片段
├── live01_sheet.jpg ..  # 每段实况的 6 宫格总览
├── sheet_01.jpg ..      # 长视频分段时间戳拼图
├── shot01.jpg ..        # 关键帧抽图（传入 --shots / --fps / --scene 时生成）
├── audio.mp3            # 从视频分离的真音轨或原声配乐
├── subtitles.txt        # 清洗后的带时间戳字幕
├── danmaku.txt          # B站时间戳弹幕采样
├── transcript.txt       # 可选本地 Whisper 转写稿
└── comments.json        # 置顶与热门评论
```

---

## 运行测试

完整离线测试需要 FFmpeg、FFprobe 和 Node.js。Node.js 用来运行适配器的 JavaScript，输入是合成的页面数据与 API 响应。媒体测试用脚本生成的片段。推送或打开拉取请求时，GitHub Actions 会在 Windows 和 Ubuntu 上分别用 Python 3.10、3.12 跑测试。

```bash
python -m unittest discover -s tests -v
```

## 合规与使用说明

- 需要登录态时，请使用 `--profile`（`agent-browser`）或 `--cookies` / `--cookies-from-browser`（`yt-dlp`）在本机复用你自己的合法会话。使用这些选项产生的账号与会话安全风险，由使用者自行承担。
- 本工具不会绕过验证码、付费墙或反爬验证；遇到风控拦截时会明确提示你手动处理。
- 本项目由第三方独立维护。请遵守各平台服务条款和版权规范，用于个人学习、研究或获得授权的场景。
- Cookie 文件和浏览器配置含有账号访问凭据，请仅在本机保管。分享 `info.json` 前，请检查其中是否有个人路径或带签名的链接。

## 开源协议

[MIT](LICENSE)

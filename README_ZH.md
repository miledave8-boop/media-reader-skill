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

---

## 环境依赖

- **Python 3.10+**
- **`ffmpeg` & `ffprobe`**（Windows 可用 `winget install Gyan.FFmpeg`；macOS 可用 `brew install ffmpeg`）
- **`yt-dlp`**（`pip install -U yt-dlp`）—— 负责 YouTube、B站、TikTok 及兜底下载
- **`agent-browser`**（`npm install -g agent-browser`）—— 负责抖音、小红书、快手及 TikTok 图集兜底
- **可选**：`faster-whisper`（`pip install faster-whisper`），用于在无字幕时离线转写音频；可通过环境变量 `WHISPER_MODEL_PATH` 指定本地模型目录

随时运行自检命令确认各平台就绪状态：

```bash
python scripts/media_reader.py doctor
```

---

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

## 合规与使用说明

- 需要登录态时，请使用 `--profile` 或 `--cookies-from-browser` 复用你自己在正常浏览器中的合法会话。
- 本工具不会绕过验证码、付费墙或反爬验证；遇到风控拦截时会明确提示你手动处理。
- 请遵守各平台服务条款与版权规范，仅用于个人学习、研究与合法授权场景。

## 开源协议

[MIT](LICENSE)

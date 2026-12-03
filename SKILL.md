---
name: universal-video-downloader
description: Universal, audited, cross-platform video & audio downloader skill for AI agents. Supports YouTube, Bilibili (B站全站/合集/高画质), Douyin (抖音无水印), TikTok, Instagram, Twitter/X, Xiaohongshu (小红书), Kuaishou (快手), WeChat Channels (微信视频号本地Cookie/嗅探), and 1700+ sites via yt-dlp + native Python parsers. Triggers on requests to download, save, probe, or extract audio/subtitles from any video URL.
---

# Universal Video Downloader Skill

全平台视频/音频/字幕下载与解析技能（跨 Windows / macOS / Linux），基于 `yt-dlp` + `ffmpeg` + 纯本地 Python 官方分享页解析器构建。所有请求仅直连目标视频平台官方域名，**绝不经过任何第三方解析中转服务**。

## 支持平台

| 平台 | 支持能力 | 解析引擎 |
|---|---|---|
| **YouTube / YouTube Music** | 最高画质、指定分辨率、播放列表、字幕、MP3 音频 | `yt-dlp`（建议配合 `--cookies-from-browser`） |
| **Bilibili（B站）** | 单P/多P全集、合集、4K/1080P+（需浏览器 Cookie）、字幕、音频 | `yt-dlp` |
| **抖音（Douyin）** | 短链/长链/`modal_id` 链接、无水印视频直链下载 | 内置纯 Python 官方分享页 SSR 解析（回退 `yt-dlp`） |
| **TikTok / Instagram / X(Twitter)** | 视频下载、音频提取、原画质 | `yt-dlp` |
| **小红书 / 快手 / Vimeo / Twitch** | 视频/音频下载（1700+ 站点） | `yt-dlp` |
| **微信视频号** | 本地环境变量 `SPH_COOKIE` 直连官方接口，或指引本地抓包嗅探 | 纯本地官方接口（无第三方 Worker） |

## 阶段 0：定位 Skill 目录与环境体检

首次使用或遇到命令报错时，先执行环境体检：

```bash
python scripts/video_dl.py --doctor
```

Windows PowerShell 下如无全局 `yt-dlp` / `ffmpeg`，可按以下方式安装：
- `pip install -U yt-dlp`
- `winget install Gyan.FFmpeg`（Windows） / `brew install ffmpeg`（macOS） / `sudo apt install ffmpeg`（Linux）

## 阶段 1：探测可用格式（推荐先探测再下载）

```bash
python scripts/video_dl.py --probe "<VIDEO_URL>"
```

若需要 JSON 结构化输出供程序解析，追加 `--json`：

```bash
python scripts/video_dl.py --probe --json "<VIDEO_URL>"
```

## 阶段 2：执行下载

### 常用下载命令

```bash
# 1. 默认最佳画质下载（保存到 ~/Downloads/video-downloads）
python scripts/video_dl.py "<VIDEO_URL>"

# 2. 兼容优先模式（1080p 以内 H.264 + MP4，全设备通用播放）
python scripts/video_dl.py --preset compat "<VIDEO_URL>"

# 3. 限制最高分辨率（如 720 / 1080）
python scripts/video_dl.py --quality 1080 "<VIDEO_URL>"

# 4. 仅提取音频（MP3）
python scripts/video_dl.py --audio mp3 "<VIDEO_URL>"

# 5. 同时下载字幕（B站 / YouTube 等）
python scripts/video_dl.py --subs "<VIDEO_URL>"

# 6. 指定浏览器 Cookie（YouTube 防 403 / B站 1080P+ / Instagram 登录态）
python scripts/video_dl.py --cookies-from-browser chrome "<VIDEO_URL>"

# 7. 下载 B站多P/YouTube 播放列表或指定分P范围
python scripts/video_dl.py --playlist --items "1:5" "<PLAYLIST_URL>"

# 8. 指定输出目录与代理，并输出 JSON 结果
python scripts/video_dl.py -o "/path/to/save" --proxy "http://127.0.0.1:7890" --json "<VIDEO_URL>"
```

### 微信视频号说明（纯本地安全模式）

微信视频号链接（`weixin.qq.com/sph/...` 或 `channels.weixin.qq.com/...`）风控严格，本技能**不依赖任何第三方远程解析服务**，仅支持以下本地安全方式：
1. 在当前环境变量中设置 `SPH_COOKIE`（腾讯视频号/元宝官方 Web Cookie）后运行 `python scripts/video_dl.py "<SPH_URL>"`。
2. 或使用本地开源抓包工具（如 `putyy/res-downloader`）在本地解密保存。

## 阶段 3：下载后校验

脚本在下载完成后会自动调用 `ffprobe`（若已安装）校验文件是否存在、大小 > 10KB、包含有效视频/音频流及媒体元数据，并在 `--json` 输出中返回 `filepath`、`size_bytes`、`duration`、`width`、`height`、`vcodec`、`acodec` 等字段。

## 安全与隐私约束

- 仅下载用户明确提供且有权访问的公开或已授权内容。
- 严禁将 Cookie、Token 或带鉴权参数的直链写入日志或提交至代码仓库。
- 代理参数与 Cookie 仅通过运行时参数或环境变量传入，绝不硬编码。

# Universal Video Downloader Skill

Reusable AI Agent Skill for downloading videos, audio, and subtitles from mainstream platforms (YouTube, Bilibili, Douyin, TikTok, Instagram, Twitter/X, Xiaohongshu, Kuaishou, WeChat Channels, and 1700+ sites).

## Features

- **Cross-platform Python CLI** (`scripts/video_dl.py`): Works natively on Windows, macOS, and Linux with zero third-party Python package dependencies.
- **Security-first design**: No third-party worker/relay services; all requests go directly to official platform endpoints or local `yt-dlp`.
- **Douyin Watermark-Free SSR Parser**: Built-in official share-page parser with automatic `yt-dlp` fallback.
- **Format Probing & Presets**: `--probe` before downloading, plus `quality`, `compat` (1080p H.264 MP4), and `speed` presets.
- **Post-download Verification**: Automatic `ffprobe` media stream & file-size check with optional `--json` structured output.

## Quick Start

```bash
# 1. Check local dependencies
python scripts/video_dl.py --doctor

# 2. Probe formats
python scripts/video_dl.py --probe "https://www.bilibili.com/video/BV1xx411c7mD"

# 3. Download best quality
python scripts/video_dl.py "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# 4. Extract MP3 audio
python scripts/video_dl.py --audio mp3 "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

## Installation as an Agent Skill

Clone or copy this folder into your agent skills directory (e.g. `~/.agents/skills/universal-video-downloader` or `~/.claude/skills/universal-video-downloader`).

## Prerequisites

- Python 3.10+
- `yt-dlp` (`pip install -U yt-dlp`)
- `ffmpeg` / `ffprobe` (optional, recommended for merging high-res streams, MP3 extraction, and verification)

## License

MIT

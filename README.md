# Universal Video Downloader Skill

Reusable AI Agent Skill for downloading videos, audio, and subtitles from mainstream platforms (YouTube, Bilibili, Douyin, TikTok, Instagram, Twitter/X, Xiaohongshu, Kuaishou, WeChat Channels, and 1700+ sites), with built-in Google Drive archival (`gdrive` CLI) and verified local source cleanup.

## Features

- **Share-text URL Auto-extraction**: Paste raw share text copied from mobile apps (Douyin, Xiaohongshu, Bilibili, etc.) or plain URLs directly.
- **Cross-platform Python CLI** (`scripts/video_dl.py`): Works natively on Windows, macOS, and Linux with zero third-party Python package dependencies.
- **Security-first Design**: No third-party worker/relay services; all requests go directly to official platform endpoints or local `yt-dlp`.
- **Google Drive Archival & Cleanup (`--archive`)**: Automatically uploads downloaded files via `gdrive` CLI, verifies the Drive File ID, and deletes local source files (with **WeChat Channels** handled as an explicit local exception).
- **Douyin Watermark-Free SSR Parser**: Built-in official share-page parser with automatic `yt-dlp` fallback.

## Quick Start

```bash
# 1. Check local dependencies (yt-dlp, ffmpeg, ffprobe, gdrive)
python scripts/video_dl.py --doctor

# 2. Download, upload to Google Drive, and delete local source after verification
python scripts/video_dl.py --archive "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# 3. Bilibili 1080P+ with browser cookies + archive
python scripts/video_dl.py --cookies-from-browser edge --archive "https://www.bilibili.com/video/BV1xx411c7mD"
```

## Prerequisites

- Python 3.10+
- `yt-dlp` (`pip install -U yt-dlp`)
- `ffmpeg` / `ffprobe` (required for merging 1080P+/4K streams, MP3 extraction, and media verification)
- `gdrive` CLI (optional, required for `--upload-gdrive` / `--archive`)

## License

MIT

# Universal Video Downloader Skill

Reusable AI Agent Skill for downloading videos, images, Live Photos, audio, and subtitles from mainstream platforms (YouTube, Bilibili, Douyin, Xiaohongshu, TikTok, Instagram, Twitter/X, Kuaishou, WeChat Channels, and 1700+ sites), with built-in Google Drive archival (`gdrive` CLI) and verified local source cleanup.

## Features

- **Share-text URL Auto-extraction**: Paste raw share text copied from mobile apps (Douyin, Xiaohongshu, Bilibili, etc.) or plain URLs directly.
- **Cross-platform Python CLI** (`scripts/video_dl.py`): Works natively on Windows, macOS, and Linux with zero third-party Python package dependencies.
- **Douyin Native SSR Parser + `yt-dlp` Fallback**: Built-in official share-page parser for watermark-free videos with automatic `yt-dlp` fallback.
- **Xiaohongshu Native Parser + `yt-dlp` Fallback** (`scripts/xiaohongshu.py`): First-class native support alongside Douyin:
  - Extracts official links from raw share text: `xhslink.com` short links, `xiaohongshu.com/explore/...`, `/discovery/item/...`, and `/user/profile/...` (plus `xiaohongshu.cn` variants, preserving `xsec_token`/`xsec_source`).
  - Resolves short links with strict official-domain-only redirect validation.
  - Parses `window.__INITIAL_STATE__` to download watermark-free video streams, official-CDN multi-image notes, and Live Photo / mixed notes (downloads Live Photo short videos when available, otherwise saves still images with clear type and warning info).
  - Automatically falls back to `yt-dlp` when native parsing is limited (while never bypassing official-domain security checks).
- **Security-first Design**: Connects **only** to official platform domains and official CDNs (including Xiaohongshu official domains and CDNs); **never** routes through third-party relay/parser services, and never hardcodes Cookies, Tokens, Folder IDs, or personal paths.
- **Google Drive Archival & Cleanup (`--archive`)**: Automatically uploads downloaded files (single videos as well as multi-file image/Live Photo notes) via `gdrive` CLI, verifies the Drive File ID, and deletes local source files (with **WeChat Channels** handled as an explicit local exception).

## Quick Start

```bash
# 1. Check local dependencies (yt-dlp, ffmpeg, ffprobe, gdrive)
python scripts/video_dl.py --doctor

# 2. Download, upload to Google Drive, and delete local source after verification
python scripts/video_dl.py --archive "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# 3. Bilibili 1080P+ with browser cookies + archive
python scripts/video_dl.py --cookies-from-browser edge --archive "https://www.bilibili.com/video/BV1xx411c7mD"

# 4. Xiaohongshu: probe a raw share text / short link (metadata & note type only)
python scripts/video_dl.py --probe "笔记标题示例 http://xhslink.com/o/DemoShort01 打开【小红书】App查看！"

# 5. Xiaohongshu: download watermark-free video / gallery / Live Photo & archive to Google Drive
python scripts/video_dl.py --archive "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345?xsec_token=DEMO_XSEC_TOKEN"

# 6. Xiaohongshu: pass browser cookies when a note requires login
python scripts/video_dl.py --cookies-from-browser edge --archive "https://www.xiaohongshu.com/user/profile/5f0000000000000001000001/65a1b2c3000000001e012347"
```

## Security & Privacy

- All page fetches, redirects, and media downloads connect strictly to official platform domains and official CDNs (for Xiaohongshu: `xiaohongshu.com`, `xiaohongshu.cn`, `xhslink.com`, `xhscdn.com`, `xhscdn.net`) — zero third-party parser relays.
- Never hardcode Cookies, Tokens, API Keys, personal Google Drive Folder IDs, personal local paths, or proxy URLs into repository files or logs. Provide `--cookies-from-browser`, `--gdrive-parent` / `GDRIVE_FOLDER_ID`, and `--proxy` at runtime only.

## Prerequisites

- Python 3.10+
- `yt-dlp` (`pip install -U yt-dlp`)
- `ffmpeg` / `ffprobe` (required for merging 1080P+/4K streams, MP3 extraction, and media verification)
- `gdrive` CLI (optional, required for `--upload-gdrive` / `--archive`)

## License

MIT

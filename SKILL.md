---
name: universal-video-downloader
description: Universal, audited, cross-platform video & audio downloader skill for AI agents. Supports YouTube, Bilibili (B站全站/合集/高画质), Douyin (抖音无水印), TikTok, Instagram, Twitter/X, Xiaohongshu (小红书), Kuaishou (快手), WeChat Channels (微信视频号例外本地处理), and 1700+ sites via yt-dlp + native Python parsers. Supports automatic URL extraction from raw share text, Google Drive upload via gdrive CLI, and verified local source deletion (--archive).
---

# Universal Video Downloader Skill

全平台视频/音频/字幕下载、Google Drive 自动归档与源文件清理技能（跨 Windows / macOS / Linux）。所有网络请求仅直连目标视频平台官方域名，**绝不经过任何第三方解析中转服务**。

## 支持平台与例外规则

| 平台 | 支持能力 | 默认归档策略 |
|---|---|---|
| **YouTube / YouTube Music** | 最高画质、指定分辨率、播放列表、字幕、MP3 | 支持 `--archive`（下载 → 上传 Google Drive → 校验后删源文件） |
| **Bilibili（B站）** | 单P/多P全集、合集、4K/1080P+（需浏览器 Cookie）、字幕 | 支持 `--archive` |
| **抖音（Douyin）** | 整段分享口令/短链/`modal_id`、无水印视频直链 | 支持 `--archive` |
| **TikTok / Instagram / X(Twitter)** | 视频下载、音频提取、原画质 | 支持 `--archive` |
| **小红书 / 快手 / Vimeo / Twitch** | 视频/音频下载（1700+ 站点） | 支持 `--archive` |
| **微信视频号（例外）** | 仅支持本地 `SPH_COOKIE` 或本地抓包工具（不走第三方 Worker） | **默认例外**：不自动删源/不强制上传（需显式 `--force-wechat-upload`） |

## 阶段 0：环境体检

```bash
python scripts/video_dl.py --doctor
```

检查项：`python`、`yt-dlp`、`ffmpeg`/`ffprobe`、`gdrive` CLI、`deno`/`node`（YouTube JS challenge）、`SPH_COOKIE` 与 `GDRIVE_FOLDER_ID` 环境变量。

## 阶段 1：探测格式（可选）

支持直接传入 URL 或从 App 复制的整段分享文案（脚本自动提取首个有效链接）：

```bash
python scripts/video_dl.py --probe "<URL或整段分享文案>"
```

## 阶段 2：下载并归档至 Google Drive（推荐成品用法）

### 一键「下载 → 上传 Google Drive → 确认 File ID 后删除本地源文件」

```bash
# 上传至 Google Drive（默认读取 GDRIVE_FOLDER_ID 环境变量，未设则上传到 Drive 根目录）
python scripts/video_dl.py --archive "<URL或整段分享文案>"

# 指定 Google Drive 目标文件夹 ID
python scripts/video_dl.py --archive --gdrive-parent "<FOLDER_ID>" "<URL或整段分享文案>"

# B站高画质 / YouTube 防 403（带浏览器登录态）+ 自动归档删源
python scripts/video_dl.py --cookies-from-browser edge --archive "<URL>"
```

> **安全删除保证**：仅当 `gdrive mutate upload` 返回成功且解析到有效的 `gdrive_file_id` 后，才会删除本地源文件；上传失败时保留本地文件。

### 仅本地下载（不上传不删源）

```bash
python scripts/video_dl.py "<URL或整段分享文案>"
python scripts/video_dl.py --preset compat "<URL>"          # 1080p H.264 MP4 兼容模式
python scripts/video_dl.py --audio mp3 "<URL>"              # 仅提取 MP3 音频
python scripts/video_dl.py --subs "<URL>"                   # 同时下载字幕
python scripts/video_dl.py --playlist --items "1:5" "<URL>" # 播放列表/多P范围
```

## 阶段 3：配合 `res-downloader` 的目录监控自动归档（微信视频号适用）

当用户使用 `putyy/res-downloader` 等本地抓包工具下载微信视频号视频后，可启动目录监控脚本自动上传至 Google Drive 并清理本地源文件：

```bash
# 持续监控下载目录（写入稳定后自动上传 Google Drive 并删源文件）
python scripts/watch_and_archive.py --watch-dir "~/Downloads/res-downloader"

# 单次扫描归档（不常驻）
python scripts/watch_and_archive.py --watch-dir "~/Downloads/res-downloader" --once
```

## 安全与隐私约束

- 仅下载用户明确提供且有权访问的公开或已授权内容，不破解 DRM 或绕过付费墙。
- 严禁将 Cookie、Token、个人 Folder ID、个人本地路径或代理地址硬编码进仓库或日志。
- 代理参数（`--proxy`）与 Google Drive 目标目录（`--gdrive-parent` / `GDRIVE_FOLDER_ID`）均通过运行时传入。

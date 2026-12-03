---
name: universal-video-downloader
description: Universal, audited, cross-platform video & audio downloader skill for AI agents. Supports YouTube, Bilibili (B站全站/合集/高画质), Douyin (抖音无水印), Xiaohongshu (小红书原生解析：无水印视频/图文/实况图 + yt-dlp 兜底), TikTok, Instagram, Twitter/X, Kuaishou (快手), WeChat Channels (微信视频号例外本地处理), and 1700+ sites via yt-dlp + native Python parsers. Supports automatic URL extraction from raw share text, Google Drive upload via gdrive CLI, and verified local source deletion (--archive).
---

# Universal Video Downloader Skill

全平台视频/音频/图文/字幕下载、Google Drive 自动归档与源文件清理技能（跨 Windows / macOS / Linux）。所有网络请求仅直连目标视频平台官方域名及官方 CDN，**绝不经过任何第三方解析中转服务**。

## 支持平台与例外规则

| 平台 | 支持能力 | 默认归档策略 |
|---|---|---|
| **YouTube / YouTube Music** | 最高画质、指定分辨率、播放列表、字幕、MP3 | 支持 `--archive`（下载 → 上传 Google Drive → 校验后删源文件） |
| **Bilibili（B站）** | 单P/多P全集、合集、4K/1080P+（需浏览器 Cookie）、字幕 | 支持 `--archive` |
| **抖音（Douyin）** | 原生解析 + `yt-dlp` 兜底：整段分享口令/短链/`modal_id`、无水印视频直链 | 支持 `--archive` |
| **小红书（Xiaohongshu）** | 原生解析 + `yt-dlp` 兜底：整段分享口令提取（`xhslink.com` / `explore` / `discovery/item` / `user/profile`）、短链官方域重定向、`window.__INITIAL_STATE__` 解析；无水印视频直链、图文官方 CDN 图片、实况图优先下短视频否则存静态图并附类型说明 | 支持 `--archive`（视频及多图/实况图全量上传校验后删源） |
| **TikTok / Instagram / X(Twitter)** | 视频下载、音频提取、原画质 | 支持 `--archive` |
| **快手 / Vimeo / Twitch 等** | 视频/音频下载（1700+ 站点） | 支持 `--archive` |
| **微信视频号（例外）** | 仅支持本地 `SPH_COOKIE` 或本地抓包工具（不走第三方 Worker） | **默认例外**：不自动删源/不强制上传（需显式 `--force-wechat-upload`） |

## 小红书（Xiaohongshu）原生解析说明

小红书与抖音同级，采用 **原生解析优先 + `yt-dlp` 自动兜底** 策略（使用 `--audio` / `--subs` / `--format-id` 时直接走 `yt-dlp`）：

- **分享口令与链接提取**：直接粘贴手机 App 复制的整段分享口令或纯 URL，自动提取 `xhslink.com` 短链、`xiaohongshu.com/explore/<note_id>`、`xiaohongshu.com/discovery/item/<note_id>`、`xiaohongshu.com/user/profile/<user_id>/<note_id>`（含 `xiaohongshu.cn` 变体），并保留访问所需的 `xsec_token` / `xsec_source` 参数。
- **官方域名白名单与重定向拦截**：短链跳转与媒体下载严格校验官方域名白名单，**仅直连小红书官方域名及官方 CDN**（`xiaohongshu.com` / `xiaohongshu.cn` / `xhslink.com` / `xhscdn.com` / `xhscdn.net`），绝不经过任何第三方解析中转服务；若命中非官方域名将直接拒绝且不会回退 `yt-dlp`。
- **`window.__INITIAL_STATE__` 笔记解析与内容类型**：
  - **视频笔记（`video`）**：优先提取官方无水印视频直链（含 `originVideoKey` 与官方高清无水印流）。
  - **图文笔记（`image`）**：从官方 CDN 按序下载高清无水印图片。
  - **实况图 / 混排笔记（`live_photo` / `mixed`）**：尽量下载实况图短视频，若页面状态未暴露短视频直链或短视频拉取失败，则回退保存静态图，并在输出中给出清晰的类型标注（`type`）与提示信息（`warnings`）。
- **登录态支持**：若部分笔记需要登录态或触发风控，可传 `--cookies-from-browser <browser>`（或运行时通过 `XHS_COOKIE` 环境变量传入），原生解析受限时自动回退 `yt-dlp` 兜底。

```bash
# 探测小红书整段分享口令（仅解析元数据与类型，不下载）
python scripts/video_dl.py --probe "笔记标题示例 http://xhslink.com/o/DemoShort01 复制本条信息，打开【小红书】App查看！"

# 下载小红书视频/图文/实况图并归档至 Google Drive（校验 File ID 后删本地源）
python scripts/video_dl.py --archive "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345?xsec_token=DEMO_XSEC_TOKEN"

# 需要登录态时携带浏览器 Cookie 探测或归档（支持 edge / chrome / firefox 等）
python scripts/video_dl.py --cookies-from-browser edge --archive "https://www.xiaohongshu.com/discovery/item/65a1b2c3000000001e012346"
```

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

# B站高画质 / YouTube 防 403 / 小红书需登录笔记（带浏览器登录态）+ 自动归档删源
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
- 所有网络请求仅直连目标平台及小红书官方域名与官方 CDN，**绝不经过任何第三方解析中转服务**。
- 严禁将 Cookie、Token、API Key、个人 Folder ID、个人本地路径或代理地址硬编码进仓库或日志。
- 代理参数（`--proxy`）、浏览器登录态（`--cookies-from-browser`）与 Google Drive 目标目录（`--gdrive-parent` / `GDRIVE_FOLDER_ID`）均通过运行时传入。

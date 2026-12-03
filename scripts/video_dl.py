#!/usr/bin/env python3
"""Universal Video Downloader CLI.

Cross-platform, zero-third-party-dependency Python wrapper around yt-dlp and
official share-page parsers (Douyin SSR), with ffprobe verification.
All network requests go strictly to the target platform's official endpoints.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

IOS_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def default_output_dir() -> Path:
    """Return the default download directory under the user's home folder."""
    return Path.home() / "Downloads" / "video-downloads"


def find_ytdlp() -> list[str] | None:
    """Locate yt-dlp executable or fallback to `python -m yt_dlp`."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        res = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0:
            return [sys.executable, "-m", "yt_dlp"]
    except Exception:
        pass
    return None


def get_tool_version(cmd: list[str]) -> str | None:
    """Return the first line of version output for a CLI tool, or None."""
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            out = (res.stdout or res.stderr).strip()
            return out.splitlines()[0] if out else "installed"
    except Exception:
        pass
    return None


def run_doctor(as_json: bool = False) -> int:
    """Check local dependencies and print diagnostics."""
    ytdlp_cmd = find_ytdlp()
    ytdlp_ver = get_tool_version([*ytdlp_cmd, "--version"]) if ytdlp_cmd else None
    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    deno_path = shutil.which("deno")
    node_path = shutil.which("node")

    report = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "yt_dlp": {"installed": bool(ytdlp_ver), "version": ytdlp_ver, "cmd": ytdlp_cmd},
        "ffmpeg": {"installed": bool(ffmpeg_path), "path": ffmpeg_path},
        "ffprobe": {"installed": bool(ffprobe_path), "path": ffprobe_path},
        "js_runtime": {
            "deno": bool(deno_path),
            "node": bool(node_path),
        },
        "wechat_sph_cookie_set": bool(os.environ.get("SPH_COOKIE", "").strip()),
        "default_output_dir": str(default_output_dir()),
    }

    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("=== Universal Video Downloader Doctor ===")
        print(f"Python   : {report['python']} ({report['platform']})")
        print(f"yt-dlp   : {'OK - ' + ytdlp_ver if ytdlp_ver else 'MISSING (pip install -U yt-dlp)'}")
        print(f"ffmpeg   : {'OK - ' + str(ffmpeg_path) if ffmpeg_path else 'MISSING (optional for merge/mp3)'}")
        print(f"ffprobe  : {'OK - ' + str(ffprobe_path) if ffprobe_path else 'MISSING (optional for verify)'}")
        print(f"JS (YouTube): deno={bool(deno_path)}, node={bool(node_path)}")
        print(f"SPH_COOKIE  : {'SET' if report['wechat_sph_cookie_set'] else 'NOT SET (only needed for WeChat Channels)'}")
        print(f"Output Dir  : {report['default_output_dir']}")

    return 0 if ytdlp_ver else 1


def detect_platform(url: str) -> str:
    """Identify the video platform from a URL."""
    u = url.lower()
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "bilibili.com" in u or "b23.tv" in u:
        return "bilibili"
    if "douyin.com" in u or "iesdouyin.com" in u:
        return "douyin"
    if "tiktok.com" in u:
        return "tiktok"
    if "instagram.com" in u:
        return "instagram"
    if "twitter.com" in u or "x.com" in u:
        return "twitter"
    if "xiaohongshu.com" in u or "xhslink.com" in u:
        return "xiaohongshu"
    if "kuaishou.com" in u:
        return "kuaishou"
    if "weixin.qq.com/sph" in u or "channels.weixin.qq.com" in u:
        return "wechat_channels"
    return "generic"


def build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    """Build a urllib opener with optional HTTP/SOCKS proxy support."""
    handlers: list[urllib.request.BaseHandler] = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def sanitize_filename(name: str, fallback: str = "video") -> str:
    """Sanitize a string into a safe cross-platform filename stem."""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" .")
    return (cleaned[:120] or fallback)


def ffprobe_verify(filepath: Path) -> dict[str, Any]:
    """Verify a downloaded media file using ffprobe if available."""
    info: dict[str, Any] = {
        "exists": filepath.exists(),
        "size_bytes": filepath.stat().st_size if filepath.exists() else 0,
    }
    ffprobe_exe = shutil.which("ffprobe")
    if not ffprobe_exe or not filepath.exists():
        return info

    cmd = [
        ffprobe_exe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(filepath),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            fmt = data.get("format", {})
            info["duration"] = float(fmt["duration"]) if fmt.get("duration") else None
            for s in data.get("streams", []):
                if s.get("codec_type") == "video" and "vcodec" not in info:
                    info["vcodec"] = s.get("codec_name")
                    info["width"] = s.get("width")
                    info["height"] = s.get("height")
                elif s.get("codec_type") == "audio" and "acodec" not in info:
                    info["acodec"] = s.get("codec_name")
    except Exception:
        pass
    return info


def extract_douyin_aweme_id(url: str, proxy: str | None = None) -> str | None:
    """Resolve short links or extract aweme_id directly from a Douyin URL."""
    patterns = [
        r"/(?:video|share/video|note)/(\d+)",
        r"[?&]modal_id=(\d+)",
    ]
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return m.group(1)

    if "v.douyin.com" in url or "iesdouyin.com" in url:
        opener = build_opener(proxy)
        req = urllib.request.Request(url, headers={"User-Agent": IOS_UA})
        try:
            with opener.open(req, timeout=15) as resp:
                final_url = resp.geturl()
                for pat in patterns:
                    m = re.search(pat, final_url)
                    if m:
                        return m.group(1)
        except Exception:
            pass
    return None


def download_douyin_ssr(
    url: str,
    output_dir: Path,
    proxy: str | None = None,
    probe_only: bool = False,
) -> dict[str, Any]:
    """Download watermark-free Douyin video directly via official iesdouyin SSR page."""
    aweme_id = extract_douyin_aweme_id(url, proxy=proxy)
    if not aweme_id:
        raise RuntimeError(f"无法从抖音链接提取 aweme_id: {url}")

    share_url = f"https://www.iesdouyin.com/share/video/{aweme_id}/"
    opener = build_opener(proxy)
    req = urllib.request.Request(share_url, headers={"User-Agent": IOS_UA})
    with opener.open(req, timeout=20) as resp:
        page_html = resp.read().decode("utf-8", errors="replace")

    title_match = re.search(r"<title[^>]*>([^<]+)</title>", page_html)
    title = (
        sanitize_filename(html.unescape(title_match.group(1)), f"douyin_{aweme_id}")
        if title_match
        else f"douyin_{aweme_id}"
    )

    play_match = re.search(r'"play_addr"\s*:\s*\{([^}]+)\}', page_html)
    if not play_match:
        raise RuntimeError("未能从抖音分享页解析到 play_addr，可能页面结构更新或为图文作品。")

    raw_urls = re.findall(r'https?[^"]+', play_match.group(1))
    clean_urls = [u.replace("\\u002F", "/").replace("\\/", "/") for u in raw_urls]
    preferred = next((u for u in clean_urls if "playwm" not in u and "watermark" not in u), None)
    if not preferred and clean_urls:
        preferred = clean_urls[0].replace("playwm", "play")
    if not preferred:
        raise RuntimeError("未找到可用的抖音视频播放地址。")

    # Upgrade to watermark-free play endpoint if still playwm
    preferred = preferred.replace("playwm", "play")

    if probe_only:
        return {
            "platform": "douyin",
            "id": aweme_id,
            "title": title,
            "formats": [{"format_id": "ssr-no-watermark", "ext": "mp4", "note": "Official SSR play"}],
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{title}_{aweme_id}.mp4"
    dl_req = urllib.request.Request(preferred, headers={"User-Agent": IOS_UA, "Referer": share_url})
    with opener.open(dl_req, timeout=120) as resp, out_path.open("wb") as f:
        shutil.copyfileobj(resp, f)

    return {
        "status": "ok",
        "platform": "douyin",
        "title": title,
        "filepath": str(out_path),
        "verify": ffprobe_verify(out_path),
    }


def probe_ytdlp(ytdlp_cmd: list[str], args: argparse.Namespace) -> dict[str, Any]:
    """Probe metadata and available formats using yt-dlp -J."""
    cmd = [*ytdlp_cmd, "-J", "--no-warnings"]
    if not args.playlist:
        cmd.append("--no-playlist")
    if args.cookies_from_browser:
        cmd.extend(["--cookies-from-browser", args.cookies_from_browser])
    if args.proxy:
        cmd.extend(["--proxy", args.proxy])
    cmd.append(args.url)

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "yt-dlp probe 失败")

    info = json.loads(res.stdout)
    formats = []
    for fmt in info.get("formats", []):
        if fmt.get("vcodec") == "none" and fmt.get("acodec") == "none":
            continue
        formats.append(
            {
                "format_id": fmt.get("format_id"),
                "ext": fmt.get("ext"),
                "resolution": fmt.get("resolution")
                or (f"{fmt.get('width')}x{fmt.get('height')}" if fmt.get("height") else "audio"),
                "fps": fmt.get("fps"),
                "vcodec": fmt.get("vcodec"),
                "acodec": fmt.get("acodec"),
                "filesize": fmt.get("filesize") or fmt.get("filesize_approx"),
            }
        )
    return {
        "platform": detect_platform(args.url),
        "id": info.get("id"),
        "title": info.get("title"),
        "uploader": info.get("uploader"),
        "duration": info.get("duration"),
        "formats": formats[-20:],  # Keep the most relevant/highest formats
    }


def download_ytdlp(ytdlp_cmd: list[str], args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    """Execute download via yt-dlp and verify output file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out_template = "%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s" if args.playlist else "%(title)s.%(ext)s"

    cmd = [
        *ytdlp_cmd,
        "-P",
        str(output_dir),
        "-o",
        out_template,
        "--print",
        "after_move:filepath",
        "--no-warnings",
    ]

    if not args.playlist:
        cmd.append("--no-playlist")
    elif args.items:
        cmd.extend(["-I", args.items])

    if args.cookies_from_browser:
        cmd.extend(["--cookies-from-browser", args.cookies_from_browser])
    if args.proxy:
        cmd.extend(["--proxy", args.proxy])

    if args.audio:
        cmd.extend(["-x", "--audio-format", args.audio])
    elif args.format_id:
        cmd.extend(["-f", args.format_id])
    elif args.preset == "compat":
        cmd.extend(["-f", "bv*[vcodec^=avc1][height<=1080]+ba/b[ext=mp4][height<=1080]/best", "--merge-output-format", "mp4"])
    elif args.preset == "speed":
        cmd.extend(["-f", "bv*[height<=480]+ba/b[height<=480]/best", "--merge-output-format", "mp4"])
    elif args.quality:
        cmd.extend(["-f", f"bv*[height<={args.quality}]+ba/b[height<={args.quality}]/best", "--merge-output-format", "mp4"])
    else:
        cmd.extend(["-f", "bv*+ba/b", "--merge-output-format", "mp4"])

    if args.subs:
        cmd.extend(["--write-subs", "--sub-langs", "all"])

    cmd.append(args.url)

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip() or f"yt-dlp exit code {res.returncode}"
        raise RuntimeError(err)

    printed_lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    files = [Path(p) for p in printed_lines if Path(p).exists()]
    primary = files[-1] if files else None

    return {
        "status": "ok",
        "platform": detect_platform(args.url),
        "files": [str(f) for f in files],
        "filepath": str(primary) if primary else None,
        "verify": ffprobe_verify(primary) if primary else None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Universal Video Downloader CLI")
    parser.add_argument("url", nargs="?", help="Video or playlist URL")
    parser.add_argument("--doctor", action="store_true", help="Check local tool dependencies")
    parser.add_argument("--probe", action="store_true", help="Probe metadata and formats without downloading")
    parser.add_argument("-o", "--output-dir", type=Path, default=default_output_dir(), help="Output directory")
    parser.add_argument("--preset", choices=["quality", "compat", "speed"], default="quality", help="Quality preset")
    parser.add_argument("-q", "--quality", type=int, help="Max video height (e.g. 720, 1080)")
    parser.add_argument("-f", "--format-id", help="Explicit yt-dlp format ID or expression")
    parser.add_argument("--audio", choices=["mp3", "m4a", "wav", "flac"], help="Extract audio only")
    parser.add_argument("--subs", action="store_true", help="Download subtitles")
    parser.add_argument("--playlist", action="store_true", help="Allow playlist / multi-part download")
    parser.add_argument("--items", help="Playlist item range, e.g. 1:5")
    parser.add_argument("--cookies-from-browser", help="Browser name for cookies (chrome, edge, firefox, etc.)")
    parser.add_argument("--proxy", help="Proxy URL (e.g. http://127.0.0.1:7890)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.doctor:
        return run_doctor(as_json=args.json)

    if not args.url:
        print("Error: 请提供视频 URL 或使用 --doctor 检查环境。", file=sys.stderr)
        return 2

    platform = detect_platform(args.url)
    if platform == "wechat_channels":
        cookie = os.environ.get("SPH_COOKIE", "").strip()
        if not cookie:
            msg = (
                "微信视频号链接需要本地 SPH_COOKIE 环境变量（本技能不上传链接至第三方 Worker）。\n"
                "请设置 SPH_COOKIE 后重试，或使用本地开源抓包工具 putyy/res-downloader。"
            )
            if args.json:
                print(json.dumps({"status": "needs_cookie", "platform": platform, "message": msg}, ensure_ascii=False))
            else:
                print(msg, file=sys.stderr)
            return 3

    try:
        if platform == "douyin":
            try:
                result = download_douyin_ssr(
                    args.url,
                    args.output_dir,
                    proxy=args.proxy,
                    probe_only=args.probe,
                )
            except Exception:
                # Fallback to yt-dlp if SSR fails (e.g. when cookies are provided)
                ytdlp_cmd = find_ytdlp()
                if not ytdlp_cmd:
                    raise
                result = probe_ytdlp(ytdlp_cmd, args) if args.probe else download_ytdlp(ytdlp_cmd, args, args.output_dir)
        else:
            ytdlp_cmd = find_ytdlp()
            if not ytdlp_cmd:
                raise RuntimeError("未检测到 yt-dlp，请先运行: pip install -U yt-dlp")
            result = probe_ytdlp(ytdlp_cmd, args) if args.probe else download_ytdlp(ytdlp_cmd, args, args.output_dir)

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            if args.probe:
                print(f"Title   : {result.get('title')}")
                print(f"Platform: {result.get('platform')}")
                for fmt in result.get("formats", []):
                    print(f"  - {fmt.get('format_id'):>12} | {fmt.get('ext'):>4} | {fmt.get('resolution')} | {fmt.get('vcodec')}/{fmt.get('acodec')}")
            else:
                print(f"✅ 下载完成: {result.get('filepath')}")
                if result.get("verify"):
                    v = result["verify"]
                    print(f"   校验: size={v.get('size_bytes')} bytes, vcodec={v.get('vcodec')}, acodec={v.get('acodec')}, {v.get('width')}x{v.get('height')}")
        return 0
    except Exception as exc:
        if args.json:
            print(json.dumps({"status": "error", "platform": platform, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"❌ 错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

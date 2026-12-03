#!/usr/bin/env python3
"""Watch a download folder (e.g. res-downloader output) and archive new media to Google Drive.

Waits until each new media file stops growing, uploads it via `gdrive` CLI,
verifies the returned Google Drive File ID, and deletes the local source file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from video_dl import find_gdrive, upload_to_gdrive  # noqa: E402

MEDIA_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".flv", ".mp3", ".m4a"}
IGNORE_SUFFIXES = (".part", ".tmp", ".crdownload", ".aria2", ".downloading")


def default_watch_dir() -> Path:
    """Return the default folder to watch (res-downloader default or Downloads)."""
    candidates = [
        Path.home() / "Downloads" / "res-downloader",
        Path.home() / "Downloads",
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


def is_file_stable(path: Path, wait_sec: float = 2.0) -> bool:
    """Ensure a file is non-empty and its size has stopped changing."""
    try:
        s1 = path.stat().st_size
        if s1 <= 0:
            return False
        time.sleep(wait_sec)
        if not path.exists():
            return False
        s2 = path.stat().st_size
        return s1 == s2
    except OSError:
        return False


def scan_once(
    watch_dir: Path,
    parent_id: str | None,
    delete_source: bool,
    as_json: bool,
) -> list[dict]:
    """Scan watch_dir once and archive completed media files."""
    if not watch_dir.exists():
        return []

    archived: list[dict] = []
    for item in sorted(watch_dir.iterdir()):
        if not item.is_file():
            continue
        lower = item.name.lower()
        if lower.endswith(IGNORE_SUFFIXES):
            continue
        if item.suffix.lower() not in MEDIA_EXTS:
            continue
        if not is_file_stable(item):
            continue

        try:
            res = upload_to_gdrive([item], parent_id=parent_id, delete_source=delete_source)
            archived.extend(res)
            if not as_json:
                for r in res:
                    print(
                        f"✅ 已归档: {r['filename']} -> Drive ID: {r['gdrive_file_id']} "
                        f"(本地已删: {r['source_deleted']})"
                    )
        except Exception as exc:
            err_item = {"filename": item.name, "error": str(exc)}
            archived.append(err_item)
            if not as_json:
                print(f"❌ 归档失败 ({item.name}): {exc}", file=sys.stderr)

    return archived


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Watch folder -> Google Drive -> Delete source")
    parser.add_argument("-d", "--watch-dir", type=Path, default=default_watch_dir(), help="Folder to watch")
    parser.add_argument("--gdrive-parent", help="Target Google Drive folder ID (or GDRIVE_FOLDER_ID env)")
    parser.add_argument("--keep-source", action="store_true", help="Do not delete local file after upload")
    parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds (default: 5)")
    parser.add_argument("--once", action="store_true", help="Run a single scan and exit")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not find_gdrive():
        print("Error: 未找到 gdrive CLI，无法上传至 Google Drive。", file=sys.stderr)
        return 1

    parent_id = args.gdrive_parent or os.environ.get("GDRIVE_FOLDER_ID", "").strip() or None
    delete_source = not args.keep_source
    args.watch_dir.mkdir(parents=True, exist_ok=True)

    if args.once:
        res = scan_once(args.watch_dir, parent_id, delete_source, args.json)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if not args.json:
        print(f"👀 正在监控目录: {args.watch_dir}")
        print(f"☁️  上传目标: {'Folder ' + parent_id if parent_id else 'Google Drive 根目录'} | 传完删源: {delete_source}")
        print("   按 Ctrl+C 停止监控。")

    try:
        while True:
            res = scan_once(args.watch_dir, parent_id, delete_source, args.json)
            if args.json and res:
                print(json.dumps(res, ensure_ascii=False), flush=True)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        if not args.json:
            print("\n已停止监控。")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

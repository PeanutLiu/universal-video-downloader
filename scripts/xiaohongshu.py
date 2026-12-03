#!/usr/bin/env python3
"""Native Xiaohongshu (小红书) parser and downloader.

Zero-third-party-dependency module using Python standard library only.
Strictly enforces official Xiaohongshu page and CDN domain whitelists
(no third-party relay/worker/watermark-removal APIs).
"""

from __future__ import annotations

import html
import http.cookiejar
import json
import mimetypes
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)

# 官方网页与短链域名白名单（仅允许精确匹配或子域匹配）
OFFICIAL_PAGE_DOMAIN_SUFFIXES: tuple[str, ...] = (
    "xiaohongshu.com",
    "xiaohongshu.cn",
    "xhslink.com",
)

# 官方媒体 CDN 域名白名单（仅允许精确匹配或子域匹配）
OFFICIAL_MEDIA_DOMAIN_SUFFIXES: tuple[str, ...] = (
    "xhscdn.com",
    "xhscdn.net",
    "xiaohongshu.com",
    "xiaohongshu.cn",
)

# 保留对官方页面访问至关重要的查询参数
PRESERVED_QUERY_KEYS: tuple[str, ...] = (
    "xsec_token",
    "xsec_source",
)

# 允许的图片扩展名映射
CONTENT_TYPE_EXT_MAP: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "image/heic": ".heic",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
}


class OfficialDomainError(ValueError):
    """Raised when a URL or redirect points outside official Xiaohongshu domains."""


def _hostname_matches_suffixes(hostname: str | None, suffixes: tuple[str, ...]) -> bool:
    """判断主机名是否精确匹配或属于白名单官方域名的子域。"""
    if not hostname:
        return False
    host = hostname.strip().lower().rstrip(".")
    if not host:
        return False
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in suffixes)


def is_official_xhs_page_url(url: str) -> bool:
    """校验 URL 是否为合法的 http(s) 小红书官方网页/短链域名。"""
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    return _hostname_matches_suffixes(parsed.hostname, OFFICIAL_PAGE_DOMAIN_SUFFIXES)


def is_official_xhs_media_url(url: str) -> bool:
    """校验 URL 是否为合法的 http(s) 小红书官方 CDN / 媒体域名。"""
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    return _hostname_matches_suffixes(parsed.hostname, OFFICIAL_MEDIA_DOMAIN_SUFFIXES)


def _clean_extracted_url(raw_url: str) -> str:
    """清理分享文案中紧贴 URL 尾部的标点或 @ 标记，保留 xsec_token 等查询参数。"""
    cleaned = html.unescape(raw_url.strip())
    # 移除尾部紧贴的孤立 @（如 "...12345@小红书App" 被中文截断后残留的 "@"）
    cleaned = cleaned.rstrip(".,;:!?)]}'\"@")
    return cleaned


def extract_xhs_url(text: str) -> str | None:
    """从整段小红书分享口令、App 复制文案或纯 URL 中提取官方链接。

    支持：
    - http(s)://xhslink.com/o/... 等短链
    - https://www.xiaohongshu.com/explore/<id>?xsec_token=...
    - https://www.xiaohongshu.com/discovery/item/<id>
    - https://www.xiaohongshu.com/user/profile/<userId>/<noteId>
    - www.xiaohongshu.cn 变体
    """
    if not text or not text.strip():
        return None

    # 匹配 ASCII URL 合法字符，遇到空白、中文、全角标点、emoji 或引号自动停止
    candidates = re.findall(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+", text)
    official_candidates: list[str] = []
    for raw in candidates:
        cleaned = _clean_extracted_url(raw)
        if is_official_xhs_page_url(cleaned):
            official_candidates.append(cleaned)

    if not official_candidates:
        return None

    # 优先选择直接含笔记路径或 xhslink 短链的官方 URL
    for cand in official_candidates:
        lower = cand.lower()
        if (
            "xhslink.com/" in lower
            or "/explore/" in lower
            or "/discovery/item/" in lower
            or "/user/profile/" in lower
        ):
            return cand
    return official_candidates[0]


def extract_xhs_note_id(url: str) -> str | None:
    """从规范的小红书官方 URL 中提取 note_id。"""
    if not is_official_xhs_page_url(url):
        return None

    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or ""

    patterns = (
        r"^/explore/([A-Za-z0-9]{8,64})(?:/|$)",
        r"^/discovery/item/([A-Za-z0-9]{8,64})(?:/|$)",
        r"^/user/profile/[^/]+/([A-Za-z0-9]{8,64})(?:/|$)",
    )
    for pat in patterns:
        match = re.match(pat, path)
        if match:
            return match.group(1)

    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
    for key in ("noteId", "note_id", "id"):
        vals = query.get(key)
        if vals and re.fullmatch(r"[A-Za-z0-9]{8,64}", vals[0]):
            return vals[0]

    return None


def normalize_xhs_url(url: str, note_id: str | None = None) -> str:
    """规范化为官方 explore 链接，同时保留 xsec_token / xsec_source 等查询参数。"""
    if not is_official_xhs_page_url(url):
        raise OfficialDomainError(f"拒绝非小红书官方链接: {url}")

    resolved_id = note_id or extract_xhs_note_id(url)
    if not resolved_id:
        return url.strip()

    parsed = urllib.parse.urlsplit(url)
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
    kept_pairs = [(k, v) for k, v in query_pairs if k in PRESERVED_QUERY_KEYS and v]

    canonical = f"https://www.xiaohongshu.com/explore/{resolved_id}"
    if kept_pairs:
        canonical = f"{canonical}?{urllib.parse.urlencode(kept_pairs)}"
    return canonical


class _OfficialOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """在每一次 HTTP 重定向前校验目标域名是否属于官方白名单。"""

    def __init__(self, validator: Callable[[str], bool], kind: str) -> None:
        super().__init__()
        self._validator = validator
        self._kind = kind

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        if not self._validator(resolved):
            raise OfficialDomainError(f"拒绝{self._kind}重定向到非小红书官方域名: {resolved}")
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _try_load_browser_cookiejar(browser_spec: str | None) -> http.cookiejar.CookieJar | None:
    """尝试复用本机已安装的 yt-dlp Cookie 提取器读取浏览器 Cookie（无硬依赖）。

    失败时返回 None，不影响无 Cookie 原生解析或后续 yt-dlp 兜底。
    """
    if not browser_spec or not browser_spec.strip():
        return None
    try:
        from yt_dlp.cookies import extract_cookies_from_browser  # type: ignore[import-not-found]
    except Exception:
        return None

    spec = browser_spec.strip()
    browser_name = spec
    profile: str | None = None
    keyring: str | None = None
    container: str | None = None

    if "::" in browser_name:
        browser_name, container = browser_name.split("::", 1)
    if ":" in browser_name:
        browser_name, profile = browser_name.split(":", 1)
    if "+" in browser_name:
        browser_name, keyring = browser_name.split("+", 1)

    try:
        return extract_cookies_from_browser(
            browser_name,
            profile=profile,
            keyring=keyring,
            container=container,
        )
    except Exception:
        return None


def _build_xhs_opener(
    proxy: str | None = None,
    validator: Callable[[str], bool] = is_official_xhs_page_url,
    kind: str = "页面",
    cookiejar: http.cookiejar.CookieJar | None = None,
) -> urllib.request.OpenerDirector:
    """构建带官方域名重定向拦截与可选代理/Cookie 的 urllib opener。"""
    handlers: list[urllib.request.BaseHandler] = [_OfficialOnlyRedirectHandler(validator, kind)]
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    if cookiejar is not None:
        handlers.append(urllib.request.HTTPCookieProcessor(cookiejar))
    return urllib.request.build_opener(*handlers)


def _build_headers(
    referer: str = "https://www.xiaohongshu.com/",
    mobile: bool = False,
    cookie_header: str | None = None,
) -> dict[str, str]:
    """构造访问小红书官方接口/CDN 的基础请求头。"""
    headers = {
        "User-Agent": MOBILE_UA if mobile else DESKTOP_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": referer,
    }
    env_cookie = (cookie_header if cookie_header is not None else os.environ.get("XHS_COOKIE", "")).strip()
    if env_cookie:
        headers["Cookie"] = env_cookie
    return headers


def resolve_xhs_short_url(
    url: str,
    proxy: str | None = None,
    cookies_from_browser: str | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    timeout: int = 20,
) -> str:
    """跟随 xhslink.com 等官方短链重定向，返回最终官方 URL。"""
    if not is_official_xhs_page_url(url):
        raise OfficialDomainError(f"拒绝非小红书官方链接: {url}")

    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    if extract_xhs_note_id(url) and not _hostname_matches_suffixes(host, ("xhslink.com",)):
        return url

    if opener is None:
        jar = _try_load_browser_cookiejar(cookies_from_browser)
        opener = _build_xhs_opener(proxy=proxy, validator=is_official_xhs_page_url, kind="短链", cookiejar=jar)

    req = urllib.request.Request(url, headers=_build_headers(mobile=True))
    with opener.open(req, timeout=timeout) as resp:
        final_url = resp.geturl()

    if not is_official_xhs_page_url(final_url):
        raise OfficialDomainError(f"短链跳转到了非小红书官方域名: {final_url}")
    return final_url


def _replace_js_undefined_with_null(js_text: str) -> str:
    """将 JS 对象字面量中位于字符串外部的裸 `undefined` 替换为合法 JSON `null`。"""
    out: list[str] = []
    i = 0
    n = len(js_text)
    in_str: str | None = None
    escaped = False

    while i < n:
        ch = js_text[i]
        if in_str is not None:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            i += 1
            continue

        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue

        if js_text.startswith("undefined", i):
            prev_ch = js_text[i - 1] if i > 0 else ""
            next_ch = js_text[i + 9] if i + 9 < n else ""
            is_ident_before = prev_ch.isalnum() or prev_ch in ("_", "$")
            is_ident_after = next_ch.isalnum() or next_ch in ("_", "$")
            if not is_ident_before and not is_ident_after:
                out.append("null")
                i += 9
                continue

        out.append(ch)
        i += 1

    return "".join(out)


def _extract_balanced_json_object(text: str, start_idx: int) -> str | None:
    """从指定 `{` 位置开始使用括号平衡扫描提取完整 JSON 对象文本。"""
    n = len(text)
    if start_idx >= n or text[start_idx] != "{":
        return None

    depth = 0
    in_str: str | None = None
    escaped = False

    for idx in range(start_idx, n):
        ch = text[idx]
        if in_str is not None:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue

        if ch in ('"', "'"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_idx : idx + 1]
    return None


def extract_initial_state(page_html: str) -> dict[str, Any]:
    """从官方小红书 HTML 页面提取并解析 `window.__INITIAL_STATE__` JSON。"""
    marker = re.search(r"window\.__INITIAL_STATE__\s*=\s*", page_html)
    if not marker:
        raise RuntimeError("未能从页面找到 window.__INITIAL_STATE__，可能需要登录态或页面结构已变化。")

    brace_idx = page_html.find("{", marker.end())
    if brace_idx == -1:
        raise RuntimeError("window.__INITIAL_STATE__ 缺少有效的 JSON 对象起始符。")

    raw_obj = _extract_balanced_json_object(page_html, brace_idx)
    if not raw_obj:
        raise RuntimeError("window.__INITIAL_STATE__ JSON 对象未正确闭合。")

    sanitized = _replace_js_undefined_with_null(raw_obj)
    try:
        data = json.loads(sanitized)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"解析 window.__INITIAL_STATE__ JSON 失败: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError("window.__INITIAL_STATE__ 根节点不是 JSON 对象。")
    return data


def _normalize_media_url(raw_url: str) -> str:
    """清洗媒体直链中的转义字符与 HTML 实体，并补全协议。"""
    url = html.unescape(raw_url.strip())
    url = url.replace("\\u002F", "/").replace("\\u002f", "/").replace("\\/", "/")
    if url.startswith("//"):
        url = f"https:{url}"
    return url


def _is_watermarked_url(url: str, extra_hint: str = "") -> bool:
    """启发式判断媒体 URL 或场景标识是否带水印。"""
    combined = f"{url} {extra_hint}".lower()
    watermark_markers = ("watermark", "playwm", "/wm/", "_wm_", "crd_wm", "wm_webp", "wm=1")
    return any(marker in combined for marker in watermark_markers)


def _locate_note_dict(state: dict[str, Any], note_id: str | None = None) -> dict[str, Any] | None:
    """从不同版本的小红书 __INITIAL_STATE__ 结构中稳健定位笔记对象。"""
    # 1. 标准桌面端 explore 页：state.note.noteDetailMap[note_id].note
    note_section = state.get("note")
    if isinstance(note_section, dict):
        detail_map = note_section.get("noteDetailMap")
        if isinstance(detail_map, dict) and detail_map:
            if note_id and isinstance(detail_map.get(note_id), dict):
                entry = detail_map[note_id]
                if isinstance(entry.get("note"), dict) and entry["note"]:
                    return entry["note"]
            for key, entry in detail_map.items():
                if not isinstance(entry, dict):
                    continue
                inner = entry.get("note")
                if isinstance(inner, dict) and inner:
                    if not note_id or key == note_id or inner.get("noteId") == note_id or inner.get("id") == note_id:
                        return inner
            # 若仍未精确匹配，取第一个非空 note
            for entry in detail_map.values():
                if isinstance(entry, dict) and isinstance(entry.get("note"), dict) and entry["note"]:
                    return entry["note"]

        if isinstance(note_section.get("note"), dict) and note_section["note"]:
            return note_section["note"]
        if any(k in note_section for k in ("video", "imageList", "image_list", "title", "desc")):
            return note_section

    # 2. 移动端 discovery/item 页：state.noteData.data.noteData / state.noteData.noteData
    note_data = state.get("noteData")
    if isinstance(note_data, dict):
        for candidate in (
            note_data.get("data", {}).get("noteData") if isinstance(note_data.get("data"), dict) else None,
            note_data.get("noteData"),
            note_data.get("data"),
        ):
            if isinstance(candidate, dict) and any(
                k in candidate for k in ("video", "imageList", "image_list", "title", "desc")
            ):
                return candidate

    # 3. 递归兜底搜索包含媒体字段的字典
    best: dict[str, Any] | None = None

    def _walk(obj: Any) -> None:
        nonlocal best
        if isinstance(obj, dict):
            has_media = any(k in obj for k in ("video", "imageList", "image_list"))
            if has_media:
                obj_id = obj.get("noteId") or obj.get("id")
                if note_id and obj_id == note_id:
                    best = obj
                    return
                if best is None:
                    best = obj
            for val in obj.values():
                _walk(val)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(state)
    return best


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _collect_stream_candidates(
    container: Any,
    rejected_non_official: list[str],
    source_prefix: str = "stream",
) -> list[dict[str, Any]]:
    """递归提取流媒体结构（h264/h265/av1/masterUrl/originVideoKey 等）中的所有官方视频直链。"""
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    def _add_candidate(
        raw_url: str,
        *,
        backup_urls: list[str] | None = None,
        codec: str = "unknown",
        width: int = 0,
        height: int = 0,
        bitrate: int = 0,
        fps: int = 0,
        size: int = 0,
        quality_hint: str = "",
        is_origin: bool = False,
    ) -> None:
        url = _normalize_media_url(raw_url)
        if not url:
            return
        if not is_official_xhs_media_url(url):
            rejected_non_official.append(url)
            return
        if url in seen_urls:
            return
        seen_urls.add(url)

        safe_backups: list[str] = []
        for b in backup_urls or []:
            if not isinstance(b, str) or not b.strip():
                continue
            b_norm = _normalize_media_url(b)
            if is_official_xhs_media_url(b_norm):
                if b_norm != url and b_norm not in safe_backups:
                    safe_backups.append(b_norm)
            else:
                rejected_non_official.append(b_norm)

        watermarked = _is_watermarked_url(url, quality_hint)
        resolution = f"{width}x{height}" if width > 0 and height > 0 else "unknown"
        fmt_id = f"{source_prefix}-{codec}"
        if height > 0:
            fmt_id = f"{fmt_id}-{height}p"
        elif is_origin:
            fmt_id = f"{source_prefix}-origin"

        candidates.append(
            {
                "url": url,
                "backup_urls": safe_backups,
                "format_id": fmt_id,
                "ext": "mp4",
                "vcodec": codec,
                "acodec": "aac",
                "width": width,
                "height": height,
                "resolution": resolution,
                "bitrate": bitrate,
                "fps": fps,
                "filesize": size or None,
                "watermarked": watermarked,
                "is_origin": is_origin,
                "note": "origin no-watermark" if is_origin else (quality_hint or "official stream"),
            }
        )

    def _walk(node: Any, codec_hint: str = "unknown") -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item, codec_hint)
            return
        if not isinstance(node, dict):
            return

        # 1. originVideoKey：官方无水印原片直链
        origin_key = node.get("originVideoKey") or node.get("origin_video_key")
        if isinstance(origin_key, str) and origin_key.strip():
            key_clean = origin_key.strip().lstrip("/")
            if key_clean.startswith(("http://", "https://")):
                _add_candidate(key_clean, codec="origin", is_origin=True, quality_hint="originVideoKey")
            else:
                origin_url = f"https://sns-video-bd.xhscdn.com/{key_clean}"
                backup_origin = f"https://sns-video-al.xhscdn.com/{key_clean}"
                _add_candidate(
                    origin_url,
                    backup_urls=[backup_origin],
                    codec="origin",
                    is_origin=True,
                    quality_hint="originVideoKey",
                )

        # 2. 标准流条目（含 masterUrl / backupUrls / url / playUrl）
        raw_node_url = node.get("url")
        is_video_url_field = False
        if isinstance(raw_node_url, str) and raw_node_url.strip():
            lower_u = raw_node_url.lower()
            is_img_like = any(ext in lower_u for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif")) or any(
                h in lower_u for h in ("sns-webpic", "sns-img", "ci.xiaohongshu.com")
            )
            if not is_img_like and (
                ".mp4" in lower_u
                or "sns-video" in lower_u
                or codec_hint in ("h264", "h265", "hevc", "av1", "h266")
                or any(k in node for k in ("videoCodec", "videoBitrate", "avgBitrate", "streamType"))
            ):
                is_video_url_field = True

        master_url = (
            node.get("masterUrl")
            or node.get("master_url")
            or node.get("playUrl")
            or node.get("play_url")
            or (raw_node_url if is_video_url_field else None)
        )
        if isinstance(master_url, str) and master_url.strip():
            raw_backups = node.get("backupUrls") or node.get("backup_urls") or []
            backup_list = raw_backups if isinstance(raw_backups, list) else []
            codec = str(node.get("videoCodec") or node.get("codec") or codec_hint or "unknown").lower()
            quality_hint = str(node.get("qualityType") or node.get("streamDesc") or node.get("format") or "")
            _add_candidate(
                master_url,
                backup_urls=backup_list,
                codec=codec,
                width=_safe_int(node.get("width")),
                height=_safe_int(node.get("height")),
                bitrate=_safe_int(node.get("videoBitrate") or node.get("avgBitrate") or node.get("bitrate")),
                fps=_safe_int(node.get("fps")),
                size=_safe_int(node.get("size")),
                quality_hint=quality_hint,
            )

        # 3. 递归探索子字段（h264 / h265 / av1 / media / stream / consumer 等）
        for key, val in node.items():
            if key in ("backupUrls", "backup_urls"):
                continue
            next_codec = key.lower() if key.lower() in ("h264", "h265", "hevc", "av1", "h266") else codec_hint
            if isinstance(val, (dict, list)):
                _walk(val, next_codec)

    _walk(container)

    # 排序：无水印绝对优先 -> 分辨率（面积）-> 码率 -> origin 优先于未知分辨率流 -> 编码偏好
    codec_rank = {"origin": 4, "h264": 3, "h265": 2, "hevc": 2, "av1": 1}

    def _sort_key(item: dict[str, Any]) -> tuple[int, int, int, int, int]:
        no_wm = 0 if item["watermarked"] else 1
        pixels = item["width"] * item["height"]
        # originVideoKey 往往缺少 width/height 元数据，若无显式高分辨率流，给它中等像素兜底分，
        # 若存在显式 1080p+ 无水印流，高分辨率流自然排在前。
        effective_pixels = pixels if pixels > 0 else (1280 * 720 if item["is_origin"] else 0)
        return (
            no_wm,
            effective_pixels,
            item["bitrate"],
            1 if item["is_origin"] else 0,
            codec_rank.get(item["vcodec"], 0),
        )

    candidates.sort(key=_sort_key, reverse=True)
    return candidates


def _extract_image_item(
    img_obj: dict[str, Any],
    index: int,
    rejected_non_official: list[str],
) -> dict[str, Any]:
    """解析 imageList 中的单个条目（静态图或实况图 Live Photo）。"""
    img_urls: list[tuple[int, str]] = []

    def _consider_img(raw_url: Any, priority: int, scene: str = "") -> None:
        if not isinstance(raw_url, str) or not raw_url.strip():
            return
        norm = _normalize_media_url(raw_url)
        if not is_official_xhs_media_url(norm):
            rejected_non_official.append(norm)
            return
        wm_penalty = -50 if _is_watermarked_url(norm, scene) else 0
        img_urls.append((priority + wm_penalty, norm))

    # infoList 通常包含不同场景（WB_DFT 无水印高清优先于 WB_PRV 预览和 WM 水印）
    info_list = img_obj.get("infoList") or img_obj.get("info_list") or []
    if isinstance(info_list, list):
        for entry in info_list:
            if not isinstance(entry, dict):
                continue
            scene = str(entry.get("imageScene") or entry.get("scene") or "")
            upper_scene = scene.upper()
            if "DFT" in upper_scene and "WM" not in upper_scene:
                prio = 100
            elif "WM" in upper_scene:
                prio = 20
            elif "PRV" in upper_scene:
                prio = 60
            else:
                prio = 80
            _consider_img(entry.get("url"), prio, scene)

    _consider_img(img_obj.get("urlDefault") or img_obj.get("url_default"), 95, "urlDefault")
    _consider_img(img_obj.get("url"), 85, "url")
    _consider_img(img_obj.get("urlPre") or img_obj.get("url_pre"), 55, "urlPre")

    if not img_urls:
        file_id = img_obj.get("fileId") or img_obj.get("traceId")
        if isinstance(file_id, str) and file_id.strip():
            clean_id = file_id.strip().lstrip("/")
            _consider_img(f"https://ci.xiaohongshu.com/{clean_id}?imageView2/2/w/format/png", 70, "fileId")

    img_urls.sort(key=lambda pair: pair[0], reverse=True)
    ordered_img_urls: list[str] = []
    for _, u in img_urls:
        if u not in ordered_img_urls:
            ordered_img_urls.append(u)

    is_live = bool(img_obj.get("livePhoto") or img_obj.get("live_photo"))
    live_streams: list[dict[str, Any]] = []
    if "stream" in img_obj and img_obj["stream"]:
        live_streams = _collect_stream_candidates(
            img_obj["stream"],
            rejected_non_official,
            source_prefix=f"live-{index}",
        )
        if live_streams:
            is_live = True

    width = _safe_int(img_obj.get("width"))
    height = _safe_int(img_obj.get("height"))
    return {
        "index": index,
        "is_live_photo": is_live,
        "image_urls": ordered_img_urls,
        "live_streams": live_streams,
        "width": width,
        "height": height,
    }


def parse_xhs_note_from_html(page_html: str, source_url: str, note_id: str | None = None) -> dict[str, Any]:
    """从官方小红书 HTML 页面解析完整的笔记元数据、视频流、图片与实况图信息。"""
    state = extract_initial_state(page_html)
    resolved_id = note_id or extract_xhs_note_id(source_url)
    note = _locate_note_dict(state, note_id=resolved_id)
    if not note:
        raise RuntimeError("未能从 __INITIAL_STATE__ 定位笔记数据，可能笔记不存在、已设为私密或需要登录态。")

    final_id = str(note.get("noteId") or note.get("id") or resolved_id or "unknown")
    raw_title = str(note.get("title") or "").strip()
    if not raw_title:
        desc = str(note.get("desc") or "").strip()
        raw_title = desc.splitlines()[0].strip() if desc else ""
    if not raw_title:
        title_match = re.search(r"<title[^>]*>([^<]+)</title>", page_html, re.IGNORECASE)
        if title_match:
            raw_title = html.unescape(title_match.group(1)).strip()
            raw_title = re.sub(r"\s*[-–|]\s*小红书\s*$", "", raw_title)
    title = raw_title or f"xiaohongshu_{final_id}"

    user = note.get("user") if isinstance(note.get("user"), dict) else {}
    uploader = user.get("nickname") or user.get("nickName") or user.get("name")

    rejected_non_official: list[str] = []

    # 1. 解析主视频流
    video_streams: list[dict[str, Any]] = []
    if note.get("video"):
        video_streams = _collect_stream_candidates(note["video"], rejected_non_official, source_prefix="video")

    # 2. 解析图文/实况图列表
    raw_images = note.get("imageList") or note.get("image_list") or note.get("images") or []
    images: list[dict[str, Any]] = []
    if isinstance(raw_images, list):
        for idx, item in enumerate(raw_images, start=1):
            if isinstance(item, dict):
                images.append(_extract_image_item(item, idx, rejected_non_official))

    # 3. 判定笔记类型（video / image / live_photo / mixed）
    raw_note_type = str(note.get("type") or "").lower()
    live_items = [img for img in images if img["is_live_photo"]]
    static_only_items = [img for img in images if not img["is_live_photo"] and img["image_urls"]]

    if video_streams:
        # 视频笔记往往也会在 imageList 里带 1 张封面图，正常归类为 video；
        # 若除封面外还包含多个实况图或明确图文混合，则归为 mixed。
        if live_items or (raw_note_type != "video" and len(static_only_items) > 1):
            note_type = "mixed"
        else:
            note_type = "video"
    elif live_items:
        note_type = "mixed" if static_only_items else "live_photo"
    elif images and any(img["image_urls"] for img in images):
        note_type = "image"
    else:
        if rejected_non_official:
            raise OfficialDomainError(
                f"解析到的媒体地址均不属于小红书官方域名，已拒绝下载（共拦截 {len(rejected_non_official)} 条）。"
            )
        raise RuntimeError(f"未能从笔记 ({final_id}) 解析到任何可用的官方视频或图片直链。")

    # 4. 组装 --probe 格式摘要
    formats: list[dict[str, Any]] = []
    for stream in video_streams:
        formats.append(
            {
                "format_id": stream["format_id"],
                "ext": stream["ext"],
                "resolution": stream["resolution"],
                "fps": stream["fps"] or None,
                "vcodec": stream["vcodec"],
                "acodec": stream["acodec"],
                "filesize": stream["filesize"],
                "watermarked": stream["watermarked"],
                "note": stream["note"],
            }
        )

    if note_type in ("image", "live_photo", "mixed"):
        for img in images:
            res_str = f"{img['width']}x{img['height']}" if img["width"] and img["height"] else "image"
            if img["is_live_photo"]:
                if img["live_streams"]:
                    best_live = img["live_streams"][0]
                    formats.append(
                        {
                            "format_id": f"live-photo-{img['index']:02d}",
                            "ext": "mp4",
                            "resolution": best_live["resolution"],
                            "fps": best_live["fps"] or None,
                            "vcodec": best_live["vcodec"],
                            "acodec": best_live["acodec"],
                            "filesize": best_live["filesize"],
                            "note": "live photo video",
                        }
                    )
                else:
                    formats.append(
                        {
                            "format_id": f"live-photo-{img['index']:02d}-still",
                            "ext": _guess_ext_from_url(img["image_urls"][0]).lstrip(".") if img["image_urls"] else "jpg",
                            "resolution": res_str,
                            "vcodec": "image",
                            "acodec": "none",
                            "note": "live photo (no video stream exposed; fallback to still image)",
                        }
                    )
            elif img["image_urls"]:
                formats.append(
                    {
                        "format_id": f"image-{img['index']:02d}",
                        "ext": _guess_ext_from_url(img["image_urls"][0]).lstrip("."),
                        "resolution": res_str,
                        "vcodec": "image",
                        "acodec": "none",
                        "note": "official image",
                    }
                )

    canonical_url = normalize_xhs_url(source_url, note_id=final_id) if is_official_xhs_page_url(source_url) else source_url
    return {
        "platform": "xiaohongshu",
        "id": final_id,
        "title": title,
        "uploader": uploader,
        "type": note_type,
        "url": canonical_url,
        "video_streams": video_streams,
        "images": images,
        "formats": formats,
        "rejected_non_official_count": len(rejected_non_official),
    }


def _guess_ext_from_url(url: str, default: str = ".jpg") -> str:
    """根据 URL 路径或查询参数猜测文件扩展名。"""
    parsed = urllib.parse.urlsplit(url)
    path_lower = parsed.path.lower()
    for ext in (".mp4", ".mov", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        if path_lower.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    query_lower = parsed.query.lower()
    for fmt, ext in (("format/png", ".png"), ("format/jpg", ".jpg"), ("format/jpeg", ".jpg"), ("format/webp", ".webp")):
        if fmt in query_lower:
            return ext
    return default


def _ext_from_content_type(content_type: str | None, fallback_url: str, default: str = ".jpg") -> str:
    """结合 HTTP Content-Type 与 URL 确定保存扩展名。"""
    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime in CONTENT_TYPE_EXT_MAP:
            return CONTENT_TYPE_EXT_MAP[mime]
        guessed = mimetypes.guess_extension(mime)
        if guessed:
            return ".jpg" if guessed in (".jpe", ".jpeg") else guessed
    return _guess_ext_from_url(fallback_url, default=default)


def _download_official_media(
    candidate_urls: list[str],
    output_stem: Path,
    *,
    default_ext: str,
    opener: urllib.request.OpenerDirector,
    referer: str,
    timeout: int = 120,
) -> Path:
    """从官方 CDN 候选列表依次尝试下载媒体文件，写入完成后返回实际路径。"""
    last_error: Exception | None = None
    for url in candidate_urls:
        if not is_official_xhs_media_url(url):
            raise OfficialDomainError(f"拒绝从非小红书官方 CDN 下载媒体: {url}")

        req = urllib.request.Request(url, headers=_build_headers(referer=referer))
        tmp_path = output_stem.with_suffix(".part")
        try:
            with opener.open(req, timeout=timeout) as resp:
                final_url = resp.geturl()
                if not is_official_xhs_media_url(final_url):
                    raise OfficialDomainError(f"媒体下载重定向到了非小红书官方域名: {final_url}")

                content_type = resp.headers.get("Content-Type") if resp.headers else None
                ext = _ext_from_content_type(content_type, final_url, default=default_ext)
                final_path = output_stem.with_suffix(ext)

                with tmp_path.open("wb") as fh:
                    shutil.copyfileobj(resp, fh)

            if not tmp_path.exists() or tmp_path.stat().st_size == 0:
                raise RuntimeError(f"下载到的文件为空: {url}")

            tmp_path.replace(final_path)
            return final_path
        except OfficialDomainError:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            last_error = exc

    raise RuntimeError(f"所有官方 CDN 候选地址均下载失败: {last_error}")


def fetch_xhs_note_html(
    url: str,
    *,
    proxy: str | None = None,
    cookies_from_browser: str | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    timeout: int = 20,
) -> tuple[str, str]:
    """解析短链并抓取小红书官方笔记页面 HTML，返回 `(final_url, html)`。"""
    if not is_official_xhs_page_url(url):
        raise OfficialDomainError(f"拒绝非小红书官方链接: {url}")

    if opener is None:
        jar = _try_load_browser_cookiejar(cookies_from_browser)
        opener = _build_xhs_opener(proxy=proxy, validator=is_official_xhs_page_url, kind="页面", cookiejar=jar)

    resolved_url = resolve_xhs_short_url(url, opener=opener, timeout=timeout)
    canonical_url = normalize_xhs_url(resolved_url)

    # 优先请求规范化后的 explore 链接（带保留的 xsec_token）；若与原始最终链接不同，失败时回退后者
    attempt_urls = [canonical_url]
    if resolved_url != canonical_url:
        attempt_urls.append(resolved_url)

    last_error: Exception | None = None
    for target in attempt_urls:
        if not is_official_xhs_page_url(target):
            raise OfficialDomainError(f"拒绝访问非小红书官方页面: {target}")
        req = urllib.request.Request(target, headers=_build_headers(referer="https://www.xiaohongshu.com/"))
        try:
            with opener.open(req, timeout=timeout) as resp:
                final_url = resp.geturl()
                if not is_official_xhs_page_url(final_url):
                    raise OfficialDomainError(f"页面重定向到了非小红书官方域名: {final_url}")
                page_html = resp.read().decode("utf-8", errors="replace")
            if "window.__INITIAL_STATE__" in page_html:
                return final_url, page_html
            last_error = RuntimeError("官方页面未返回 window.__INITIAL_STATE__，可能需要登录 Cookie。")
        except OfficialDomainError:
            raise
        except Exception as exc:
            last_error = exc

    raise RuntimeError(f"抓取小红书官方页面失败: {last_error}")


def download_xiaohongshu_native(
    url: str,
    output_dir: Path,
    *,
    sanitize_filename: Callable[[str, str], str],
    ffprobe_verify: Callable[[Path], dict[str, Any]],
    proxy: str | None = None,
    cookies_from_browser: str | None = None,
    probe_only: bool = False,
    page_opener: urllib.request.OpenerDirector | None = None,
    media_opener: urllib.request.OpenerDirector | None = None,
) -> dict[str, Any]:
    """原生解析并下载小红书视频、图文或实况图笔记（仅直连官方域）。"""
    final_url, page_html = fetch_xhs_note_html(
        url,
        proxy=proxy,
        cookies_from_browser=cookies_from_browser,
        opener=page_opener,
    )
    parsed = parse_xhs_note_from_html(page_html, final_url)
    note_id = parsed["id"]
    safe_title = sanitize_filename(parsed["title"], f"xiaohongshu_{note_id}")
    note_type = parsed["type"]

    if probe_only:
        return {
            "platform": "xiaohongshu",
            "id": note_id,
            "title": parsed["title"],
            "uploader": parsed["uploader"],
            "type": note_type,
            "url": parsed["url"],
            "formats": parsed["formats"],
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    if media_opener is None:
        jar = _try_load_browser_cookiejar(cookies_from_browser)
        media_opener = _build_xhs_opener(proxy=proxy, validator=is_official_xhs_media_url, kind="媒体", cookiejar=jar)

    referer = parsed["url"] if is_official_xhs_page_url(parsed["url"]) else "https://www.xiaohongshu.com/"
    downloaded_files: list[Path] = []
    warnings: list[str] = []
    primary_video: Path | None = None

    # 1. 下载主视频（video / mixed）
    if parsed["video_streams"]:
        candidate_urls: list[str] = []
        for stream in parsed["video_streams"]:
            if stream["url"] not in candidate_urls:
                candidate_urls.append(stream["url"])
            for b in stream.get("backup_urls", []):
                if b not in candidate_urls:
                    candidate_urls.append(b)
        video_path = _download_official_media(
            candidate_urls,
            output_dir / f"{safe_title}_{note_id}",
            default_ext=".mp4",
            opener=media_opener,
            referer=referer,
        )
        downloaded_files.append(video_path)
        primary_video = video_path

    # 2. 下载图文与实况图（image / live_photo / mixed）
    if note_type in ("image", "live_photo", "mixed"):
        for img in parsed["images"]:
            idx = img["index"]
            if img["is_live_photo"]:
                if img["live_streams"]:
                    live_urls: list[str] = []
                    for stream in img["live_streams"]:
                        if stream["url"] not in live_urls:
                            live_urls.append(stream["url"])
                        for b in stream.get("backup_urls", []):
                            if b not in live_urls:
                                live_urls.append(b)
                    try:
                        live_path = _download_official_media(
                            live_urls,
                            output_dir / f"{safe_title}_{note_id}_live_{idx:02d}",
                            default_ext=".mp4",
                            opener=media_opener,
                            referer=referer,
                        )
                        downloaded_files.append(live_path)
                        if primary_video is None:
                            primary_video = live_path
                    except OfficialDomainError:
                        raise
                    except Exception as exc:
                        warnings.append(f"实况图 #{idx} 短视频下载失败，已回退保存静态图: {exc}")
                else:
                    warnings.append(f"实况图 #{idx} 未在页面状态中暴露短视频直链，已尽力保存静态图。")

                # 保存对应静态图/封面图
                if img["image_urls"]:
                    try:
                        still_path = _download_official_media(
                            img["image_urls"],
                            output_dir / f"{safe_title}_{note_id}_{idx:02d}",
                            default_ext=".jpg",
                            opener=media_opener,
                            referer=referer,
                        )
                        downloaded_files.append(still_path)
                    except OfficialDomainError:
                        raise
                    except Exception as exc:
                        warnings.append(f"实况图 #{idx} 静态封面下载失败: {exc}")
            elif img["image_urls"]:
                try:
                    img_path = _download_official_media(
                        img["image_urls"],
                        output_dir / f"{safe_title}_{note_id}_{idx:02d}",
                        default_ext=".jpg",
                        opener=media_opener,
                        referer=referer,
                    )
                    downloaded_files.append(img_path)
                except OfficialDomainError:
                    raise
                except Exception as exc:
                    warnings.append(f"第 {idx} 张图片下载失败: {exc}")

    if not downloaded_files:
        detail = "; ".join(warnings) if warnings else "未获取到可保存的媒体资源"
        raise RuntimeError(f"小红书{note_type}笔记 ({note_id}) 下载失败: {detail}")

    primary_path = primary_video or downloaded_files[0]
    verify_info = ffprobe_verify(primary_path) if primary_path.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"} else {
        "exists": primary_path.exists(),
        "size_bytes": primary_path.stat().st_size if primary_path.exists() else 0,
        "file_count": len(downloaded_files),
    }

    result: dict[str, Any] = {
        "status": "ok",
        "platform": "xiaohongshu",
        "id": note_id,
        "title": parsed["title"],
        "uploader": parsed["uploader"],
        "type": note_type,
        "url": parsed["url"],
        "files": [str(p) for p in downloaded_files],
        "filepath": str(primary_path),
        "verify": verify_info,
    }
    if warnings:
        result["warnings"] = warnings
    return result

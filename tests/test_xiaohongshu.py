#!/usr/bin/env python3
"""Offline unit tests for Xiaohongshu native parser and video_dl integration.

Uses Python standard library unittest only; performs zero real network or
Google Drive calls.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import video_dl  # noqa: E402
import xiaohongshu  # noqa: E402


class _FakeHTTPResponse:
    """Minimal urllib response double for offline testing."""

    def __init__(self, body: bytes, final_url: str, content_type: str = "text/html; charset=utf-8") -> None:
        self._buf = io.BytesIO(body)
        self._final_url = final_url
        self.headers = {"Content-Type": content_type}

    def read(self, amt: int = -1) -> bytes:
        return self._buf.read(amt)

    def geturl(self) -> str:
        return self._final_url

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._buf.close()


class _FakeOpener:
    """Offline opener mapping URLs to fake responses."""

    def __init__(self, routes: dict[str, tuple[bytes, str, str]]) -> None:
        self._routes = routes
        self.requested_urls: list[str] = []

    def open(self, req: urllib.request.Request | str, timeout: int = 20) -> _FakeHTTPResponse:
        url = req.full_url if isinstance(req, urllib.request.Request) else req
        self.requested_urls.append(url)
        if url not in self._routes:
            raise RuntimeError(f"Unexpected mock URL: {url}")
        body, final_url, content_type = self._routes[url]
        return _FakeHTTPResponse(body, final_url, content_type)


def _wrap_initial_state_html(js_state_literal: str, page_title: str = "测试笔记 - 小红书") -> str:
    return (
        "<!DOCTYPE html><html><head>"
        f"<title>{page_title}</title></head><body>"
        f"<script>window.__INITIAL_STATE__={js_state_literal};(function(){{}})();</script>"
        "</body></html>"
    )


class TestXiaohongshuExtractionAndDomains(unittest.TestCase):
    def test_share_text_extraction_variants(self) -> None:
        cases = [
            (
                "56 城市夜景记录发布了一篇小红书笔记，快来看吧！ 😆 xxxxxx 😆 http://xhslink.com/o/AbCdEf12345 复制本条信息，打开【小红书】App查看精彩内容！",
                "http://xhslink.com/o/AbCdEf12345",
            ),
            (
                "看看这个攻略 http://xhslink.com/a/DemoShort01@小红书App 超级实用！",
                "http://xhslink.com/a/DemoShort01",
            ),
            (
                "推荐：https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345?xsec_token=AB12_cd-34==&amp;xsec_source=pc_feed，赶紧收藏！@小红书App",
                "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345?xsec_token=AB12_cd-34==&xsec_source=pc_feed",
            ),
            (
                "分享笔记 https://www.xiaohongshu.com/discovery/item/65a1b2c3000000001e012346?xsec_token=tok999。",
                "https://www.xiaohongshu.com/discovery/item/65a1b2c3000000001e012346?xsec_token=tok999",
            ),
            (
                "主页里的视频 https://www.xiaohongshu.com/user/profile/5f0000000000000001000001/65a1b2c3000000001e012347?xsec_token=uTok1&xsec_source=pc_user)",
                "https://www.xiaohongshu.com/user/profile/5f0000000000000001000001/65a1b2c3000000001e012347?xsec_token=uTok1&xsec_source=pc_user",
            ),
            (
                "国内域 https://www.xiaohongshu.cn/explore/65a1b2c3000000001e012348",
                "https://www.xiaohongshu.cn/explore/65a1b2c3000000001e012348",
            ),
        ]
        for raw_text, expected in cases:
            with self.subTest(raw_text=raw_text):
                self.assertEqual(xiaohongshu.extract_xhs_url(raw_text), expected)
                self.assertEqual(video_dl.extract_first_url(raw_text), expected)

    def test_other_platforms_url_extraction_no_regression(self) -> None:
        self.assertEqual(
            video_dl.extract_first_url("复制打开抖音 https://v.douyin.com/iDemo123/ 看看吧"),
            "https://v.douyin.com/iDemo123/",
        )
        self.assertEqual(
            video_dl.extract_first_url("频道 https://www.youtube.com/@ExampleChannel"),
            "https://www.youtube.com/@ExampleChannel",
        )
        self.assertEqual(
            video_dl.extract_first_url("B站 【测试】https://www.bilibili.com/video/BV1xx411c7mD"),
            "https://www.bilibili.com/video/BV1xx411c7mD",
        )

    def test_platform_detection(self) -> None:
        self.assertEqual(video_dl.detect_platform("http://xhslink.com/o/AbCdEf12345"), "xiaohongshu")
        self.assertEqual(video_dl.detect_platform("https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345"), "xiaohongshu")
        self.assertEqual(video_dl.detect_platform("https://www.xiaohongshu.cn/explore/65a1b2c3000000001e012345"), "xiaohongshu")
        self.assertEqual(video_dl.detect_platform("https://v.douyin.com/iDemo123/"), "douyin")
        self.assertEqual(video_dl.detect_platform("https://channels.weixin.qq.com/sph/demo"), "wechat_channels")

    def test_note_id_and_normalization(self) -> None:
        u1 = "https://www.xiaohongshu.com/discovery/item/65a1b2c3000000001e012345?xsec_token=AB12==&xsec_source=app_share&utm_source=demo"
        self.assertEqual(xiaohongshu.extract_xhs_note_id(u1), "65a1b2c3000000001e012345")
        self.assertEqual(
            xiaohongshu.normalize_xhs_url(u1),
            "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345?xsec_token=AB12%3D%3D&xsec_source=app_share",
        )

        u2 = "https://www.xiaohongshu.com/user/profile/5f0000000000000001000001/65a1b2c3000000001e099999?xsec_token=tok9"
        self.assertEqual(xiaohongshu.extract_xhs_note_id(u2), "65a1b2c3000000001e099999")
        self.assertEqual(
            xiaohongshu.normalize_xhs_url(u2),
            "https://www.xiaohongshu.com/explore/65a1b2c3000000001e099999?xsec_token=tok9",
        )

    def test_official_domain_whitelist_blocks_third_party_relays(self) -> None:
        # Allowed official page URLs
        self.assertTrue(xiaohongshu.is_official_xhs_page_url("https://www.xiaohongshu.com/explore/65a1b2c3000000001e012345"))
        self.assertTrue(xiaohongshu.is_official_xhs_page_url("https://www.xiaohongshu.cn/explore/65a1b2c3000000001e012345"))
        self.assertTrue(xiaohongshu.is_official_xhs_page_url("http://xhslink.com/o/Demo123"))

        # Blocked spoofed / third-party page URLs
        for bad in (
            "https://evil-xiaohongshu.com/explore/123",
            "https://xiaohongshu.com.evil.net/explore/123",
            "https://worker.thirdparty-parser.dev/xhs?url=123",
            "https://xhslink.com.proxy.example/o/Demo123",
            "javascript:alert(1)",
            "file:///etc/passwd",
        ):
            with self.subTest(bad_page=bad):
                self.assertFalse(xiaohongshu.is_official_xhs_page_url(bad))

        # Allowed official CDN media URLs
        for good_media in (
            "https://sns-video-bd.xhscdn.com/stream/110/258/demo.mp4",
            "https://sns-img-qc.xhscdn.com/notes_pre_post/demo.jpg",
            "https://ci.xiaohongshu.com/demo123?imageView2/2/w/format/png",
        ):
            with self.subTest(good_media=good_media):
                self.assertTrue(xiaohongshu.is_official_xhs_media_url(good_media))

        # Blocked third-party media URLs
        for bad_media in (
            "https://nowm.thirdparty-api.com/download/demo.mp4",
            "https://xhscdn.com.evil.org/demo.mp4",
            "https://fake-xhscdn.com/demo.jpg",
        ):
            with self.subTest(bad_media=bad_media):
                self.assertFalse(xiaohongshu.is_official_xhs_media_url(bad_media))

    def test_redirect_handler_blocks_third_party_redirect(self) -> None:
        handler = xiaohongshu._OfficialOnlyRedirectHandler(xiaohongshu.is_official_xhs_page_url, "短链")
        req = urllib.request.Request("http://xhslink.com/o/DemoShort")
        with self.assertRaises(xiaohongshu.OfficialDomainError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://relay.thirdparty.example/parse")


class TestInitialStateParsing(unittest.TestCase):
    def test_parse_video_note_with_undefined_and_escapes_prefers_highest_no_watermark(self) -> None:
        note_id = "65a1b2c3000000001e012345"
        js_literal = (
            '{"note":{"noteDetailMap":{"' + note_id + '":{"note":{'
            '"noteId":"' + note_id + '",'
            '"type":"video",'
            '"title":"标题包含 undefined 字样不被破坏",'
            '"xsecToken":undefined,'
            '"user":{"nickname":"测试作者"},'
            '"video":{'
            '  "consumer":{"originVideoKey":"spectrum/origin_demo.mp4"},'
            '  "media":{"stream":{'
            '    "h264":['
            '      {"masterUrl":"https:\\u002F\\u002Fsns-video-bd.xhscdn.com\\u002Fwm\\u002Fwatermarked_1080.mp4?a=1&amp;b=2","width":1080,"height":1920,"videoBitrate":5000000},'
            '      {"masterUrl":"https:\\u002F\\u002Fsns-video-qc.xhscdn.com\\u002Fstream\\u002Fclean_720.mp4","width":720,"height":1280,"videoBitrate":2000000},'
            '      {"masterUrl":"https:\\u002F\\u002Fsns-video-al.xhscdn.com\\u002Fstream\\u002Fclean_1080.mp4?sign=ok&amp;t=1","backupUrls":["https://sns-video-hw.xhscdn.com/stream/clean_1080_bak.mp4","https://evil.thirdparty.example/hijack.mp4"],"width":1080,"height":1920,"videoBitrate":4500000}'
            '    ]'
            '  }}'
            '}'
            '}}}}}'
        )
        page_html = _wrap_initial_state_html(js_literal)
        parsed = xiaohongshu.parse_xhs_note_from_html(
            page_html,
            f"https://www.xiaohongshu.com/explore/{note_id}",
        )

        self.assertEqual(parsed["platform"], "xiaohongshu")
        self.assertEqual(parsed["id"], note_id)
        self.assertEqual(parsed["type"], "video")
        self.assertEqual(parsed["title"], "标题包含 undefined 字样不被破坏")
        self.assertEqual(parsed["uploader"], "测试作者")
        # 最高清无水印 1080p 排第一位，且 HTML 实体 &amp; 已解码，非官方备份域名已被过滤
        best = parsed["video_streams"][0]
        self.assertEqual(best["url"], "https://sns-video-al.xhscdn.com/stream/clean_1080.mp4?sign=ok&t=1")
        self.assertFalse(best["watermarked"])
        self.assertEqual(best["backup_urls"], ["https://sns-video-hw.xhscdn.com/stream/clean_1080_bak.mp4"])
        self.assertEqual(parsed["rejected_non_official_count"], 1)

    def test_parse_image_note_prefers_no_watermark_official_cdn(self) -> None:
        note_id = "65a1b2c3000000001e012346"
        state = {
            "note": {
                "noteDetailMap": {
                    note_id: {
                        "note": {
                            "noteId": note_id,
                            "type": "normal",
                            "title": "图文笔记示例",
                            "imageList": [
                                {
                                    "width": 1080,
                                    "height": 1440,
                                    "infoList": [
                                        {
                                            "imageScene": "CRD_WM_WEBP",
                                            "url": "https://sns-webpic-qc.xhscdn.com/wm_1.webp",
                                        },
                                        {
                                            "imageScene": "WB_DFT",
                                            "url": "https://sns-img-bd.xhscdn.com/clean_1.jpg",
                                        },
                                    ],
                                },
                                {
                                    "width": 1080,
                                    "height": 1440,
                                    "urlDefault": "https://sns-img-qc.xhscdn.com/clean_2.png",
                                },
                            ],
                        }
                    }
                }
            }
        }
        page_html = _wrap_initial_state_html(json.dumps(state, ensure_ascii=False))
        parsed = xiaohongshu.parse_xhs_note_from_html(
            page_html,
            f"https://www.xiaohongshu.com/explore/{note_id}",
        )
        self.assertEqual(parsed["type"], "image")
        self.assertEqual(len(parsed["images"]), 2)
        self.assertEqual(parsed["images"][0]["image_urls"][0], "https://sns-img-bd.xhscdn.com/clean_1.jpg")
        self.assertEqual(parsed["images"][1]["image_urls"][0], "https://sns-img-qc.xhscdn.com/clean_2.png")
        self.assertEqual(len(parsed["formats"]), 2)

    def test_parse_live_photo_and_mixed_notes(self) -> None:
        note_id = "65a1b2c3000000001e012347"
        state = {
            "noteData": {
                "data": {
                    "noteData": {
                        "noteId": note_id,
                        "type": "normal",
                        "title": "实况图混排笔记",
                        "imageList": [
                            {
                                "livePhoto": True,
                                "urlDefault": "https://sns-img-bd.xhscdn.com/live_cover_1.jpg",
                                "stream": {
                                    "h264": [
                                        {
                                            "masterUrl": "https://sns-video-bd.xhscdn.com/live_1.mp4",
                                            "width": 1080,
                                            "height": 1440,
                                        }
                                    ]
                                },
                            },
                            {
                                "livePhoto": False,
                                "urlDefault": "https://sns-img-bd.xhscdn.com/static_2.jpg",
                            },
                        ],
                    }
                }
            }
        }
        page_html = _wrap_initial_state_html(json.dumps(state, ensure_ascii=False))
        parsed = xiaohongshu.parse_xhs_note_from_html(
            page_html,
            f"https://www.xiaohongshu.com/discovery/item/{note_id}",
        )
        self.assertEqual(parsed["type"], "mixed")
        self.assertTrue(parsed["images"][0]["is_live_photo"])
        self.assertEqual(parsed["images"][0]["live_streams"][0]["url"], "https://sns-video-bd.xhscdn.com/live_1.mp4")

        # 纯实况图（无短视频直链暴露时仍应识别为 live_photo）
        live_only_state = {
            "note": {
                "note": {
                    "noteId": "65a1b2c3000000001e012348",
                    "type": "normal",
                    "title": "纯实况图无视频流",
                    "imageList": [
                        {
                            "livePhoto": True,
                            "urlDefault": "https://sns-img-bd.xhscdn.com/live_still.jpg",
                        }
                    ],
                }
            }
        }
        parsed_live = xiaohongshu.parse_xhs_note_from_html(
            _wrap_initial_state_html(json.dumps(live_only_state, ensure_ascii=False)),
            "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012348",
        )
        self.assertEqual(parsed_live["type"], "live_photo")
        self.assertEqual(parsed_live["formats"][0]["ext"], "jpg")

    def test_parse_rejects_when_all_media_urls_are_non_official(self) -> None:
        note_id = "65a1b2c3000000001e012349"
        state = {
            "note": {
                "note": {
                    "noteId": note_id,
                    "type": "video",
                    "title": "非法第三方域名测试",
                    "video": {
                        "media": {
                            "stream": {
                                "h264": [
                                    {"masterUrl": "https://relay.thirdparty-parser.com/video.mp4"}
                                ]
                            }
                        }
                    },
                }
            }
        }
        page_html = _wrap_initial_state_html(json.dumps(state, ensure_ascii=False))
        with self.assertRaises(xiaohongshu.OfficialDomainError):
            xiaohongshu.parse_xhs_note_from_html(
                page_html,
                f"https://www.xiaohongshu.com/explore/{note_id}",
            )


class TestDownloadAndCLIIntegration(unittest.TestCase):
    def test_native_download_probe_and_multifile_image(self) -> None:
        short_url = "http://xhslink.com/o/DemoImage01"
        note_id = "65a1b2c3000000001e012350"
        final_url = f"https://www.xiaohongshu.com/explore/{note_id}?xsec_token=tok123&xsec_source=app_share"
        img1 = "https://sns-img-bd.xhscdn.com/p1.jpg"
        img2 = "https://sns-img-qc.xhscdn.com/p2.webp"
        state = {
            "note": {
                "noteDetailMap": {
                    note_id: {
                        "note": {
                            "noteId": note_id,
                            "type": "normal",
                            "title": "测试多图笔记",
                            "imageList": [
                                {"urlDefault": img1, "width": 1000, "height": 1500},
                                {"urlDefault": img2, "width": 1000, "height": 1500},
                            ],
                        }
                    }
                }
            }
        }
        page_bytes = _wrap_initial_state_html(json.dumps(state, ensure_ascii=False)).encode("utf-8")
        page_opener = _FakeOpener(
            {
                short_url: (b"", final_url, "text/html"),
                final_url: (page_bytes, final_url, "text/html"),
            }
        )
        media_opener = _FakeOpener(
            {
                img1: (b"\xff\xd8\xff\xe0fakejpg", img1, "image/jpeg"),
                img2: (b"RIFF\x00\x00\x00\x00WEBPfake", img2, "image/webp"),
            }
        )

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            probe_res = xiaohongshu.download_xiaohongshu_native(
                short_url,
                out_dir,
                sanitize_filename=video_dl.sanitize_filename,
                ffprobe_verify=lambda p: {"exists": p.exists(), "size_bytes": p.stat().st_size},
                probe_only=True,
                page_opener=page_opener,
                media_opener=media_opener,
            )
            self.assertEqual(probe_res["platform"], "xiaohongshu")
            self.assertEqual(probe_res["type"], "image")
            self.assertEqual(len(probe_res["formats"]), 2)
            self.assertEqual(list(out_dir.iterdir()), [])

            dl_res = xiaohongshu.download_xiaohongshu_native(
                short_url,
                out_dir,
                sanitize_filename=video_dl.sanitize_filename,
                ffprobe_verify=lambda p: {"exists": p.exists(), "size_bytes": p.stat().st_size},
                probe_only=False,
                page_opener=page_opener,
                media_opener=media_opener,
            )
            self.assertEqual(dl_res["status"], "ok")
            self.assertEqual(dl_res["type"], "image")
            self.assertEqual(len(dl_res["files"]), 2)
            for fpath in dl_res["files"]:
                self.assertTrue(Path(fpath).exists())

    def test_cli_archive_uploads_all_xhs_files_and_does_not_hit_wechat_exception(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            f1 = out_dir / "note_01.jpg"
            f2 = out_dir / "note_02.jpg"
            f1.write_bytes(b"img1")
            f2.write_bytes(b"img2")

            fake_native_result = {
                "status": "ok",
                "platform": "xiaohongshu",
                "id": "65a1b2c3000000001e012351",
                "title": "多图归档测试",
                "type": "image",
                "files": [str(f1), str(f2)],
                "filepath": str(f1),
                "verify": {"exists": True, "size_bytes": 4, "file_count": 2},
            }

            uploaded_batches: list[tuple[list[Path], str | None, bool]] = []

            def _fake_upload(
                files: list[Path],
                parent_id: str | None = None,
                delete_source: bool = False,
            ) -> list[dict[str, Any]]:
                uploaded_batches.append((list(files), parent_id, delete_source))
                out = []
                for idx, p in enumerate(files, start=1):
                    if delete_source and p.exists():
                        p.unlink()
                    out.append(
                        {
                            "filename": p.name,
                            "gdrive_file_id": f"fakeDriveId0000000000{idx}",
                            "gdrive_url": f"https://drive.google.com/file/d/fakeDriveId0000000000{idx}/view",
                            "source_deleted": not p.exists(),
                        }
                    )
                return out

            buf = io.StringIO()
            with (
                mock.patch.object(video_dl, "download_xiaohongshu_native", return_value=fake_native_result),
                mock.patch.object(video_dl, "upload_to_gdrive", side_effect=_fake_upload),
                redirect_stdout(buf),
            ):
                rc = video_dl.main(
                    [
                        "--archive",
                        "--gdrive-parent",
                        "DEMO_FOLDER_ID",
                        "-o",
                        str(out_dir),
                        "--json",
                        "分享内容 http://xhslink.com/o/DemoArchive01 @小红书App",
                    ]
                )

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["platform"], "xiaohongshu")
            self.assertEqual(len(uploaded_batches), 1)
            files_arg, parent_arg, delete_arg = uploaded_batches[0]
            self.assertEqual(files_arg, [f1, f2])
            self.assertEqual(parent_arg, "DEMO_FOLDER_ID")
            self.assertTrue(delete_arg)
            self.assertFalse(f1.exists())
            self.assertFalse(f2.exists())
            self.assertIsInstance(payload["gdrive"], list)
            self.assertEqual(len(payload["gdrive"]), 2)

    def test_cli_falls_back_to_ytdlp_on_native_error_but_not_on_domain_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            fallback_result = {
                "status": "ok",
                "platform": "xiaohongshu",
                "files": [str(out_dir / "fallback.mp4")],
                "filepath": str(out_dir / "fallback.mp4"),
                "verify": None,
            }
            buf = io.StringIO()
            with (
                mock.patch.object(video_dl, "download_xiaohongshu_native", side_effect=RuntimeError("login required")),
                mock.patch.object(video_dl, "find_ytdlp", return_value=["yt-dlp"]),
                mock.patch.object(video_dl, "download_ytdlp", return_value=fallback_result) as mock_ytdlp,
                redirect_stdout(buf),
            ):
                rc = video_dl.main(
                    [
                        "--cookies-from-browser",
                        "edge",
                        "-o",
                        str(out_dir),
                        "--json",
                        "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012352",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(mock_ytdlp.call_count, 1)
            passed_args = mock_ytdlp.call_args[0][2]
            self.assertEqual(passed_args.cookies_from_browser, "edge")

            # 安全违规（非官方域名）绝不能 fallback 到 yt-dlp
            buf_err = io.StringIO()
            with (
                mock.patch.object(
                    video_dl,
                    "download_xiaohongshu_native",
                    side_effect=xiaohongshu.OfficialDomainError("blocked non-official domain"),
                ),
                mock.patch.object(video_dl, "find_ytdlp", return_value=["yt-dlp"]),
                mock.patch.object(video_dl, "download_ytdlp") as mock_ytdlp_blocked,
                redirect_stdout(buf_err),
            ):
                rc_err = video_dl.main(
                    [
                        "-o",
                        str(out_dir),
                        "--json",
                        "https://www.xiaohongshu.com/explore/65a1b2c3000000001e012352",
                    ]
                )
            self.assertEqual(rc_err, 1)
            self.assertEqual(mock_ytdlp_blocked.call_count, 0)

    def test_wechat_channels_exception_preserved(self) -> None:
        buf = io.StringIO()
        with mock.patch.dict("os.environ", {"SPH_COOKIE": ""}, clear=False), redirect_stdout(buf):
            rc = video_dl.main(["--archive", "--json", "https://channels.weixin.qq.com/sph/demo"])
        self.assertEqual(rc, 3)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "wechat_exception")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Comprehensive unit and integration test suite for media-reader-skill."""

import functools
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import media_reader
from lib.adapters.kuaishou import _parse_init_state_html
from lib.adapters.xiaohongshu import _unwrap_login_redirect
from lib.common import (
    detect_platform,
    download_from_candidates,
    extract_target,
    find_bin,
    probe_video,
)
from lib.media_ops import (
    extract_audio_from_video,
    extract_frames_ffmpeg,
    make_adaptive_contact_sheets,
    make_contact_sheet,
    parse_bilibili_danmaku,
    parse_subtitle_file,
    write_clean_subtitles,
)


class TestRoutingAndParsing(unittest.TestCase):
    def test_extract_target_and_detect_platform(self):
        hint, tgt = extract_target("BV1xx411c7mD")
        self.assertEqual(hint, "bilibili")
        self.assertEqual(tgt, "https://www.bilibili.com/video/BV1xx411c7mD")
        self.assertEqual(detect_platform(tgt), "bilibili")

        hint, tgt = extract_target("7699421282018962058")
        self.assertEqual(hint, "douyin")
        self.assertEqual(detect_platform(tgt), "douyin")

        _, dy_url = extract_target("1.53 复制打开抖音 https://v.douyin.com/PQFKRsKkDl8/ 直接观看")
        self.assertEqual(dy_url, "https://v.douyin.com/PQFKRsKkDl8/")
        self.assertEqual(detect_platform(dy_url), "douyin")

        _, xhs_url = extract_target("小红书笔记 http://xhslink.com/a/xyz123，快来看")
        self.assertEqual(xhs_url, "http://xhslink.com/a/xyz123")
        self.assertEqual(detect_platform(xhs_url), "xiaohongshu")

        self.assertEqual(detect_platform("https://www.rednote.com/discovery/item/6aca1dff000000001500dbcb?xsec_token=abc"), "xiaohongshu")
        self.assertEqual(
            _unwrap_login_redirect("https://www.rednote.com/login?redirectPath=http%3A%2F%2Fwww.rednote.com%2Fdiscovery%2Fitem%2F6aca1dff000000001500dbcb%3Fxsec_token%3Dabc"),
            "http://www.rednote.com/discovery/item/6aca1dff000000001500dbcb?xsec_token=abc",
        )
        self.assertEqual(detect_platform("https://v.kuaishou.com/abc123"), "kuaishou")
        self.assertEqual(detect_platform("https://youtu.be/dQw4w9WgXcQ"), "youtube")
        self.assertEqual(detect_platform("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "youtube")
        self.assertEqual(detect_platform("https://www.tiktok.com/@user/video/123456"), "tiktok")
        self.assertEqual(detect_platform("https://b23.tv/abc"), "bilibili")
        self.assertEqual(detect_platform("https://example.com/v.mp4"), "generic")

    def test_kuaishou_init_state_parser(self):
        sample_payload = {
            "sectionKey": {
                "photo": {
                    "photoId": "3xsncfdhw9un6hy",
                    "userName": "梗知识",
                    "caption": "测试快手视频 #AI #段子",
                    "duration": 38966,
                    "mainMvUrls": [{"url": "https://txmov2.a.kwimgs.com/demo.mp4"}],
                    "ext_params": {
                        "atlas": {
                            "cdn": ["tx2.a.kwimgs.com"],
                            "list": ["/ufile/1.jpg", "/ufile/2.jpg"],
                        }
                    },
                }
            }
        }
        html = f'<html><script>window.INIT_STATE = {json.dumps(sample_payload, ensure_ascii=False)}</script></html>'
        parsed = _parse_init_state_html(html)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["id"], "3xsncfdhw9un6hy")
        self.assertEqual(parsed["author"], "梗知识")
        self.assertEqual(parsed["duration_sec"], 38.97)
        self.assertEqual(parsed["video_urls"], ["https://txmov2.a.kwimgs.com/demo.mp4"])
        self.assertEqual(parsed["images"], ["https://tx2.a.kwimgs.com/ufile/1.jpg", "https://tx2.a.kwimgs.com/ufile/2.jpg"])
        self.assertEqual(parsed["tags"], ["AI", "段子"])


class TestSubtitlesAndDanmaku(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mr_sub_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_srt_vtt_ass_json3_and_danmaku(self):
        srt_p = os.path.join(self.tmp, "demo.zh-Hans.srt")
        with open(srt_p, "w", encoding="utf-8") as f:
            f.write(
                "1\n00:00:01,000 --> 00:00:03,000\n<b>你好世界</b>\n\n"
                "2\n00:00:03,000 --> 00:00:05,000\n你好世界\n\n"
                "3\n00:00:06,000 --> 00:00:08,000\n第二句台词\n"
            )
        entries_srt = parse_subtitle_file(srt_p)
        self.assertEqual(entries_srt, [("00:01", "你好世界"), ("00:06", "第二句台词")])

        vtt_p = os.path.join(self.tmp, "demo.en.vtt")
        with open(vtt_p, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n00:00:02.000 --> 00:00:04.000\nHello <c>world</c>\n")
        self.assertEqual(parse_subtitle_file(vtt_p), [("00:02", "Hello world")])

        ass_p = os.path.join(self.tmp, "demo.ass")
        with open(ass_p, "w", encoding="utf-8") as f:
            f.write("[Events]\nDialogue: 0,0:00:10.00,0:00:12.00,Default,,0,0,0,,{\\an8}测试字幕\\N第二行\n")
        self.assertEqual(parse_subtitle_file(ass_p), [("00:10", "测试字幕 第二行")])

        j3_p = os.path.join(self.tmp, "demo.json3")
        with open(j3_p, "w", encoding="utf-8") as f:
            json.dump({"events": [{"tStartMs": 15000, "segs": [{"utf8": "Line 1"}]}]}, f)
        self.assertEqual(parse_subtitle_file(j3_p), [("00:15", "Line 1")])

        out_sub = os.path.join(self.tmp, "subtitles.txt")
        chosen = write_clean_subtitles([vtt_p, srt_p], out_sub)
        self.assertEqual(chosen, out_sub)
        with open(out_sub, encoding="utf-8") as fh:
            txt = fh.read()
        self.assertIn("[00:01] 你好世界", txt)
        self.assertIn("[00:06] 第二句台词", txt)

        xml_p = os.path.join(self.tmp, "sub.danmaku.xml")
        with open(xml_p, "w", encoding="utf-8") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?><i>'
                '<d p="12.5,1,25,16777215,0,0,0,0">前方高能</d>'
                '<d p="14.0,1,25,16777215,0,0,0,0">前方高能</d>'
                '<d p="45.2,1,25,16777215,0,0,0,0">画得太好了</d>'
                "</i>"
            )
        dm_out = os.path.join(self.tmp, "danmaku.txt")
        self.assertEqual(parse_bilibili_danmaku(xml_p, dm_out), dm_out)
        with open(dm_out, encoding="utf-8") as fh:
            dm_txt = fh.read()
        self.assertIn("[00:12] 前方高能", dm_txt)
        self.assertIn("[00:45] 画得太好了", dm_txt)


class TestMediaPipelineEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ff = find_bin("ffmpeg")
        if not cls.ff:
            raise unittest.SkipTest("ffmpeg is required for media pipeline tests")
        cls.tmp = tempfile.mkdtemp(prefix="mr_e2e_")
        cls.srv_dir = os.path.join(cls.tmp, "srv")
        cls.out_dir = os.path.join(cls.tmp, "out")
        os.makedirs(cls.srv_dir, exist_ok=True)
        os.makedirs(cls.out_dir, exist_ok=True)

        # 1.5s short video with audio
        cls.v_short = os.path.join(cls.srv_dir, "short.mp4")
        subprocess.run(
            [
                cls.ff, "-y",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=1.5",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                cls.v_short,
            ],
            check=True,
            capture_output=True,
        )

        # 6s multi-scene video with audio
        cls.v_scene = os.path.join(cls.srv_dir, "scene6s.mp4")
        subprocess.run(
            [
                cls.ff, "-y",
                "-f", "lavfi", "-i", "color=c=red:size=640x360:rate=24:duration=2",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=2",
                "-f", "lavfi", "-i", "color=c=blue:size=640x360:rate=24:duration=2",
                "-f", "lavfi", "-i", "sine=frequency=523:duration=6",
                "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
                "-map", "[v]", "-map", "3:a",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                cls.v_scene,
            ],
            check=True,
            capture_output=True,
        )

        # JPEGs and WebP (>4096 bytes)
        for name, vf in [
            ("pic1.jpg", "testsrc2=size=720x960:rate=1"),
            ("pic2.webp", "mandelbrot=size=720x960:rate=1"),
            ("pic3.jpg", "smptebars=size=720x960:rate=1"),
        ]:
            p = os.path.join(cls.srv_dir, name)
            subprocess.run([cls.ff, "-y", "-f", "lavfi", "-i", vf, "-frames:v", "1", p], check=True, capture_output=True)

        with open(os.path.join(cls.srv_dir, "bad.html"), "w", encoding="utf-8") as f:
            f.write("<!DOCTYPE html><html><body>" + ("error " * 900) + "</body></html>")

        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        handler = functools.partial(QuietHandler, directory=cls.srv_dir)
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "httpd"):
            cls.httpd.shutdown()
            cls.httpd.server_close()
        if hasattr(cls, "tmp"):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_download_and_validators(self):
        bad_p = os.path.join(self.out_dir, "bad.jpg")
        self.assertFalse(download_from_candidates([f"{self.base}/bad.html"], bad_p, kind="image"))
        self.assertFalse(os.path.exists(bad_p))

        jpg_p = os.path.join(self.out_dir, "pic1.jpg")
        self.assertTrue(download_from_candidates([f"{self.base}/pic1.jpg"], jpg_p, kind="image"))
        with open(jpg_p, "rb") as f:
            self.assertEqual(f.read(3), b"\xff\xd8\xff")

        webp_p = os.path.join(self.out_dir, "pic2.jpg")
        self.assertTrue(download_from_candidates([f"{self.base}/pic2.webp"], webp_p, kind="image"))
        with open(webp_p, "rb") as f:
            self.assertEqual(f.read(3), b"\xff\xd8\xff")

        v_p = os.path.join(self.out_dir, "short.mp4")
        self.assertTrue(download_from_candidates([f"{self.base}/bad.html", f"{self.base}/short.mp4"], v_p, kind="video"))
        ok, dur, has_aud, _ = probe_video(v_p)
        self.assertTrue(ok)
        self.assertTrue(has_aud)
        self.assertGreater(dur, 1.0)

    def test_audio_frames_and_adaptive_sheets(self):
        aud_p = extract_audio_from_video(self.v_short, os.path.join(self.out_dir, "audio.mp3"))
        self.assertIsNotNone(aud_p)
        self.assertTrue(os.path.isfile(aud_p))

        d_shots = os.path.join(self.out_dir, "shots_short")
        os.makedirs(d_shots, exist_ok=True)
        f_shots = extract_frames_ffmpeg(self.v_short, d_shots, prefix="shot", shots=5)
        self.assertEqual(len(f_shots), 5)

        d_fps = os.path.join(self.out_dir, "shots_fps")
        os.makedirs(d_fps, exist_ok=True)
        f_fps = extract_frames_ffmpeg(self.v_scene, d_fps, prefix="shot", fps=1.0, max_shots=20)
        self.assertGreaterEqual(len(f_fps), 5)

        d_scene = os.path.join(self.out_dir, "shots_scene")
        os.makedirs(d_scene, exist_ok=True)
        f_scene = extract_frames_ffmpeg(self.v_scene, d_scene, prefix="shot", scene=0.3, max_shots=20)
        self.assertGreaterEqual(len(f_scene), 3)

        # Adaptive contact sheets: 1 sheet for short clip, 3 sheets for 6s clip with segment_sec=2
        s_short_dir = os.path.join(self.out_dir, "sheets_short")
        os.makedirs(s_short_dir, exist_ok=True)
        s_short = make_adaptive_contact_sheets(self.v_short, s_short_dir, segment_sec=180.0)
        self.assertEqual(len(s_short), 1)
        self.assertTrue(s_short[0].endswith("sheet_01.jpg"))

        s_long_dir = os.path.join(self.out_dir, "sheets_long")
        os.makedirs(s_long_dir, exist_ok=True)
        s_long = make_adaptive_contact_sheets(self.v_scene, s_long_dir, segment_sec=2.0, max_sheets=6)
        self.assertEqual(len(s_long), 3)
        self.assertTrue(all(os.path.isfile(p) for p in s_long))

    def test_live_photo_pipeline(self):
        lp_dir = os.path.join(self.out_dir, "live_post")
        os.makedirs(lp_dir, exist_ok=True)
        items = [
            {"urls": [f"{self.base}/pic1.jpg"], "video_urls": [f"{self.base}/short.mp4"]},
            {"urls": [f"{self.base}/pic2.webp"], "video_urls": [f"{self.base}/short.mp4"]},
            {"urls": [f"{self.base}/pic3.jpg"], "video_urls": []},
        ]
        imgs, lives, sheets = [], [], []
        for idx, item in enumerate(items, 1):
            ip = os.path.join(lp_dir, f"image{idx:02d}.jpg")
            self.assertTrue(download_from_candidates(item["urls"], ip, kind="image"))
            imgs.append(ip)
            if item["video_urls"]:
                vp = os.path.join(lp_dir, f"live{idx:02d}.mp4")
                self.assertTrue(download_from_candidates(item["video_urls"], vp, kind="video"))
                lives.append(vp)
                sp = os.path.join(lp_dir, f"live{idx:02d}_sheet.jpg")
                res = make_contact_sheet(vp, sp, tiles=6, cols=3)
                self.assertIsNotNone(res)
                sheets.append(res)
        self.assertEqual(len(imgs), 3)
        self.assertEqual(len(lives), 2)
        self.assertEqual(len(sheets), 2)

    def test_doctor_cli(self):
        self.assertEqual(media_reader.run_doctor(), 0)


if __name__ == "__main__":
    unittest.main()

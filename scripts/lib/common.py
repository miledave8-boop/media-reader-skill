#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared URL parsing, HTTP downloaders, media validators, and result envelope helpers."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_IOS = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)


def find_bin(name):
    """Locate an executable on PATH across Windows, macOS, and Linux."""
    cands = [name]
    if os.name == "nt" and not name.lower().endswith(".exe"):
        cands.insert(0, f"{name}.exe")
    for cand in cands:
        p = shutil.which(cand)
        if p:
            return p
    return None


def extract_target(raw_text):
    """Extract (platform_hint, clean_target) from raw URLs, share text, BV IDs, or numeric IDs."""
    s = (raw_text or "").strip()
    if not s:
        return (None, "")

    if re.fullmatch(r"BV[0-9A-Za-z]{10}", s):
        return ("bilibili", f"https://www.bilibili.com/video/{s}")

    if re.fullmatch(r"\d{15,22}", s):
        return ("douyin", s)

    m_url = re.search(r"https?://[^\s\u4e00-\u9fff\"'<>]+", s)
    if m_url:
        clean = m_url.group(0).rstrip(".,;:!?)]}，。；！？）】")
        return (None, clean)

    m_bv = re.search(r"\b(BV[0-9A-Za-z]{10})\b", s)
    if m_bv:
        return ("bilibili", f"https://www.bilibili.com/video/{m_bv.group(1)}")

    return (None, s)


def resolve_redirect(url, ua=UA_IOS, timeout=60):
    """Follow redirects and return the final effective URL via curl (with urllib fallback)."""
    if not url or not url.startswith(("http://", "https://")):
        return url
    curl_bin = find_bin("curl")
    if curl_bin:
        try:
            r = subprocess.run(
                [
                    curl_bin,
                    "-s",
                    "-L",
                    "-o",
                    "NUL" if os.name == "nt" else "/dev/null",
                    "-w",
                    "%{url_effective}",
                    "-A",
                    ua,
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
            )
            out = (r.stdout or "").strip()
            if out.startswith(("http://", "https://")):
                return out
        except Exception:
            pass

    req = urllib.request.Request(url, headers={"User-Agent": ua})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl() or url
    except Exception:
        return url


def detect_platform(url):
    """Identify target platform from URL hostname."""
    if not url:
        return "generic"
    if re.fullmatch(r"\d{15,22}", url.strip()):
        return "douyin"
    host = urllib.parse.urlsplit(url).netloc.lower()
    host = host.split("@")[-1].split(":")[0]

    def _match(domains):
        return any(host == d or host.endswith("." + d) for d in domains)

    if _match(("douyin.com", "iesdouyin.com", "v.douyin.com")):
        return "douyin"
    if _match(("xiaohongshu.com", "xhslink.com", "rednote.com")):
        return "xiaohongshu"
    if _match(("bilibili.com", "b23.tv")):
        return "bilibili"
    if _match(("kuaishou.com", "v.kuaishou.com", "gifshow.com", "chenzhongtech.com")):
        return "kuaishou"
    if _match(("youtube.com", "youtu.be", "music.youtube.com")):
        return "youtube"
    if _match(("tiktok.com", "vm.tiktok.com", "vt.tiktok.com")):
        return "tiktok"
    return "generic"


def safe_remove(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def is_html_or_json(hdr):
    low = (hdr or b"").lstrip().lower()
    return (
        low.startswith(b"<html")
        or low.startswith(b"<!doc")
        or low.startswith(b"<head")
        or low.startswith(b"{")
    )


def is_valid_image(path):
    """Validate image magic bytes and convert WebP/HEIC/AVIF to real JPEG when ffmpeg exists."""
    if not os.path.isfile(path) or os.path.getsize(path) <= 128:
        return False
    with open(path, "rb") as f:
        hdr = f.read(32)
    if is_html_or_json(hdr):
        return False
    if hdr[:3] == b"\xff\xd8\xff":
        return True
    if hdr[:8] == b"\x89PNG\r\n\x1a\n":
        return True

    is_webp = hdr[:4] == b"RIFF" and hdr[8:12] == b"WEBP"
    is_heif = len(hdr) >= 12 and hdr[4:8] == b"ftyp"
    if is_webp or is_heif:
        ff = find_bin("ffmpeg")
        if ff:
            tmp = path + ".conv.jpg"
            r = subprocess.run(
                [ff, "-y", "-i", path, "-frames:v", "1", "-q:v", "2", tmp],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if r.returncode == 0 and os.path.isfile(tmp) and os.path.getsize(tmp) > 128:
                with open(tmp, "rb") as tf:
                    is_jpg = tf.read(3) == b"\xff\xd8\xff"
                if is_jpg:
                    os.replace(tmp, path)
                    return True
            safe_remove(tmp)
        return True
    return False


def probe_video(path):
    """Return (ok, duration_sec, has_audio, codec_name) via ffprobe."""
    if not os.path.isfile(path) or os.path.getsize(path) <= 4096:
        return (False, 0.0, False, "")
    fp = find_bin("ffprobe")
    if not fp:
        with open(path, "rb") as f:
            hdr = f.read(32)
        return (not is_html_or_json(hdr), 0.0, False, "")
    try:
        r = subprocess.run(
            [
                fp,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height",
                "-of",
                "json",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode != 0:
            return (False, 0.0, False, "")
        data = json.loads(r.stdout or "{}")
        streams = data.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if not v_streams:
            return (False, 0.0, False, "")
        dur = 0.0
        try:
            dur = float((data.get("format") or {}).get("duration") or 0.0)
        except (TypeError, ValueError):
            dur = 0.0
        codec = v_streams[0].get("codec_name") or ""
        w = int(v_streams[0].get("width") or 0)
        return (dur > 0 or w > 0, dur, len(a_streams) > 0, codec)
    except Exception:
        return (False, 0.0, False, "")


def is_valid_audio(path):
    if not os.path.isfile(path) or os.path.getsize(path) <= 4096:
        return False
    with open(path, "rb") as f:
        hdr = f.read(32)
    return not is_html_or_json(hdr)


def validate_download(path, kind):
    if not os.path.isfile(path) or os.path.getsize(path) <= 4096:
        return False
    if kind == "image":
        return is_valid_image(path)
    if kind == "video":
        ok, _, _, _ = probe_video(path)
        return ok
    if kind == "audio":
        return is_valid_audio(path)
    with open(path, "rb") as f:
        return not is_html_or_json(f.read(32))


def order_candidate_urls(urls, kind):
    deduped = []
    seen = set()
    for u in (urls or []):
        if isinstance(u, str) and u and u not in seen:
            seen.add(u)
            deduped.append(u)
    if kind != "image":
        return deduped

    def img_rank(u):
        p = urllib.parse.urlsplit(u).path.lower()
        if p.endswith((".jpg", ".jpeg", ".png")):
            return 0
        if p.endswith((".webp", ".heic", ".avif")):
            return 2
        return 1

    return sorted(deduped, key=img_rank)


def download_from_candidates(
    urls,
    path,
    kind="raw",
    referer=None,
    fallback_ytdlp_url=None,
    ytdlp_extra_args=None,
):
    """Try candidate URLs via urllib -> curl -> optional yt-dlp, validating output format."""
    cands = order_candidate_urls(urls, kind)
    curl_bin = find_bin("curl")
    headers = {"User-Agent": UA_DESKTOP}
    if referer:
        headers["Referer"] = referer

    for u in cands:
        req = urllib.request.Request(u, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
                shutil.copyfileobj(r, f)
            if validate_download(path, kind):
                return True
        except Exception:
            pass
        safe_remove(path)

        if curl_bin:
            cmd = [curl_bin, "-s", "-S", "-L", "-A", UA_DESKTOP]
            if referer:
                cmd.extend(["-e", referer])
            cmd.extend(["-o", path, u])
            try:
                rc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    encoding="utf-8",
                    errors="replace",
                )
                if rc.returncode == 0 and validate_download(path, kind):
                    return True
            except Exception:
                pass
            safe_remove(path)

    if kind == "video" and fallback_ytdlp_url:
        ytdlp = find_bin("yt-dlp")
        if ytdlp:
            cmd = [
                ytdlp,
                "--no-part",
                "--no-playlist",
                "--merge-output-format",
                "mp4",
                *(ytdlp_extra_args or []),
                "-o",
                path,
                fallback_ytdlp_url,
            ]
            try:
                ry = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=240,
                    encoding="utf-8",
                    errors="replace",
                )
                if ry.returncode == 0 and validate_download(path, "video"):
                    return True
            except Exception:
                pass
            safe_remove(path)

    safe_remove(path)
    return False


def make_output_dir(out_arg, platform, item_id):
    """Resolve and create output directory."""
    if out_arg:
        out_dir = os.path.abspath(out_arg)
    else:
        safe_id = re.sub(r"[^0-9A-Za-z._-]+", "_", str(item_id or "item")).strip("_") or "item"
        out_dir = os.path.join(tempfile.gettempdir(), "media_reader", f"{platform}_{safe_id}")
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def new_result_envelope(platform, item_id="", url=""):
    """Build standard unified info.json structure across all platforms."""
    return {
        "platform": platform,
        "id": item_id or "",
        "url": url or "",
        "ok": False,
        "content_type": "unknown",
        "author": "",
        "title": "",
        "desc": "",
        "tags": [],
        "duration_sec": 0.0,
        "image_count": 0,
        "live_count": 0,
        "has_subtitles": False,
        "comment_count": 0,
        "music": {
            "title": "",
            "author": "",
            "duration_sec": 0.0,
            "url": "",
        },
        "chapters": [],
        "saved_files": {
            "video": None,
            "images": [],
            "live_videos": [],
            "audio": None,
            "subtitles": None,
            "danmaku": None,
            "comments": None,
            "transcript": None,
            "sheets": [],
            "shots": [],
        },
        "warnings": [],
        "raw_detail": {},
    }

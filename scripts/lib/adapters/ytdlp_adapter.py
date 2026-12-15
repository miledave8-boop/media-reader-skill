#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified yt-dlp adapter for YouTube, Bilibili, TikTok, and generic video sites."""

import glob
import json
import os
import shutil
import subprocess

from ..browser import AgentBrowser, json_unwrap
from ..common import (
    download_from_candidates,
    find_bin,
    is_valid_audio,
    probe_video,
    safe_remove,
)
from ..media_ops import parse_bilibili_danmaku, write_clean_subtitles

JS_TIKTOK_REHYDRATION = r"""
(() => {
  try {
    const el = document.querySelector('#__UNIVERSAL_DATA_FOR_REHYDRATION__');
    if (!el) return JSON.stringify({ ok: false });
    const j = JSON.parse(el.textContent || '{}');
    const detail = ((((j['__DEFAULT_SCOPE__'] || {})['webapp.video-detail'] || {}).itemInfo || {}).itemStruct) || {};
    const imgPost = detail.imagePost || {};
    const imgs = (imgPost.images || []).map(x => ((x.imageURL && x.imageURL.urlList) || [])).filter(a => a.length > 0);
    const musicUrl = (detail.music && detail.music.playUrl) || '';
    return JSON.stringify({
      ok: Boolean(imgs.length > 0 || detail.id),
      id: detail.id || '',
      author: (detail.author && detail.author.nickname) || '',
      desc: detail.desc || '',
      images: imgs,
      music_url: musicUrl
    });
  } catch (e) {
    return JSON.stringify({ ok: false, error: String(e) });
  }
})()
"""


def _auth_args(opts):
    args = []
    if opts.cookies:
        args.extend(["--cookies", opts.cookies])
    elif opts.cookies_from_browser:
        args.extend(["--cookies-from-browser", opts.cookies_from_browser])
    return args


def _tiktok_slideshow_fallback(target_url, out_dir, opts, result):
    with AgentBrowser(profile=opts.profile) as br:
        br.open(target_url)
        br.wait(2000)
        info = json_unwrap(br.eval(JS_TIKTOK_REHYDRATION)) or {}
    if not isinstance(info, dict) or not info.get("ok"):
        return False
    imgs = info.get("images") or []
    if not imgs:
        return False

    result["ok"] = True
    result["content_type"] = "images"
    result["id"] = info.get("id") or result["id"]
    result["author"] = info.get("author") or result["author"]
    result["desc"] = info.get("desc") or result["desc"]
    result["image_count"] = len(imgs)
    if info.get("music_url"):
        result["music"]["url"] = info["music_url"]

    for idx, urls in enumerate(imgs, 1):
        ip = os.path.join(out_dir, f"image{idx:02d}.jpg")
        if download_from_candidates(urls, ip, kind="image", referer="https://www.tiktok.com/"):
            result["saved_files"]["images"].append(ip)
    return len(result["saved_files"]["images"]) > 0


def run_ytdlp(target_url, out_dir, opts, result):
    ytdlp = find_bin("yt-dlp")
    if not ytdlp:
        result["warnings"].append("yt-dlp is not installed. Install with: pip install -U yt-dlp")
        return result

    auth = _auth_args(opts)
    platform = result["platform"]
    need_frames = bool(opts.shots > 0 or opts.fps > 0 or opts.scene > 0)

    # 1. Metadata & optional bounded comments probe
    meta_cmd = [ytdlp, "--dump-single-json", "--no-playlist", "--skip-download", *auth]
    if opts.comments > 0:
        meta_cmd.append("--write-comments")
        if platform == "youtube":
            meta_cmd.extend(["--extractor-args", f"youtube:max_comments={int(opts.comments)},all,0,0"])
    meta_cmd.append(target_url)

    meta = {}
    try:
        rm = subprocess.run(
            meta_cmd,
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
        )
        if rm.returncode == 0 and (rm.stdout or "").strip():
            meta = json.loads(rm.stdout.strip().splitlines()[-1])
        else:
            err_msg = (rm.stderr or "").strip().splitlines()[-1] if (rm.stderr or "").strip() else "metadata fetch failed"
            result["warnings"].append(f"yt-dlp metadata warning: {err_msg}")
    except Exception as e:
        result["warnings"].append(f"yt-dlp metadata exception: {e}")

    if meta:
        result["ok"] = True
        result["id"] = str(meta.get("id") or result["id"])
        result["url"] = meta.get("webpage_url") or target_url
        result["author"] = meta.get("uploader") or meta.get("channel") or ""
        result["title"] = meta.get("title") or ""
        result["desc"] = meta.get("description") or ""
        result["tags"] = meta.get("tags") or []
        result["duration_sec"] = float(meta.get("duration") or 0.0)
        result["content_type"] = "video" if result["duration_sec"] > 0 or meta.get("formats") else "images"
        chapters = meta.get("chapters") or []
        result["chapters"] = [
            {
                "title": c.get("title") or "",
                "start_sec": c.get("start_time") or 0,
                "end_sec": c.get("end_time") or 0,
            }
            for c in chapters
        ]

        raw_comments = meta.get("comments") or []
        if opts.comments > 0 and raw_comments:
            trimmed = [
                {
                    "author": c.get("author") or "",
                    "text": c.get("text") or "",
                    "digg_count": int(c.get("like_count") or 0),
                    "is_pinned": bool(c.get("is_pinned")),
                    "is_author": bool(c.get("author_is_uploader")),
                }
                for c in raw_comments[: int(opts.comments)]
                if c.get("text")
            ]
            if trimmed:
                c_path = os.path.join(out_dir, "comments.json")
                with open(c_path, "w", encoding="utf-8") as cf:
                    json.dump(trimmed, cf, ensure_ascii=False, indent=2)
                result["saved_files"]["comments"] = c_path
                result["comment_count"] = len(trimmed)

        # Avoid bloating info.json with huge format arrays
        slim_meta = {
            k: meta.get(k)
            for k in ("id", "extractor", "webpage_url", "uploader", "title", "duration", "upload_date", "view_count", "like_count")
            if k in meta
        }
        result["raw_detail"] = slim_meta

    # 2. Subtitles & Bilibili danmaku
    if opts.subtitles:
        sub_dir = os.path.join(out_dir, "_subs_tmp")
        os.makedirs(sub_dir, exist_ok=True)
        sub_langs = "zh-Hans,zh-CN,zh,en,ja,danmaku" if platform == "bilibili" else "zh-Hans,zh-CN,zh,en,ja"
        sub_cmd = [
            ytdlp,
            "--skip-download",
            "--no-playlist",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            sub_langs,
            "--convert-subs",
            "srt",
            *auth,
            "-o",
            os.path.join(sub_dir, "sub.%(ext)s"),
            target_url,
        ]
        try:
            subprocess.run(
                sub_cmd,
                capture_output=True,
                text=True,
                timeout=120,
                encoding="utf-8",
                errors="replace",
            )
            sub_files = glob.glob(os.path.join(sub_dir, "*"))
            xml_files = [p for p in sub_files if p.lower().endswith(".xml")]
            if xml_files:
                dm_path = os.path.join(out_dir, "danmaku.txt")
                if parse_bilibili_danmaku(xml_files[0], dm_path):
                    result["saved_files"]["danmaku"] = dm_path
            sub_out = os.path.join(out_dir, "subtitles.txt")
            if write_clean_subtitles(sub_files, sub_out):
                result["saved_files"]["subtitles"] = sub_out
                result["has_subtitles"] = True
        except Exception as e:
            result["warnings"].append(f"Subtitle extraction warning: {e}")
        finally:
            shutil.rmtree(sub_dir, ignore_errors=True)

    # 3. Video or Audio download
    want_video = bool(opts.video or opts.sheet or need_frames or (opts.transcribe and not result["has_subtitles"]))
    if want_video:
        vp = os.path.join(out_dir, "video.mp4")
        max_h = int(getattr(opts, "max_height", 1080) or 1080)
        fmt = (
            f"bv*[height<={max_h}][ext=mp4]+ba[ext=m4a]/"
            f"b[height<={max_h}][ext=mp4]/"
            f"bv*[height<={max_h}]+ba/b[height<={max_h}]/best"
        )
        v_cmd = [
            ytdlp,
            "--no-part",
            "--no-playlist",
            "-f",
            fmt,
            "--merge-output-format",
            "mp4",
            *auth,
            "-o",
            vp,
            target_url,
        ]
        rv = subprocess.run(
            v_cmd,
            capture_output=True,
            text=True,
            timeout=360,
            encoding="utf-8",
            errors="replace",
        )
        ok_v, vdur, _, _ = probe_video(vp)
        if rv.returncode == 0 and ok_v:
            result["ok"] = True
            result["content_type"] = "video"
            result["saved_files"]["video"] = vp
            if vdur > 0:
                result["duration_sec"] = round(vdur, 2)
        else:
            safe_remove(vp)
            if platform == "tiktok" and _tiktok_slideshow_fallback(target_url, out_dir, opts, result):
                return result
            err = (rv.stderr or "").strip().splitlines()[-1] if (rv.stderr or "").strip() else "video download failed"
            result["warnings"].append(f"yt-dlp video download failed: {err}")

    elif opts.audio:
        aud_p = os.path.join(out_dir, "audio.mp3")
        a_cmd = [
            ytdlp,
            "--no-part",
            "--no-playlist",
            "-x",
            "--audio-format",
            "mp3",
            *auth,
            "-o",
            os.path.join(out_dir, "audio.%(ext)s"),
            target_url,
        ]
        ra = subprocess.run(
            a_cmd,
            capture_output=True,
            text=True,
            timeout=240,
            encoding="utf-8",
            errors="replace",
        )
        if ra.returncode == 0 and is_valid_audio(aud_p):
            result["ok"] = True
            result["saved_files"]["audio"] = aud_p

    return result

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
media-reader: Universal multi-platform video, carousel, Live Photo, subtitle, and comment reader for AI agents.

Usage:
  python media_reader.py doctor
  python media_reader.py "<url_or_share_text>" --all
  python media_reader.py read "<url_or_share_text>" --all --out ./output
"""

import argparse
import importlib.util
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from lib.adapters import get_adapter
from lib.browser import find_agent_browser
from lib.common import (
    UA_IOS,
    detect_platform,
    download_from_candidates,
    extract_target,
    find_bin,
    make_output_dir,
    new_result_envelope,
    resolve_redirect,
)
from lib.media_ops import (
    extract_audio_from_video,
    extract_frames_ffmpeg,
    make_adaptive_contact_sheets,
    make_contact_sheet,
    transcribe_audio_whisper,
)


def run_doctor():
    """Check installed tools and report platform readiness."""
    checks = {
        "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "ffmpeg": find_bin("ffmpeg"),
        "ffprobe": find_bin("ffprobe"),
        "yt-dlp": find_bin("yt-dlp"),
        "curl": find_bin("curl"),
        "agent-browser": find_agent_browser(),
        "faster-whisper": bool(importlib.util.find_spec("faster_whisper")),
        "WHISPER_MODEL_PATH": os.environ.get("WHISPER_MODEL_PATH") or "(unset, defaults to 'small')",
    }

    print("media-reader environment diagnostics")
    print("=" * 42)
    for k, v in checks.items():
        if isinstance(v, bool):
            status = "OK" if v else "MISSING (optional)"
        elif v:
            status = f"OK -> {v}"
        else:
            status = "MISSING"
        print(f"  {k:<20} : {status}")

    print("\nPlatform readiness:")
    has_ytdlp = bool(checks["yt-dlp"])
    has_ab = bool(checks["agent-browser"])
    has_ff = bool(checks["ffmpeg"])
    print(f"  YouTube              : {'READY' if (has_ytdlp and has_ff) else 'NEEDS yt-dlp + ffmpeg'}")
    print(f"  Bilibili             : {'READY' if (has_ytdlp and has_ff) else 'NEEDS yt-dlp + ffmpeg'}")
    print(f"  TikTok               : {'READY' if (has_ytdlp and has_ff) else 'NEEDS yt-dlp + ffmpeg'}")
    print(f"  Douyin               : {'READY' if (has_ab and has_ff) else 'NEEDS agent-browser + ffmpeg'}")
    print(f"  Xiaohongshu          : {'READY' if (has_ab and has_ff) else 'NEEDS agent-browser + ffmpeg'}")
    print(f"  Kuaishou             : {'READY' if ((has_ab or has_ytdlp) and has_ff) else 'NEEDS agent-browser/yt-dlp + ffmpeg'}")

    if not has_ff or not has_ytdlp or not has_ab:
        print("\nInstall missing tools:")
        if not has_ff:
            print("  - ffmpeg/ffprobe : https://ffmpeg.org/download.html (or winget install Gyan.FFmpeg / brew install ffmpeg)")
        if not has_ytdlp:
            print("  - yt-dlp         : pip install -U yt-dlp")
        if not has_ab:
            print("  - agent-browser  : npm install -g agent-browser")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(
        prog="media_reader.py",
        description="Universal AI-agent media extractor for Douyin, Xiaohongshu, Bilibili, Kuaishou, YouTube, and TikTok.",
        epilog="Run `python media_reader.py doctor` to check dependencies and platform readiness.",
    )
    ap.add_argument("target", help="URL, share text, Bilibili BV ID, or Douyin numeric ID")
    ap.add_argument("--out", default="", help="Output directory (defaults to system temp dir)")
    ap.add_argument("--platform", default="", help="Force platform adapter (douyin/xiaohongshu/bilibili/kuaishou/youtube/tiktok/generic)")
    ap.add_argument("--all", action="store_true", help="Full mode: video/images/live-photos + audio + adaptive sheets + subtitles + top 20 comments")
    ap.add_argument("--video", action="store_true", help="Download full video.mp4 (or all Live Photo liveNN.mp4)")
    ap.add_argument("--image", action="store_true", help="Download all images imageNN.jpg (and liveNN.mp4 for Live Photos)")
    ap.add_argument("--audio", action="store_true", help="Extract audio.mp3 from video (or download original audio)")
    ap.add_argument("--sheet", action="store_true", help="Generate timestamped contact sheets (adaptive multi-page for long videos)")
    ap.add_argument("--subtitles", action="store_true", help="Extract official/auto subtitles (and Bilibili danmaku) when supported")
    ap.add_argument("--comments", type=int, default=None, help="Fetch up to N top/pinned comments (default 20 with --all, 0 otherwise)")
    ap.add_argument("--shots", type=int, default=0, help="Extract N uniform keyframes locally via ffmpeg")
    ap.add_argument("--fps", type=float, default=0.0, help="Extract frames at fixed FPS (e.g. 0.5 or 1.0)")
    ap.add_argument("--scene", type=float, default=0.0, help="Extract frames on scene changes (e.g. 0.3)")
    ap.add_argument("--max-shots", type=int, default=60, help="Maximum frames for --fps / --scene (default 60)")
    ap.add_argument("--segment-sec", type=float, default=180.0, help="Seconds per contact sheet segment for long videos (default 180)")
    ap.add_argument("--max-sheets", type=int, default=6, help="Maximum contact sheet pages for long videos (default 6)")
    ap.add_argument("--max-height", type=int, default=1080, help="Max video height for yt-dlp downloads (default 1080)")
    ap.add_argument("--transcribe", action="store_true", help="Run local faster-whisper transcription if subtitles are unavailable")
    ap.add_argument("--force-transcribe", action="store_true", help="Run Whisper transcription even if subtitles were found")
    ap.add_argument("--whisper-model", default="", help="Whisper model name or local path (overrides WHISPER_MODEL_PATH)")
    ap.add_argument("--whisper-lang", default="", help="Optional language hint for Whisper (e.g. zh, en, ja)")
    ap.add_argument("--verify-whisper", action="store_true", help="Run 3-pass Whisper verification to guard against hallucinations")
    ap.add_argument("--profile", default="", help="Persistent browser profile name/path for agent-browser")
    ap.add_argument("--cookies", default="", help="Path to Netscape cookies.txt for yt-dlp")
    ap.add_argument("--cookies-from-browser", default="", help="Browser name for yt-dlp --cookies-from-browser (e.g. chrome, edge)")
    return ap


def _slug_from_target(clean_target):
    m = re.search(r"([0-9A-Za-z_-]{6,32})/?(?:\?.*)?$", clean_target or "")
    return m.group(1) if m else "item"


def main(argv=None):
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list and args_list[0] == "doctor":
        return run_doctor()
    if args_list and args_list[0] == "read":
        args_list = args_list[1:]

    ap = build_parser()
    opts = ap.parse_args(args_list)

    if opts.all:
        opts.video = True
        opts.image = True
        opts.audio = True
        opts.sheet = True
        opts.subtitles = True
    if opts.comments is None:
        opts.comments = 20 if opts.all else 0
    if opts.force_transcribe:
        opts.transcribe = True
    if opts.transcribe:
        opts.audio = True

    hint, clean_target = extract_target(opts.target)
    if not clean_target:
        print("Error: empty target URL or ID.", file=sys.stderr)
        return 1

    resolved_url = clean_target
    if clean_target.startswith(("http://", "https://")) and not opts.platform:
        # Resolve known short links to detect platform accurately (b23.tv, xhslink.com, etc.)
        early_plat = detect_platform(clean_target)
        if early_plat == "generic" or any(
            s in clean_target.lower()
            for s in ("v.douyin.com", "b23.tv", "xhslink.com", "v.kuaishou.com", "vm.tiktok.com", "vt.tiktok.com", "t.co")
        ):
            resolved_url = resolve_redirect(clean_target, ua=UA_IOS, timeout=45) or clean_target

    platform = (opts.platform or hint or detect_platform(resolved_url)).lower()
    item_slug = _slug_from_target(resolved_url)
    out_dir = make_output_dir(opts.out, platform, item_slug)

    print(f"[1/3] Platform: {platform} | Target: {resolved_url}")
    result = new_result_envelope(platform=platform, item_id=item_slug, url=resolved_url)
    adapter = get_adapter(platform)
    result = adapter(resolved_url, out_dir, opts, result)

    # [2/3] Unified local ffmpeg post-processing
    print("[2/3] Local post-processing (audio / sheets / frames / subtitles) ...")
    video_path = result["saved_files"].get("video")
    live_videos = result["saved_files"].get("live_videos") or []
    need_frames = bool(opts.shots > 0 or opts.fps > 0 or opts.scene > 0)

    if opts.audio and not result["saved_files"].get("audio"):
        aud_target = os.path.join(out_dir, "audio.mp3")
        extracted = extract_audio_from_video(video_path, aud_target) if video_path else None
        if extracted:
            result["saved_files"]["audio"] = extracted
        elif (result.get("music") or {}).get("url"):
            referer = f"https://www.{platform}.com/" if platform in ("douyin", "xiaohongshu", "kuaishou") else None
            if download_from_candidates([result["music"]["url"]], aud_target, kind="audio", referer=referer):
                result["saved_files"]["audio"] = aud_target

    if opts.sheet:
        if video_path:
            sheets = make_adaptive_contact_sheets(
                video_path,
                out_dir,
                prefix="sheet",
                tiles=16,
                cols=4,
                tile_width=360,
                segment_sec=opts.segment_sec,
                max_sheets=opts.max_sheets,
            )
            result["saved_files"]["sheets"].extend(sheets)
        for lv_p in live_videos:
            stem = os.path.splitext(os.path.basename(lv_p))[0]
            sp = os.path.join(out_dir, f"{stem}_sheet.jpg")
            res_s = make_contact_sheet(lv_p, sp, tiles=6, cols=3, tile_width=360)
            if res_s:
                result["saved_files"]["sheets"].append(res_s)

    if need_frames:
        if video_path:
            result["saved_files"]["shots"].extend(
                extract_frames_ffmpeg(
                    video_path,
                    out_dir,
                    prefix="shot",
                    shots=opts.shots,
                    fps=opts.fps,
                    scene=opts.scene,
                    max_shots=opts.max_shots,
                )
            )
        elif live_videos:
            for lv_p in live_videos:
                stem = os.path.splitext(os.path.basename(lv_p))[0]
                result["saved_files"]["shots"].extend(
                    extract_frames_ffmpeg(
                        lv_p,
                        out_dir,
                        prefix=f"{stem}_shot",
                        shots=opts.shots,
                        fps=opts.fps,
                        scene=opts.scene,
                        max_shots=opts.max_shots,
                    )
                )

    if opts.transcribe and (opts.force_transcribe or not result.get("has_subtitles")):
        aud_p = result["saved_files"].get("audio")
        if aud_p:
            tr_p, tr_warn = transcribe_audio_whisper(
                aud_p,
                os.path.join(out_dir, "transcript.txt"),
                model_name_or_path=opts.whisper_model or None,
                language=opts.whisper_lang or None,
                verify=opts.verify_whisper,
            )
            if tr_p:
                result["saved_files"]["transcript"] = tr_p
            if tr_warn:
                result["warnings"].append(tr_warn)

    # [3/3] Write unified manifest
    info_path = os.path.join(out_dir, "info.json")
    with open(info_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"[3/3] Done -> {out_dir}")
    print(f"  type       : {result['content_type']} | duration: {result['duration_sec']}s | images: {result['image_count']} | live: {result['live_count']}")
    if result.get("author") or result.get("title"):
        print(f"  author     : {result.get('author', '')} | title: {(result.get('title') or '')[:70]}")
    print(f"  info.json  : {info_path}")
    sf = result["saved_files"]
    if sf.get("video"):
        print(f"  video      : {sf['video']}")
    if sf.get("images"):
        print(f"  images     : {len(sf['images'])} -> {sf['images'][0]} .. {sf['images'][-1]}")
    if sf.get("live_videos"):
        print(f"  live       : {len(sf['live_videos'])} -> {sf['live_videos'][0]} .. {sf['live_videos'][-1]}")
    if sf.get("audio"):
        print(f"  audio      : {sf['audio']}")
    if sf.get("subtitles"):
        print(f"  subtitles  : {sf['subtitles']}")
    if sf.get("danmaku"):
        print(f"  danmaku    : {sf['danmaku']}")
    if sf.get("comments"):
        print(f"  comments   : {sf['comments']} ({result['comment_count']} items)")
    if sf.get("transcript"):
        print(f"  transcript : {sf['transcript']}")
    if sf.get("sheets"):
        print(f"  sheets     : {len(sf['sheets'])} -> {', '.join(sf['sheets'])}")
    if sf.get("shots"):
        print(f"  shots      : {len(sf['shots'])} -> {sf['shots'][0]} .. {sf['shots'][-1]}")
    if result["warnings"]:
        print("  warnings   :")
        for w in result["warnings"]:
            print(f"    - {w}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

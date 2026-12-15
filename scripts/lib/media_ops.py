#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local ffmpeg processing: audio extraction, adaptive contact sheets, frame extraction, subtitles, danmaku, Whisper."""

import glob
import json
import math
import os
import re
import subprocess
import xml.etree.ElementTree as ET

from .common import find_bin, is_valid_audio, probe_video, safe_remove


def extract_audio_from_video(video_path, out_mp3):
    """Extract true audio stream from video via ffmpeg. Returns output path or None."""
    ff = find_bin("ffmpeg")
    if not ff:
        return None
    ok, _, has_audio, _ = probe_video(video_path)
    if not ok or not has_audio:
        return None
    r = subprocess.run(
        [ff, "-y", "-i", video_path, "-vn", "-c:a", "libmp3lame", "-q:a", "2", out_mp3],
        capture_output=True,
        text=True,
        timeout=180,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode == 0 and is_valid_audio(out_mp3):
        return out_mp3
    safe_remove(out_mp3)

    out_m4a = os.path.splitext(out_mp3)[0] + ".m4a"
    r2 = subprocess.run(
        [ff, "-y", "-i", video_path, "-vn", "-c:a", "aac", "-b:a", "192k", out_m4a],
        capture_output=True,
        text=True,
        timeout=180,
        encoding="utf-8",
        errors="replace",
    )
    if r2.returncode == 0 and is_valid_audio(out_m4a):
        return out_m4a
    safe_remove(out_m4a)
    return None


def _clear_glob(pattern):
    for p in glob.glob(pattern):
        safe_remove(p)


def extract_frames_ffmpeg(
    video_path,
    out_dir,
    prefix="shot",
    shots=0,
    fps=0.0,
    scene=0.0,
    max_shots=60,
):
    """Extract frames locally via ffmpeg using fps, scene detection, or uniform N-shot sampling."""
    ff = find_bin("ffmpeg")
    if not ff:
        return []
    ok, dur, _, _ = probe_video(video_path)
    if not ok:
        return []

    pattern = os.path.join(out_dir, f"{prefix}%02d.jpg")
    glob_pat = os.path.join(out_dir, f"{prefix}[0-9]*.jpg")
    _clear_glob(glob_pat)

    if fps and fps > 0:
        subprocess.run(
            [
                ff,
                "-y",
                "-i",
                video_path,
                "-vf",
                f"fps={fps}",
                "-frames:v",
                str(max_shots),
                "-q:v",
                "2",
                pattern,
            ],
            capture_output=True,
            text=True,
            timeout=240,
            encoding="utf-8",
            errors="replace",
        )
        return sorted(glob.glob(glob_pat))

    if scene and scene > 0:
        subprocess.run(
            [
                ff,
                "-y",
                "-i",
                video_path,
                "-vf",
                f"select='eq(n,0)+gt(scene,{scene})'",
                "-vsync",
                "vfr",
                "-frames:v",
                str(max_shots),
                "-q:v",
                "2",
                pattern,
            ],
            capture_output=True,
            text=True,
            timeout=240,
            encoding="utf-8",
            errors="replace",
        )
        found = sorted(glob.glob(glob_pat))
        if len(found) >= 3 or dur <= 2.0:
            return found
        _clear_glob(glob_pat)
        shots = shots if shots and shots > 0 else 8

    if shots and shots > 0:
        for k in range(shots):
            if shots == 1:
                t = 0.0
            else:
                t = round(dur * (k / (shots - 1)) * 0.96, 3)
            if dur > 0.1:
                t = min(t, max(0.0, round(dur - 0.05, 3)))
            else:
                t = 0.0
            out_p = os.path.join(out_dir, f"{prefix}{k + 1:02d}.jpg")
            subprocess.run(
                [ff, "-y", "-ss", str(t), "-i", video_path, "-frames:v", "1", "-q:v", "2", out_p],
                capture_output=True,
                text=True,
                timeout=60,
                encoding="utf-8",
                errors="replace",
            )
        return sorted(glob.glob(glob_pat))

    return []


def find_font_escaped():
    """Find a cross-platform monospace/sans font escaped for ffmpeg drawtext."""
    cands = [
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ]
    for fp in cands:
        if os.path.isfile(fp):
            return fp.replace("\\", "/").replace(":", r"\:")
    return None


def make_contact_sheet(
    video_path,
    out_path,
    tiles=16,
    cols=4,
    tile_width=360,
    start_sec=0.0,
    seg_dur=None,
):
    """Generate a tiled contact sheet (with absolute timestamp overlay when font works) via ffmpeg."""
    ff = find_bin("ffmpeg")
    if not ff:
        return None
    ok, total_dur, _, _ = probe_video(video_path)
    if not ok:
        return None

    dur = seg_dur if (seg_dur is not None and seg_dur > 0) else max(0.0, total_dur - start_sec)
    if dur <= 0:
        dur = max(total_dur, 0.5)

    actual_tiles = min(tiles, max(4, int(round(dur * 2)))) if dur > 0 else tiles
    rows = max(1, math.ceil(actual_tiles / max(1, cols)))
    fps_val = actual_tiles / max(dur, 0.5)

    seek_args = []
    if start_sec and start_sec > 0:
        seek_args.extend(["-ss", f"{start_sec:.3f}"])
    if seg_dur and seg_dur > 0:
        seek_args.extend(["-t", f"{seg_dur:.3f}"])

    font_esc = find_font_escaped()
    if font_esc:
        # Burn absolute video timestamp using pts+offset
        offset = float(start_sec or 0.0)
        ts_expr = f"%{{pts\\:hms\\:{offset:.3f}}}" if offset > 0 else "%{pts\\:hms}"
        vf_ts = (
            f"fps={fps_val:.6f},scale={tile_width}:-2,"
            f"drawtext=fontfile='{font_esc}':text='{ts_expr}':x=8:y=8:"
            f"fontsize=18:fontcolor=white:box=1:boxcolor=black@0.55,"
            f"tile={cols}x{rows}"
        )
        r = subprocess.run(
            [ff, "-y", *seek_args, "-i", video_path, "-vf", vf_ts, "-frames:v", "1", "-q:v", "2", out_path],
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 1024:
            return out_path
        safe_remove(out_path)

    vf_plain = f"fps={fps_val:.6f},scale={tile_width}:-2,tile={cols}x{rows}"
    r2 = subprocess.run(
        [ff, "-y", *seek_args, "-i", video_path, "-vf", vf_plain, "-frames:v", "1", "-q:v", "2", out_path],
        capture_output=True,
        text=True,
        timeout=180,
        encoding="utf-8",
        errors="replace",
    )
    if r2.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 1024:
        return out_path
    safe_remove(out_path)
    return None


def make_adaptive_contact_sheets(
    video_path,
    out_dir,
    prefix="sheet",
    tiles=16,
    cols=4,
    tile_width=360,
    segment_sec=180.0,
    max_sheets=6,
):
    """Generate 1 sheet for short/medium videos or evenly split multi-page sheets for long videos."""
    ok, dur, _, _ = probe_video(video_path)
    if not ok:
        return []

    if dur <= segment_sec or segment_sec <= 0:
        out_p = os.path.join(out_dir, f"{prefix}_01.jpg")
        res = make_contact_sheet(video_path, out_p, tiles=tiles, cols=cols, tile_width=tile_width)
        return [res] if res else []

    n = min(max(1, max_sheets), max(1, math.ceil(dur / segment_sec)))
    slice_len = dur / n
    sheets = []
    for idx in range(n):
        start_s = idx * slice_len
        out_p = os.path.join(out_dir, f"{prefix}_{idx + 1:02d}.jpg")
        res = make_contact_sheet(
            video_path,
            out_p,
            tiles=tiles,
            cols=cols,
            tile_width=tile_width,
            start_sec=start_s,
            seg_dur=slice_len,
        )
        if res:
            sheets.append(res)
    return sheets


def _fmt_sec(seconds):
    s = max(0, int(round(seconds)))
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def _parse_ts_to_sec(ts_str):
    parts = ts_str.replace(",", ".").strip().split(":")
    try:
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
    except ValueError:
        return 0.0
    return 0.0


def _clean_sub_text(text):
    t = re.sub(r"<[^>]+>", "", text or "")
    t = re.sub(r"\{[^}]+\}", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def parse_subtitle_file(path):
    """Parse .srt, .vtt, .ass, or .json3 into deduplicated [(timestamp_str, text), ...]."""
    if not path or not os.path.isfile(path):
        return []
    ext = os.path.splitext(path)[1].lower()
    with open(path, encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    entries = []

    if ext == ".json3":
        try:
            data = json.loads(raw)
            for ev in data.get("events") or []:
                segs = ev.get("segs") or []
                txt = _clean_sub_text("".join(sg.get("utf8", "") for sg in segs))
                if txt:
                    entries.append((_fmt_sec((ev.get("tStartMs") or 0) / 1000.0), txt))
        except Exception:
            return []
    elif ext == ".ass":
        for line in raw.splitlines():
            if not line.startswith("Dialogue:"):
                continue
            parts = line.split(",", 9)
            if len(parts) >= 10:
                ts = _fmt_sec(_parse_ts_to_sec(parts[1]))
                txt = _clean_sub_text(parts[9].replace("\\N", " ").replace("\\n", " "))
                if txt:
                    entries.append((ts, txt))
    else:
        # SRT / VTT
        blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if not lines or lines[0].upper().startswith("WEBVTT") or lines[0].startswith("NOTE"):
                continue
            ts_line = None
            text_lines = []
            for ln in lines:
                if "-->" in ln:
                    ts_line = ln
                elif ts_line is not None:
                    text_lines.append(ln)
            if not ts_line:
                continue
            start_part = ts_line.split("-->")[0].strip().split()[0]
            ts = _fmt_sec(_parse_ts_to_sec(start_part))
            txt = _clean_sub_text(" ".join(text_lines))
            if txt:
                entries.append((ts, txt))

    deduped = []
    for ts, txt in entries:
        if deduped and deduped[-1][1] == txt:
            continue
        deduped.append((ts, txt))
    return deduped


def write_clean_subtitles(raw_paths, out_txt):
    """Select the best subtitle track and write normalized '[MM:SS] text' lines to out_txt."""
    cands = [p for p in (raw_paths or []) if os.path.isfile(p) and not p.lower().endswith(".xml")]
    if not cands:
        return None

    lang_priority = ("zh-hans", "zh-cn", "zh-tw", "zh", "en", "ja")

    def rank(p):
        name = os.path.basename(p).lower()
        lang_score = len(lang_priority) + 1
        for i, code in enumerate(lang_priority):
            if f".{code}." in name:
                lang_score = i
                break
        ext_score = 0 if name.endswith(".srt") else (1 if name.endswith(".vtt") else 2)
        return (lang_score, ext_score, -os.path.getsize(p))

    cands.sort(key=rank)
    for best in cands:
        entries = parse_subtitle_file(best)
        if entries:
            with open(out_txt, "w", encoding="utf-8") as f:
                for ts, txt in entries:
                    f.write(f"[{ts}] {txt}\n")
            return out_txt
    return None


def parse_bilibili_danmaku(xml_path, out_txt, max_lines=120):
    """Extract timestamped danmaku lines from Bilibili XML file into a concise readable file."""
    if not xml_path or not os.path.isfile(xml_path):
        return None
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception:
        return None

    items = []
    for d in root.findall(".//d"):
        p_attr = d.attrib.get("p", "")
        txt = re.sub(r"\s+", " ", (d.text or "")).strip()
        if not txt or not p_attr:
            continue
        try:
            t_sec = float(p_attr.split(",")[0])
        except ValueError:
            t_sec = 0.0
        items.append((t_sec, txt))

    if not items:
        return None

    items.sort(key=lambda x: x[0])
    # Deduplicate consecutive/spam identical texts while preserving chronological spread
    filtered = []
    seen_recent = {}
    for t_sec, txt in items:
        last_t = seen_recent.get(txt)
        if last_t is not None and (t_sec - last_t) < 10.0:
            continue
        seen_recent[txt] = t_sec
        filtered.append((t_sec, txt))

    if len(filtered) > max_lines:
        step = len(filtered) / max_lines
        filtered = [filtered[int(i * step)] for i in range(max_lines)]

    with open(out_txt, "w", encoding="utf-8") as f:
        for t_sec, txt in filtered:
            f.write(f"[{_fmt_sec(t_sec)}] {txt}\n")
    return out_txt


def transcribe_audio_whisper(
    audio_path,
    out_txt,
    model_name_or_path=None,
    language=None,
    verify=False,
):
    """Optionally transcribe audio locally using faster-whisper with optional 3-pass verification."""
    if not audio_path or not os.path.isfile(audio_path):
        return (None, "No audio file available for Whisper transcription.")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return (None, "faster-whisper is not installed; skipping local transcription.")

    model_src = model_name_or_path or os.environ.get("WHISPER_MODEL_PATH") or "small"
    try:
        model = WhisperModel(model_src, device="cpu", compute_type="int8")
        kwargs = {"beam_size": 5, "vad_filter": True}
        if language:
            kwargs["language"] = language
        segs, info = model.transcribe(audio_path, **kwargs)
        pass1 = [
            (s.start, s.end, s.text.strip(), getattr(s, "no_speech_prob", 0.0))
            for s in segs
            if s.text and s.text.strip()
        ]
    except Exception as e:
        return (None, f"Whisper transcription failed ({model_src}): {e}")

    lines = [
        f"# language={getattr(info, 'language', 'unknown')} "
        f"prob={getattr(info, 'language_probability', 0.0):.2f} model={model_src}"
    ]
    for st, ed, txt, nsp in pass1:
        lines.append(f"[{_fmt_sec(st)}-{_fmt_sec(ed)}] (no_speech={nsp:.2f}) {txt}")

    if verify:
        for label, extra in [
            ("pass2_no_vad", {"vad_filter": False, "condition_on_previous_text": False, "temperature": 0.0}),
            ("pass3_beam1", {"beam_size": 1, "vad_filter": True}),
        ]:
            if language:
                extra["language"] = language
            try:
                segs_x, _ = model.transcribe(audio_path, **extra)
                lines.append(f"\n## {label}")
                for s in segs_x:
                    if s.text and s.text.strip():
                        lines.append(f"[{_fmt_sec(s.start)}-{_fmt_sec(s.end)}] {s.text.strip()}")
            except Exception as e:
                lines.append(f"\n## {label} failed: {e}")

    with open(out_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return (out_txt, None)

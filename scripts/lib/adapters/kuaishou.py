#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Kuaishou (快手) adapter using fast mobile SSR window.INIT_STATE + browser/yt-dlp fallback."""

import json
import os
import re
import subprocess
import urllib.request

from ..browser import AgentBrowser, detect_gate, json_unwrap
from ..common import (
    UA_IOS,
    download_from_candidates,
    find_bin,
    probe_video,
    resolve_redirect,
)

JS_KS_DETAIL = r"""
(() => {
  const uniq = (arr) => {
    const out = [], seen = new Set();
    for (const u of (arr || [])) {
      if (typeof u === 'string' && u && !seen.has(u)) { seen.add(u); out.push(u); }
    }
    return out;
  };
  try {
    let photo = null;
    const initState = window.INIT_STATE || window.__INITIAL_STATE__ || {};
    for (const k of Object.keys(initState)) {
      const v = initState[k];
      if (v && typeof v === 'object' && v.photo && typeof v.photo === 'object') {
        photo = v.photo;
        break;
      }
    }
    if (!photo) {
      const apollo = window.__APOLLO_STATE__ || {};
      const clients = apollo.defaultClient || {};
      for (const k of Object.keys(clients)) {
        const val = clients[k];
        if (val && typeof val === 'object' && (val.photoUrl || val.manifest || val.atlas || val.caption)) {
          photo = val;
          if (val.photoUrl || val.manifest || val.atlas) break;
        }
      }
    }

    const videoUrls = [];
    if (photo && Array.isArray(photo.mainMvUrls)) {
      for (const u of photo.mainMvUrls) {
        if (u && u.url) videoUrls.push(u.url);
      }
    }
    if (photo && photo.photoUrl) videoUrls.push(photo.photoUrl);
    if (photo && Array.isArray(photo.photoH265Url)) videoUrls.push(...photo.photoH265Url);
    if (photo && photo.manifest && Array.isArray(photo.manifest.adaptationSet)) {
      for (const aset of photo.manifest.adaptationSet) {
        const reps = Array.isArray(aset.representation) ? aset.representation : [];
        const sorted = [...reps].sort((a, b) => (b.maxBitrate || b.avgBitrate || 0) - (a.maxBitrate || a.avgBitrate || 0));
        for (const r of sorted) {
          if (r && r.url) videoUrls.push(r.url);
          if (r && Array.isArray(r.backupUrl)) videoUrls.push(...r.backupUrl);
        }
      }
    }

    const atlasUrls = [];
    const atlas = (photo && (photo.atlas || (photo.ext_params && photo.ext_params.atlas))) || null;
    if (atlas && Array.isArray(atlas.list)) {
      const cdn = (Array.isArray(atlas.cdn) && atlas.cdn[0]) || 'tx2.a.kwimgs.com';
      for (const path of atlas.list) {
        if (!path) continue;
        atlasUrls.push(path.startsWith('http') ? path : `https://${cdn}${path.startsWith('/') ? '' : '/'}${path}`);
      }
    }

    if (videoUrls.length === 0) {
      for (const v of document.querySelectorAll('video')) {
        if (v.currentSrc && !v.currentSrc.startsWith('blob:')) videoUrls.push(v.currentSrc);
        if (v.src && !v.src.startsWith('blob:')) videoUrls.push(v.src);
      }
    }

    let musicUrl = '';
    if (photo && photo.soundTrack && Array.isArray(photo.soundTrack.audioUrls)) {
      const first = photo.soundTrack.audioUrls[0];
      musicUrl = (first && first.url) || (typeof first === 'string' ? first : '');
    }

    const comments = [...document.querySelectorAll('.comment-item, .comment-content')].slice(0, 20).map(el => ({
      author: (el.querySelector('.author-name, .user-name')?.textContent || '').trim(),
      text: (el.querySelector('.comment-text, .content')?.textContent || el.textContent || '').trim(),
      digg_count: 0
    })).filter(c => c.text);

    const caption = (photo && (photo.caption || photo.title)) || document.title || '';
    const durSec = Number(((photo && photo.duration) || 0) / 1000.0);
    const hasContent = Boolean(videoUrls.length > 0 || atlasUrls.length > 0);
    return JSON.stringify({
      ok: hasContent,
      id: (photo && (photo.photoId || photo.id)) || '',
      author: (photo && photo.userName) || '',
      title: caption.slice(0, 80),
      desc: caption,
      content_type: atlasUrls.length > 0 && videoUrls.length === 0 ? 'images' : 'video',
      duration_sec: durSec,
      video_urls: uniq(videoUrls),
      images: uniq(atlasUrls),
      music_url: musicUrl,
      comments,
      page_text: (document.body && document.body.innerText || '').slice(0, 600)
    });
  } catch (e) {
    return JSON.stringify({
      ok: false,
      error: String(e),
      page_text: (document.body && document.body.innerText || '').slice(0, 600)
    });
  }
})()
"""


def _uniq(seq):
    out = []
    seen = set()
    for x in (seq or []):
        if isinstance(x, str) and x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _parse_init_state_html(html):
    """Parse Kuaishou mobile SSR window.INIT_STATE JSON into unified info dict."""
    if not html:
        return {}
    m = re.search(r"window\.INIT_STATE\s*=\s*(\{.*?\})\s*</script>", html, re.S)
    if not m:
        return {}
    try:
        state = json.loads(m.group(1))
    except Exception:
        return {}
    if not isinstance(state, dict):
        return {}

    photo = None
    section = None
    comments_raw = []
    for _, val in state.items():
        if not isinstance(val, dict):
            continue
        if isinstance(val.get("photo"), dict) and not photo:
            section = val
            photo = val["photo"]
        for ck in ("hotComments", "comments"):
            if isinstance(val.get(ck), list) and val[ck]:
                comments_raw.extend(val[ck])

    if not photo:
        return {}

    video_urls = []
    for item in photo.get("mainMvUrls") or []:
        if isinstance(item, dict) and item.get("url"):
            video_urls.append(item["url"])
    if photo.get("photoUrl"):
        video_urls.append(photo["photoUrl"])

    manifest = photo.get("manifest")
    if isinstance(manifest, dict):
        for aset in manifest.get("adaptationSet") or []:
            reps = list((aset or {}).get("representation") or [])
            reps.sort(key=lambda r: (r.get("maxBitrate") or r.get("avgBitrate") or 0), reverse=True)
            for rep in reps:
                if not isinstance(rep, dict):
                    continue
                if rep.get("url"):
                    video_urls.append(rep["url"])
                for bu in rep.get("backupUrl") or []:
                    video_urls.append(bu)

    h265 = photo.get("photoH265Url")
    if isinstance(h265, str):
        video_urls.append(h265)
    elif isinstance(h265, list):
        video_urls.extend(h265)

    atlas_urls = []
    atlas = photo.get("atlas")
    if not isinstance(atlas, dict):
        ext_p = photo.get("ext_params")
        if isinstance(ext_p, dict) and isinstance(ext_p.get("atlas"), dict):
            atlas = ext_p["atlas"]
    if isinstance(atlas, dict) and isinstance(atlas.get("list"), list):
        cdns = atlas.get("cdn") or []
        cdn = cdns[0] if cdns else "tx2.a.kwimgs.com"
        for p in atlas["list"]:
            if not isinstance(p, str) or not p:
                continue
            if p.startswith("http"):
                atlas_urls.append(p)
            else:
                atlas_urls.append(f"https://{cdn}{'' if p.startswith('/') else '/'}{p}")

    video_urls = _uniq(video_urls)
    atlas_urls = _uniq(atlas_urls)

    sound = photo.get("soundTrack") if isinstance(photo.get("soundTrack"), dict) else {}
    music_url = ""
    music_title = sound.get("name") or sound.get("title") or ""
    music_author = sound.get("artist") or ""
    for au in sound.get("audioUrls") or []:
        if isinstance(au, dict) and au.get("url"):
            music_url = au["url"]
            break
        if isinstance(au, str) and au:
            music_url = au
            break

    comments = []
    for c in comments_raw:
        if not isinstance(c, dict):
            continue
        txt = (c.get("content") or c.get("text") or "").strip()
        if not txt:
            continue
        comments.append({
            "author": c.get("authorName") or (c.get("user") or {}).get("userName") or "",
            "text": txt,
            "digg_count": int(c.get("likedCount") or c.get("diggCount") or 0),
        })

    caption = photo.get("caption") or photo.get("title") or ""
    tags = _uniq(re.findall(r"#([^\s#]+)", caption))
    dur_sec = round(float(photo.get("duration") or 0) / 1000.0, 2)

    return {
        "ok": bool(video_urls or atlas_urls),
        "id": photo.get("photoId") or photo.get("id") or "",
        "author": photo.get("userName") or "",
        "title": caption[:80],
        "desc": caption,
        "tags": tags,
        "content_type": "images" if (atlas_urls and not video_urls) else "video",
        "duration_sec": dur_sec,
        "video_urls": video_urls,
        "images": atlas_urls,
        "music_title": music_title,
        "music_author": music_author,
        "music_url": music_url,
        "comments": comments,
        "counts": (section or {}).get("counts") or {},
    }


def _fetch_mobile_ssr_state(url):
    """Fetch Kuaishou mobile share page HTML directly with iPhone UA and parse INIT_STATE."""
    html = ""
    curl_bin = find_bin("curl")
    if curl_bin:
        try:
            r = subprocess.run(
                [curl_bin, "-s", "-L", "-A", UA_IOS, url],
                capture_output=True,
                text=True,
                timeout=45,
                encoding="utf-8",
                errors="replace",
            )
            if r.returncode == 0 and r.stdout:
                html = r.stdout
        except Exception:
            pass

    if not html:
        req = urllib.request.Request(url, headers={"User-Agent": UA_IOS})
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                html = resp.read().decode("utf-8", errors="replace")
        except Exception:
            html = ""

    return _parse_init_state_html(html)


def run_kuaishou(target_url, out_dir, opts, result):
    eff_url = resolve_redirect(target_url, ua=UA_IOS, timeout=60) or target_url
    result["url"] = eff_url
    m_id = re.search(r"/(?:short-video|fw/photo|photo)/([0-9A-Za-z_-]+)", eff_url)
    if m_id:
        result["id"] = m_id.group(1)

    need_frames = bool(opts.shots > 0 or opts.fps > 0 or opts.scene > 0)

    # 1. Fast primary path: mobile SSR HTML window.INIT_STATE
    info = _fetch_mobile_ssr_state(eff_url)
    if not info.get("ok") and eff_url != target_url:
        info = _fetch_mobile_ssr_state(target_url)

    # 2. Browser fallback only if mobile SSR lacked media URLs
    if not info.get("ok"):
        with AgentBrowser(profile=opts.profile) as br:
            br.open(eff_url)
            br.wait(2000)
            b_info = json_unwrap(br.eval(JS_KS_DETAIL)) or {}
            if isinstance(b_info, dict) and b_info.get("ok"):
                info = b_info
            elif isinstance(b_info, dict):
                gate = detect_gate(b_info.get("page_text") or "")
                if gate:
                    result["warnings"].append(
                        f"Kuaishou gate detected ({gate}). Pass --profile <browser_profile> or retry later."
                    )

    result["ok"] = bool(info.get("ok"))
    if info.get("id"):
        result["id"] = info["id"]
    result["author"] = info.get("author") or ""
    result["title"] = info.get("title") or ""
    result["desc"] = info.get("desc") or ""
    result["tags"] = info.get("tags") or []
    result["content_type"] = info.get("content_type") or "video"
    result["duration_sec"] = float(info.get("duration_sec") or 0.0)
    imgs = info.get("images") or []
    result["image_count"] = len(imgs)
    if info.get("music_url") or info.get("music_title"):
        result["music"] = {
            "title": info.get("music_title") or "",
            "author": info.get("music_author") or "",
            "duration_sec": 0.0,
            "url": info.get("music_url") or "",
        }
    result["raw_detail"] = info

    if opts.comments > 0 and info.get("comments"):
        c_list = info["comments"][: int(opts.comments)]
        c_path = os.path.join(out_dir, "comments.json")
        with open(c_path, "w", encoding="utf-8") as cf:
            json.dump(c_list, cf, ensure_ascii=False, indent=2)
        result["saved_files"]["comments"] = c_path
        result["comment_count"] = len(c_list)

    if imgs and (opts.image or opts.all):
        for idx, u in enumerate(imgs, 1):
            ip = os.path.join(out_dir, f"image{idx:02d}.jpg")
            ok_img = download_from_candidates([u], ip, kind="image", referer="https://www.kuaishou.com/")
            if not ok_img:
                ok_img = download_from_candidates([u], ip, kind="image", referer=None)
            if ok_img:
                result["saved_files"]["images"].append(ip)

    want_video = result["content_type"] == "video" and (
        opts.video or opts.sheet or opts.audio or need_frames or opts.transcribe
    )
    if want_video:
        vp = os.path.join(out_dir, "video.mp4")
        ytdlp_args = []
        if opts.cookies:
            ytdlp_args.extend(["--cookies", opts.cookies])
        elif opts.cookies_from_browser:
            ytdlp_args.extend(["--cookies-from-browser", opts.cookies_from_browser])

        ok_v = download_from_candidates(
            info.get("video_urls") or [],
            vp,
            kind="video",
            referer="https://www.kuaishou.com/",
            fallback_ytdlp_url=eff_url,
            ytdlp_extra_args=ytdlp_args,
        )
        if not ok_v and info.get("video_urls"):
            ok_v = download_from_candidates(info.get("video_urls") or [], vp, kind="video", referer=None)

        if ok_v:
            result["ok"] = True
            result["saved_files"]["video"] = vp
            _, vdur, _, _ = probe_video(vp)
            if vdur > 0:
                result["duration_sec"] = round(vdur, 2)
        else:
            result["warnings"].append("Failed to download Kuaishou video stream.")

    return result

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Douyin (抖音) adapter using agent-browser + official detail/comment APIs."""

import base64
import json
import os
import re

from ..browser import AgentBrowser, detect_gate, json_unwrap
from ..common import (
    UA_IOS,
    download_from_candidates,
    probe_video,
    resolve_redirect,
)

JS_CLEAN_LOGIN = r"""
(() => {
  const t = [...document.querySelectorAll('div,span,h1,p')]
    .find(e => (e.textContent || '').trim() === 'Log in to Douyin');
  if (!t) return 'no-login';
  let el = t, target = null;
  while (el && el !== document.body) {
    if (getComputedStyle(el).position === 'fixed') target = el;
    el = el.parentElement;
  }
  if (!target) return 'no-fixed';
  target.remove();
  return 'removed-login';
})()
"""

JS_CLEAN_GUIDE = r"""
(() => {
  let n = 0;
  const b = [...document.querySelectorAll('button,div,span')]
    .find(e => (e.textContent || '').trim() === '我知道了');
  if (b) { b.click(); n++; }
  document.querySelectorAll('div').forEach(el => {
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (cs.position === 'fixed' && r.width > innerWidth * 0.3 && r.height > innerHeight * 0.3
        && (el.textContent || '').includes('查看更多推荐视频')) { el.remove(); n++; }
  });
  return 'cleaned:' + n;
})()
"""

JS_DETAIL = r"""
(async () => {
  const id = window.__DY_ID__;
  const uniq = (arr) => {
    const out = [], seen = new Set();
    for (const u of (arr || [])) {
      if (typeof u === 'string' && u && !seen.has(u)) { seen.add(u); out.push(u); }
    }
    return out;
  };
  const collectVideoUrls = (vid) => {
    if (!vid) return [];
    const list = [];
    if (vid.play_addr_h264 && Array.isArray(vid.play_addr_h264.url_list)) {
      list.push(...vid.play_addr_h264.url_list);
    }
    const brs = Array.isArray(vid.bit_rate) ? [...vid.bit_rate] : [];
    const h264 = brs.filter(b => !b.is_h265).sort((a, b) => {
      const ra = ((a.play_addr && a.play_addr.width) || 0) * ((a.play_addr && a.play_addr.height) || 0);
      const rb = ((b.play_addr && b.play_addr.width) || 0) * ((b.play_addr && b.play_addr.height) || 0);
      return rb - ra || (b.bit_rate || 0) - (a.bit_rate || 0);
    });
    for (const b of h264) {
      if (b.play_addr && Array.isArray(b.play_addr.url_list)) list.push(...b.play_addr.url_list);
    }
    if (vid.play_addr && Array.isArray(vid.play_addr.url_list)) {
      list.push(...vid.play_addr.url_list);
    }
    const rest = brs.filter(b => b.is_h265).sort((a, b) => (b.bit_rate || 0) - (a.bit_rate || 0));
    for (const b of rest) {
      if (b.play_addr && Array.isArray(b.play_addr.url_list)) list.push(...b.play_addr.url_list);
    }
    return uniq(list);
  };
  try {
    const r = await fetch('/aweme/v1/web/aweme/detail/?aweme_id=' + id + '&aid=6383&device_platform=webapp',
                          { credentials: 'include' });
    const j = await r.json();
    const d = j.aweme_detail || {};
    const v = d.video || {};
    const pa = collectVideoUrls(v);
    const m = d.music || {};
    const mu = uniq((m.play_url || {}).url_list || []);
    const rawImgs = Array.isArray(d.images) ? d.images : [];
    const images_detail = rawImgs.map((img, idx) => {
      const urls = uniq(img.url_list || []);
      const vurls = collectVideoUrls(img.video);
      const clipType = img.clip_type || 0;
      const vdur = (img.video && img.video.duration) || 0;
      return {
        index: idx + 1,
        width: img.width || 0,
        height: img.height || 0,
        clip_type: clipType,
        urls,
        video_duration: vdur,
        video_urls: vurls,
        is_live: Boolean(vurls.length > 0)
      };
    });
    const imgs = images_detail.map(x => x.urls[0] || '');
    const live_count = images_detail.filter(x => x.is_live).length;
    const content_type = images_detail.length > 0
      ? (live_count > 0 ? 'live_photo' : 'images')
      : 'video';
    const tags = Array.isArray(d.text_extra)
      ? d.text_extra.map(t => t.hashtag_name).filter(Boolean)
      : [];
    return JSON.stringify({
      ok: j.status_code === 0,
      author: (d.author && d.author.nickname) || '',
      author_uid: (d.author && d.author.uid) || '',
      desc: d.desc || '',
      tags,
      aweme_type: d.aweme_type,
      content_type,
      video_duration: v.duration || 0,
      image_count: images_detail.length,
      live_count,
      images: imgs,
      images_detail,
      music_title: m.title || '',
      music_author: m.author || '',
      music_duration: m.duration || 0,
      music_url: mu[0] || '',
      play_urls: pa
    });
  } catch (e) {
    return JSON.stringify({ ok: false, error: String(e), page_text: (document.body && document.body.innerText || '').slice(0, 600) });
  }
})()
"""

JS_COMMENTS = r"""
(async () => {
  const id = window.__DY_ID__;
  const count = window.__DY_COMMENT_COUNT__ || 20;
  try {
    const r = await fetch(
      `/aweme/v1/web/comment/list/?aweme_id=${id}&cursor=0&count=${count}&aid=6383&device_platform=webapp`,
      { credentials: 'include' }
    );
    const j = await r.json();
    const list = Array.isArray(j.comments) ? j.comments : [];
    const items = list.map(c => ({
      author: (c.user && c.user.nickname) || '',
      is_author: Boolean(c.label_text === '作者' || (c.user && c.user.uid && c.user.uid === window.__DY_AUTHOR_UID__)),
      is_pinned: Boolean(c.stick_position || c.is_author_digged),
      text: c.text || '',
      digg_count: c.digg_count || 0,
      reply_count: c.reply_comment_total || 0,
      create_time: c.create_time || 0
    }));
    return JSON.stringify({ ok: j.status_code === 0, comments: items });
  } catch (e) {
    return JSON.stringify({ ok: false, error: String(e), comments: [] });
  }
})()
"""

JS_GRAB = r"""
(async () => {
  const v = [...document.querySelectorAll('video')]
    .filter(x => x.videoWidth > 0 && Number.isFinite(x.duration) && x.duration > 0.1)
    .sort((a, b) => (b.videoWidth * b.videoHeight) - (a.videoWidth * a.videoHeight) || b.duration - a.duration)[0];
  if (!v) return 'no-video';
  v.pause(); v.muted = true;
  const target = Math.min(Math.max(0, %s), Math.max(0, v.duration - 0.05));
  await new Promise(resolve => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(1); } };
    v.addEventListener('seeked', finish, { once: true });
    setTimeout(finish, 4000);
    try { v.currentTime = target; } catch (e) { finish(); }
  });
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const c = document.createElement('canvas');
  c.width = v.videoWidth || 720; c.height = v.videoHeight || 1280;
  c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
  return 'OK:' + c.toDataURL('image/jpeg', 0.9);
})()
"""


def resolve_douyin_id(target):
    s = (target or "").strip()
    if re.fullmatch(r"\d{15,22}", s):
        return s
    for pat in (
        r"[?&]modal_id=(\d{15,22})",
        r"(?:share/)?(?:video|note|slides)/(\d{15,22})",
    ):
        m = re.search(pat, s)
        if m:
            return m.group(1)

    eff = resolve_redirect(s, ua=UA_IOS, timeout=60)
    for pat in (
        r"(?:share/)?(?:video|note|slides)/(\d{15,22})",
        r"[?&]modal_id=(\d{15,22})",
        r"(\d{19})",
    ):
        m = re.search(pat, eff or "")
        if m:
            return m.group(1)
    return None


def _grab_shots_browser(br, dur_sec, shots, out_dir):
    saved = []
    for k in range(shots):
        t = 0.0 if shots == 1 else round(dur_sec * k / (shots - 1) * 0.95, 2)
        raw = br.eval(JS_GRAB % t, timeout=240)
        m = re.search(r"OK:data:image/jpeg;base64,(.+?)(?:\"|\s*$)", raw or "", re.S)
        if not m:
            continue
        b64 = re.sub(r"\s", "", m.group(1))
        try:
            data = base64.b64decode(b64)
        except Exception:
            continue
        p = os.path.join(out_dir, f"shot{k + 1:02d}.jpg")
        with open(p, "wb") as f:
            f.write(data)
        saved.append(p)
    return saved


def run_douyin(target_url, out_dir, opts, result):
    vid = resolve_douyin_id(target_url)
    if not vid:
        result["warnings"].append("Failed to resolve Douyin video/note ID.")
        return result

    result["id"] = vid
    modal_url = f"https://www.douyin.com/jingxuan?modal_id={vid}"
    result["url"] = modal_url

    need_frames = bool(opts.shots > 0 or opts.fps > 0 or opts.scene > 0)
    info = {}

    with AgentBrowser(profile=opts.profile) as br:
        br.open(modal_url)
        br.eval(JS_CLEAN_LOGIN)
        br.eval(JS_CLEAN_GUIDE)
        br.eval(f"window.__DY_ID__ = '{vid}'; 'ok'")
        info = json_unwrap(br.eval(JS_DETAIL)) or {}
        if not isinstance(info, dict):
            result["warnings"].append(f"Unexpected Douyin API payload: {str(info)[:160]}")
            info = {}

        if not info.get("ok"):
            gate = detect_gate(info.get("page_text") or "")
            if gate:
                result["warnings"].append(
                    f"Douyin gate detected ({gate}). Please verify/login in browser (--profile) and retry."
                )

        result["ok"] = bool(info.get("ok"))
        result["author"] = info.get("author") or ""
        result["desc"] = info.get("desc") or ""
        result["title"] = (info.get("desc") or "")[:80]
        result["tags"] = info.get("tags") or []
        result["content_type"] = info.get("content_type") or "video"
        result["duration_sec"] = round((info.get("video_duration") or 0) / 1000.0, 2)
        result["image_count"] = info.get("image_count") or 0
        result["live_count"] = info.get("live_count") or 0
        result["music"] = {
            "title": info.get("music_title") or "",
            "author": info.get("music_author") or "",
            "duration_sec": info.get("music_duration") or 0,
            "url": info.get("music_url") or "",
        }
        result["raw_detail"] = info

        if opts.comments > 0:
            br.eval(f"window.__DY_COMMENT_COUNT__ = {int(opts.comments)}; 'ok'")
            auid = info.get("author_uid") or ""
            br.eval(f"window.__DY_AUTHOR_UID__ = '{auid}'; 'ok'")
            c_res = json_unwrap(br.eval(JS_COMMENTS)) or {}
            c_list = c_res.get("comments") if isinstance(c_res, dict) else []
            if c_list:
                c_path = os.path.join(out_dir, "comments.json")
                with open(c_path, "w", encoding="utf-8") as cf:
                    json.dump(c_list, cf, ensure_ascii=False, indent=2)
                result["saved_files"]["comments"] = c_path
                result["comment_count"] = len(c_list)
            else:
                result["warnings"].append("Douyin comments list returned empty (login may be required for comments).")

        is_image_post = bool(result["image_count"])
        want_video = not is_image_post and (opts.video or opts.sheet or opts.audio or need_frames or opts.transcribe)

        if want_video:
            vp = os.path.join(out_dir, "video.mp4")
            ytdlp_args = []
            if opts.cookies:
                ytdlp_args.extend(["--cookies", opts.cookies])
            elif opts.cookies_from_browser:
                ytdlp_args.extend(["--cookies-from-browser", opts.cookies_from_browser])

            if download_from_candidates(
                info.get("play_urls") or [],
                vp,
                kind="video",
                referer="https://www.douyin.com/",
                fallback_ytdlp_url=modal_url,
                ytdlp_extra_args=ytdlp_args,
            ):
                result["saved_files"]["video"] = vp
                _, vdur, _, _ = probe_video(vp)
                if vdur > 0:
                    result["duration_sec"] = round(vdur, 2)
            elif opts.shots > 0 and result["duration_sec"] > 0:
                result["warnings"].append("Full video download failed; using browser canvas fallback.")
                result["saved_files"]["shots"].extend(
                    _grab_shots_browser(br, result["duration_sec"], opts.shots, out_dir)
                )

        if is_image_post and (opts.image or opts.video or opts.sheet or need_frames):
            for idx, item in enumerate(info.get("images_detail") or [], 1):
                if opts.image or opts.all:
                    ip = os.path.join(out_dir, f"image{idx:02d}.jpg")
                    if download_from_candidates(
                        item.get("urls") or [],
                        ip,
                        kind="image",
                        referer="https://www.douyin.com/",
                    ):
                        result["saved_files"]["images"].append(ip)
                vurls = item.get("video_urls") or []
                if vurls:
                    lv = os.path.join(out_dir, f"live{idx:02d}.mp4")
                    if download_from_candidates(
                        vurls,
                        lv,
                        kind="video",
                        referer="https://www.douyin.com/",
                    ):
                        result["saved_files"]["live_videos"].append(lv)

    return result

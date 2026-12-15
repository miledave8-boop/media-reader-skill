#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Xiaohongshu / RedNote adapter via agent-browser __INITIAL_STATE__ + direct media downloads."""

import json
import os
import re
import urllib.parse

from ..browser import AgentBrowser, detect_gate, json_unwrap
from ..common import (
    UA_DESKTOP,
    download_from_candidates,
    probe_video,
    resolve_redirect,
)

JS_XHS_DETAIL = r"""
(() => {
  const toHttps = (u) => (typeof u === 'string' && u.startsWith('http://')) ? 'https://' + u.slice(7) : u;
  const uniq = (arr) => {
    const out = [], seen = new Set();
    for (const raw of (arr || [])) {
      const u = toHttps(raw);
      if (typeof u === 'string' && u && !seen.has(u)) { seen.add(u); out.push(u); }
    }
    return out;
  };
  const unwrap = (v) => {
    if (!v || typeof v !== 'object') return v;
    if (v._rawValue !== undefined) return v._rawValue;
    if (v.__v_raw !== undefined) return v.__v_raw;
    if (v._value !== undefined) return v._value;
    return v;
  };
  const collectStreamUrls = (streamObj) => {
    const st = unwrap(streamObj) || {};
    const urls = [];
    for (const codecKey of ['h264', 'h265', 'av1']) {
      const list = Array.isArray(st[codecKey]) ? st[codecKey] : [];
      for (const item of list) {
        if (item && item.masterUrl) urls.push(item.masterUrl);
        if (item && Array.isArray(item.backupUrls)) urls.push(...item.backupUrls);
      }
    }
    return uniq(urls);
  };

  try {
    const state = unwrap(window.__INITIAL_STATE__) || {};
    const noteWrap = unwrap(state.note) || {};
    const detailMap = unwrap(noteWrap.noteDetailMap) || {};
    const urlMatch = location.pathname.match(/\/(?:explore|discovery\/item|note)\/([0-9a-fA-F]+)/);
    const targetId = (urlMatch && urlMatch[1]) || Object.keys(detailMap)[0] || '';
    const entry = unwrap(detailMap[targetId]) || unwrap(detailMap[Object.keys(detailMap)[0]]) || {};
    const note = unwrap(entry.note) || {};

    if (!note || (!note.noteId && !note.title && !note.desc && !Array.isArray(note.imageList))) {
      return JSON.stringify({
        ok: false,
        note_id: targetId,
        page_title: document.title || '',
        page_text: (document.body && document.body.innerText || '').slice(0, 800)
      });
    }

    const rawImgs = Array.isArray(note.imageList) ? note.imageList : [];
    const images_detail = rawImgs.map((img, idx) => {
      const i = unwrap(img) || {};
      const urls = [];
      if (i.urlDefault) urls.push(i.urlDefault);
      if (i.urlPre) urls.push(i.urlPre);
      if (i.url) urls.push(i.url);
      if (Array.isArray(i.infoList)) {
        for (const info of i.infoList) {
          if (info && info.url) urls.push(info.url);
        }
      }
      const vurls = collectStreamUrls(i.stream);
      return {
        index: idx + 1,
        width: i.width || 0,
        height: i.height || 0,
        urls: uniq(urls),
        video_urls: vurls,
        is_live: Boolean(vurls.length > 0)
      };
    });

    const videoObj = unwrap(note.video) || {};
    const mediaObj = unwrap(videoObj.media) || {};
    let video_urls = collectStreamUrls(mediaObj.stream);
    const originKey = (unwrap(videoObj.consumer) || {}).originVideoKey || '';
    if (originKey) {
      video_urls = uniq([...video_urls, `https://sns-video-bd.xhscdn.com/${originKey}`]);
    }
    const durSec = Number(((mediaObj.video || {}).duration) || (videoObj.capa && videoObj.capa.duration) || 0);
    const live_count = images_detail.filter(x => x.is_live).length;
    const is_video = (note.type === 'video' || video_urls.length > 0);
    const content_type = is_video
      ? 'video'
      : (live_count > 0 ? 'live_photo' : (images_detail.length > 0 ? 'images' : 'unknown'));

    const rawComments = ((unwrap(entry.comments) || {}).list) || [];
    let comments = rawComments.map(c => ({
      author: (c.userInfo && c.userInfo.nickname) || '',
      text: c.content || '',
      digg_count: Number(c.likeCount || 0),
      ip_location: c.ipLocation || ''
    })).filter(c => c.text);

    if (comments.length === 0) {
      comments = [...document.querySelectorAll('.comment-item, .parent-comment')].slice(0, 20).map(el => ({
        author: (el.querySelector('.author-wrapper .name, .name')?.textContent || '').trim(),
        text: (el.querySelector('.content, .note-text')?.textContent || '').trim(),
        digg_count: 0
      })).filter(c => c.text);
    }

    const tags = Array.isArray(note.tagList) ? note.tagList.map(t => t.name).filter(Boolean) : [];
    return JSON.stringify({
      ok: true,
      note_id: note.noteId || targetId,
      author: (note.user && note.user.nickname) || '',
      title: note.title || '',
      desc: note.desc || '',
      tags,
      content_type,
      duration_sec: durSec,
      image_count: images_detail.length,
      live_count,
      images_detail,
      video_urls,
      comments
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


def _unwrap_login_redirect(url):
    """Recover target note URL if redirected to /login?redirectPath=..."""
    parts = urllib.parse.urlsplit(url or "")
    if "/login" in parts.path and parts.query:
        qs = urllib.parse.parse_qs(parts.query)
        rp = qs.get("redirectPath")
        if rp and rp[0]:
            recovered = urllib.parse.unquote(rp[0])
            if recovered.startswith(("http://", "https://")):
                return recovered
            if recovered.startswith("/"):
                return f"{parts.scheme}://{parts.netloc}{recovered}"
    return url


def run_xiaohongshu(target_url, out_dir, opts, result):
    eff_url = target_url
    if "xhslink.com" in (target_url or "").lower():
        eff_url = resolve_redirect(target_url, ua=UA_DESKTOP, timeout=60) or target_url
    eff_url = _unwrap_login_redirect(eff_url)
    result["url"] = eff_url

    parts = urllib.parse.urlsplit(eff_url)
    referer = f"{parts.scheme}://{parts.netloc}/" if parts.scheme and parts.netloc else "https://www.xiaohongshu.com/"

    m_id = re.search(r"/(?:explore|discovery/item|note)/([0-9a-fA-F]{16,32})", eff_url)
    if m_id:
        result["id"] = m_id.group(1)

    need_frames = bool(opts.shots > 0 or opts.fps > 0 or opts.scene > 0)
    info = {}

    with AgentBrowser(profile=opts.profile) as br:
        br.open(eff_url)
        br.wait(2500)
        info = json_unwrap(br.eval(JS_XHS_DETAIL)) or {}
        if not isinstance(info, dict):
            info = {}

        if not info.get("ok"):
            gate = detect_gate(info.get("page_text") or info.get("page_title") or "")
            if gate:
                result["warnings"].append(
                    f"Xiaohongshu gate detected ({gate}). Pass --profile <browser_profile> with a logged-in session and retry."
                )
            else:
                result["warnings"].append(
                    "Xiaohongshu __INITIAL_STATE__ did not expose note detail (login or xsec_token may be required)."
                )
            result["raw_detail"] = info
            return result

        result["ok"] = True
        result["id"] = info.get("note_id") or result["id"]
        result["author"] = info.get("author") or ""
        result["title"] = info.get("title") or ""
        result["desc"] = info.get("desc") or ""
        result["tags"] = info.get("tags") or []
        result["content_type"] = info.get("content_type") or "images"
        result["duration_sec"] = float(info.get("duration_sec") or 0.0)
        result["image_count"] = info.get("image_count") or 0
        result["live_count"] = info.get("live_count") or 0
        result["raw_detail"] = info

        if opts.comments > 0 and info.get("comments"):
            c_list = info["comments"][: int(opts.comments)]
            c_path = os.path.join(out_dir, "comments.json")
            with open(c_path, "w", encoding="utf-8") as cf:
                json.dump(c_list, cf, ensure_ascii=False, indent=2)
            result["saved_files"]["comments"] = c_path
            result["comment_count"] = len(c_list)

        if result["content_type"] == "video" and (opts.video or opts.sheet or opts.audio or need_frames or opts.transcribe):
            vp = os.path.join(out_dir, "video.mp4")
            ytdlp_args = []
            if opts.cookies:
                ytdlp_args.extend(["--cookies", opts.cookies])
            elif opts.cookies_from_browser:
                ytdlp_args.extend(["--cookies-from-browser", opts.cookies_from_browser])

            if download_from_candidates(
                info.get("video_urls") or [],
                vp,
                kind="video",
                referer=referer,
                fallback_ytdlp_url=eff_url,
                ytdlp_extra_args=ytdlp_args,
            ):
                result["saved_files"]["video"] = vp
                _, vdur, _, _ = probe_video(vp)
                if vdur > 0:
                    result["duration_sec"] = round(vdur, 2)
            else:
                result["warnings"].append("Failed to download Xiaohongshu video stream.")

        if result["image_count"] > 0 and (opts.image or opts.video or opts.sheet or need_frames):
            for idx, item in enumerate(info.get("images_detail") or [], 1):
                if opts.image or opts.all:
                    ip = os.path.join(out_dir, f"image{idx:02d}.jpg")
                    if download_from_candidates(
                        item.get("urls") or [],
                        ip,
                        kind="image",
                        referer=referer,
                    ):
                        result["saved_files"]["images"].append(ip)
                vurls = item.get("video_urls") or []
                if vurls:
                    lv = os.path.join(out_dir, f"live{idx:02d}.mp4")
                    if download_from_candidates(
                        vurls,
                        lv,
                        kind="video",
                        referer=referer,
                    ):
                        result["saved_files"]["live_videos"].append(lv)

    return result

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Platform adapter registry for media-reader."""

from .douyin import run_douyin
from .kuaishou import run_kuaishou
from .xiaohongshu import run_xiaohongshu
from .ytdlp_adapter import run_ytdlp

ADAPTERS = {
    "douyin": run_douyin,
    "xiaohongshu": run_xiaohongshu,
    "kuaishou": run_kuaishou,
    "bilibili": run_ytdlp,
    "youtube": run_ytdlp,
    "tiktok": run_ytdlp,
    "generic": run_ytdlp,
}


def get_adapter(platform):
    return ADAPTERS.get(platform, run_ytdlp)

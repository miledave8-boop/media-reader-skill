#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-platform agent-browser automation wrapper with persistent profile & gate detection."""

import json
import os
import shutil
import subprocess
import tempfile


def find_agent_browser():
    """Locate agent-browser binary across Windows (.exe), macOS, and Linux."""
    if os.name == "nt":
        cands = [
            os.path.expandvars(r"%APPDATA%\npm\node_modules\agent-browser\bin\agent-browser-win32-x64.exe"),
            os.path.expandvars(r"%APPDATA%\npm\node_modules\agent-browser\bin\agent-browser.exe"),
        ]
        for c in cands:
            if c and os.path.isfile(c):
                return c
    w = shutil.which("agent-browser")
    if w:
        return w
    return None


def json_unwrap(raw):
    """Unwrap nested JSON strings returned by agent-browser eval."""
    if not raw:
        return None
    s = raw.strip()
    for _ in range(2):
        if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            try:
                parsed = json.loads(s)
                if isinstance(parsed, str):
                    s = parsed
                    continue
                return parsed
            except Exception:
                break
    try:
        return json.loads(s)
    except Exception:
        return s


def detect_gate(text):
    """Detect CAPTCHA / anti-bot / mandatory login gates in page text without bypassing them."""
    low = (text or "").lower()
    captcha_markers = (
        "验证码",
        "滑动拼图",
        "拖动滑块",
        "安全验证",
        "人机验证",
        "verify you are human",
        "captcha",
        "turnstile",
        "recaptcha",
    )
    for m in captcha_markers:
        if m in low:
            return f"captcha_or_antibot:{m}"
    login_markers = (
        "扫码登录",
        "登录后查看",
        "请先登录",
        "login to continue",
    )
    for m in login_markers:
        if m in low:
            return f"login_wall:{m}"
    return None


class AgentBrowser:
    """Context-managed wrapper around the agent-browser CLI."""

    def __init__(self, profile=None):
        self.profile = profile
        self.exe = find_agent_browser()
        self._opened = False

    def require(self):
        if not self.exe:
            self.exe = find_agent_browser()
        if not self.exe:
            raise RuntimeError(
                "agent-browser not found. Install it with: npm install -g agent-browser"
            )
        return self.exe

    def _base_cmd(self):
        cmd = [self.require()]
        if self.profile:
            cmd.extend(["--profile", self.profile])
        return cmd

    def run(self, *args, timeout=180):
        cmd = [*self._base_cmd(), *args]
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return (r.stdout or "").strip()

    def open(self, url, timeout=180):
        self.close()
        out = self.run("open", url, timeout=timeout)
        self._opened = True
        return out

    def wait(self, ms_or_sel=1500, timeout=60):
        return self.run("wait", str(ms_or_sel), timeout=timeout)

    def eval(self, js, timeout=180):
        """Pass JS via UTF-8 temp file to avoid shell quoting issues across platforms."""
        fd, p = tempfile.mkstemp(suffix=".js")
        os.close(fd)
        with open(p, "w", encoding="utf-8") as f:
            f.write(js)
        try:
            with open(p, encoding="utf-8") as f:
                return self.run("eval", f.read(), timeout=timeout)
        finally:
            try:
                os.remove(p)
            except OSError:
                pass

    def close(self):
        if not self.exe:
            return
        try:
            subprocess.run(
                [self.exe, "close"],
                capture_output=True,
                text=True,
                timeout=30,
                encoding="utf-8",
                errors="replace",
            )
        except Exception:
            pass
        self._opened = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

# -*- coding: utf-8 -*-
"""無頭瀏覽器在哪：只用安裝時自己下載在點點剪資料夾 .browser/ 的那一顆，不用系統的 Chrome。"""
import os
from pathlib import Path

HOME = Path(os.environ.get("DIANDIAN_HOME") or Path(__file__).resolve().parents[2])
DIR = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or HOME / ".browser")
ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"]


def path():
    for n in ("chrome-headless-shell", "chrome-headless-shell.exe", "headless_shell"):
        hit = sorted(DIR.glob(f"chromium_headless_shell-*/*/{n}"))
        if hit:
            return str(hit[-1])
    return None

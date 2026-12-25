"""Locate ffmpeg binaries without writing into an installed Python package."""
import os
import shutil
import subprocess
import warnings
from pathlib import Path


NEEDED_FILTERS = ("drawtext", "subtitles", "xfade", "sidechaincompress")


def has_needed_filters(ffmpeg):
    """這顆 ffmpeg 有沒有 Irene 需要的濾鏡。查不出來一律當作沒有。"""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True,
                           timeout=30, encoding="utf-8", errors="replace")
    except Exception:
        return False
    names = {parts[1] for parts in (ln.split() for ln in r.stdout.splitlines()) if len(parts) >= 2}
    return all(f in names for f in NEEDED_FILTERS)


def _bundled_pair(allow_fetch=True):
    """Irene 自帶的 ffmpeg（static-ffmpeg）。沒有就回傳 (None, None)。"""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import static_ffmpeg
        package = Path(static_ffmpeg.__file__).resolve().parent
        for binary in package.glob("bin/*/ffmpeg"):
            probe = binary.with_name("ffprobe")
            if binary.is_file() and probe.is_file() and os.access(binary, os.X_OK):
                return str(binary), str(probe)
        if allow_fetch:
            from static_ffmpeg import run
            return run.get_or_fetch_platform_executables_else_raise()
    except (ImportError, OSError, PermissionError):
        pass
    return None, None


def find_ffmpeg_pair(allow_fetch=True):
    """順序：電腦上的 ffmpeg（功能齊全才用）→ Irene 自帶的 → 功能不全的電腦版（總比沒有好）。"""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg and ffprobe and has_needed_filters(ffmpeg):
        return ffmpeg, ffprobe
    try:
        own_ffmpeg, own_ffprobe = _bundled_pair(allow_fetch)
    except Exception:
        own_ffmpeg = own_ffprobe = None
    if own_ffmpeg and own_ffprobe:
        return str(own_ffmpeg), str(own_ffprobe)
    if ffmpeg and ffprobe:
        return ffmpeg, ffprobe
    return None, None

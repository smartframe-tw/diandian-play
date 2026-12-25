#!/usr/bin/env python3

"""審片版／高畫質：審片前每一版都出 720p 快速版，過案後才輸出一次 1080p 高畫質。
背景總管（auto_run.py）和收尾（finish.py）都用這支判斷尺寸，不靠 AI 記。

用法：~/diandian-muse/py quality.py "<影片>"   → 印出 寬x高、是不是高畫質
"""
import json
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from pathlib import Path

FULL = {"直式 9:16": (1080, 1920), "橫式 16:9": (1920, 1080), "正方形 1:1": (1080, 1080)}
DRAFT = {"直式 9:16": (720, 1280), "橫式 16:9": (1280, 720), "正方形 1:1": (720, 720)}
DRAFT_ENC = "-c:v libx264 -preset veryfast -crf 24"
FULL_ENC = "-c:v libx264 -preset medium -crf 18"


def size(video):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height:format=duration", "-of", "json", str(video)],
                           capture_output=True, text=True, encoding="utf-8",
                           creationflags=0x08000000 if sys.platform == "win32" else 0)
        d = json.loads(r.stdout)
        s = d["streams"][0]
        return int(s["width"]), int(s["height"]), float(d.get("format", {}).get("duration") or 0)
    except Exception:
        return None, None, 0.0


def ratio_of(video):
    """從影片往上找 _ir/session.json 的 ratio；找不到用影片本身的方向猜。"""
    v = Path(video).resolve()
    for d in [v.parent, *v.parents][:4]:
        p = d / "_ir" / "session.json"
        if p.is_file():
            try:
                r = (json.loads(p.read_text(encoding="utf-8")).get("cut_helper") or {}).get("ratio")
                if r in FULL:
                    return r
            except Exception:
                pass
    w, h, _ = size(v)
    if not w:
        return "橫式 16:9"
    return "直式 9:16" if h > w * 1.1 else ("正方形 1:1" if abs(w - h) <= w * 0.1 else "橫式 16:9")


def is_full(video):
    """長邊到高畫質的 95% 以上才算高畫質。"""
    w, h, _ = size(video)
    if not w:
        return False
    return max(w, h) >= max(FULL[ratio_of(video)]) * 0.95


if __name__ == "__main__":
    v = sys.argv[1]
    w, h, dur = size(v)
    r = ratio_of(v)
    print(f"{w}x{h}，{dur:.1f} 秒，比例 {r}，{'高畫質' if is_full(v) else '審片版'}（高畫質要 {FULL[r][0]}x{FULL[r][1]}）")

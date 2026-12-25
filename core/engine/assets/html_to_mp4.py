#!/usr/bin/env python3
"""Beat Cut Editor — HTML 動畫轉 mp4（B-Roll 動畫免螢幕錄影）.

用無頭 Chrome 逐格截圖(每格推進 virtual-time),再用 ffmpeg 串成影片,
把 B-Roll Studio 的 HTML 動畫變成完整會動的 mp4——不用開瀏覽器手動螢幕錄影。

用法:
    ~/diandian-muse/py html_to_mp4.py <animation.html> [--out out.mp4]
        [--fps 20] [--duration 6.5] [--w 1080] [--h 1920]

需求:系統要裝 Google Chrome(或 Edge/Chromium)。
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from media_tools import find_ffmpeg_pair

CHROME_CANDS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome", "chromium", "chromium-browser", "msedge",
]


def find_chrome():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    import chrome
    if chrome.path():
        return chrome.path()
    for c in CHROME_CANDS:
        if Path(c).exists() or shutil.which(c):
            return c
    sys.exit("找不到 Chrome/Edge/Chromium——HTML→mp4 需要其中一個瀏覽器。")


def render_with_engine(html, out, fps, duration, ffmpeg):
    """優先用 B-Roll 工作室的渲染器（Playwright＋時間快轉墊片，會自己找 Irene 專用的精簡瀏覽器，
    Codex 沙盒裡也跑得動）。成功回傳 True；引擎不在或失敗就回 False，改走下面的舊方法。"""
    eng = Path(__file__).resolve().parents[2] / "broll-animation-studio" / "engine" / "render-template.mjs"
    node = shutil.which("node")
    if not (node and eng.exists() and (eng.parent / "node_modules" / "playwright-core").exists()):
        return False
    r = subprocess.run([node, str(eng), str(html), str(out), f"--dur={duration}", f"--fps={fps}",
                        f"--ffmpeg={ffmpeg}"])
    return r.returncode == 0 and out.exists()


def find_ffmpeg():
    ff, _ = find_ffmpeg_pair()
    if not ff:
        sys.exit("找不到 ffmpeg；請先安裝 ffmpeg")
    return ff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--out")
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--duration", type=float, default=6.5)
    ap.add_argument("--w", type=int, default=1080)
    ap.add_argument("--h", type=int, default=1920)
    args = ap.parse_args()

    html = Path(args.html).expanduser().resolve()
    if not html.exists():
        sys.exit(f"找不到 HTML: {html}")
    out = Path(args.out).resolve() if args.out else html.with_suffix(".mp4")
    ffmpeg = find_ffmpeg()

    if render_with_engine(html, out, args.fps, args.duration, ffmpeg):
        print(f"完成：{out}")
        return
    chrome = find_chrome()


    url = html.as_uri()

    tmp = Path(tempfile.mkdtemp(prefix="h2mp4_"))
    n = int(args.fps * args.duration)
    step_ms = 1000.0 / args.fps
    print(f"逐格渲染 {n} 格 @ {args.fps}fps（約 {n} 次 Chrome,請稍等幾分鐘）...", flush=True)
    for i in range(n):
        budget = int((i + 1) * step_ms)
        shot = tmp / f"f{i:04d}.png"
        result = subprocess.run(
            [chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
             "--allow-file-access-from-files", "--hide-scrollbars", "--no-first-run",
             "--no-default-browser-check", f"--user-data-dir={tmp}/chrome-profile",
             "--force-device-scale-factor=1", f"--window-size={args.w},{args.h}",
             f"--virtual-time-budget={budget}",
             "--default-background-color=00000000",
             f"--screenshot={shot}", url],
            capture_output=True, text=True)
        if result.returncode != 0 and not shot.exists():
            detail = (result.stderr or result.stdout or "Chrome 無錯誤訊息").strip()[-800:]
            sys.exit(
                "瀏覽器無法在目前環境啟動無頭渲染。這通常是 Claude Code／系統沙箱限制，"
                "不是動畫範本壞掉。請重跑 bash ~/diandian-muse/安裝.sh"
                f"\n瀏覽器: {detail}"
            )
        if (i + 1) % 20 == 0:
            print(f"  ...{i+1}/{n}", flush=True)
    if not list(tmp.glob("f*.png")):
        sys.exit("Chrome 沒截到任何影格；請交付 HTML，改用瀏覽器開啟後錄影。")

    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-framerate", str(args.fps),
         "-i", f"{tmp}/f%04d.png",
         "-vf", f"scale={args.w}:{args.h},format=yuv420p",
         "-r", str(args.fps), "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "16", str(out)], check=True)
    print(f"\n✅ 動畫 mp4: {out}  ({args.duration}s @ {args.fps}fps, 完整動態)")


if __name__ == "__main__":
    main()

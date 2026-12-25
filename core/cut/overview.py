
"""點點剪｜素材總覽圖。

每支素材抽幾格排在一起，標檔名和秒數，寫腳本的 AI 看幾張圖就知道拍了什麼，不用自己一支一支開 4K。
只跳到附近的關鍵格，不從頭解；標的秒數是大概位置（差不到 1 秒），真正的起訖剪的時候再對。

  ~/diandian-muse/py overview.py "<這支片的資料夾>" [其他素材資料夾…]   → _ir/總覽/總覽_1.jpg…，印出路徑
"""
import io
import math
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import footage
import proxy

CELL, COLS, PER, MAX = 300, 6, 36, 180


def grab(job):
    from PIL import Image
    f, t = job
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-skip_frame", "nokey", "-noaccurate_seek", "-ss", f"{t:.2f}", "-i", str(f),
                            "-an", "-frames:v", "1", "-vf", f"scale={CELL}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"],
                           capture_output=True, timeout=40)
        if not r.stdout:
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(f), "-an", "-frames:v", "1", "-vf", f"scale={CELL}:-2",
                                "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"], capture_output=True, timeout=60)
        return Image.open(io.BytesIO(r.stdout)).convert("RGB")
    except Exception:
        return None


def make(folder, *extra):
    from PIL import Image, ImageDraw
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine" / "assets"))
    from dense_frames import font
    folder = Path(folder)
    fs = footage.videos(folder, extra)
    with ThreadPoolExecutor(8) as ex:
        durs = list(ex.map(lambda f: proxy.info(f).get("dur") or 0, fs))
    step = max(8.0, sum(durs) / MAX)
    jobs, tags = [], []
    for f, d in zip(fs, durs):
        if d <= 0:
            continue
        n = max(2 if d > 4 and len(fs) * 2 <= MAX else 1, min(24, round(d / step)))
        for k in range(n):
            t = d * (k + 0.5) / n
            jobs.append((proxy.ready(f, folder), t))
            tags.append(f"{f.stem} {int(t // 60)}:{int(t % 60):02d}")
    with ThreadPoolExecutor(proxy.jobs(4)) as ex:
        ims = list(ex.map(grab, jobs))
    got = [(im, t) for im, t in zip(ims, tags) if im]
    from PIL import ImageOps
    for f in footage.videos(folder, extra, (".jpg", ".jpeg", ".png", ".webp")):
        try:
            im = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
            im.thumbnail((CELL, CELL * 2))
            got.append((im, f.stem[:16] + " 照片"))
        except Exception:
            continue
    out = folder / "_ir" / "總覽"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("總覽_*.jpg"):
        old.unlink()
    F, made = font(17), []
    for i in range(0, len(got), PER):
        part = got[i:i + PER]
        h = max(min(im.height, CELL) for im, _ in part)
        S = Image.new("RGB", (COLS * (CELL + 4), math.ceil(len(part) / COLS) * (h + 26)), "white")
        d = ImageDraw.Draw(S)
        for k, (im, t) in enumerate(part):
            x, y = k % COLS * (CELL + 4), k // COLS * (h + 26)
            im.thumbnail((CELL, h))
            S.paste(im, (x, y + 22))
            d.text((x + 3, y + 1), t, font=F, fill="black")
        p = out / f"總覽_{i // PER + 1}.jpg"
        S.save(p, quality=80)
        made.append(p)
    return made


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proxy.low()
    for p in make(*sys.argv[1:]):
        print(p)

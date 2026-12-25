"""點點剪｜出片前檢查：成片裡有沒有切太快、一閃而過的畫面。

直接量成片（不管剪的時候用什麼程式）：ffmpeg 找出每個換鏡頭的時間點，算每個鏡頭停多久，
比 SESSION_FORMAT.md「A-roll／B-roll 不能切太快」的下限。
  不到 1 秒 → 一定要修（卡點剪輯、參考影片本來就這麼快才例外，用 --卡點 跳過）
  比這個節奏的最短秒數還短 → 要修，或確認是刻意的
溶接、淡入淡出這種慢慢換的轉場可能抓不到換鏡點，那段會被算成一個比較長的鏡頭，不影響「太短」的判斷。

用法：
  ~/diandian-muse/py check_shots.py "<成片.mp4>" [--session "<素材資料夾>/_ir/session.json"] [--節奏 快|中|慢] [--卡點]
  有問題的鏡頭會列出時間，結束代碼 1；沒問題結束代碼 0。
"""
import json
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys

MIN_SHOT = {"快": 1.5, "中": 2.0, "慢": 3.0}
FLASH = 1.0
SCENE = 0.3


def cuts(video):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
                        f"scale=320:-2,select='gt(scene\\,{SCENE})',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ts = [float(m) for m in re.findall(r"pts_time:([\d.]+)", p.stderr)]
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True).stdout.strip()
    return ts, float(d or 0)


def rhythm_of(session):
    try:
        ch = json.load(open(session, encoding="utf-8")).get("cut_helper", {})
    except Exception:
        return "中", False
    r = ch.get("rhythm") or "AI 看著辦"
    learned_fast = r == "照樣剪"
    return (r if r in MIN_SHOT else "中"), learned_fast


DUP = 12.0
FLAT = 8.0


def dup_shots(video, ts=None, dur=None):
    """成片裡重複出現的畫面：每個鏡頭取兩張小圖，跟不相鄰的鏡頭比。回傳 [(鏡頭A起, 鏡頭B起, 差)]。"""
    import numpy as np
    if ts is None:
        ts, dur = cuts(video)
    edges = [0.0] + list(ts) + [dur]
    shots = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] - edges[i] > 0.5]
    W, H = 32, 18

    def frame(t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={W}:{H},format=gray", "-f", "rawvideo", "-"], capture_output=True)
        a = np.frombuffer(r.stdout, np.uint8).astype(float)
        return a if a.size == W * H and a.std() >= FLAT else None

    fs = [[f for f in (frame(a + (b - a) * k) for k in (0.3, 0.7)) if f is not None] for a, b in shots]
    out, used = [], set()
    for i in range(len(shots)):
        for j in range(i + 2, len(shots)):
            if j in used or not fs[i] or not fs[j]:
                continue
            d = min(float(np.abs(x - y).mean()) for x in fs[i] for y in fs[j])
            if d < DUP:
                out.append((shots[i][0], shots[j][0], d))
                used.add(j)
    return out


def fmt(t):
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


def main(a):
    if not a or a[0].startswith("-"):
        sys.exit(__doc__)
    video, rhythm, beat, soft = a[0], "中", "--卡點" in a, False
    if "--session" in a:
        rhythm, soft = rhythm_of(a[a.index("--session") + 1])
    if "--節奏" in a:
        rhythm = a[a.index("--節奏") + 1]
    lim = MIN_SHOT.get(rhythm, 2.0)
    ts, dur = cuts(video)
    if dur <= 0:
        sys.exit(f"讀不到影片：{video}")
    edges = [0.0] + ts + [dur]
    shots = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] - edges[i] > 0.04]
    flash = [(s, e) for s, e in shots if e - s < FLASH]
    short = [(s, e) for s, e in shots if FLASH <= e - s < lim]
    pingpong = [shots[i] for i in range(1, len(shots) - 1)
                if shots[i][1] - shots[i][0] < lim and shots[i - 1][1] - shots[i - 1][0] < lim + 1]
    print(f"成片 {dur:.1f} 秒，{len(shots)} 個鏡頭，節奏「{rhythm}」→ 每個鏡頭至少 {lim} 秒，不到 {FLASH} 秒算一閃而過")
    if beat:
        print("（卡點剪輯：快閃是刻意的，只列出來參考）")
    for s, e in flash:
        print(f"  ✗ 一閃而過 {fmt(s)}–{fmt(e)}（{e - s:.2f} 秒）")
    for s, e in short:
        print(f"  △ 太短 {fmt(s)}–{fmt(e)}（{e - s:.2f} 秒，至少 {lim} 秒）")
    for s, e in pingpong:
        print(f"  △ 來回跳 {fmt(s)} 附近：前後兩個鏡頭都很短")
    bad = not beat and (flash or (short and not soft))
    if not (flash or short or pingpong):
        print("  ✓ 沒有切太快的地方")
    elif soft and not flash:
        print("  （節奏照參考影片，太短的請對照參考片確認是不是本來就這麼快）")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main(sys.argv[1:])


QUIET = -55.0


def music_gaps(video, head=3.0, tail=4.0):
    """配樂斷掉的地方。回傳 [(起, 迄)]，片頭片尾不算。"""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True)
    a = np.frombuffer(r.stdout, np.int16).astype(float) / 32768
    w = 2000
    if a.size < w * 8:
        return []
    db = 20 * np.log10(np.sqrt((a[:a.size // w * w].reshape(-1, w) ** 2).mean(1)) + 1e-9)
    end = len(db) * 0.25
    out, st = [], None
    for i, v in enumerate(db):
        t = i * 0.25
        q = v < QUIET and head <= t <= end - tail
        if q and st is None:
            st = t
        if not q and st is not None:
            out.append((st, t))
            st = None
    if st is not None:
        out.append((st, end - tail))
    return out


STILL = 0.15
CUT_D = 10.0
HOLD_OK = 2.0


def _gray_frames(video, w, h, fps=None, start=0, length=None):
    import numpy as np
    vf = (f"fps={fps}," if fps else "") + f"scale={w}:{h},format=gray"
    cut = (["-ss", f"{start:.3f}"] if start else []) + (["-t", f"{length:.3f}"] if length else [])
    r = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", str(video), "-an", "-vf", vf, "-f", "rawvideo", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)


def _fps(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip()
    try:
        a, b = r.split("/")
        return float(a) / float(b or 1)
    except Exception:
        return 30.0


def freeze_issues(video, head=1.0, tail=1.0):
    """畫面卡住。回傳 [(起, 迄, 種類)]：
    「卡住」＝會動的畫面停住又接著動（素材不夠長被補格、慢動作補不出來）；
    「停一下就切」＝推／播到一半停不到 2 秒就換鏡頭。字卡、照片從一開始就不動的不算。"""
    import numpy as np
    fps = _fps(video)
    fr = _gray_frames(video, 96, 54)
    if len(fr) < fps * 3:
        return []
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    still = d < STILL
    k, n, out = int(fps * 0.5), len(d), []
    i = 0
    while i < n:
        if not still[i]:
            i += 1
            continue
        j = i
        while j < n and still[j]:
            j += 1
        dur = (j - i) / fps
        t0, t1 = i / fps, j / fps
        pre = d[max(0, i - k):i]
        moving_in = len(pre) >= k // 2 and pre.mean() > 0.4 and pre.max() < CUT_D
        post = d[j:j + k]
        resumes = j < n and d[j] < CUT_D and len(post) and post.mean() > 0.4
        if dur >= 0.3 and head <= t0 and t1 <= n / fps - tail:
            if resumes and moving_in:
                out.append((t0, t1, "卡住"))
            elif moving_in and j < n and d[j] >= CUT_D and dur < HOLD_OK:
                out.append((t0, t1, "停一下就切"))
        i = j
    return out


PANEL_AREA = 0.06


def dark_panels(video, step=0.5):
    """深色實心字卡底塊。回傳 [(秒, 面積比例, 碰邊)]。"""
    import numpy as np
    import cv2
    W, H = 192, 108
    fr = _gray_frames(video, W, H, fps=1 / step)
    out = []
    for n_, g in enumerate(fr):
        gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
        m = ((g < 50) & (np.hypot(gx, gy) < 30)).astype(np.uint8)
        cnt, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
        for c in range(1, cnt):
            x, y, w, h, area = st[c]
            frac = w * h / (W * H)
            if frac < PANEL_AREA or frac > 0.9 or w < 8 or h < 6:
                continue
            if w >= W * 0.97 and (y <= 1 or y + h >= H - 1) and h <= H * 0.2:
                continue
            box = lab[y:y + h, x:x + w] == c
            rim = np.concatenate([box[1, :], box[-2, :], box[:, 1], box[:, -2]])
            if rim.mean() < 0.8 or box.mean() < 0.45:
                continue
            edge = x <= 1 or y <= 1 or x + w >= W - 1 or y + h >= H - 1
            out.append((round(n_ * step, 1), round(frac, 3), edge))
            break
    return out


def runs(ts, gap=1.01):
    """把 [(秒, …)] 連在一起的併成 [(起, 迄, 第一筆)]"""
    out = []
    for r in ts:
        if out and r[0] - out[-1][1] <= gap:
            out[-1][1] = r[0]
        else:
            out.append([r[0], r[0], r])
    return [tuple(x) for x in out]


FLASH_Y = 200.0
FLASH_JUMP = 60.0


def white_flashes(video, fps=10):
    """素材自己的白閃轉場、閃白。回傳 [(起, 迄)]：亮度在 0.3 秒內衝上 FLASH_Y 以上。"""
    import numpy as np
    fr = _gray_frames(video, 64, 36, fps=fps)
    if len(fr) < 4:
        return []
    y = fr.mean(axis=(1, 2))
    k = max(1, int(fps * 0.3))
    hit = []
    for i in range(len(y)):
        if y[i] < FLASH_Y:
            continue
        before = y[max(0, i - k):i]
        after = y[i + 1:i + 1 + k]
        if (len(before) and y[i] - before.min() > FLASH_JUMP) or (len(after) and y[i] - after.min() > FLASH_JUMP):
            hit.append(round(i / fps, 1))
    return [(a, b) for a, b, _ in runs([(t,) for t in hit], gap=0.31)]


def edge_strips(video, step=0.5):
    """裁切後邊緣沒填滿、殘留一條。
    回傳 [(秒, 哪一邊)]：最外面一條（約 1.5%）幾乎是素色，而且跟往內一點的畫面差很多。整片素色（字卡底、淡出）不算。"""
    import numpy as np
    W, H = 192, 108
    fr = _gray_frames(video, W, H, fps=1 / step)
    out = []
    for n_, g in enumerate(fr):
        if g.std() < 12:
            continue
        sides = {"左": (g[:, :3], g[:, 5:12]), "右": (g[:, -3:], g[:, -12:-5]),
                 "上": (g[:3, :], g[5:12, :]), "下": (g[-3:, :], g[-12:-5, :])}
        for name, (band, inner) in sides.items():
            if band.std() < 3.0 and inner.std() > 8.0 and abs(band.mean() - inner.mean()) > 25:
                if name in "上下" and band.mean() < 20 and np.abs(g - g.mean()).mean() > 0:
                    pass
                out.append((round(n_ * step, 1), name))
    return out


def contact_sheet(video, out_dir, cols=10, rows=6, w=288):
    """每秒抽一格拼成總表。每張 cols×rows 格，左上角標秒數。回傳圖檔路徑。"""
    import numpy as np
    from PIL import Image, ImageDraw
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip().split(",")
    vw, vh = int(r[0]), int(r[1])
    h = int(round(w * vh / vw / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps=1,scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    stem = pathlib.Path(video).stem
    for old in out_dir.glob(f"總表_{stem}_*.jpg"):
        old.unlink()
    paths, per = [], cols * rows
    for p0 in range(0, len(fr), per):
        chunk = fr[p0:p0 + per]
        sheet = Image.new("RGB", (cols * (w + 4), ((len(chunk) + cols - 1) // cols) * (h + 4)), (255, 255, 255))
        d = ImageDraw.Draw(sheet)
        for i, f in enumerate(chunk):
            x, y = (i % cols) * (w + 4), (i // cols) * (h + 4)
            sheet.paste(Image.fromarray(f), (x, y))
            t = p0 + i
            lab = f"{t // 60}:{t % 60:02d}"
            d.rectangle([x, y, x + 8 * len(lab) + 6, y + 16], fill=(0, 0, 0))
            d.text((x + 3, y + 2), lab, fill=(255, 255, 0))
        p = out_dir / f"總表_{stem}_{p0 // per + 1}.jpg"
        sheet.save(p, quality=82)
        paths.append(p)
    return paths


def blur_gaps(video, fps=5):
    """空拍：換鏡前後字卡先淡出、只剩模糊背景一下下。
    量每格清晰度（Laplacian 變異數），比前後 1 秒低到一半以下、維持 0.3 秒以上的地方。回傳 [(起, 迄)]。"""
    import numpy as np
    import cv2
    fr = _gray_frames(video, 192, 108, fps=fps)
    if len(fr) < fps * 3:
        return []
    lap = np.array([cv2.Laplacian(g, cv2.CV_32F).var() for g in fr])
    n, k, out, i = len(lap), fps, [], 0
    low = np.zeros(n, bool)
    for j in range(n):
        ref = np.concatenate([lap[max(0, j - k - 2):max(0, j - 2)], lap[j + 3:j + k + 3]])
        if len(ref) >= k and lap[j] < 0.5 * np.median(ref) and fr[j].std() > 12:
            low[j] = True
    while i < n:
        if not low[i]:
            i += 1
            continue
        j = i
        while j < n and low[j]:
            j += 1
        if (j - i) / fps >= 0.3 and i / fps > 1.0 and j / fps < n / fps - 1.0:
            out.append((round(i / fps, 1), round(j / fps, 1)))
        i = j
    return out

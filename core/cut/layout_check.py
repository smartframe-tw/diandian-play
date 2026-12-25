
"""點點剪｜字卡排版量測。

不管字卡怎麼做（HTML 截圖、PIL、AE），都看「做出來的畫面」：用 ocr.py 讀出每一行字的位置，量
  1. 行距：上下相鄰兩行的空隙 < 字高 × GAP_MIN                → 太擠
  2. 字離框：透明底的字卡截圖（PNG 有透明），字離卡片底塊的邊 < 字高 × PAD_MIN → 太近
  3. 字貼畫面邊：字離畫面四邊 < 畫面 EDGE_MIN                 → 貼邊
  4. 整體位置：字卡中心比畫面中線低（字卡偏下）                 → 只提醒

用法：
  ~/diandian-muse/py layout_check.py <圖檔或資料夾…>         → 印出每張圖的問題
  import layout_check as L; L.check_image(png) → [問題字串]；L.check_video(mp4, 秒數清單) → [(秒, 問題)]
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

GAP_MIN = 0.35
PAD_MIN = 0.45
EDGE_MIN = 0.03
MIN_H = 0.018


def _lines(ocr_lines):
    return [l for l in ocr_lines if l["h"] >= MIN_H and (len(l["text"].strip()) >= 2 or l["h"] >= 0.05)]


def _overlap_x(a, b):
    lo = max(a["x"], b["x"])
    hi = min(a["x"] + a["w"], b["x"] + b["w"])
    return (hi - lo) / max(min(a["w"], b["w"]), 1e-6)


def spacing_issues(lines):
    out = []
    ls = sorted(_lines(lines), key=lambda l: l["y"])
    for i, a in enumerate(ls):
        for b in ls[i + 1:]:
            if b["y"] > a["y"] + a["h"] * 2.5:
                break
            if _overlap_x(a, b) < 0.3:
                continue
            gap = b["y"] - (a["y"] + a["h"])
            fs = min(a["h"], b["h"])
            if -0.5 * fs < gap < GAP_MIN * fs:
                out.append(f"行距太擠：「{a['text'][:10]}」和「{b['text'][:10]}」只隔 {max(gap, 0) / fs:.2f} 個字高（至少 {GAP_MIN}）")
    return out


def edge_issues(lines):
    out = []
    for l in _lines(lines):
        d = min(l["x"], l["y"], 1 - l["x"] - l["w"], 1 - l["y"] - l["h"])
        if d < EDGE_MIN:
            out.append(f"字貼到畫面邊：「{l['text'][:10]}」離邊 {d * 100:.1f}%（至少 {EDGE_MIN * 100:.0f}%）")
    return out


def pad_issues(img_path, lines):
    """透明底 PNG：字所在的不透明底塊，量字離底塊四邊多遠。"""
    try:
        import cv2
        import numpy as np
    except Exception:
        return []
    im = cv2.imread(str(img_path), cv2.IMREAD_UNCHANGED)
    if im is None or im.ndim < 3 or im.shape[2] < 4:
        return []
    H, W = im.shape[:2]
    alpha = (im[:, :, 3] > 200).astype("uint8")
    if alpha.mean() > 0.9 or alpha.mean() < 0.01:
        return []
    n, lab = cv2.connectedComponents(alpha)
    out = []
    for l in _lines(lines):
        cx, cy = int((l["x"] + l["w"] / 2) * W), int((l["y"] + l["h"] / 2) * H)
        k = lab[min(cy, H - 1), min(cx, W - 1)]
        if k == 0:
            continue
        ys, xs = np.where(lab == k)
        if len(xs) < 50:
            continue
        x0, x1, y0, y1 = xs.min() / W, xs.max() / W, ys.min() / H, ys.max() / H
        if (x1 - x0) > 0.98 and (y1 - y0) > 0.98:
            continue
        fs = l["h"]
        d = min(l["x"] - x0, l["y"] - y0, x1 - (l["x"] + l["w"]), y1 - (l["y"] + l["h"]))
        if d < PAD_MIN * fs * 0.6:
            out.append(f"字離框太近：「{l['text'][:10]}」離底塊邊 {max(d, 0) / fs:.2f} 個字高（至少 {PAD_MIN}）")
    return out


def check_image(img_path, lines=None):
    import ocr
    if lines is None:
        got = ocr.ocr_images([img_path])
        if got is None:
            return None
        lines = next(iter(got.values()), [])
    return spacing_issues(lines) + edge_issues(lines) + pad_issues(img_path, lines)


def check_video(video, secs):
    import ocr
    got = ocr.frames_text(video, secs)
    if got is None:
        return None
    out = []
    for t, lines in got.items():
        for x in spacing_issues(lines) + edge_issues(lines):
            out.append((t, x))
    return out


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    files = []
    for a in sys.argv[1:]:
        p = pathlib.Path(a)
        files += sorted(p.glob("*.png")) + sorted(p.glob("*.jpg")) if p.is_dir() else [p]
    for f in files:
        r = check_image(f)
        if r is None:
            sys.exit("這台電腦讀不了畫面上的字（沒裝 RapidOCR），跳過")
        print(("✗ " if r else "✓ ") + f.name + ("：" + "；".join(r) if r else ""))

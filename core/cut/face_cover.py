# -*- coding: utf-8 -*-
"""字卡、動畫有沒有蓋到臉（眼睛到下巴）。出片後拿還沒疊字卡的底片找臉，跟每個疊圖的不透明範圍比。

  python3 face_cover.py "<這支片的資料夾>"     有蓋到就列出來，結束代碼 1
真的要蓋（例如遮住路人的臉）：在那個疊圖寫 "可蓋臉": "原因"。
"""
import json
import subprocess
import sys
from pathlib import Path

LIMIT = 0.08      # 蓋住臉的 8% 以上才算
MIN_FACE = 0.12   # 臉比畫面寬的 12% 還小的不管（遠景、路人）


def face_boxes(base, t):
    """回 [(x0, y0, x1, y1)]，0～1；只取眼睛到下巴那一塊。"""
    import numpy as np
    import qc_focus_shake as qf
    import stab
    W0, H0 = qf.FW, qf.FH
    w, h = stab.size_of(base)
    z = min(W0 / w, H0 / h)
    w, h = w * z, h * z
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(base), "-frames:v", "1", "-an", "-vf",
                        f"scale={W0}:{H0}:force_original_aspect_ratio=decrease,pad={W0}:{H0}:(ow-iw)/2:(oh-ih)/2", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    if len(r.stdout) != W0 * H0:
        return []
    fs, out = qf._faces(np.frombuffer(r.stdout, np.uint8).reshape(H0, W0)), []
    for f in fs if fs is not None else []:
        x, y, fw, fh = [float(v) for v in f[:4]]
        x, y, fw, fh = (x - (W0 - w) / 2) / w, (y - (H0 - h) / 2) / h, fw / w, fh / h
        if fw >= MIN_FACE:
            out.append((x + fw * .1, y + fh * .2, x + fw * .9, y + fh))
    return out


def alpha_at(o, folder, k):
    """疊圖播到 k（0～1）時的不透明範圍；整個畫布大小的圖或一資料夾的圖才看得懂，其他回 None。"""
    import numpy as np
    from PIL import Image
    p = Path(o["file"])
    p = p if p.is_absolute() else folder / p
    if p.is_dir():
        fs = sorted(p.glob("*.png"))
        if not fs:
            return None, 0
        n, p = len(fs), fs[min(len(fs) - 1, int(len(fs) * k))]
    elif p.suffix.lower() == ".png":
        n = 0
    else:
        return None, 0
    im = Image.open(p)
    if im.mode != "RGBA" or any(q in o for q in ("x", "y", "寬", "w", "放大", "scale")):
        return None, n
    return np.asarray(im.getchannel("A")) > 90, n


def check(folder):
    folder = Path(folder)
    plan = json.loads((folder / "_ir" / "work" / "成片清單.json").read_text(encoding="utf-8-sig"))
    base = folder / "_ir" / "work" / "_輸出暫存" / "base.mp4"
    if not base.is_file():
        return []
    bad = []
    for n, o in enumerate(plan.get("疊圖") or [], 1):
        if o.get("可蓋臉") or not isinstance(o.get("at"), (int, float)):
            continue
        hit, where = 0, 0.0
        for k in (0.3, 0.55, 0.8):
            a, frames = alpha_at(o, folder, k)
            if a is None:
                break
            dur = float(o.get("dur") or (frames / 30 if frames else 2))
            H, W = a.shape
            for x0, y0, x1, y1 in face_boxes(base, float(o["at"]) + dur * k):
                box = a[max(0, int(y0 * H)):max(1, int(y1 * H)), max(0, int(x0 * W)):max(1, int(x1 * W))]
                c = float(box.mean()) if box.size else 0.0
                if c >= LIMIT:
                    hit += 1
                    where = max(where, c)
                    break
        if hit >= 2:
            bad.append(f"第 {n} 個疊圖 {o.get('id') or ''}（{o['at']:.1f} 秒起）蓋住臉 {where * 100:.0f}%：往上移到頭頂上面，或移到胸口、字幕下面，或換小一點的款式")
    return bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = check(sys.argv[1])
    print("\n".join("✗ " + x for x in r) or "✓ 字卡沒有蓋到臉")
    sys.exit(1 if r else 0)

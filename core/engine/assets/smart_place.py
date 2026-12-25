#!/usr/bin/env python3
"""Beat Cut Editor — 貼圖智慧定位（自動避開人臉/主體）.

不靠人臉模型,而是分析畫面「視覺複雜度」:抽樣該時間區間的數幀,算每個區塊的
邊緣密度(細節多寡),找出放得下卡片、且蓋到最少東西的位置。
臉、文字、主體都是高細節區 → 自動被避開;牆面、天空、背景虛化處 → 優先選中。

還會避開:字幕帶(畫面下方 22%)、四邊安全邊界。

用法:
  ~/diandian-muse/py smart_place.py <影片> --w 640 --h 340 [--start 7 --end 10] [--json out.json]
輸出建議的 x,y(左上角座標)。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from media_tools import find_ffmpeg_pair

from PIL import Image, ImageFilter


def find_ff():
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        sys.exit("找不到 ffmpeg/ffprobe；請先安裝 ffmpeg")
    return ff, fp


FFMPEG, FFPROBE = find_ff()


def duration(v):
    r = subprocess.run([FFPROBE, "-v", "quiet", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(v)], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--w", type=int, required=True, help="卡片寬(px)")
    ap.add_argument("--h", type=int, required=True, help="卡片高(px)")
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--samples", type=int, default=6)
    ap.add_argument("--json")
    args = ap.parse_args()

    v = Path(args.video).expanduser().resolve()
    dur = duration(v)
    s = args.start if args.start is not None else 0.0
    e = args.end if args.end is not None else dur
    s, e = max(0, s), min(dur, max(s + 0.1, e))

    tmp = Path(tempfile.mkdtemp(prefix="place_"))
    times = [s + (e - s) * i / max(1, args.samples - 1) for i in range(args.samples)]
    heat = None
    VW = VH = None
    for i, t in enumerate(times):
        f = tmp / f"p{i}.png"
        subprocess.run([FFMPEG, "-v", "quiet", "-ss", f"{t:.2f}", "-i", str(v),
                        "-frames:v", "1", "-y", str(f)], check=True)
        if not f.exists():
            continue
        im = Image.open(f).convert("L")
        if VW is None:
            VW, VH = im.size

        ed = im.filter(ImageFilter.FIND_EDGES).resize((64, 36), Image.BILINEAR)
        px = list(ed.getdata())
        heat = px if heat is None else [a + b for a, b in zip(heat, px)]

    if heat is None or VW is None:
        sys.exit("抽不到畫面,無法定位")

    GW, GH = 64, 36
    cw = max(1, round(args.w / VW * GW))
    ch = max(1, round(args.h / VH * GH))

    integ = [[0] * (GW + 1) for _ in range(GH + 1)]
    for y in range(GH):
        for x in range(GW):
            integ[y + 1][x + 1] = (heat[y * GW + x] + integ[y][x + 1]
                                   + integ[y + 1][x] - integ[y][x])

    margin_x = max(1, round(VW * 0.04 / VW * GW))
    margin_y = max(1, round(VH * 0.05 / VH * GH))
    sub_zone = int(GH * 0.68)
    best, best_xy = None, (margin_x, margin_y)
    for y in range(margin_y, GH - ch - margin_y + 1):
        if y + ch > sub_zone:
            continue
        for x in range(margin_x, GW - cw - margin_x + 1):
            tot = (integ[y + ch][x + cw] - integ[y][x + cw]
                   - integ[y + ch][x] + integ[y][x])

            cx = (x + cw / 2) / GW
            center_pen = (1 - abs(cx - 0.5) * 2) * 0.12 * tot
            score = tot + center_pen
            if best is None or score < best:
                best, best_xy = score, (x, y)

    gx, gy = best_xy
    X = int(gx / GW * VW)
    Y = int(gy / GH * VH)
    X = max(0, min(VW - args.w, X))
    Y = max(0, min(VH - args.h, Y))
    where = ("左" if X + args.w / 2 < VW * 0.42 else
             "右" if X + args.w / 2 > VW * 0.58 else "中")
    vert = "上" if Y + args.h / 2 < VH * 0.45 else "中"
    print(f"影片 {VW}x{VH} | 卡片 {args.w}x{args.h}")
    print(f"建議位置: x={X}, y={Y}  （畫面{vert}{where}方，已避開主體與字幕帶）")
    if args.json:
        Path(args.json).write_text(json.dumps({"x": X, "y": Y, "vw": VW, "vh": VH},
                                              ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

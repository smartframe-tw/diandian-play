#!/usr/bin/env python3
"""Beat Cut Editor — 參考影片風格分析（用戶自帶 MV / 範例片定風格用）.

用戶丟一支「我想要這種感覺」的參考影片,這支客觀量出它的剪輯節奏:
分鏡數、平均/中位鏡頭長度、快慢判定,並抽代表幀讓 Claude 看視覺風格。
Claude 據此對齊剪輯節奏——**主觀氛圍仍要問用戶他到底喜歡哪裡**(配色?節奏?字幕?)。

用法: ~/diandian-muse/py analyze_reference.py <參考影片> [--out <輸出資料夾>]
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from media_tools import find_ffmpeg_pair


def find_ff():
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        sys.exit("找不到 ffmpeg/ffprobe；請先安裝 ffmpeg")
    return ff, fp


FFMPEG, FFPROBE = find_ff()


def duration(p):
    r = subprocess.run([FFPROBE, "-v", "quiet", "-show_entries",
                        "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out")
    args = ap.parse_args()
    v = Path(args.video).expanduser().resolve()
    if not v.exists():
        sys.exit(f"找不到影片: {v}")
    out = Path(args.out).resolve() if args.out else v.parent / "_ref"
    frames = out / "frames"
    frames.mkdir(parents=True, exist_ok=True)

    dur = duration(v)

    try:
        from scenedetect import detect, ContentDetector
        scenes = detect(str(v), ContentDetector(threshold=27.0))
        cuts = [(s.get_seconds(), e.get_seconds()) for s, e in scenes]
    except Exception as e:
        sys.exit(f"分鏡偵測失敗: {e}")

    if not cuts:
        cuts = [(0.0, dur)]
    lens = sorted(e - s for s, e in cuts)
    n = len(lens)
    avg = sum(lens) / n
    median = lens[n // 2]

    if median < 1.2:
        pace = "很快(每顆<1.2s,強節奏卡點/快剪)"
    elif median < 2.5:
        pace = "中快(1.2–2.5s,一般 vlog/旅遊節奏)"
    elif median < 4.5:
        pace = "中慢(2.5–4.5s,敘事/質感留白)"
    else:
        pace = "很慢(>4.5s,電影感/氛圍長鏡)"


    step = max(1, n // 8)
    picked = cuts[::step][:8]
    for i, (s, e) in enumerate(picked):
        subprocess.run([FFMPEG, "-v", "quiet", "-ss", f"{(s+e)/2:.2f}",
                        "-i", str(v), "-frames:v", "1", "-vf", "scale=480:-2",
                        "-q:v", "4", "-y", str(frames / f"ref_{i:02d}.jpg")],
                       check=True)

    print(f"參考影片: {v.name}")
    print(f"總長: {dur:.1f}s | 分鏡數: {n} | 平均鏡頭 {avg:.2f}s | 中位 {median:.2f}s")
    print(f"剪輯節奏: {pace}")
    print(f"每分鐘切點數: {n / (dur/60):.0f} 刀/分")
    print(f"代表幀: {frames}/ (請 Claude 讀圖看配色/景別/字幕風格)")
    print("\n→ 用途:對齊這個節奏(鏡頭長度、切點密度);"
          "主觀氛圍請追問用戶他喜歡哪裡(配色/節奏/字幕/運鏡)")


if __name__ == "__main__":
    main()

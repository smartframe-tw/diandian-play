#!/usr/bin/env python3

"""點點剪｜配樂底。

有旁白的片，配樂一律先用這支做成「配樂底」，再跟旁白混：
  1. 歌不夠長就自己接（從第 --loop-from 秒接回去，交叉淡化 3 秒），一路鋪滿整支片，不准中途停。
  2. 音量拉平：每 3 秒量一次，比整首中位數小的地方補回來（最多補 12 dB），歌曲安靜段不會被旁白蓋掉。
  3. 頭尾淡入 2 秒、淡出 4 秒。
做完寫 _ir/配樂底.json（出片前檢查會看）。跟旁白混的時候只能「壓低」，不能壓到沒聲音（建議旁白下壓 8～10 dB）。

用法：
  ~/diandian-muse/py music_bed.py "<素材資料夾>" --song 歌.mp3 --length 242.5 --out _ir/work/配樂底.wav [--loop-from 30]
"""
import argparse
import json
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from pathlib import Path

import numpy as np

SR = 48000
XF = 3.0
WIN = 3.0
MAX_BOOST = 12.0
LOW_OK = -6.0


def read(song):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(song), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def extend(a, length, loop_from):
    n, xf = int(length * SR), int(XF * SR)
    if len(a) < n:
        w = SR
        db = 20 * np.log10(np.sqrt(np.array([(a[i * w:(i + 1) * w] ** 2).mean() for i in range(len(a) // w)])) + 1e-9)
        if len(db):
            keep = [i for i, v in enumerate(db) if v > np.median(db) - 8]
            if keep:
                a = a[:(keep[-1] + 1) * w]
        if len(a) < SR:
            sys.exit("ERROR: 這首歌太短（能用的不到 1 秒），鋪不滿整支片。請換一首長一點的配樂")
    out = a.copy()
    seg = a[int(loop_from * SR):]
    if len(seg) < xf * 2:
        seg = a
    xf = min(xf, len(seg) // 2)
    while len(out) < n:
        ramp = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
        mix = out[-xf:] * (1 - ramp) + seg[:xf] * ramp
        out = np.concatenate([out[:-xf], mix, seg[xf:]])
    return out[:n]


def level(a):
    w = int(WIN * SR)
    nb = max(1, len(a) // w)
    rms = np.array([np.sqrt((a[i * w:(i + 1) * w] ** 2).mean()) + 1e-9 for i in range(nb)])
    db = 20 * np.log10(rms)
    med = float(np.median(db))
    gain = np.clip(med - db, 0, MAX_BOOST)
    x = np.arange(len(a))
    g = 10 ** (np.interp(x, np.arange(nb) * w + w / 2, gain) / 20)
    b = a * g[:, None].astype(np.float32)
    peak = np.abs(b).max()
    if peak > 0.98:
        b *= 0.98 / peak
    rms2 = np.array([np.sqrt((b[i * w:(i + 1) * w] ** 2).mean()) + 1e-9 for i in range(nb)])
    db2 = 20 * np.log10(rms2)
    return b, db2, float(np.median(db2))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--song", required=True)
    ap.add_argument("--length", type=float, required=True, help="成片秒數")
    ap.add_argument("--out", required=True)
    ap.add_argument("--loop-from", type=float, default=0.0, help="歌不夠長時從第幾秒接回去")
    a = ap.parse_args(argv)
    folder = Path(a.folder)
    out = Path(a.out) if Path(a.out).is_absolute() else folder / a.out
    x = extend(read(a.song), a.length, a.loop_from)
    x, db, med = level(x)
    n = len(x)
    fi, fo = min(int(2 * SR), n // 3), min(int(4 * SR), n // 3)
    x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", str(out)],
                   input=x.tobytes(), check=True)
    inner = db[1:-2] if len(db) > 4 else db
    low = [(i * WIN, float(v - med)) for i, v in enumerate(db) if 1 <= i < len(db) - 2 and v - med < LOW_OK]
    rec = {"song": str(Path(a.song).resolve()), "bed": str(out.resolve()), "length": round(n / SR, 2),
           "min_rel_db": round(float(min(inner) - med), 1) if len(inner) else 0.0, "low": low[:10], "ok": not low}
    (folder / "_ir").mkdir(exist_ok=True)
    (folder / "_ir" / "配樂底.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    if low:
        print("ERROR: 拉平後還有太小聲的地方（歌曲本身停住或幾乎沒聲音）：" + "、".join(f"{t:.0f} 秒" for t, _ in low[:5])
              + "。換一首、或用 --loop-from 跳過那段")
        sys.exit(1)
    print(f"OK -> {out}（{n / SR:.1f} 秒，最小聲的地方比中位數小 {rec['min_rel_db']} dB）")


if __name__ == "__main__":
    main(sys.argv[1:])

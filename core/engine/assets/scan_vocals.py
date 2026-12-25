#!/usr/bin/env python3
"""Beat Cut Editor — 曲庫人聲區間初篩工具.

口播墊樂時,音樂裡有人在唱歌會跟旁白打架。catalog.md 目前只有兩首標了 vocals,
其餘「人聲未標」= 每次墊樂都在賭。這支工具把整個曲庫掃一遍,標出「疑似人聲」區間。

原理:流行編曲的主唱幾乎都置中(center-panned)。
  mid  = (L+R)/2  → 含主唱 + 貝斯 + 大鼓
  side = (L-R)/2  → 只有兩側樂器,沒有主唱
在人聲頻段(200–4000Hz)比較兩者能量,mid 明顯壓過 side 且持續一段時間 = 疑似人聲。

⚠️ 這是**機器初篩,不是確認**。置中的獨奏樂器(合成器 lead、鋼琴)會誤報。
   結果請人工聽過再寫進 beats.json 的 vocals 欄位。

用法:
    ~/diandian-muse/py scan_vocals.py <music-library 資料夾或單一 mp3>
"""
import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 16000
WIN = 0.25
MIN_RUN = 1.2
GAP_MERGE = 0.8
RATIO_DB = 6.0


def _decode(src: Path, mode: str) -> np.ndarray:
    """用 ffmpeg 取出 mid 或 side 聲道,並帶通到人聲頻段。"""
    pan = "0.5*c0+0.5*c1" if mode == "mid" else "0.5*c0-0.5*c1"
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        out = Path(tf.name)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src),
           "-af", f"pan=mono|c0={pan},highpass=f=200,lowpass=f=4000",
           "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg 失敗({src.name} / {mode}):\n{r.stderr[:400]}")
    with wave.open(str(out), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    out.unlink(missing_ok=True)
    return data.astype(np.float64) / 32768.0


def _rms_windows(x: np.ndarray) -> np.ndarray:
    n = int(SR * WIN)
    usable = len(x) - len(x) % n
    if usable <= 0:
        return np.zeros(0)
    return np.sqrt((x[:usable].reshape(-1, n) ** 2).mean(axis=1) + 1e-12)


def scan(src: Path):
    mid, side = _decode(src, "mid"), _decode(src, "side")
    n = min(len(mid), len(side))
    m, s = _rms_windows(mid[:n]), _rms_windows(side[:n])
    k = min(len(m), len(s))
    if k == 0:
        return []
    centered = 20 * np.log10(m[:k] / (s[:k] + 1e-9))
    loud = m[:k] > (m[:k].max() * 0.06)
    flag = (centered > RATIO_DB) & loud


    spans, start = [], None
    for i, f in enumerate(flag):
        if f and start is None:
            start = i
        elif not f and start is not None:
            spans.append((start * WIN, i * WIN))
            start = None
    if start is not None:
        spans.append((start * WIN, len(flag) * WIN))

    merged = []
    for a, b in spans:
        if merged and a - merged[-1][1] <= GAP_MERGE:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [(round(a, 1), round(b, 1)) for a, b in merged if b - a >= MIN_RUN]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="music-library 資料夾,或單一音檔")
    args = ap.parse_args()
    t = Path(args.target).expanduser()
    files = sorted(t.rglob("*.mp3")) if t.is_dir() else [t]
    if not files:
        sys.exit(f"找不到 mp3: {t}")

    print("⚠️  機器初篩結果 —— 置中樂器會誤報,寫進 beats.json 前請人工聽過確認\n")
    report = {}
    for f in files:
        spans = scan(f)
        report[f.name] = spans
        head = f"{f.parent.name}/{f.name}"
        if spans:
            total = sum(b - a for a, b in spans)
            print(f"🎤 {head}")
            print(f"    疑似人聲 {len(spans)} 段 / 共 {total:.0f} 秒")
            for a, b in spans:
                print(f"      {a:6.1f} – {b:6.1f}s")
        else:
            print(f"✅ {head}\n    沒有偵測到明顯置中人聲(較可能是純演奏)")
        print()
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

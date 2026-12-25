#!/usr/bin/env python3
"""Beat Cut Editor — 錄音體檢（先量出問題,再對症下藥）.

口說影片的聲音比畫面重要。這支先分析素材的錄音狀況:
底噪多大、有沒有電流嗡嗡聲、音量夠不夠、有沒有爆音、齒音重不重,
再建議該用哪一組修復參數(強/中/輕),而不是所有片子都套同一組。

用法: ~/diandian-muse/py audio_check.py <影片或音檔> [--json out.json]
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from media_tools import find_ffmpeg_pair


def find_ff():
    ff, _ = find_ffmpeg_pair()
    if not ff:
        sys.exit("找不到 ffmpeg；請先安裝 ffmpeg")
    return ff


FFMPEG = find_ff()
SR = 44100


def load_audio(path, max_sec=180):
    r = subprocess.run(
        [FFMPEG, "-v", "quiet", "-i", str(path), "-t", str(max_sec),
         "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True)
    a = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if a.size == 0:
        sys.exit("讀不到音訊(這個檔可能沒有聲音)")
    return a


def db(x):
    return 20 * np.log10(max(float(x), 1e-9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--json")
    args = ap.parse_args()
    p = Path(args.media).expanduser().resolve()
    a = load_audio(p)


    win = int(SR * 0.05)
    n = len(a) // win
    frames = a[:n * win].reshape(n, win)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    rms_db = np.array([db(v) for v in rms])


    w = max(1, int(0.5 / 0.05))
    if n > w:
        sliding = np.convolve(rms, np.ones(w) / w, mode="valid")
        noise_db = db(sliding.min())
    else:
        noise_db = float(np.percentile(rms_db, 5))
    speech_db = float(np.percentile(rms_db, 75))
    snr = speech_db - noise_db
    peak_db = db(np.abs(a).max())
    clipped = float((np.abs(a) > 0.985).mean() * 100)


    seg = a[:SR * 20] if len(a) > SR * 20 else a
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1 / SR)

    def band(lo, hi):
        m = (freqs >= lo) & (freqs < hi)
        return float(spec[m].mean()) if m.any() else 0.0

    total = band(20, 16000) + 1e-9
    hum = max(band(45, 65), band(95, 125)) / total
    low_rumble = band(20, 80) / total
    sibil = band(6000, 9000) / total
    presence = band(2000, 5000) / total

    issues, chain = [], []


    if snr < 30:
        level = "強"
        chain += ["anlmdn=s=0.0005", "afftdn=nr=20:nf=-20:tn=1"]
        issues.append(f"底噪偏高（訊噪比 {snr:.0f} dB，理想 >35）— 用強力降噪")
    elif snr < 38:
        level = "中"
        chain.append("afftdn=nf=-25:nt=w:tn=1")
        issues.append(f"底噪中等（訊噪比 {snr:.0f} dB）— 一般降噪")
    else:
        level = "輕"
        chain.append("afftdn=nf=-30")
        issues.append(f"錄音乾淨（訊噪比 {snr:.0f} dB）— 只做輕度降噪就好")

    if hum > 0.05 or low_rumble > 0.30:
        chain.append("highpass=f=100")
        issues.append("有低頻嗡嗡聲/電流聲 — 切掉 100Hz 以下")
    else:
        chain.append("highpass=f=75")

    if presence < 0.16:
        chain.append("equalizer=f=3000:t=q:w=1.2:g=3")
        issues.append("人聲偏悶 — 提升 3kHz 讓咬字清楚")

    if sibil > 0.10:
        chain.append("deesser=i=0.4")
        issues.append("齒音（ㄙ、ㄘ）偏刺 — 加去齒音")

    chain.append("acompressor=threshold=-18dB:ratio=3:attack=8:release=180")
    if speech_db < -28:
        issues.append(f"整體音量偏小（人聲 {speech_db:.0f} dB）— 響度標準化會拉起來")
    if clipped > 0.05:
        issues.append(f"⚠️ 有 {clipped:.2f}% 的取樣爆音（錄製時已破音，無法完全修復）")

    print(f"🎧 錄音體檢：{p.name}")
    print(f"   人聲 {speech_db:.0f} dB｜底噪 {noise_db:.0f} dB｜"
          f"訊噪比 {snr:.0f} dB｜峰值 {peak_db:.1f} dB")
    print(f"   建議降噪強度：{level}")
    print("\n📋 發現的狀況：")
    for i in issues:
        print(f"   · {i}")
    print(f"\n🔧 建議的處理鏈：\n   {','.join(chain)}")
    print("\n（把它填進 EDL 的 \"audio\": {\"chain\": \"...\"}，"
          "render 會照這組處理；最後仍會做 -14 LUFS 響度標準化）")

    if args.json:
        Path(args.json).write_text(json.dumps({
            "speech_db": speech_db, "noise_db": noise_db, "snr": snr,
            "peak_db": peak_db, "clipped_pct": clipped, "level": level,
            "issues": issues, "chain": ",".join(chain)}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

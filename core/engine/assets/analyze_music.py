#!/usr/bin/env python3
"""Beat Cut Editor — 音樂節拍分析（自帶音樂 / MV 模式用）.

對一首歌產出同名 .beats.json:BPM、每拍時間戳、高/低能量段落。
內建曲庫已預先分析好;這支是給「用戶自帶原創音樂」時現場分析用。

用法: ~/diandian-muse/py analyze_music.py <音檔或資料夾>
"""
import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import librosa

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"}


def detect_sections(y, sr, duration):
    hop = 2048
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)
    win = max(1, int(2.0 * sr / hop))
    smooth = np.convolve(rms, np.ones(win) / win, mode="same")
    thresh = np.median(smooth)
    high = smooth > thresh * 1.15
    sections, cur, start = [], bool(high[0]), 0.0
    for t, h in zip(times, high):
        if bool(h) != cur:
            if t - start >= 4.0:
                sections.append({"energy": "high" if cur else "low",
                                 "start": round(start, 2), "end": round(float(t), 2)})
                cur, start = bool(h), float(t)
    sections.append({"energy": "high" if cur else "low",
                     "start": round(start, 2), "end": round(duration, 2)})
    return sections


def analyze(audio: Path):
    y, sr = librosa.load(str(audio), sr=22050, mono=True)
    duration = float(len(y)) / sr
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    beats = librosa.frames_to_time(beat_frames, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])
    data = {
        "file": audio.name,
        "duration_sec": round(duration, 2),
        "bpm": round(bpm, 1),
        "beat_interval_sec": round(60.0 / bpm, 3) if bpm else None,
        "beats": [round(float(b), 3) for b in beats],
        "sections": detect_sections(y, sr, duration),
    }
    out = audio.with_suffix(".beats.json")
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    n_high = sum(1 for s in data["sections"] if s["energy"] == "high")
    print(f"  {audio.name}: {data['duration_sec']}s | {data['bpm']} BPM | "
          f"{len(data['beats'])} beats | {n_high} 段副歌 → {out.name}")
    return data


def main():
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print("用法: ~/diandian-muse/py analyze_music.py <音檔或資料夾>")
        return
    target = Path(sys.argv[1]).expanduser().resolve()
    if target.is_dir():
        files = sorted(p for p in target.iterdir()
                       if p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("."))
    elif target.suffix.lower() in AUDIO_EXTS:
        files = [target]
    else:
        sys.exit(f"不是音檔或資料夾: {target}")
    if not files:
        sys.exit("沒有找到音檔")
    print(f"分析 {len(files)} 首...", flush=True)
    for f in files:
        analyze(f)
    print("完成")


if __name__ == "__main__":
    main()

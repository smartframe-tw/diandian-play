#!/usr/bin/env python3

"""點點剪｜去掉喀喀聲。

AI 聽不到聲音，不要自己猜位置壓音量：這支用「人聲到不了的高頻（16.5 kHz 以上）突然冒出來」一下一下找，
只把那幾毫秒換成前後的聲音，人聲留著。
  ~/diandian-muse/py declick.py --找 "素材.mp4" [起秒] [長度]          # 只列出哪幾秒有
  ~/diandian-muse/py declick.py "素材.mp4" 起秒 長度 "輸出.wav"         # 去掉，印出剩幾下
成片清單直接用：鏡頭寫 "去喀聲": true，ddrender 輸出時自動做，字幕、總長都不變。
量成片會誤報（壓縮過，子音像喀聲）：要驗收就量 _ir/work/_輸出暫存/mix.wav。
素材音質沒有高頻（手機壓縮過、8 kHz 以下）就找不到，會老實說。"""
import subprocess
import sys

import numpy as np

R = 48000
N, H = 512, 64


def read(p, ss=0.0, t=None):
    c = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{ss:.3f}"] + (["-t", f"{t:.3f}"] if t else []) + ["-i", str(p), "-vn", "-ac", "2", "-ar", str(R), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(c, capture_output=True).stdout, np.float32).reshape(-1, 2).copy()


def _stft(x):
    w = np.hanning(N + 1)[:N]
    x = np.pad(x, (N, N + H))
    return np.fft.rfft(np.stack([x[i:i + N] * w for i in range(0, len(x) - N, H)]), axis=1)


def _istft(X, n):
    w = np.hanning(N + 1)[:N]
    y, g = np.zeros(len(X) * H + N), np.zeros(len(X) * H + N)
    for i, s in enumerate(np.fft.irfft(X, N, axis=1)):
        y[i * H:i * H + N] += s * w
        g[i * H:i * H + N] += w * w
    return (y / np.maximum(g, 1e-6))[N:N + n]


def _flag(X, over, sure=False):
    f = np.fft.rfftfreq(N, 1 / R)
    e = 20 * np.log10(np.sqrt((np.abs(X[:, (f > 16500) & (f < 21000)]) ** 2).mean(1)) + 1e-7)
    k = 47
    pad = np.pad(e, k, mode="edge")
    base = np.median(np.lib.stride_tricks.sliding_window_view(pad, 2 * k + 1), axis=1)
    d = e - np.maximum(base, np.median(e))
    if sure:
        s = 20 * np.log10(np.sqrt((np.abs(X[:, (f > 5000) & (f < 10000)]) ** 2).mean(1)) + 1e-7)
        top = lambda a: np.lib.stride_tricks.sliding_window_view(np.pad(a, 3, mode="edge"), 7).max(1)
        d = np.where((top(e) > -30) & (top(e) - top(s) > -20), d, 0)
    return d, e


def find(x, over=13.0, sure=False):
    """[(第幾秒, 比旁邊高幾 dB)]。sure＝只算確定是喀聲的（沒人交代、程式自動做時用）"""
    d, _ = _flag(_stft(x.mean(1) if x.ndim == 2 else x), over, sure)
    out = []
    for i in np.argsort(-d):
        if d[i] < over:
            break
        t = i * H / R - N / 2 / R
        if all(abs(t - o[0]) > 0.05 for o in out):
            out.append((round(float(t), 2), round(float(d[i]))))
    return sorted(out)


def clean(x, over=9.0, rounds=3, sure=False):
    y = x.copy()
    for _ in range(rounds):
        d, _e = _flag(_stft(y.mean(1)), over, sure)
        hit = np.flatnonzero(d > over)
        if not len(hit):
            break
        m = np.zeros(len(d), bool)
        for i in hit:
            m[max(0, i - 5):i + 6] = True
        runs = np.split(np.flatnonzero(m), np.flatnonzero(np.diff(np.flatnonzero(m)) > 1) + 1)
        for ch in range(y.shape[1]):
            X = _stft(y[:, ch])
            for r in runs:
                a, b = r[0], r[-1]
                if b - a > 60:
                    continue
                L, Rr = np.abs(X[max(0, a - 14):max(1, a - 2)]), np.abs(X[b + 3:b + 15])
                if not len(L) or not len(Rr):
                    continue
                u = np.linspace(0, 1, b - a + 1)[:, None]
                want = np.median(L, 0) * (1 - u) + np.median(Rr, 0) * u
                mag = np.abs(X[a:b + 1])
                X[a:b + 1] *= np.minimum(1, want * 1.25 / np.maximum(mag, 1e-9))
            y[:, ch] = _istft(X, len(y))
    return y.astype(np.float32)


def save(y, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(R), "-ac", "2", "-i", "-", str(out)], input=y.clip(-1, 1).tobytes(), check=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a and a[0] == "--找":
        s0 = float(a[2]) if len(a) > 2 else 0.0
        x = read(a[1], s0, float(a[3]) if len(a) > 3 else None)
        k = find(x, sure=True)
        maybe = len(find(x)) - len(k)
        print(f"喀聲 {len(k)} 下：" + "、".join(f"{s0 + t:.2f} 秒（高 {d} dB）" for t, d in k) if k else "沒找到喀聲（或素材沒有高頻可以判斷）")
        if maybe > 0:
            print(f"另外 {maybe} 下多半是人聲的子音，不是喀聲，不用修")
    elif len(a) == 4:
        x = read(a[0], float(a[1]), float(a[2]))
        y = clean(x)
        save(y, a[3])
        print(f"OK -> {a[3]}　原本 {len(find(x))} 下，剩 {len(find(y))} 下")
    else:
        print(__doc__)

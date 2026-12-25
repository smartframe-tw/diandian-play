#!/usr/bin/env python3

"""點點剪｜整支片的音量。

以前最後用 loudnorm 一次做完：它邊播邊調，開頭只有配樂就拉很大，講過話之後又收回去，沒人講話的段落配樂小到聽不見。
現在全部先量再調，每一段的音量從頭到尾固定：
  1. 每一段講話、現場聲各自調到一樣大（錄得小聲的拉起來）
  2. 配樂：有人講話時墊在底下；空 1.2 秒以上沒人講話就慢慢升起來，下一句開口前降回去
  3. 整支只乘一個固定的倍數到 −14 LUFS，太尖的峰值用限幅器壓住
"""
import re
import subprocess
import wave
try:
    import nowin
except ImportError:
    pass

try:
    import numpy as np
except ImportError:
    np = None

TALK = -16.0
UNDER = 18.0
ALONE = 5.0
DB0 = -16.0
GAP, DOWN, UP = 1.2, 0.35, 0.8
HZ = 20


def lufs(args, af=""):
    """量整段響度；沒聲音、太短回 None。args＝ffmpeg 的輸入參數。"""
    for way in ("ebur128=framelog=quiet", "ebur128"):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *[str(a) for a in args], "-vn", "-af", (af + "," if af else "") + way, "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            break
    m = re.findall(r"\bI:\s*(-?[\d.]+|-inf)\s*LUFS", r.stderr)
    v = float(m[-1]) if m and m[-1] != "-inf" else -99.0
    return v if v > -60 else None


def talk_gain(args, vol=1.0, lo=-10.0, hi=20.0):
    """這段講話要再乘幾 dB 才會跟別段一樣大。"""
    v = lufs(args, f"volume={vol}")
    return 0.0 if v is None else max(lo, min(hi, TALK - v))


def _rms(path, hz=HZ):
    sr = 8000
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, stdin=subprocess.DEVNULL)
    a = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    n = sr // hz
    a = a[:len(a) // n * n].reshape(-1, n)
    return (a ** 2).mean(1) if len(a) else np.zeros(1)


def voice_spans(path):
    """旁白檔裡真的有出聲的時間（中間停 1.2 秒以上才算斷開）。"""
    if np is None:
        return [[0.0, 1e6]]
    e = 10 * np.log10(_rms(path) + 1e-10)
    out = []
    for i in np.where(e > max(-50.0, np.percentile(e, 95) - 28))[0]:
        t = i / HZ
        if out and t - out[-1][1] < GAP:
            out[-1][1] = t + 1 / HZ
        else:
            out.append([t, t + 1 / HZ])
    return out


def bed_curve(rms, spans, length, db=DB0):
    """配樂每 1/20 秒要乘幾 dB。回傳（曲線, 這首歌平常多大）。"""
    n = max(2, int(np.ceil(length * HZ)) + 1)
    e = np.interp(np.arange(n), np.arange(len(rms)), rms)

    pad = 8 * HZ
    k = np.exp(-0.5 * (np.arange(-pad, pad + 1) / (2.5 * HZ)) ** 2)
    sm = np.convolve(np.pad(e, pad, mode="reflect" if n > pad else "edge"), k / k.sum(), "valid")[:n]
    lv = 10 * np.log10(sm + 1e-10)
    mid = float(np.median(lv[lv > lv.max() - 25]))
    g = np.clip(mid - lv, -6, 14)
    if n > 6 * HZ:
        g[-3 * HZ:] = g[-3 * HZ]
        g[:HZ] = g[HZ]
    join = []
    for a, b in sorted([a, b] for a, b in spans if b > a):
        if join and a - join[-1][1] < GAP:
            join[-1][1] = max(join[-1][1], b)
        else:
            join.append([a, b])
    t = np.arange(n) / HZ
    talk = np.zeros(n)
    for a, b in join:
        if a < GAP:
            a = -1.0
        talk = np.maximum(talk, np.clip(np.minimum((t - (a - DOWN)) / DOWN, 1 - (t - b) / UP), 0, 1))
    adj = max(-10.0, min(10.0, db - DB0))
    want = TALK - ALONE + adj - (UNDER - ALONE) * talk
    return g + np.minimum(want, TALK - 2), mid


def level_bed(bed, out, spans, length, db=DB0):
    """把配樂底照曲線調好寫成 out（48k 雙聲道）。一次只讀一小段，長片也不吃記憶體。"""
    rms = _rms(bed)
    curve, mid = bed_curve(rms, spans, length, db)
    real = lufs(["-i", bed])
    curve = curve - mid - ((real - 10 * np.log10(np.mean(rms) + 1e-10)) if real is not None else 0.0)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(bed), "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(48000)
        pos, x = 0, np.arange(len(curve))
        while True:
            b = p.stdout.read(48000 * 4 * 10)
            if not b:
                break
            a = np.frombuffer(b[:len(b) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32)
            g = 10 ** (np.interp((pos + np.arange(len(a))) / 48000 * HZ, x, curve) / 20)
            w.writeframes(np.clip(a * g[:, None], -32767, 32767).astype(np.int16).tobytes())
            pos += len(a)
    if p.wait() != 0 or not pos:
        raise RuntimeError("配樂調音量失敗")


def master(raw, out, target=-14.0):
    """整支乘一個固定倍數到 −14 LUFS，尖峰限幅。回傳最後的響度（沒聲音回 None）。"""
    def go(af):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)], check=True, stdin=subprocess.DEVNULL)
    v = lufs(["-i", raw])
    if v is None:
        go("anull")
        return None
    g, now = min(30.0, target - v), None
    for _ in range(4):
        go(f"volume={g:.2f}dB,aresample=192000,alimiter=limit=0.82:attack=3:release=80:level=disabled,aresample=48000")
        now = lufs(["-i", out])
        if now is None or abs(now - target) < 0.3 or g >= 30:
            break
        g = min(30.0, g + (target - now))
    return now

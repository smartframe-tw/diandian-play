"""點點剪｜嘴型和聲音有沒有對上。

做法（用 Google MediaPipe 臉部 478 點模型 models/face_landmarker.task，Apache 2.0；需要 numpy、mediapipe）：
  1. 每一格量上下內唇的距離 ÷ 嘴寬＝嘴巴張多開。
  2. 聲音每一格的音量（對數）＝講話起伏。
  3. 每個「有臉、有人在講話、3 秒以上」的鏡頭，把兩條曲線前後挪 ±10 格比對，找最吻合的差距；整支片再合計一次（最準）。
  4. 吻合度不夠就跳過：A 的聲音配 B 的畫面、畫面上的人沒在講話，都對不起來 → 不擋。
判定：聲音比嘴巴早 0.07 秒、或晚 0.1 秒以上（人眼對「聲音先到」比較敏感），而且兩個以上鏡頭都量出一樣的差距
（或一個 8 秒以上的鏡頭吻合度很高）→ 不過；只有一段像錯位 → 只提醒（可能是配旁白的畫面碰巧像）。
臉太小、側臉、嘴被擋住會跳過，這些還是要靠審片看。

用法：
  ~/diandian-muse/py check_lipsync.py "<成片>"          → 印出結果；不過結束代碼 1
  import：check(檔) → {"ok", "lag", "shots": [...], "bad": [...], "warn": [...], "checked": 幾個鏡頭}
"""
import math
import pathlib
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys

import numpy as np
import cv2

LM_MODEL = pathlib.Path(__file__).with_name("models") / "face_landmarker.task"
LONG = 720
MAXLAG = 18
USE_LAG = 15
NEAR_LAG = 8
FAR_CORR = 0.5
MIN_SHOT = 3.0
EARLY_S, LATE_S = 0.07, 0.10
MIN_CORR = 0.35
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass


def _fps(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip()
    try:
        a, b = r.split("/")
        fps = float(a) / float(b)
    except Exception:
        fps = 30.0
    return fps if 10 < fps < 121 else 30.0


def mouth_motion(f, fps, windows=None, deadline=None):
    """每一格嘴巴張開多少（上下內唇距離 ÷ 嘴寬；沒臉＝nan）。用 MediaPipe 臉部 478 點。
    windows＝只看這幾段 [(起, 訖)]，其他當沒臉；deadline（time.time()）到了就停。回傳 (曲線, 有沒有看完)。"""
    import mediapipe as mp
    from mediapipe.tasks.python import vision, BaseOptions
    opt = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_buffer=LM_MODEL.read_bytes()),
                                       running_mode=vision.RunningMode.VIDEO, num_faces=1,
                                       min_face_detection_confidence=0.4, min_tracking_confidence=0.4)
    lm = vision.FaceLandmarker.create_from_options(opt)
    r0 = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip().split(",")
    try:
        sw, sh = int(r0[0]), int(r0[1])
    except Exception:
        sw, sh = 1920, 1080
    k = LONG / max(sw, sh)
    W, H = int(sw * k) // 2 * 2, int(sh * k) // 2 * 2
    size = W * H * 3
    out, i, full = [], 0, True
    for w0, w1 in windows if windows is not None else [(0, None)]:
        i = max(i, round(w0 * fps))
        out += [np.nan] * (i - len(out))
        p = subprocess.Popen(["ffmpeg", "-v", "error", *(["-ss", f"{i / fps:.3f}"] if i else []), *(["-t", f"{w1 - i / fps:.3f}"] if w1 else []), "-i", str(f), "-an",
                              "-vf", f"fps={fps},scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        i, full = _mouths(p, size, W, H, fps, lm, mp, out, i, deadline)
        p.kill()
        p.wait()
        if not full:
            break
    lm.close()
    return np.array(out, dtype=float), full


def _mouths(p, size, W, H, fps, lm, mp, out, i, deadline):
    import time
    while True:
        b = p.stdout.read(size)
        if len(b) < size:
            return i, True
        if deadline and i % 30 == 0 and time.time() > deadline:
            return i, False
        im = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.frombuffer(b, np.uint8).reshape(H, W, 3))
        r = lm.detect_for_video(im, int(i * 1000 / fps))
        v = np.nan
        if r.face_landmarks:
            q = r.face_landmarks[0]
            mw = math.hypot((q[61].x - q[291].x) * W, (q[61].y - q[291].y) * H)
            fh = abs(q[10].y - q[152].y) * H
            if fh >= 60 and mw > 1:
                v = math.hypot((q[13].x - q[14].x) * W, (q[13].y - q[14].y) * H) / mw
        out.append(v)
        i += 1


def audio_env(f, fps, n):
    """每一格的聲音起伏（對數音量的變化量，只取變大的部分＝開口發聲）。"""
    sr = 16000
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                       capture_output=True)
    a = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    hop = sr / fps
    e = np.array([math.log10(float((a[int(k * hop):int((k + 1) * hop)] ** 2).mean()) + 1e-8) if int(k * hop) < len(a) else -8
                  for k in range(n)])
    loud = e > (np.percentile(e, 90) - 2.0)
    return np.convolve(e, np.ones(3) / 3, mode="same"), loud


def _z(x):
    s = x.std()
    return (x - x.mean()) / s if s > 1e-6 else x * 0


def _shots(m, fps):
    """連續有臉的段落（中間短暫沒抓到 ≤0.3 秒的補起來），至少 MIN_SHOT 秒。"""
    ok = ~np.isnan(m)
    runs, s, gap = [], None, 0
    for i, v in enumerate(ok):
        if v:
            if s is None:
                s = i
            gap = 0
        elif s is not None:
            gap += 1
            if gap > fps * 0.3:
                runs.append((s, i - gap + 1))
                s, gap = None, 0
    if s is not None:
        runs.append((s, len(m) - gap))
    return [r for r in runs if r[1] - r[0] >= fps * MIN_SHOT]


def check(f, windows=None, deadline=None):
    if not LM_MODEL.exists():
        return dict(ok=True, skipped="沒有臉部 478 點模型", shots=[], bad=[], checked=0)
    fps = _fps(f)
    if windows is not None and not windows:
        return dict(ok=True, fps=round(fps, 2), shots=[], bad=[], checked=0, lag=None)
    m, full = mouth_motion(f, fps, windows, deadline)
    if len(m) < fps * MIN_SHOT:
        return dict(ok=True, skipped="片太短", shots=[], bad=[], checked=0)
    a, loud = audio_env(f, fps, len(m))
    idx = np.arange(len(m))
    good = ~np.isnan(m)
    if good.sum() < 2:
        return dict(ok=True, fps=round(fps, 2), shots=[], bad=[], checked=0, lag=None)
    mf = np.interp(idx, idx[good], m[good])
    early, late = -EARLY_S * fps, LATE_S * fps
    shots, tot, wsum = [], np.zeros(2 * MAXLAG + 1), 0
    for s0, e0 in _shots(m, fps):
        s1, e1 = max(s0, MAXLAG), min(e0, len(m) - MAXLAG)
        if e1 - s1 < fps * MIN_SHOT or loud[s1:e1].mean() < 0.5:
            continue
        mm = _z(mf[s1:e1])
        cs = np.array([float((mm * _z(a[s1 + l:e1 + l])).mean()) for l in range(-MAXLAG, MAXLAG + 1)])
        k = int(cs.argmax())
        lag = k - MAXLAG
        if cs[k] < (MIN_CORR if abs(lag) <= NEAR_LAG else FAR_CORR) or abs(lag) > USE_LAG:
            continue
        tot += cs * (e1 - s1)
        wsum += e1 - s1
        shots.append(dict(start=round(s0 / fps, 1), end=round(e0 / fps, 1), lag=lag, corr=round(float(cs[k]), 2),
                          bad=lag <= early - 1 or lag >= late + 1))
    if not shots:
        return dict(ok=True, fps=round(fps, 2), shots=[], bad=[], checked=0, lag=None, late=not full)
    lag = int(tot.argmax()) - MAXLAG
    support = [x for x in shots if abs(x["lag"] - lag) <= 1]


    sure = len(support) >= 2 or any(x["end"] - x["start"] >= 8 and x["corr"] >= 0.45 for x in support)
    whole_bad = (lag <= early or lag >= late) and sure
    agree = [x for x in shots if x["bad"] and sum(abs(y["lag"] - x["lag"]) <= 1 for y in shots if y["bad"]) >= 2]
    bad = [x for x in shots if x["bad"] and (x in agree or (x["end"] - x["start"] >= 8 and x["corr"] >= 0.45))]
    warn = [x for x in shots if x["bad"] and x not in bad]
    return dict(ok=not whole_bad and not bad, fps=round(fps, 2), lag=lag, whole_bad=whole_bad, sure=sure,
                shots=shots, bad=bad, warn=warn, checked=len(shots), seconds=round(wsum / fps, 1), late=not full)


def _t(x):
    return f"{int(x // 60):02d}:{x % 60:04.1f}"


def _how(lag, fps):
    ms = round(abs(lag) / fps * 1000)
    return f"聲音比嘴巴早 {-lag} 格（{ms} 毫秒）" if lag < 0 else f"聲音比嘴巴晚 {lag} 格（{ms} 毫秒）"


def describe(r):
    if r.get("skipped"):
        return f"嘴型：跳過（{r['skipped']}）"
    if not r["checked"]:
        return "嘴型：沒有看得清楚、正在講話的臉（或畫面上的人不是講話的人），跳過"
    tip = "".join(f"；提醒 {_t(b['start'])}–{_t(b['end'])} 量起來像{_how(b['lag'], r['fps'])}，"
                  "只有這一段、可能是畫面上的人沒在講這句（例如配旁白），請在審片時看一下" for b in r.get("warn", []))
    if r["ok"]:
        return f"嘴型：比對 {r['checked']} 個鏡頭共 {r['seconds']} 秒，對得上" +             (f"（差 {r['lag']} 格）" if r["sure"] else "（能比對的鏡頭不多，僅供參考）") + tip
    out = []
    if r["whole_bad"]:
        out.append(f"整支片{_how(r['lag'], r['fps'])}")
    for b in r["bad"]:
        out.append(f"{_t(b['start'])}–{_t(b['end'])} {_how(b['lag'], r['fps'])}")
    return "嘴型對不上：" + "；".join(out) + tip


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    r = check(sys.argv[1])
    print(describe(r))
    if "--詳細" in sys.argv:
        for w in r["shots"]:
            print(w)
    sys.exit(0 if r["ok"] else 1)

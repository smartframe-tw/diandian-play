"""點點剪｜挑素材前先篩畫質，並找出每支影片「最穩、最清楚」的那幾秒。

每支影片「逐秒」打分數，不再每 3 秒取平均（平均會把一兩下明顯的抖蓋掉）：
  晃動＝每秒 15 張（960x540 換算），追蹤畫面特徵點算出上下左右＋轉動，扣掉 1 秒平滑後的正常運鏡路徑，
        剩下的偏移量取「這一秒的平均」和「這一秒最晃的那一下」。特徵點用 RANSAC 挑背景，小朋友跑來跑去不會被當成晃。
  清晰＝看主角：有人臉模型（models/face_detection_yunet.onnx）就量人臉清不清楚；沒有臉或沒有模型就量畫面中間那塊。
        背景的草、樹葉很清楚但臉糊掉，不會再被當成有對焦。
  聲音＝每秒音量和人聲比例。畫面不能用但有人講話、笑、叫的秒數會列在 keep_audio：聲音留著，畫面蓋別的鏡頭。
分數跟「同一台相機」（同機型＋同解析度）的其他秒數比，不用固定門檻。被標記的只是可疑，AI 要看截圖確認
（天空、霧、夜景、刻意淺景深會被誤判成失焦；跑步、搭車的晃可能是刻意的）。

用法：
  ~/diandian-muse/py qc_focus_shake.py "<素材資料夾>" [其他素材資料夾…]   → 寫 <主資料夾>/_ir/qc.json，印出每支最好的片段和可疑處
  ~/diandian-muse/py qc_focus_shake.py --best "<影片>" 3                    → 這支影片裡最穩最清楚的 3 秒（前三名）
  import：scan_file(檔) → 每秒分數；best_windows(結果, 秒數)；stabilize(檔, 輸出, 起, 長)
需要 numpy、opencv-python（免費）：沒有就 `~/diandian-muse/py -m pip install numpy opencv-python`。
"""
import json
import math
import os
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import footage
import proxy

try:
    import numpy as np
    import cv2
except ImportError:
    sys.exit("缺少套件：請先執行  ~/diandian-muse/py -m pip install numpy opencv-python")

FW, FH = 960, 540
MW, MH = 480, 270
FPS = 15
HALF_DIAG = math.hypot(FW, FH) / 2
VIDEO = {".mp4", ".mov", ".m4v", ".mts", ".avi", ".mkv"}
FACE_MODEL = pathlib.Path(__file__).with_name("models") / "face_detection_yunet.onnx"

SHARP_RATIO = 0.45
JIT_RATIO = 2.5
JIT_MIN = 3.0
JIT_ABS = 7.0
PEAK_ABS = 16.0
JIT_HEAVY = 14.0
VOICE_DB = -38.0


def _ffmpeg_frames(f, start=0.0, dur=None):
    cut = ["-ss", f"{start}"] + (["-t", f"{dur}"] if dur else [])
    p = subprocess.Popen(["ffmpeg", "-v", "error", *cut, "-i", str(f), "-an",
                          "-vf", f"fps={FPS},scale={FW}:{FH},format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = FW * FH
    try:
        while True:
            b = p.stdout.read(size)
            if len(b) < size:
                break
            yield np.frombuffer(b, np.uint8).reshape(FH, FW)
    finally:
        p.stdout.close()
        p.wait()


_tls = threading.local()
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass


def _face_det():
    """這條工作的人臉辨識器；沒有模型或載入失敗回 None（改看畫面中間）。
    模型先讀進記憶體再交給 OpenCV：Windows 的 OpenCV 讀不到中文路徑（帳號名稱是中文時外掛就在中文路徑底下）。"""
    det = getattr(_tls, "face", None)
    if det is None:
        det = False
        if FACE_MODEL.exists() and hasattr(cv2, "FaceDetectorYN"):
            opt = ((FW, FH), 0.6, 0.3, 50)
            for how in (lambda: cv2.FaceDetectorYN.create("onnx", np.fromfile(FACE_MODEL, np.uint8), np.empty(0, np.uint8), *opt),
                        lambda: cv2.FaceDetectorYN.create(str(FACE_MODEL), "", *opt)):
                try:
                    det = how()
                    break
                except Exception:
                    continue
        _tls.face = det
    return det or None


def _faces(g):
    det = _face_det()
    if det is None:
        return []
    _, faces = det.detect(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))
    return [] if faces is None else [f[:4].astype(int) for f in faces if f[2] >= 24]


def subject_sharp(g):
    """主角清不清楚：最大的那張臉；沒有臉就看畫面中間 60%（取第 75 百分位那塊，主體有焦就算有焦）。"""
    lap = cv2.Laplacian(g, cv2.CV_32F)
    fs = _faces(g)
    if fs:
        x, y, w, h = max(fs, key=lambda b: b[2] * b[3])
        x0, y0 = max(0, x - w // 10), max(0, y - h // 10)
        return "face", float(lap[y0:y + h + h // 10, x0:x + w + w // 10].var())
    c = lap[int(FH * .2):int(FH * .8), int(FW * .2):int(FW * .8)]
    th, tw = c.shape[0] // 4, c.shape[1] // 5
    tiles = [c[y:y + th, x:x + tw].var() for y in range(0, th * 4, th) for x in range(0, tw * 5, tw)]
    return "center", float(np.percentile(tiles, 75))


def _motion(a, b):
    """相鄰兩張的鏡頭移動（960 寬像素）：dx、dy、轉動換算成邊緣位移。"""
    p0 = cv2.goodFeaturesToTrack(a, 200, 0.01, 10)
    if p0 is not None and len(p0) >= 15:
        p1, st, _ = cv2.calcOpticalFlowPyrLK(a, b, p0, None, winSize=(21, 21), maxLevel=3)
        ok = st.ravel() == 1
        if ok.sum() >= 12:
            m, _ = cv2.estimateAffinePartial2D(p0[ok], p1[ok], method=cv2.RANSAC, ransacReprojThreshold=2.0)
            if m is not None:
                k = FW / MW
                return m[0, 2] * k, m[1, 2] * k, math.atan2(m[1, 0], m[0, 0]) * HALF_DIAG
    (dx, dy), _ = cv2.phaseCorrelate(a.astype(np.float32), b.astype(np.float32))
    return dx * FW / MW, dy * FW / MW, 0.0


def _audio(f, dur):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True)
    a = np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768
    out = []
    for s in range(int(math.ceil(dur))):
        x = a[s * 16000:(s + 1) * 16000]
        if len(x) < 1600:
            out.append((-90.0, 0.0))
            continue
        db = 20 * math.log10(float(np.sqrt((x ** 2).mean())) + 1e-9)
        sp = np.abs(np.fft.rfft(x)) ** 2
        fr = np.fft.rfftfreq(len(x), 1 / 16000)
        tot = sp[(fr >= 80) & (fr <= 7000)].sum() + 1e-12
        out.append((round(db, 1), round(float(sp[(fr >= 300) & (fr <= 3400)].sum() / tot), 2)))
    return out


def probe(f):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags=com.apple.quicktime.model,model",
                        "-show_entries", "stream=width,height", "-select_streams", "v:0", "-of", "json", str(f)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    j = json.loads(p.stdout or "{}")
    st = (j.get("streams") or [{}])[0]
    fm = j.get("format") or {}
    tags = fm.get("tags") or {}
    cam = f'{tags.get("com.apple.quicktime.model") or tags.get("model") or "?"}_{st.get("width")}x{st.get("height")}'
    return float(fm.get("duration") or 0), cam


def scan_file(f, start=0.0, dur=None, view=None):
    """逐秒分數：[{t, sharp, kind, jitter, peak, motion, db, voice}]（還沒跟同相機比，_judge() 會補 flags 和 q）。view＝畫面改讀這個小檔（聲音、相機資訊還是看原檔）。"""
    full, cam = probe(f)
    dur = dur or max(0.0, full - start)
    prev, mo, sharp = None, [], {}
    for i, g in enumerate(_ffmpeg_frames(view or f, start, dur)):
        sm = cv2.resize(g, (MW, MH), interpolation=cv2.INTER_AREA)
        if prev is not None:
            mo.append(_motion(prev, sm))
        if i % 3 == 0:
            sharp.setdefault(i // FPS, []).append(subject_sharp(g))
        prev = sm
    if len(mo) < 3:
        return dict(camera=cam, dur=round(dur, 2), seconds=[])
    d = np.array(mo)
    traj = np.cumsum(d, 0)
    k = np.ones(FPS) / FPS
    pad = FPS // 2
    smooth = np.stack([np.convolve(np.pad(traj[:, j], (pad, FPS - 1 - pad), mode="edge"), k, mode="valid") for j in range(3)], 1)
    dev = np.linalg.norm(traj - smooth, axis=1)
    vel = np.linalg.norm(np.diff(smooth[:, :2], axis=0, prepend=smooth[:1, :2]), axis=1)
    aud = _audio(f, dur) if start == 0 else [(-90.0, 0.0)] * int(math.ceil(dur))
    secs = []
    for s in range(int(math.ceil(len(d) / FPS))):
        seg = dev[s * FPS:(s + 1) * FPS]
        if len(seg) < FPS // 3:
            break
        sh = sharp.get(s) or sharp.get(s - 1) or [("center", 0.0)]
        kinds = [x[0] for x in sh]
        kind = "face" if kinds.count("face") * 2 > len(kinds) else "center"
        vals = [v for kk, v in sh if kk == kind] or [v for _, v in sh]
        db, vr = aud[s] if s < len(aud) else (-90.0, 0.0)
        secs.append(dict(t=round(start + s, 1), sharp=round(float(np.median(vals)), 1), kind=kind,
                         jitter=round(float(np.sqrt((seg ** 2).mean())), 2), peak=round(float(seg.max()), 2),
                         motion=round(float(vel[s * FPS:(s + 1) * FPS].mean()), 2), db=db,
                         voice=bool(db > VOICE_DB and vr >= 0.5)))
    return dict(camera=cam, dur=round(dur, 2), seconds=secs)


def _judge(results):
    """跟同一台相機比，替每一秒補 flags（可能失焦／輕微晃／太晃）和品質分數 q（0～1）。"""
    by = {}
    for r in results.values():
        by.setdefault(r["camera"], []).extend(r["seconds"])
    for cam, ss in by.items():
        med = {kd: float(np.median([s["sharp"] for s in ss if s["kind"] == kd])) for kd in ("face", "center")
               if any(s["kind"] == kd for s in ss)}
        mj = float(np.median([s["jitter"] for s in ss])) if ss else 1.0
        jref = max(mj, 1.5)
        for s in ss:
            m = med.get(s["kind"]) or 1.0
            fl = []
            if s["sharp"] < m * SHARP_RATIO:
                fl.append("可能失焦")
            shaky = s["jitter"] >= JIT_ABS or s["peak"] >= PEAK_ABS or s["jitter"] >= max(JIT_MIN, mj * JIT_RATIO)
            if shaky:
                fl.append("太晃" if s["jitter"] >= JIT_HEAVY else "輕微晃")
            s["flags"] = fl
            q = min(1.0, s["sharp"] / (0.8 * m)) / (1 + (s["jitter"] / jref) ** 2 / 4 + (s["peak"] / PEAK_ABS) ** 2 / 4)
            if "可能失焦" in fl or "太晃" in fl:
                q *= 0.2
            s["q"] = round(q, 3)


def best_windows(r, length, top=3):
    """這支影片裡最好的 length 秒（品質平均 60%＋最差那秒 40%，最差那一秒不能太爛）。"""
    ss = r["seconds"]
    n = max(1, int(math.ceil(length)))
    if len(ss) < n:
        return []
    cand = []
    for i in range(len(ss) - n + 1):
        w = [s["q"] for s in ss[i:i + n]]
        cand.append((round(0.6 * sum(w) / n + 0.4 * min(w), 3), ss[i]["t"], round(ss[i]["t"] + length, 1),
                     sorted({f for s in ss[i:i + n] for f in s["flags"]})))
    cand.sort(key=lambda c: -c[0])
    out = []
    for c in cand:
        if all(c[2] <= o[1] or c[1] >= o[2] for o in out):
            out.append(c)
        if len(out) == top:
            break
    return [dict(score=c[0], start=c[1], end=c[2], flags=c[3]) for c in out]


def _ranges(ss, pick):
    out = []
    for s in ss:
        v = pick(s)
        if v and out and out[-1][2] == v and abs(out[-1][1] - s["t"]) < 0.01:
            out[-1][1] = round(s["t"] + 1, 1)
        elif v:
            out.append([s["t"], round(s["t"] + 1, 1), v])
    return out


def stabilize(src, out, start=0.0, dur=None, zoom=6):
    """防手震（輕微晃用）：ffmpeg vidstab 兩次處理，畫面放大 zoom% 把晃出去的黑邊裁掉。4K 素材放大後仍清楚。"""
    out = pathlib.Path(out)
    trf = out.with_suffix(".trf")
    cut = ["-ss", f"{start}"] + (["-t", f"{dur}"] if dur else [])
    t = str(trf).replace("\\", "/").replace(":", "\\:")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, "-i", str(src), "-vf", f"vidstabdetect=shakiness=6:accuracy=15:result='{t}'",
                    "-f", "null", "-"], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *cut, "-i", str(src), "-vf",
                    f"vidstabtransform=input='{t}':smoothing=15:optzoom=0:zoom={zoom}:interpol=bicubic,unsharp=5:5:0.6",
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "copy", str(out)], check=True)
    trf.unlink(missing_ok=True)
    return out


def _write(results, out):
    """打分、寫 qc.json。還沒全部查完也可以寫（分數跟目前查過的比）"""
    _judge(results)
    files_out, legacy = {}, []
    for nm, r in results.items():
        ss = r["seconds"]
        files_out[nm] = dict(
            camera=r["camera"], dur=r["dur"], sig=r.get("sig"),
            best={str(L): best_windows(r, L) for L in (2, 3, 5, 8) if r["dur"] >= L},
            usable=_ranges(ss, lambda s: None if set(s["flags"]) & {"可能失焦", "太晃"} else ("要防手震" if s["flags"] else "穩")),
            bad=_ranges(ss, lambda s: "、".join(x for x in s["flags"] if x != "輕微晃") or None),
            keep_audio=_ranges(ss, lambda s: "畫面不能用但有人聲" if s["voice"] and set(s["flags"]) & {"可能失焦", "太晃"} else None),
            voice=_ranges(ss, lambda s: "有人聲" if s["voice"] else None),
            seconds=ss)
        for a, b, why in _ranges(ss, lambda s: "、".join(s["flags"]) or None):
            legacy.append(dict(file=nm, start=a, end=b, suspect=why.split("、")))
    out.parent.mkdir(exist_ok=True)
    text = json.dumps(dict(note=("每支影片逐秒打分。挑鏡頭一律從 best 選（同一支裡最穩最清楚的那幾秒），不要預設從頭拿；"
                         "usable＝能用的秒數（要防手震＝用 stabilize()）；bad＝失焦或太晃；keep_audio＝畫面不能用但有人聲，聲音留著、畫面蓋別的鏡頭。"
                         "標記只是可疑，要看截圖確認：天空、霧、夜景、淺景深、刻意的晃會誤判"),
                   face_model=_face_det() is not None, files=files_out, segments=legacy),
              ensure_ascii=False, indent=1)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    for _ in range(30):
        try:
            os.replace(tmp, out)
            break
        except PermissionError:
            time.sleep(0.1)
    return files_out


def scan(folder, *extra, workers=None):
    folder = pathlib.Path(folder)
    files = footage.videos(folder, extra, VIDEO)

    name = lambda f: str(f.relative_to(folder)) if folder in f.parents else footage.key(f, folder) or f"{f.parent.name}/{f.name}"
    out = folder / "_ir" / "qc.json"
    old = {}
    try:
        prev = json.load(open(out, encoding="utf-8"))
        if prev.get("face_model") == (_face_det() is not None):
            old = {k: v for k, v in prev.get("files", {}).items() if v.get("sig")}
    except Exception:
        pass
    sig = lambda f: f"{f.stat().st_size}|{int(f.stat().st_mtime)}"
    todo = [f for f in files if old.get(name(f), {}).get("sig") != sig(f)]
    print(f"共 {len(files)} 支（上次跑過沿用 {len(files) - len(todo)} 支），逐秒檢查中"
          f"（人臉模型：{'有' if _face_det() else '沒有，改看畫面中間'}）", flush=True)

    def one(f):
        o = old.get(name(f))
        if o and o.get("sig") == sig(f):
            return name(f), dict(camera=o["camera"], dur=o["dur"], seconds=o["seconds"], sig=o["sig"])
        r = scan_file(f, view=proxy.small(f, folder))
        r["sig"] = sig(f)
        print(f"  {f.name}：{r['camera']}，{r['dur']:.0f} 秒", flush=True)
        return name(f), r

    results, last = {}, time.time()
    n = workers or proxy.jobs(3)
    try:
        import speed
        cv2.setNumThreads(max(1, speed.cores() // n // 2))
    except Exception:
        cv2.setNumThreads(1)
    with ThreadPoolExecutor(n) as ex:
        for nm, r in ex.map(one, files):
            results[nm] = r
            if time.time() - last > 30:
                last = time.time()
                _write(results, out)
    files_out = _write(results, out)
    nbad = sum(len(v["bad"]) for v in files_out.values())
    nka = sum(len(v["keep_audio"]) for v in files_out.values())
    print(f"寫好了 → {out}　（失焦或太晃 {nbad} 處，其中畫面不能用但有人聲 {nka} 處）")
    for nm, v in files_out.items():
        b = (v["best"].get("3") or v["best"].get("2") or [None])[0]
        tip = f"最好的 3 秒：{b['start']}–{b['end']}" if b else "太短"
        warn = "；".join(f"{a}–{c} {w}" for a, c, w in v["bad"][:3])
        print(f"  {nm}：{tip}" + (f"　｜{warn}" if warn else ""))
    return files_out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--best":
        f, L = pathlib.Path(sys.argv[2]), float(sys.argv[3] if len(sys.argv) > 3 else 3)
        r = {f.name: scan_file(f)}
        _judge(r)
        for w in best_windows(r[f.name], L):
            print(f"{w['start']}–{w['end']} 秒　分數 {w['score']}　{'、'.join(w['flags']) or '穩、清楚'}")
    else:
        proxy.low()
        scan(*sys.argv[1:])

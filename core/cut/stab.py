
"""點點剪｜自動防手震。

ddrender.py 出每個影片鏡頭時自動叫，AI 不用管。只讀用到的那幾秒，不整支解：
  1. 先看 _ir/qc.json：那幾秒很穩就不碰（不白白裁切）；其他的在縮小畫面上逐格量鏡頭位移（有小檔就讀小檔）。
  2. 算一條最平順的運鏡路線：平移、推近、跟拍照走，只拿掉抖；放大多少看晃多少（2%～10%），不夠裁就少修一點，不露黑邊。
  3. 從原檔解一次，在比成片大 1.5 倍的畫面上整格平移＋轉正再縮小（不做局部扭曲，不會像果凍）。
  4. 修好的畫面重新量一次，沒變穩就用原本的。
不靠 ffmpeg 的 vidstab（部分 Mac 沒有，也沒辦法接在變速、還原色彩後面逐格對齊），只要 numpy、opencv；沒裝就照原樣出、講一句。
關掉：鏡頭寫 "防手震": false；整支片在成片清單最外層寫 "防手震": "不要"。鏡頭寫 true＝很輕微的晃也修。
每個鏡頭怎麼判斷、前後晃多少寫在 _ir/防手震紀錄.json。單位跟 qc.json 一樣：畫面換算成 960 寬的像素。
"""
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
try:
    import nowin
except ImportError:
    pass
try:
    import numpy as np
    import cv2
    cv2.setNumThreads(2)
except ImportError:
    np = cv2 = None

VER = 3
UNIT = 960
FIX_JIT = 0.8
FIX_PEAK = 2.5
QC_SKIP = (0.6, 1.5)
HEAVY = 14.0
ZOOMS = (1.02, 1.03, 1.04, 1.05, 1.06, 1.08, 1.10)
ZOOM_SMALL = 1.06
KEEP_HZ = 0.35
SS = 1.5
OFF = ("不要", "關", "關掉", "off")


class Tracker:
    """一格一格餵灰階畫面，累計鏡頭位移（畫面中心的左右、上下，和轉動；單位＝餵進來的像素）。"""
    def __init__(self):
        self.prev, self.d, self.ok = None, [], []

    def add(self, g):
        if self.prev is not None:
            m = self._pair(self.prev, g)
            self.d.append(m or (0.0, 0.0, 0.0))
            self.ok.append(m is not None)
        self.prev = g

    def _pair(self, a, b):
        h, w = a.shape
        p = cv2.goodFeaturesToTrack(a, 600, 0.004, max(6, min(w, h) // 45))
        if p is None or len(p) < 15:
            return None

        def cell(q):
            return np.minimum(q[:, 0] * 6 // w, 5).astype(int) * 4 + np.minimum(q[:, 1] * 4 // h, 3).astype(int)
        q, n, pick = p.reshape(-1, 2), {}, []
        for i, x in enumerate(cell(q)):
            if n.get(x, 0) < 14:
                n[x] = n.get(x, 0) + 1
                pick.append(i)
        q = q[pick]
        r, st, _ = cv2.calcOpticalFlowPyrLK(a, b, q.reshape(-1, 1, 2), None, winSize=(21, 21), maxLevel=4)
        good = st.ravel() == 1
        q, r = q[good], r.reshape(-1, 2)[good]
        if len(q) < 12:
            return None
        cells = set(cell(q))
        still = np.hypot(*(r - q).T) < 0.12
        if still.mean() >= 0.35 and len(set(cell(q[still]))) >= max(3, len(cells) / 3):
            return 0.0, 0.0, 0.0
        best, left = None, np.ones(len(q), bool)
        for _ in range(2):
            if left.sum() < 12:
                break
            m, inl = cv2.estimateAffinePartial2D(q[left], r[left], method=cv2.RANSAC, ransacReprojThreshold=0.8, maxIters=1000)
            if m is None:
                break
            i = np.flatnonzero(left)[inl.ravel() == 1]
            c = set(cell(q[i]))
            v = sum(3 if x // 4 in (0, 5) else 1 for x in c)
            if len(i) >= 12 and len(c) >= 0.35 * len(cells) and (best is None or v > best[0]):
                best = v, m
            left[i] = False
            if left.mean() < 0.25:
                break
        if best is None:
            return None
        m = best[1]
        cx, cy = w / 2, h / 2
        return (float(m[0, 0] * cx + m[0, 1] * cy + m[0, 2] - cx),
                float(m[1, 0] * cx + m[1, 1] * cy + m[1, 2] - cy), math.atan2(m[1, 0], m[0, 0]))

    def path(self):
        """每一格的累計位移 (格數, 3)；量不準的格用前後補。第二個值＝量不準的比例。"""
        d, ok = np.array(self.d or [(0, 0, 0)], float), np.array(self.ok or [False])
        if ok.any() and not ok.all():
            i = np.arange(len(d))
            for j in range(3):
                d[:, j] = np.interp(i, i[ok], d[ok, j])
        return np.vstack([np.zeros(3), np.cumsum(d, 0)]), 1 - float(ok.mean())


def frames(src, vf, ss, t, w, h, limit):
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{t:.3f}", "-i", str(src), "-an",
                          "-vf", f"{vf}scale={w}:{h},format=gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for _ in range(limit):
            b = p.stdout.read(w * h)
            if len(b) < w * h:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, w)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def size_of(src):
    """放出來看的寬高（直拍的手機影片檔頭寫橫的，另外標轉 90 度）。"""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(src)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    s = json.loads(r.stdout)["streams"][0]
    rot = next((x["rotation"] for x in s.get("side_data_list", []) if "rotation" in x), (s.get("tags") or {}).get("rotate", 0))
    w, h = int(s["width"]), int(s["height"])
    return (h, w) if round(float(rot)) % 180 else (w, h)


def _mean1s(x, fps):
    """1 秒移動平均；頭尾照原本的方向延伸，搖鏡的頭尾才不會被算成晃。"""
    p = min(max(1, int(fps) // 2), len(x) - 1)
    y = np.concatenate([2 * x[0] - x[p:0:-1], x, 2 * x[-1] - x[-2:-p - 2:-1]])
    return np.convolve(y, np.ones(2 * p + 1) / (2 * p + 1), mode="valid")


def _px(P, edge):
    return P * np.array([1, 1, edge])


def shake(P, fps, edge):
    """(最晃那一秒的平均, 最晃的一下, 整段平均, 來回幾次)。搖鏡起步、停下只會偏一次；手抖會來回很多次。"""
    Q = _px(P, edge)
    D = Q - np.stack([_mean1s(Q[:, j], fps) for j in range(3)], 1)
    dev = np.linalg.norm(D, axis=1)
    n = min(max(1, int(fps)), len(dev))
    e2 = np.convolve(dev ** 2, np.ones(n) / n, mode="valid")
    turns = 0
    for j in range(3):
        last = c = 0
        for v in D[:, j]:
            s = int(v > 0.5) - int(v < -0.5)
            if s and s != last:
                c, last = c + 1, s
        turns = max(turns, c)
    return float(np.sqrt(e2.max())), float(dev.max()), float(np.sqrt((dev ** 2).mean())), turns


def _solve(w, p):
    """解 min Σ(二階差分)² + Σ w(s−p)²：五對角矩陣，時間跟長度成正比（口說一鏡可能好幾分鐘）。"""
    n = len(p)
    D, L1, L2, y = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(n):
        d = w[i] + (1 if i in (0, n - 1) else 5 if i in (1, n - 2) else 6)
        v = w[i] * p[i]
        if i > 1:
            L2[i] = l2 = 1.0 / D[i - 2]
            d -= l2
            v -= l2 * y[i - 2]
        if i:
            b = -2.0 if i in (1, n - 1) else -4.0
            L1[i] = l1 = (b - (L1[i - 1] if i > 1 else 0.0)) / D[i - 1]
            d -= l1 * l1 * D[i - 1]
            v -= l1 * y[i - 1]
        D[i], y[i] = d, v
    s = [y[i] / D[i] for i in range(n)]
    for i in range(n - 2, -1, -1):
        s[i] -= L1[i + 1] * s[i + 1] + (L2[i + 2] * s[i + 2] if i < n - 2 else 0.0)
    return np.array(s)


def smooth(p, fps, limit=None):
    """留住運鏡、拿掉抖的路線；limit＝最多能離開原本多遠（裁切留的邊）。超出的地方慢慢拉回來，不硬切成一跳。"""
    w = np.full(len(p), (2 * math.pi * KEEP_HZ / fps) ** 4)
    s = _solve(w.tolist(), p.tolist())
    if limit is None:
        return s
    if limit <= 1e-9:
        return p.copy()
    for _ in range(30):
        r = np.abs(s - p) / limit
        if r.max() <= 1.0:
            break
        w = np.minimum(w * np.where(r > 0.97, np.maximum(r, 1.0) ** 2 * 1.3, 1.0), 1e4)
        s = _solve(w.tolist(), p.tolist())
    return p + np.clip(s - p, -limit, limit)


def rest(P, fps, edge):
    """離平順路線多遠＝純粹的抖（不含運鏡）。"""
    Q = _px(P, edge)
    return float(np.sqrt(sum(((Q[:, j] - smooth(Q[:, j], fps)) ** 2).mean() for j in range(3))))


def limits(z, sw, sh, vw, vh):
    """放大 z 倍時左右、上下、轉動各能修多少才不露邊。sw、sh＝素材畫面；vw、vh＝成片看得到的那塊（同單位）。"""
    hw, hh = vw / z / 2, vh / z / 2
    fx, fy = sw / 2 - hw, sh / 2 - hh
    th = min(0.35 * fy / hw, 0.35 * fx / hh, 0.05)
    return fx - hh * th, fy - hw * th, th


def route(P, fps, sw, sh, vw, vh, zmax):
    """挑最小的放大倍率：修完跟「不限裁切」差不多穩就好。回 (倍率, 每格要修多少)。"""
    edge = math.hypot(sw, sh) / 2
    ideal = np.stack([smooth(P[:, j], fps) for j in range(3)], 1)
    goal = rest(ideal, fps, edge) + max(0.3, 0.12 * rest(P, fps, edge))
    for z in [x for x in ZOOMS if x <= zmax]:
        lim = limits(z, sw, sh, vw, vh)
        S = ideal if (np.abs(ideal - P) <= lim).all() else np.stack([smooth(P[:, j], fps, lim[j]) for j in range(3)], 1)
        if rest(S, fps, edge) <= goal:
            break
    return z, P - S


def _calm(entry, a, b):
    ss = [s for s in (entry or {}).get("seconds", []) if s["t"] < b and s["t"] + 1 > a]
    return bool(ss) and ss[-1]["t"] + 1 >= b - 0.5 and all(s["jitter"] < QC_SKIP[0] and s["peak"] < QC_SKIP[1] for s in ss)


def _measure(folder, tmp, it):
    """量一個鏡頭（結果留著：改別的鏡頭、出高畫質時不用重量）。"""
    import proxy
    src = it["src"]
    look = proxy.ready(src, folder)
    key = hashlib.md5(json.dumps([VER, str(src), src.stat().st_mtime, look != src, it["in"], it["need"], it["sp"], it["fps"], it["n"]]).encode()).hexdigest()[:12]
    f = tmp / f"{key}.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        w, h = size_of(src)
        k = UNIT / max(w, h)
        tw, th = round(w * k / 2) * 2, round(h * k / 2) * 2
        tr = Tracker()
        for g in frames(look, f"setpts=(PTS-STARTPTS)/{it['sp']},fps={it['fps']},", it["in"], it["need"], tw, th, it["n"] + 1):
            tr.add(g)
        P, bad = tr.path()
        d = {"size": [w, h], "bad": bad, "P": np.round(P, 5).tolist()}
        f.write_text(json.dumps(d), encoding="utf-8")
    return {**d, "P": np.array(d["P"]), "k": UNIT / max(d["size"])}


def plan(folder, clip_plan, items, W, H, tmp, pmap):
    """items＝[{i, shot, src, in, need, sp, fps, n（格數，含轉場尾巴）, auto（網頁錄影）, joined（接著前一鏡同一段連續畫面）}]。
    回 (工作 {鏡頭序: {...}}, 紀錄 {鏡頭序: {...}})。"""
    off = clip_plan.get("防手震")
    log = {it["i"]: {"鏡頭": it["i"] + 1, "素材": it["src"].name, "in": round(it["in"], 3), "結果": "穩的，不用修"} for it in items}

    def no(it, why):
        log[it["i"]]["結果"] = why
        it["m"] = None
    if off is False or str(off) in OFF or np is None:
        for it in items:
            no(it, "整支片關掉防手震" if np is not None else "沒裝 opencv，照原樣")
        if np is None and items:
            print("⚠ 這台電腦沒裝 opencv／numpy，這次沒有自動防手震，鏡頭照原樣出（裝法：python -m pip install numpy opencv-python）", flush=True)
        return {}, log
    import plan_check
    try:
        qc = json.loads((folder / "_ir" / "qc.json").read_text(encoding="utf-8")).get("files", {})
    except Exception:
        qc = {}
    todo, talk = [], {}
    for it in items:
        want = it["shot"].get("防手震")
        if want is False or str(want) in OFF:
            no(it, "這個鏡頭關掉防手震")
        elif want is not True and (it.get("auto") or folder / "_ir" in it["src"].parents):
            no(it, "不是直接拍的素材（動畫、網頁錄影、做過的檔），不修")
        elif it["n"] >= 10:
            it["calm"] = want is not True and _calm(plan_check.find_entry(qc, str(it["src"]), folder), it["in"], it["in"] + it["n"] / it["fps"] * it["sp"])
            todo.append(it)
            if it["shot"].get("口說"):
                talk.setdefault(str(it["src"]), []).append(it)

    groups = []
    for it in todo:
        if it["joined"] and groups and groups[-1][-1]["i"] == it["i"] - 1:
            groups[-1].append(it)
        else:
            groups.append([it])
    shaky_talk = {k for k, v in talk.items() if not all(x["calm"] for x in v)}
    for g in groups:
        for it in g:
            it["look"] = any(not x["calm"] or x["shot"].get("口說") and str(x["src"]) in shaky_talk for x in g)
    tmp.mkdir(parents=True, exist_ok=True)

    def look(it):
        try:
            it["m"] = _measure(folder, tmp, it)
        except Exception as e:
            it["err"] = str(e)[:200]
    pmap(look, [it for it in todo if it["look"]])
    for it in todo:
        it["fix"], m = False, it.get("m")
        if not it["look"]:
            continue
        if not m or len(m["P"]) < 10:
            no(it, "量不出來，照原樣" + (f"（{it['err']}）" if it.get("err") else ""))
            continue
        it["edge"] = math.hypot(*m["size"]) * m["k"] / 2
        jit, peak, mean, turns = shake(m["P"][:it["n"]], it["fps"], it["edge"])
        log[it["i"]].update({"前_平均": round(jit, 2), "前_最晃": round(peak, 2)})
        lo = 0.5 if it["shot"].get("防手震") is True else 1.0
        if m["bad"] > 0.2:
            no(it, "畫面太花或被人擋住，量不準，照原樣")
        elif mean >= HEAVY:
            no(it, "太晃救不回來，照原樣（要換一段）")
        elif (jit >= FIX_JIT * lo or peak >= FIX_PEAK * lo) and turns >= max(3, len(m["P"]) / it["fps"]):
            it["fix"] = True
    for ms in talk.values():
        if any(x["fix"] for x in ms):
            for x in ms:
                x["fix"] = x.get("m") is not None
    jobs = {}
    for g in groups:
        run = []
        for it in g + [None]:
            if it is not None and it.get("m") is not None and (not run or fit_of(it) == fit_of(run[0])):
                run.append(it)
                continue
            if any(x["fix"] for x in run):
                jobs.update(_route(run, W, H))
            run = [it] if it is not None and it.get("m") is not None else []
    for ms in talk.values():
        on = [x["i"] for x in ms if x["i"] in jobs]
        for i in on:
            jobs[i]["z"] = max(jobs[x]["z"] for x in on)
    return jobs, log


def fit_of(it):
    """cover＝先裁成成片的形狀再修；aim＝對準人臉裁（放大x），要整個畫面修完再交給 ddrender 裁，不然只剩正中間；其他＝整個畫面留著"""
    f = str(it["shot"].get("fit", "cover"))
    if f in ("contain", "blur") or f.startswith("#"):
        return "contain"
    return "aim" if "放大x" in it["shot"] else "cover"


def _route(run, W, H):
    parts, at = [], np.zeros(3)
    for it in run:
        P = it["m"]["P"] + at
        parts.append(P[:it["n"]])
        at = P[min(it["n"], len(P) - 1)]
    w, h = run[0]["m"]["size"]
    k, cover, aim = run[0]["m"]["k"], fit_of(run[0]) == "cover", fit_of(run[0]) == "aim"
    s = max(W / w, H / h) if cover or aim else min(W / w, H / h)
    if aim:
        s = min(1.0, s * max(float(x["shot"].get("放大", 1) or 1) for x in run))
    vw, vh = (min(w, W / s), min(h, H / s)) if cover else (w, h)
    z, C = route(np.vstack(parts), run[0]["fps"], w * k, h * k, vw * k, vh * k, ZOOMS[-1] if s * ZOOMS[-1] <= 1 else ZOOM_SMALL)
    ws = min(1.0, s * SS)

    def ev(x):
        return max(2, round(x / 2) * 2)
    out, n0 = {}, 0
    for it, P in zip(run, parts):
        out[it["i"]] = {"ver": VER, "z": z, "C": np.round(C[n0:n0 + len(P)], 5).tolist(), "k": k * w / ev(w * ws),
                        "work": [ev(w * ws), ev(h * ws)], "win": [min(ev(w * ws), ev(vw * ws)), min(ev(h * ws), ev(vh * ws))],
                        "edge": it["edge"], "fps": it["fps"], "before": [*shake(P, it["fps"], it["edge"])[:2], rest(P, it["fps"], it["edge"])],
                        "aim": rest(P - C[n0:n0 + len(P)], it["fps"], it["edge"])}
        n0 += len(P)
    return out


def wrap(job, seg, plain, inp, head, tail, venc):
    """把一般的鏡頭指令換成「解碼 → 防手震 → 編碼」。head＝時間、色彩還原（解碼那邊做）；tail＝縮放裁切以後的濾鏡；plain＝原本的指令，沒變穩就用它。"""
    w, h = job["work"]
    vw, vh = job["win"]
    j = {**job, "seg": str(seg), "plain": [str(x) for x in plain],
         "dec": ["ffmpeg", "-nostdin", "-v", "error", *map(str, inp), "-an", "-filter_complex", f"{head}scale={w}:{h},format=yuv420p", "-f", "rawvideo", "-"],
         "enc": ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{vw}x{vh}", "-framerate", str(job["fps"]), "-i", "-",
                 "-filter_complex", tail, *map(str, venc), "-r", str(job["fps"])]}
    f = Path(seg).with_suffix(".job")
    f.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    return [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--shot", str(f)]


def _warp(buf, job, c):
    w, h = job["work"]
    vw, vh = job["win"]
    dx, dy, th = c[0] / job["k"], c[1] / job["k"], c[2]
    co, si = math.cos(th) / job["z"], math.sin(th) / job["z"]
    A = np.array([[co, -si], [si, co]])
    b = np.array([(w - 1) / 2 + dx, (h - 1) / 2 + dy]) - A @ np.array([(vw - 1) / 2, (vh - 1) / 2])
    half = (A @ np.array([.5, .5]) + b - .5) / 2
    y = np.frombuffer(buf, np.uint8, w * h).reshape(h, w)
    out, at = [cv2.warpAffine(y, np.c_[A, b], (vw, vh), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)], w * h
    for _ in range(2):
        p = np.frombuffer(buf, np.uint8, w * h // 4, at).reshape(h // 2, w // 2)
        at += w * h // 4
        out.append(cv2.warpAffine(p, np.c_[A, half], (vw // 2, vh // 2), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE))
    return out


def _shot(job, tmp):
    """解碼、修、編碼到 tmp，順便在修好的畫面上重新量。"""
    w, h = job["work"]
    vw, vh = job["win"]
    size, tr = w * h * 3 // 2, Tracker()
    with tempfile.TemporaryFile() as e1, tempfile.TemporaryFile() as e2:
        dec = subprocess.Popen(job["dec"], stdout=subprocess.PIPE, stderr=e1)
        enc = subprocess.Popen([*job["enc"], str(tmp)], stdin=subprocess.PIPE, stderr=e2)
        broke = False
        try:
            for c in job["C"]:
                buf = dec.stdout.read(size)
                if len(buf) < size:
                    break
                planes = _warp(buf, job, c)
                for p in planes:
                    enc.stdin.write(p.data)
                tr.add(cv2.resize(planes[0], (round(vw * job["k"]), round(vh * job["k"])), interpolation=cv2.INTER_AREA))
            enc.stdin.close()
        except OSError:
            broke = True
        finally:
            dec.stdout.close()
            dec.kill()
            dec.wait()
            if broke:
                enc.kill()
            enc.wait()
        if broke or enc.returncode or not tr.d:
            e1.seek(0), e2.seek(0)
            raise RuntimeError(((e1.read() + e2.read()).decode("utf-8", "replace") or "讀不到畫面")[-300:])
    P, _ = tr.path()
    return [*shake(P, job["fps"], job["edge"])[:2], rest(P, job["fps"], job["edge"])]


def shot(f):
    job = json.loads(Path(f).read_text(encoding="utf-8"))
    b, note = job["before"], {}
    tmp = Path(job["seg"]).with_suffix(".tmp.mp4")
    try:
        a = _shot(job, tmp)
        note = {"後_平均": round(a[0], 2), "後_最晃": round(a[1], 2), "放大": f"{(job['z'] - 1) * 100:.0f}%"}
        if a[2] <= max(job["aim"] + 0.4 * (b[2] - job["aim"]), 0.5) and a[1] <= max(b[1], 1.0):
            tmp.replace(job["seg"])
            note["結果"] = "已防手震"
        else:
            note["結果"] = "修了沒變穩，用原本的"
    except Exception as e:
        note = {"結果": f"防手震出錯，用原本的（{str(e)[:200]}）"}
    rc = 0
    if note["結果"] != "已防手震":
        tmp.unlink(missing_ok=True)
        r = subprocess.run(job["plain"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        rc = r.returncode
        sys.stderr.write(r.stderr or "")
    Path(job["seg"]).with_suffix(".json").write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    Path(f).unlink(missing_ok=True)
    return rc


def report(folder, jobs, log, segs):
    """把每個鏡頭的結果寫進 _ir/防手震紀錄.json，印一行白話。segs＝每個鏡頭段的檔案。"""
    for i in jobs:
        log[i]["結果"] = "防手震出錯，用原本的"
        try:
            log[i].update(json.loads(Path(segs[i]).with_suffix(".json").read_text(encoding="utf-8")))
        except Exception:
            pass
    rows = [log[i] for i in sorted(log)]
    (folder / "_ir" / "防手震紀錄.json").write_text(json.dumps(
        {"說明": "平均、最晃＝畫面換算成 960 寬時晃幾個像素。不想修：成片清單的鏡頭寫 \"防手震\": false，整支寫在最外層 \"防手震\": \"不要\"", "鏡頭": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")

    def n(*t):
        return [str(r["鏡頭"]) for r in rows if r["結果"].startswith(t)]
    done, heavy, same = n("已防手震"), n("太晃"), n("修了", "防手震出錯")
    say = [f"{len(done)} 個鏡頭自動修掉手抖（第 {'、'.join(done)} 個）"] if done else []
    say += [f"第 {'、'.join(heavy)} 個太晃修不回來，建議換一段"] if heavy else []
    say += [f"第 {'、'.join(same)} 個修了沒變好，用原本的"] if same else []
    if say:
        print("防手震：" + "；".join(say), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--shot":
        sys.exit(shot(sys.argv[2]))
    print(__doc__)

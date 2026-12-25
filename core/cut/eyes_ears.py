#!/usr/bin/env python3

"""點點剪｜輸出前替觀眾先看、先聽一遍。

1. 畫面重複：同一支素材分開用兩次以上，或不同支但拍起來幾乎一樣的畫面，而且還有沒用過的好素材 → 擋。
2. 音樂跟講話打架：有人講話時，歌（自己放在「音效」的整段音樂、別的鏡頭的原聲）沒有比講話小 9 dB 以上 → 擋。
precheck.py 會叫；單獨看：~/diandian-muse/py eyes_ears.py "<素材資料夾>"
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ALIKE = 0.64
UNDER = 9.0
R = 16000


def _frame(src, t):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", str(src), "-frames:v", "1", "-an",
                        "-vf", "scale=48:27", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(27, 48, 3).astype(float) if len(r.stdout) == 48 * 27 * 3 else None


def _feat(im):
    """亮暗的分布＋顏色的分布（切成 4×3 格）；鏡頭左右平移一點還是認得出來"""
    g = im.mean(2)
    g = (g - g.mean()) / (g.std() + 1e-6)
    lab = np.stack([im[..., 0] - im[..., 1], im[..., 2] - im[..., 1]], -1)
    cells = np.array([[lab[y:y + 9, x:x + 12].mean((0, 1)) for x in range(0, 48, 12)] for y in range(0, 27, 9)]).ravel()
    return g, cells


def alike(a, b):
    ga, ca = a
    gb, cb = b
    best = -1.0
    for dx in range(-12, 13, 2):
        for dy in (-3, 0, 3):
            A = ga[max(0, dy):27 + min(0, dy), max(0, dx):48 + min(0, dx)]
            B = gb[max(0, -dy):27 + min(0, -dy), max(0, -dx):48 + min(0, -dx)]
            best = max(best, float((A * B).mean() / (np.sqrt((A * A).mean() * (B * B).mean()) + 1e-6)))
    col = float(np.exp(-np.abs(ca - cb).mean() / 25))
    return best * col


def _good_unused(folder, used):
    """還沒用過、有 2 秒以上能用的素材"""
    import ddrender as D
    try:
        q = json.loads((Path(folder) / "_ir" / "qc.json").read_text(encoding="utf-8")).get("files", {})
    except Exception:
        return []
    out = []
    for k, e in q.items():
        p = D.P(folder, k)
        if "_審片意見" in k or "_ir" in Path(k).parts or str(p.resolve()) in used or not p.is_file():
            continue
        if any(u[1] - u[0] >= 2 for u in e.get("usable", [])):
            out.append(p.name)
    return out


def repeat(folder, shots):
    """shots＝實際看得到的畫面（ddrender.pictures 之後）"""
    import ddrender as D
    rows, t = [], 0.0
    for s in shots:
        src = D.P(folder, s["src"])
        if src.suffix.lower() not in D.IMG:
            rows.append({"t": t, "src": src, "in": float(s["in"]), "out": float(s["out"]), "talk": bool(s.get("口說")), "ok": bool(s.get("重複"))})
        t += s["dur"]
    talk = {str(r["src"].resolve()) for r in rows if r["talk"]}
    rows = [r for r in rows if not r["talk"]]
    used = {str(r["src"].resolve()) for r in rows} | talk
    left = _good_unused(folder, used)
    if not left or len(rows) < 2:
        return []
    fs = lambda x: f"{int(x // 60)}:{x % 60:04.1f}"
    bad = []
    for i, r in enumerate(rows):
        im = _frame(r["src"], (r["in"] + r["out"]) / 2)
        r["f"] = _feat(im) if im is not None else None
        for p in rows[:i]:
            if r["ok"] or p["src"] == r["src"] and abs(p["out"] - r["in"]) < 0.3:
                continue
            if p["f"] is None or r["f"] is None:
                continue
            k = alike(p["f"], r["f"])
            if k >= ALIKE:
                bad.append(f"成片 {fs(p['t'])}（{p['src'].name}）和 {fs(r['t'])}（{r['src'].name}）畫面太像，觀眾會覺得重複用（像度 {k:.2f}）")
                break
    if not bad:
        return []
    return [x + f"。後面那個換掉，還沒用過的好素材有 {len(left)} 支：{'、'.join(left[:8])}" for x in bad[:6]]


def _env(src, ss, t):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0, ss):.3f}", "-t", f"{t:.3f}", "-i", str(src), "-vn", "-ac", "1", "-ar", str(R), "-f", "f32le", "-"],
                       capture_output=True)
    x = np.frombuffer(r.stdout, np.float32)
    n = R // 4
    m = len(x) // n
    return (x[:m * n].reshape(m, n) ** 2).mean(1) if m else np.zeros(0)


def clash(folder, plan, shots):
    """shots＝聲音照著走的鏡頭（蓋畫面拆開之前）。「配樂」欄位程式會自動壓低，不查。"""
    import ddrender as D
    t, spans, others = 0.0, [], []
    for s in shots:
        src, vol = D.P(folder, s["src"]), float(s.get("audio", 1 if s.get("口說") else 0) or 0)
        if vol > 0 and src.suffix.lower() not in D.IMG:
            (spans if s.get("口說") else others).append((t, s["dur"], src, float(s["in"]), vol ** 2))
        t += s["dur"]
    voice = D.probe
    songs = []
    for x in plan.get("音效") or []:
        f = D.P(folder, x.get("file", ""))
        if f.is_file() and isinstance(x.get("at", 0), (int, float)):
            d = voice(f)["dur"]
            if d >= 5:
                songs.append((float(x.get("at", 0)), d, f, 0.0, 10 ** (float(x.get("db", -6)) / 10)))
    total = int(t * 4) + 4
    mus = np.zeros(total)
    for at, d, f, a, g in songs + others:
        e = _env(f, a, d) * g
        i = round(at * 4)
        n = min(len(e), total - i)
        if n > 0:
            mus[i:i + n] += e[:n]
    bad = []
    for at, d, f, a, g in spans:
        e = _env(f, a, d) * g
        if not len(e):
            continue
        i = round(at * 4)
        m = mus[i:i + len(e)]
        e = e[:len(m)]
        body = np.percentile(e, 70)
        say = e > body / 10 ** 1.2
        loud = say & (m > body / 10 ** (UNDER / 10))
        if loud.sum() >= 3:
            k = i + int(np.flatnonzero(loud)[0])
            gap = 10 * np.log10(body / max(m[loud].mean(), 1e-12))
            bad.append(f"成片 {k / 4 // 60:.0f}:{k / 4 % 60:04.1f} 有人在講話，音樂只比講話小 {gap:.0f} dB（要小 {UNDER:.0f} dB 以上），會打架：講話前把歌收掉，或那幾秒再壓低")
    return bad[:6]


def check(folder, plan):
    import ddrender as D
    folder = Path(folder)
    heard = D.resolve_shots(folder, plan.get("鏡頭") or [], None)
    out = []
    for name, fn in (("畫面重複", lambda: repeat(folder, D.pictures(folder, heard))), ("音樂打架", lambda: clash(folder, plan, heard))):
        try:
            out += [f"{name}：{x}" for x in fn()]
        except Exception as e:
            print(f"（{name}檢查出錯，跳過：{str(e)[:120]}）")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    F = Path(sys.argv[1])
    P_ = Path(sys.argv[2]) if len(sys.argv) > 2 else F / "_ir" / "work" / "成片清單.json"
    r = check(F, json.loads(P_.read_text(encoding="utf-8")))
    print("\n".join(r) if r else "OK：畫面沒有重複、音樂沒有蓋過講話")

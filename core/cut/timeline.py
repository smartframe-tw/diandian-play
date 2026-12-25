
"""點點剪｜成片時間軸：這一秒的畫面、聲音、字卡是從哪裡來的。

ddrender.py 每次輸出都存一份 _ir/時間軸/<成片檔名>.json。輸出前檢查和出片關卡靠它分得出：
  哪些字是我們疊上去的、哪些是素材裡拍到的；講話的是不是畫面上這個人；素材是用戶自己拍的，還是剪過的片。
沒有時間軸（自己寫程式輸出的片）就用現在的成片清單，總長對得上才算數；都沒有回 None，關卡照舊的方式查。
"""
import json
from pathlib import Path

DIR = "時間軸"


def load_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def make(folder, plan, shots=None, subs=None, edges=None):
    """成片清單 → 時間軸。輸出前檢查和 ddrender 輸出時都用這一支，兩邊看到的一定一樣。"""
    import ddrender as D
    folder = Path(folder)
    voice = D.make_voice(folder, plan)
    if subs is None:
        subs = D.load_subs(folder, plan, voice) or []
    if shots is None:
        shots = D.resolve_shots(folder, plan.get("鏡頭") or [], subs)
    fps = round(float(plan.get("fps") or 30))
    if edges is None:
        edges = [0]
        for s in shots:
            edges.append(round((edges[-1] / fps + s["dur"]) * fps))
    own = D.own_sound(plan, voice)
    rows = []
    for i, s in enumerate(shots):
        src = D.P(folder, s["src"])
        img = src.suffix.lower() in D.IMG
        vol = 1.0 if own and s.get("口說") and "audio" not in s else float(s.get("audio", 0) or 0)
        rows.append({"t0": round(edges[i] / fps, 3), "t1": round(edges[i + 1] / fps, 3), "src": str(src), "照片": img,
                     "in": float(s.get("in", 0) or 0), "out": float(s.get("out", 0) or 0), "速度": float(s.get("speed", 1) or 1),
                     "口說": bool(s.get("口說")), "聲音": 0.0 if img else vol, "刻意": bool(s.get("刻意"))})
    lays = []
    for i, s in enumerate(shots):
        for c in s.get("蓋畫面") or []:
            t0 = edges[i] / fps + float(c.get("at", 0))
            d = float(c["dur"]) if "dur" in c else (float(c.get("out", 0)) - float(c.get("in", 0))) / float(c.get("speed", 1) or 1)
            lays.append({"t0": round(t0, 3), "t1": round(t0 + d, 3), "file": str(D.P(folder, c["src"])), "id": None, "片名": False, "透明": False,
                         "滿版": True, "x": 0.5, "y": 0.5, "w": 1.0, "刻意": bool(c.get("刻意")), "聲音": 0.0,
                         **({} if Path(str(c["src"])).suffix.lower() in D.IMG else {"src_in": float(c.get("in", 0) or 0), "src_out": float(c.get("in", 0) or 0) + d * float(c.get("speed", 1) or 1)})})
    for o in plan.get("疊圖") or []:
        f = D.P(folder, o.get("file", ""))
        at = D.tval(o.get("at", 0), subs, "疊圖")
        dur = D.overlay_dur(folder, o, subs, at) or 0
        w = float(o.get("w", 1))
        info = D.probe(f) if f.is_file() else {}
        see = f.is_dir() or f.suffix.lower() == ".png" or bool(info.get("alpha"))
        lays.append({"t0": round(at, 3), "t1": round(at + dur, 3), "file": str(f), "id": o.get("id"), "片名": bool(o.get("片名")),
                     "透明": see, "滿版": w >= 0.999, "x": float(o.get("x", 0.5)), "y": float(o.get("y", 0.5)), "w": w, "刻意": bool(o.get("刻意")),
                     "聲音": float(o.get("audio", 1) or 0) if info.get("audio") else 0.0})
    mus = plan.get("配樂")
    songs = []
    for x in plan.get("音效") or []:
        f = D.P(folder, x.get("file", ""))
        d = D.probe(f)["dur"] if f.is_file() else 0
        if d >= 5:
            a = D.tval(x.get("at", 0), subs, "音效")
            songs.append([round(a, 3), round(a + d, 3)])
    return {"音樂段": songs, "總長": round(float(plan.get("長度") or edges[-1] / fps), 3), "旁白": str(voice) if voice else None,
            "配樂": bool(isinstance(mus, dict) and mus.get("file")), "鏡頭": rows, "疊圖": lays,
            "字幕": [[round(a, 3), round(b, 3), t] for a, b, t in subs]}


def save(folder, stem, tl):
    p = Path(folder) / "_ir" / DIR / f"{stem}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load(video, session, total=None):
    """這支成片的時間軸；沒有就用現在的成片清單推（總長差 0.3 秒內、而且就是目前這支成片才算）。"""
    if not session:
        return None
    ir, video = Path(session).parent, Path(video)
    tl = load_json(ir / DIR / f"{video.stem}.json")
    if tl and tl.get("鏡頭"):
        return tl if not total or abs(tl["總長"] - total) < 0.3 else None
    plan = load_json(ir / "work" / "成片清單.json")
    now = (load_json(ir / "成片.json", {}) or {}).get("video")
    if not isinstance(plan, dict) or not plan.get("鏡頭") or not now or Path(now).name != video.name:
        return None
    try:
        import ddrender as D
        subs = D.load_subs(ir.parent, plan, D.make_voice(ir.parent, plan), compute=False)
        if subs is None:
            return None
        tl = make(ir.parent, plan, subs=subs)
    except (Exception, SystemExit):
        return None
    return tl if total and abs(tl["總長"] - total) < 0.3 else None


def shot(tl, t):
    return next((s for s in tl["鏡頭"] if s["t0"] - 1e-6 <= t < s["t1"]), None)


def overlays(tl, t, pad=0.0):
    return [o for o in tl["疊圖"] if o["t0"] - pad <= t < o["t1"] + pad]


def cover(tl, t):
    """t 秒時整個畫面被哪張不透明的滿版疊圖蓋住（字卡、插入畫面）；沒有回 None。"""
    hit = [o for o in overlays(tl, t) if o["滿版"] and not o["透明"]]
    return hit[-1] if hit else None


def talking(tl, t):
    """t 秒聽到的是這個鏡頭自己的原聲（訪談、牧師講話、現場問候）。"""
    s = shot(tl, t)
    return s if s and s["口說"] and s["聲音"] > 0 else None


def own_sound(tl):
    """整支片的人聲都是素材原聲（沒有另外的旁白）。"""
    return bool(tl) and not tl.get("旁白") and any(s["口說"] and s["聲音"] > 0 for s in tl["鏡頭"])


def raw(folder, src):
    """用戶自己拍的原始素材＝True；剪過的片（裡面有換鏡點、白閃，或網路下載的）＝False；沒查過＝None。
    _ir 裡的檔（字卡、從素材截出來的一段）：這支片的素材全是自己拍的才算 True；有剪過的片就回 None，照查。只有疑似疊化的不算剪過（手持晃動常被當成疊化）。"""
    import plan_check
    p = Path(src)
    if "網路素材" in p.parts:
        return False
    table = (load_json(Path(folder) / "_ir" / "素材剪點.json", {}) or {}).get("files", {})
    if "_ir" in p.parts:
        net = any((Path(folder) / d).exists() for d in ("網路素材", "_ir/網路素材紀錄.json"))
        return True if table and not net and not any(e.get("cuts") or e.get("flashes") for e in table.values()) else None
    if p.suffix.lower() in plan_check.IMG_EXT:
        return None
    e = plan_check.find_entry(table, str(src), Path(folder))
    if not e or e.get("error") or not e.get("sig"):
        return None
    return not (e.get("cuts") or e.get("flashes"))

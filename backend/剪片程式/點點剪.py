#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""點點剪 Muse 版：剪片單 → 剪輯表 → 影片。

  python3 點點剪.py 自檢                                    裝好後跑一次，會真的剪一支 6 秒的示範片
  python3 點點剪.py 開始 剪片單.txt 素材1.mp4 素材2.jpg …     建好這支片的資料夾、素材總覽圖、剪輯表草稿（也可以給一個資料夾）
  python3 點點剪.py 出片 "<這支片的資料夾>"                   照 剪輯表.json 輸出審片版，自動檢查
      加 --看過 1     用戶看過 v1、有意見：這次輸出就是 v2（自己發現問題重做的不要加）
      加 --高畫質     用戶說可以了：輸出 1080p
  python3 點點剪.py 檢查 "<影片>"                             只檢查一支影片

AI 只改 剪輯表.json，不用寫別的程式。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent if (HERE.parent.parent / "assets").is_dir() else HERE
ASSETS = ROOT / "assets"
HOME = Path(os.environ.get("DIANDIAN_HOME") or Path.home() / "diandian-muse")
FILMS = HOME / "影片"
sys.path.insert(0, str(HERE / "core"))
IMG = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
VID = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp"}
SONG = {"輕鬆日常": "輕鬆日常.mp3", "開心活潑": "開心活潑.mp3", "溫暖感人": "溫暖感人.mp3", "勵志熱血": "勵志熱血.mp3"}


def stop(msg):
    print("ERROR: " + msg)
    sys.exit(1)


def probe(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:stream_tags=rotate:stream_side_data=rotation:format=duration", "-of", "json", str(f)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    o = {"dur": float(d.get("format", {}).get("duration") or 0), "audio": False, "w": 0, "h": 0}
    for s in d.get("streams", []):
        if s.get("codec_type") == "audio":
            o["audio"] = True
        if s.get("codec_type") == "video" and not o["w"]:
            o["w"], o["h"] = s.get("width") or 0, s.get("height") or 0
            rot = next((x.get("rotation") for x in s.get("side_data_list", []) if "rotation" in x), (s.get("tags") or {}).get("rotate", 0))
            if abs(int(float(rot or 0))) % 180 == 90:
                o["w"], o["h"] = o["h"], o["w"]
    return o if o["w"] else None


def sheet_of(path):
    """剪片單：對話裡複製來的整段文字，或純 JSON。"""
    tx = Path(path).read_text(encoding="utf-8-sig")
    i = tx.find("{")
    if i < 0:
        stop("剪片單裡找不到選項（{ 開頭那一段）。請用戶在點點剪房間再按一次「複製剪片單」，整段貼上。")
    try:
        return json.JSONDecoder().raw_decode(tx[i:])[0]
    except ValueError as e:
        stop(f"剪片單貼得不完整（{e}）。請用戶再複製一次，整段貼上。")


def safe(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(s or "")).strip("._") or "我的影片"


def seconds(s, usable):
    m = re.search(r"(\d+)\s*分", str(s or ""))
    n = re.search(r"(\d+)\s*秒", str(s or ""))
    if m or n:
        return int(m[1]) * 60 * bool(m) + (int(n[1]) if n else 0) if m else int(n[1])
    return max(10, min(45, round(usable)))


def session(o, title):
    look = json.loads((HERE / "core" / "風格對照.json").read_text(encoding="utf-8"))
    tone = o.get("tone") if o.get("tone") in look["色調"] else "AI 幫我調"
    trans = o.get("transition") or "AI 看著辦"
    ratio = o.get("ratio") if o.get("ratio") in ("直式 9:16", "橫式 16:9", "正方形 1:1") else "直式 9:16"
    sub = o.get("subtitles") or {}
    return {"title": title, "cut_helper": {
        "title": title, "form": o.get("form"), "ratio": ratio, "length": o.get("length"), "mood": o.get("mood"), "tone": tone,
        "tone_filter": None if tone == "原色" else look["色調"][tone]["filter"], "transition": trans,
        "transition_spec": look["轉場"].get(trans) or {"類型": "ai", "choose_from": look["轉場"]}, "sfx": "不要",
        "subtitles": {"on": sub.get("on", True), "size_pct": sub.get("size_pct") or 100, "pos_from_top": sub.get("pos_from_top") or (80 if ratio.startswith("直式") else 86), "punctuation": True, "font": "黑體"},
        "vertical_layout": {"type": "AI 看著辦", "background": {"type": "模糊的原畫面"}}, "reframe_layout": {"type": "整個畫面放中間", "background": {"type": "模糊的原畫面"}}}}


def overview(folder, items):
    """素材總覽圖：影片抽 4 格、照片 1 格，標檔名和秒數。AI 看這張就知道拍了什麼。"""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    import io
    f = ImageFont.truetype(str(ASSETS / "字型" / "jf-openhuninn-2.1.ttf"), 17)
    cells = []
    for x in items:
        p = folder / x["檔"]
        if x["類型"] == "照片":
            cells.append((ImageOps.exif_transpose(Image.open(p)).convert("RGB"), f"{x['檔']}（照片）"))
            continue
        for k in range(4):
            t = x["長度"] * (k + 0.5) / 4
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1", "-vf", "scale=360:-2", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True)
            if r.stdout:
                cells.append((Image.open(io.BytesIO(r.stdout)).convert("RGB"), f"{x['檔']}　{t:.1f} 秒"))
    outs = []
    for n in range(0, len(cells), 20):
        part = cells[n:n + 20]
        im = Image.new("RGB", (5 * 260, ((len(part) - 1) // 5 + 1) * 290), "#15171b")
        d = ImageDraw.Draw(im)
        for i, (a, tx) in enumerate(part):
            a = ImageOps.contain(a, (250, 250))
            X, Y = i % 5 * 260 + 5, i // 5 * 290
            im.paste(a, (X + (250 - a.width) // 2, Y + 5))
            d.text((X, Y + 260), tx if len(tx) < 26 else tx[:12] + "…" + tx[-12:], font=f, fill="#fff")
        out = folder / "_ir" / f"素材總覽_{n // 20 + 1}.jpg"
        im.save(out, quality=82)
        outs.append(out)
    return outs


def begin(argv):
    if len(argv) < 2:
        stop("用法：點點剪.py 開始 剪片單.txt 素材…（檔案或資料夾）")
    o = sheet_of(argv[0])
    files = []
    for a in argv[1:]:
        p = Path(a).expanduser()
        if p.is_dir():
            files += [x for x in sorted(p.iterdir()) if x.suffix.lower() in IMG | VID]
        elif p.is_file():
            files.append(p)
        else:
            stop(f"找不到素材：{a}")
    heic = [f.name for f in files if f.suffix.lower() in (".heic", ".heif")]
    if heic:
        stop("這幾張是 HEIC，先轉成 JPG 再放進來：" + "、".join(heic))
    files = [f for f in files if f.suffix.lower() in IMG | VID]
    if not files:
        stop("沒有看到影片或照片。請用戶把素材傳進對話，或給可以下載的雲端連結。")
    title = str(o.get("title") or "我的影片").strip()
    folder, n = FILMS / safe(title), 2
    while folder.exists():
        folder, n = FILMS / f"{safe(title)}_{n}", n + 1
    (folder / "_ir").mkdir(parents=True)
    items, bad = [], []
    for f in files:
        info = probe(f)
        if not info:
            bad.append(f.name)
            continue
        dst, k = folder / f"素材_{f.name}", 2
        while dst.exists():
            dst, k = folder / f"素材_{f.stem}_{k}{f.suffix}", k + 1
        try:
            os.link(f, dst)          # 同一顆硬碟不多佔空間；原檔不動
        except OSError:
            shutil.copy2(f, dst)
        pic = f.suffix.lower() in IMG
        items.append({"檔": dst.name, "類型": "照片" if pic else "影片", "長度": 0 if pic else round(info["dur"], 2), "尺寸": f"{info['w']}x{info['h']}", "有聲音": info["audio"]})
    if not items:
        stop("素材都打不開：" + "、".join(bad))
    (folder / "_ir" / "session.json").write_text(json.dumps(session(o, title), ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "_ir" / "剪片單.json").write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "_ir" / "素材.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    keep = bool(o.get("原聲"))
    L = seconds(o.get("length"), sum(3 if x["類型"] == "照片" else min(6, x["長度"]) for x in items))
    per = 1.9 if o.get("form") == "照片串成影片" else 2.5
    want = max(3, round(L / per))
    slots = []
    while len(slots) < want:      # 素材輪流用；同一支影片第二次用後面沒用過的地方
        added = False
        for x in items:
            used = sum(1 for s in slots if s["檔"] == x["檔"])
            room = 1 if x["類型"] == "照片" else int(x["長度"] // (per + 0.4)) or 1
            if used < room and len(slots) < want:
                slots.append({"檔": x["檔"], "起": 0.0 if x["類型"] == "照片" else round(min(x["長度"] / room * used + 0.2, max(0, x["長度"] - per)), 2)})
                added = True
        if not added:
            break
    slots.sort(key=lambda s: ([x["檔"] for x in items].index(s["檔"]), s["起"]))
    dur = round(L / len(slots), 2)
    rows = []
    for s in slots:
        x = next(i for i in items if i["檔"] == s["檔"])
        cap = 5.0 if x["類型"] == "照片" else max(0.6, x["長度"] - s["起"] - 0.05)
        rows.append({"檔": s["檔"], "起": s["起"], "秒": round(min(dur, cap), 2), "字": "", "原聲": keep and x["有聲音"]})
    mood = o.get("mood")
    song = None if mood == "不要音樂" else mood if mood in SONG else {"美食探店": "開心活潑", "照片串成影片": "溫暖感人"}.get(o.get("form"), "輕鬆日常")
    ta = o.get("title_anim_style")
    ta = ta if ta in ("不要", "文青質感", "活潑拼貼", "手寫溫暖", "新聞爆點") else {"美食探店": "活潑拼貼", "照片串成影片": "文青質感"}.get(o.get("form"), "手寫溫暖")
    plan = {"片名": title, "片頭標題": ta, "字幕樣式": o.get("title_cards") if o.get("title_cards") in ("綜藝風", "極簡質感", "可愛手帳") else "一般字幕",
            "配樂": song, "配樂音量": 0, "配音": o.get("配音") or None, "色調": o.get("tone"), "轉場": o.get("transition") or "AI 看著辦", "字幕大小": 100, "字幕位置": session(o, title)["cut_helper"]["subtitles"]["pos_from_top"], "鏡頭": rows}
    save(folder, plan)
    sheets = overview(folder, items)
    print(f"這支片的資料夾：{folder}")
    print("素材總覽圖（先看這個）：" + "、".join(map(str, sheets)))
    for x in items:
        print(f"・{x['檔']}　{x['類型']}　{x['尺寸']}" + (f"　{x['長度']} 秒　{'有聲音' if x['有聲音'] else '沒聲音'}" if x["長度"] else ""))
    if bad:
        print("打不開、已略過：" + "、".join(bad))
    print(f"用戶要：{o.get('form')}・{o.get('length')}・想講：{o.get('想講什麼') or '（沒寫）'}・原聲：{'要留' if keep else '不用'}・配音：{o.get('配音') or '不用'}")
    print(f"OK -> {folder / '剪輯表.json'}　（草稿已排好 {len(rows)} 個鏡頭、共 {sum(r['秒'] for r in rows):.1f} 秒。看總覽圖改「鏡頭」的順序、起、秒、字，再跑 出片）")


def save(folder, plan):
    """一個鏡頭一行，好改。"""
    head = {k: v for k, v in plan.items() if k != "鏡頭"}
    tx = json.dumps(head, ensure_ascii=False, indent=1)[:-2] + ',\n "鏡頭": [\n' + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in plan["鏡頭"]) + "\n ]\n}\n"
    (folder / "剪輯表.json").write_text(tx, encoding="utf-8")


def make(folder, final=False, seen=None):
    import ddrender
    import textpng
    folder = Path(folder).expanduser().resolve()
    if seen:        # 用戶看過、有意見的那一版：下一版才往上加號；自己檢查重做的不加
        f = folder / "_ir" / "看過的版本.json"
        old = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
        name = f"{ddrender.safe_name(json.loads((folder / '剪輯表.json').read_text(encoding='utf-8-sig'))['片名'])}_v{int(seen)}"
        f.write_text(json.dumps(old + [name] * (name not in old), ensure_ascii=False), encoding="utf-8")
    try:
        p = json.loads((folder / "剪輯表.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        stop(f"{folder} 裡沒有 剪輯表.json，先跑「開始」。")
    except ValueError as e:
        stop(f"剪輯表.json 格式壞了（{e}），修好再跑。")
    sj = folder / "_ir" / "session.json"
    s = json.loads(sj.read_text(encoding="utf-8"))
    ch = s["cut_helper"]
    ch.update({k: v for k, v in session({**ch, "tone": p.get("色調") or ch.get("tone"), "transition": p.get("轉場") or "AI 看著辦"}, p["片名"])["cut_helper"].items() if k in ("tone", "tone_filter", "transition", "transition_spec")})
    plain = p.get("字幕樣式") in (None, "一般字幕")
    ch["subtitles"].update({"size_pct": float(p.get("字幕大小") or 100), "pos_from_top": float(p.get("字幕位置") or 80), "on": plain})
    sj.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    W, H = {"直式 9:16": (1080, 1920), "橫式 16:9": (1920, 1080), "正方形 1:1": (1080, 1080)}[ch["ratio"]]
    meta = {x["檔"]: x for x in json.loads((folder / "_ir" / "素材.json").read_text(encoding="utf-8"))}
    work = folder / "_ir" / "work"
    work.mkdir(parents=True, exist_ok=True)
    shots, subs, over, t, warn = [], [], [], 0.0, []
    has_title = p.get("片頭標題") not in (None, "", "不要")
    if not p.get("鏡頭"):
        stop("剪輯表沒有鏡頭。")
    said, voice = None, None
    if p.get("配音"):
        import dub
        try:
            voice, said = dub.dub(folder, p, meta, HOME, ddrender.align_pause)
        except dub.Fail as e:
            stop(str(e))
        save(folder, p)      # 鏡頭秒數照配音排過了，寫回去，對審片意見的秒數才會準
    for i, r in enumerate(p["鏡頭"], 1):
        x = meta.get(r.get("檔"))
        if not x:
            stop(f"第 {i} 個鏡頭的檔名不對：{r.get('檔')}。能用的：{'、'.join(meta)}")
        a, d = float(r.get("起") or 0), float(r.get("秒") or 0)
        if d < 0.5:
            stop(f"第 {i} 個鏡頭只有 {d} 秒，至少 0.5 秒。")
        if x["類型"] == "影片" and a + d > x["長度"] + 0.02:
            a2 = max(0.0, x["長度"] - d)
            if a2 + d > x["長度"] + 0.02:
                d = round(x["長度"] - a2, 2)
            warn.append(f"第 {i} 個鏡頭超過素材長度（{x['長度']} 秒），改成從 {a2:.2f} 秒開始、用 {d:.2f} 秒")
            a = a2
        q = {"src": r["檔"], "dur": d, "move": ("in", "out")[i % 2]} if x["類型"] == "照片" else {"src": r["檔"], "in": a, "out": round(a + d, 3)}
        if x["類型"] == "影片":
            q["audio"] = 1 if r.get("原聲") else 0
            if r.get("放大"):
                q["放大"] = float(r["放大"])
        name = r.get("轉場") or p.get("轉場") or "AI 看著辦"
        if i > 1 and not (r.get("原聲") or p["鏡頭"][i - 2].get("原聲")):
            pick = {"柔和淡入淡出": {"xfade": "fade", "秒數": 0.4}, "動感轉場": {"xfade": "slideleft", "秒數": 0.25}, "閃白": {"xfade": "fadewhite", "秒數": 0.4}}
            if name == "AI 看著辦" and i % 4 == 3:
                name = "柔和淡入淡出"
            if name in pick and min(d, float(p["鏡頭"][i - 2].get("秒") or 0)) > 0.9:
                q["轉場"] = pick[name]
        shots.append(q)
        tx = re.sub(r"\s*\n\s*", " ", str(r.get("字") or "").strip())
        b, e = max(t, 2.6 if has_title else 0) + 0.05, t + d - 0.05
        if said is not None:
            pass
        elif tx and e - b >= 0.5:
            subs.append((b, e, tx))
        elif tx:
            warn.append(f"第 {i} 個鏡頭的字「{tx}」被片頭標題蓋掉了：鏡頭拉長，或把字移到下一個鏡頭")
        t += d
    for b, e, tx in said or []:
        b = max(b, 2.6 if has_title else 0)
        if e - b >= 0.4:
            subs.append((b, e, tx))
        else:
            warn.append(f"「{tx}」念的時候片頭標題還在，字幕沒放：最前面加一個「字」留空、2.6 秒的鏡頭就好")
    png = work / "字卡"
    shutil.rmtree(png, ignore_errors=True)
    png.mkdir()
    if has_title:
        f = textpng.title(p["片名"], p["片頭標題"], W, H, ASSETS / "字型", png / "片頭.png")
        over.append({"file": f"_ir/work/字卡/{f.name}", "at": 0.15, "dur": 2.4})
    if not plain:
        for n, (b, e, tx) in enumerate(subs):
            f = textpng.caption(tx, p["字幕樣式"], W, H, float(p.get("字幕大小") or 100), float(p.get("字幕位置") or 80), ASSETS / "字型", png / f"字{n:02d}.png")
            over.append({"file": f"_ir/work/字卡/{f.name}", "at": round(b, 2), "dur": round(e - b, 2)})
    srt = None
    if subs:
        ts = lambda v: f"{int(v // 3600):02d}:{int(v % 3600 // 60):02d}:{int(v % 60):02d},{min(999, int(round(v % 1 * 1000))):03d}"
        srt = work / "字幕.srt"
        srt.write_text("".join(f"{n}\n{ts(b)} --> {ts(e)}\n{textpng.two_lines(tx, W, H) if plain else tx}\n\n" for n, (b, e, tx) in enumerate(subs, 1)), encoding="utf-8")
    song = p.get("配樂")
    if song in SONG:
        song = str(ASSETS / "配樂" / SONG[song])
    elif song:
        f = Path(song).expanduser()
        song = str(f if f.is_absolute() else folder / f)
        if not Path(song).is_file():
            stop(f"找不到配樂：{p['配樂']}。可以寫 {'、'.join(SONG)}，或音樂檔的完整路徑，不要配樂寫 null。")
    talk = any(r.get("原聲") for r in p["鏡頭"])
    music = {"file": song, "db": (-20 if talk or voice else -14) + float(p.get("配樂音量") or 0)} if song else None
    (work / "成片清單.json").write_text(json.dumps({"片名": p["片名"], "旁白": voice, "字幕": "_ir/work/字幕.srt" if srt else None, "配樂": music, "鏡頭": shots, "疊圖": over, "音效": []}, ensure_ascii=False, indent=1), encoding="utf-8")
    for w in warn:
        print("△ " + w)
    t0 = time.time()
    try:
        out = ddrender.render(folder, final)
    except ddrender.Stop as e:
        stop(str(e))
    print(f"用了 {time.time() - t0:.0f} 秒")
    ok = check(out, t, bool(song or talk or voice))
    return ok


def check(f, want=None, sound=True):
    f = Path(f)
    x = probe(f)
    if not x:
        print(f"✗ 影片打不開：{f}")
        return False
    bad = []
    if want and abs(x["dur"] - want) > 0.6:
        bad.append(f"長度 {x['dur']:.1f} 秒，應該是 {want:.1f} 秒")
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(f), "-vf", "scale=160:-2,blackdetect=d=0.4:pix_th=0.06", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"mean_volume:\s*(-?[\d.]+)", r.stderr)
    if sound and (not m or float(m[1]) < -45):
        bad.append("沒有聲音")
    k = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r.stderr)
    if k:
        bad.append("有黑畫面：" + "、".join(f"{float(a):.1f}～{float(b):.1f} 秒" for a, b in k[:5]))
    if r.returncode:
        bad.append("播到一半壞掉")
    for b in bad:
        print("✗ " + b)
    print(f"{'✗ 先修好再給用戶' if bad else '✓ 檢查通過'}：{f.name}　{x['w']}x{x['h']}　{x['dur']:.1f} 秒　{f.stat().st_size / 1e6:.1f} MB")
    return not bad


def selftest():
    """裝好後的自我檢查：每一項都過才算裝好。"""
    import hashlib
    t0, bad = time.time(), []

    def item(name, ok, why=""):
        print(("✅ " if ok else "❌ ") + name + ("" if ok else f"：{why}"))
        ok or bad.append(name)
    item("Python 3.9 以上", sys.version_info >= (3, 9), sys.version.split()[0])
    for m in ("numpy", "PIL"):
        try:
            __import__(m)
            item(m, True)
        except ImportError as e:
            item(m, False, str(e))
    try:
        import cv2  # noqa: F401
        item("opencv（防手震、對準人臉）", True)
    except ImportError:
        print("△ 沒有 opencv：還是能剪，只是不會自動防手震")
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, errors="replace").stdout if shutil.which("ffmpeg") else ""
    fil = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, errors="replace").stdout if enc else ""
    item("ffmpeg、ffprobe", bool(enc and shutil.which("ffprobe")), "沒有安裝")
    item("ffmpeg 能輸出 mp4、能燒字幕", "libx264" in enc and " subtitles " in fil, "這個 ffmpeg 少了 libx264 或 libass")
    miss = []
    if (ROOT / "SHA256SUMS.txt").is_file():
        for ln in (ROOT / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
            h, n = ln.split("  ", 1)
            q = ROOT / n
            if not q.is_file() or hashlib.sha256(q.read_bytes()).hexdigest() != h:
                miss.append(n)
    item("檔案跟發布的一樣", not miss, "、".join(miss[:5]) + f" 共 {len(miss)} 個不一樣，重新下載")
    if not bad:
        d = HOME / "自檢"
        d.mkdir(parents=True, exist_ok=True)
        (d / "單.txt").write_text(json.dumps({"title": "自檢", "form": "vlog 生活紀錄", "ratio": "直式 9:16", "length": "6 秒", "tone": "暖調", "title_anim_style": "活潑拼貼", "mood": "輕鬆日常"}, ensure_ascii=False), encoding="utf-8")
        before = set(FILMS.glob("自檢*")) if FILMS.is_dir() else set()
        begin([str(d / "單.txt"), str(ASSETS / "示範素材")])
        f = next(iter(set(FILMS.glob("自檢*")) - before))
        p = json.loads((f / "剪輯表.json").read_text(encoding="utf-8"))
        for r, w in zip(p["鏡頭"], ("", "字幕有出現就對了", "點一點　AI 幫你剪")):
            r["字"] = w
        save(f, p)
        ok = make(f)
        item("真的剪出一支影片", ok, "看上面的錯誤")
        if ok:
            keep = next(f.glob("自檢*.mp4"))
            shutil.copy2(keep, d / "自檢成片.mp4")
            print(f"自檢成片：{d / '自檢成片.mp4'}")
        shutil.rmtree(f, ignore_errors=True)
    print(f"{'OK -> 裝好了' if not bad else 'ERROR: 還沒裝好，' + '、'.join(bad)}（自檢用了 {time.time() - t0:.0f} 秒）")
    return not bad


def main():
    a = sys.argv[1:]
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if not a or a[0] not in ("自檢", "開始", "出片", "檢查"):
        print(__doc__)
        return 1
    if a[0] == "自檢":
        return 0 if selftest() else 1
    if a[0] == "開始":
        begin(a[1:])
        return 0
    if len(a) < 2:
        stop("少了路徑")
    seen = a[a.index("--看過") + 1] if "--看過" in a[:-1] else None
    return 0 if (make(a[1], "--高畫質" in a, seen) if a[0] == "出片" else check(a[1])) else 1


if __name__ == "__main__":
    sys.exit(main())

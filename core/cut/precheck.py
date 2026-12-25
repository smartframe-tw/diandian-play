
"""點點剪｜不用看成片就查得出來的，都在輸出前查完。

RULES 是「出片會查什麼」唯一的一份：
  開剪前  brief()：照這支片的選項挑出會查到的，一條一句給 AI（auto_run.py 的 cut()、對話模式跑下面那行）
  輸出前  run()：標「輸出前」的在這裡查，plan_check.py 會叫；過了的項目記在 _ir/輸出前檢查_結果.json，ddrender 輸出時寫進時間軸
  輸出後  gate.py 只查標「輸出後」的；輸出前查過、之後沒改的，不再查一次
要加規則、改門檻就改這裡和它用的常數，給 AI 看的話會跟著變。

用法：~/diandian-muse/py precheck.py --清單 "<素材資料夾>"      印出這支片會查什麼（開剪前先看）
"""
import hashlib
import json
import os
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_shots as S
import layout_check as LC
import timeline as T

RESULT = "輸出前檢查_結果.json"
CARDS = "字卡檢查.json"
CUT_EDGE = 1.0
MOVE_MIN = 0.3
PUNC = re.compile(r"[，。：；、,.;:](?!\d)")


def _sub(ch):
    s = ch.get("subtitles")
    return s if isinstance(s, dict) else {}


def _own(ch):
    return (ch.get("voice") or {}).get("type") == "用素材的原音"


def _beat(ch):
    return "卡點" in str(ch.get("form", "")) or "卡點" in str(ch.get("track", "")) or ch.get("rhythm") == "照樣剪"


def _lim(ch):
    return S.MIN_SHOT.get(ch.get("rhythm"), 2.0)


def _title(ch):
    ta = ch.get("title_anim", "沒有這欄")
    return isinstance(ta, dict) or (ta == "沒有這欄" and bool(ch.get("title")) and "口播" not in str(ch.get("form", "")))


def _sec(ch):
    import gate
    return gate.length_seconds(ch.get("length"))


def _music(ch):
    return not any(k in str(ch.get("music_source") or "") for k in ("不要", "不用", "無"))


def _sfx(ch):
    return bool(ch.get("sfx")) and "不要" not in str(ch.get("sfx"))


def _punc_off(ch):
    return _sub(ch).get("on") and _sub(ch).get("punctuation") in (False, "不加標點", None)


RULES = [
    ("鏡頭", "輸出前", lambda c: True, lambda c: ("鏡頭不要一閃而過（卡點、照參考片的快切不擋）" if _beat(c) else f"每個鏡頭至少停 {_lim(c):.1f} 秒，插入畫面和它前後剩下的那段也一樣")
     + "；同一段畫面只能用一次；不用失焦、太晃的秒數（_ir/qc.json）；不跨過素材自己的換鏡點、疊化、白閃（_ir/素材剪點.json）"),
    ("長度", "輸出前", lambda c: bool(_sec(c)), lambda c: f"成片要在 {_sec(c) * 0.8:.0f}～{_sec(c) * 1.2:.0f} 秒（用戶選 {c.get('length')}）；用戶審過的腳本比較長就照腳本"),
    ("字幕規則", "輸出前", lambda c: _sub(c).get("on"), lambda c: f"字幕一行最多 {_sub(c).get('max_chars') or 16} 字" + ("、不留標點（稿照樣要寫標點，程式會去掉）" if _punc_off(c) else "")
     + {"一次一行": "、一次只出現一行", "最多兩行": "、最多兩行"}.get(_sub(c).get("wrap"), "") + "、不用中國用語和簡體字；一個英文單字不能拆成兩句"),
    ("字幕對原聲", "輸出前", _own, lambda c: "用素材原聲：字幕照他實際講的寫，有講的每一句都要有字幕，重複講兩次就剪掉一次或寫兩句，剪掉的句子稿裡也拿掉"),
    ("片名標題", "輸出前", _title, lambda c: f"片頭要有「{((c.get('title_anim') or {}).get('text') if isinstance(c.get('title_anim'), dict) else None) or c.get('title')}」片名動畫，進場後 1～3 秒還要一直有東西在動，疊圖那筆寫 \"片名\": true"),
    ("字卡排版", "輸出前", lambda c: c.get("title_cards") not in (None, "不要字卡") or _title(c), lambda c: f"字卡、片名的字離畫面四邊至少 {LC.EDGE_MIN * 100:.0f}%，行跟行之間至少空 {LC.GAP_MIN} 個字高；同一張滿版字卡不用兩次"),
    ("動畫數量", "輸出前", lambda c: c.get("motion_fx") not in (None, "", "不要"), lambda c: f"動畫特效至少 {max(2, round((_sec(c) or 60) / 60))} 個（字卡、片名不算），每個停滿 {2 if (_sec(c) or 60) <= 20 else 3} 秒，記進 _ir/特效紀錄.json"),
    ("特效 id", "輸出前", lambda c: "card_ids" in c or "fx_ids" in c, lambda c: "字卡、特效、片名只能用 session 的 card_ids、fx_ids、title_ids" + ("；用戶在效果字典挑的每一個都要用到" if c.get("dict_picks") else "")),
    ("音效", "輸出前", _sfx, lambda c: f"音效「{c.get('sfx')}」真的要放，清單的「音效」至少一個"),
    ("配樂蓋滿", "輸出前", _music, lambda c: "配樂從頭鋪到尾，中間不能有連配樂都沒有的地方"),
    ("色調", "輸出後", lambda c: c.get("tone_filter") not in (None, "", "null"), lambda c: "色調只用 apply_look.py 套（ddrender 會自動做），不自己調色"),
    ("畫面對旁白", "輸出後", lambda c: _sub(c).get("on") and not _own(c), lambda c: "旁白講什麼，畫面就要是什麼；找不到就做字卡、動畫，不拿開會、合照湊"),
    ("簡報頁", "輸出後", lambda c: True, lambda c: "不直接放簡報頁、文件截圖，要自己重做"),
    ("原片字", "輸出後", lambda c: c.get("has_footage", True), lambda c: "剪過的片（客戶給的、網路上的）原本燒進去的字卡、Logo 要從第 0 格整塊蓋住；用戶自己拍的素材裡拍到的招牌、裝飾字不用管"),
    ("嘴型聲音", "輸出後", lambda c: True, lambda c: "聲音畫面一樣長、嘴型對得上；響度 −14 LUFS（ddrender 會自動做）"),
    ("卡住", "輸出後", lambda c: True, lambda c: f"畫面不能卡住：素材要夠長，慢動作不超過 1.5 倍，推鏡頭停不到 {S.HOLD_OK:.0f} 秒就不要停"),
    ("引用來源", "輸出後", lambda c: bool(c.get("source_urls")), lambda c: "有引用別人的影片、資料，片尾放出處卡，寫頻道＋片名、不放網址"),
]


def brief(ch):
    """開剪前給 AI 的清單：只列這支片會查到的。"""
    out = []
    for when in ("輸出前", "輸出後"):
        ls = [f"・{say(ch)}" for _, w, on, say in RULES if w == when and _try(on, ch)]
        out.append(("輸出前就會擋（清單寫好馬上查，不用等整支輸出）：\n" if when == "輸出前" else "輸出後看成片查：\n") + "\n".join(ls))
    return "【出片會查什麼】先看完再剪，一次剪對，不要剪完才修：\n" + "\n".join(out)


def _try(fn, ch):
    try:
        return bool(fn(ch))
    except Exception:
        return False


def sub_rules(lines, ch, is_dd=True):
    """字幕字數、標點、用語。lines＝[(時間, 一行字)]，回 (fail, warn, info)。"""
    import check_terms
    sub = _sub(ch)
    maxc = sub.get("max_chars") or (16 if not is_dd else None)
    no_punc = is_dd and sub.get("punctuation") in (False, "不加標點", None)
    long_, punc, ban, maybe = [], [], [], []
    for t, x in lines:
        n = len(re.sub(r"\s", "", x))
        if maxc and n > maxc:
            long_.append(f"{t}「{x[:14]}」{n} 字")
        if no_punc and PUNC.search(x):
            punc.append(f"{t}「{x[:14]}」")
        for lv, w, rep, _, _ in check_terms.scan(x):
            (ban if lv == "擋" else maybe).append(f"{t}「{w}」→「{rep}」")
    fail, warn, info = [], [], []
    if long_:
        (fail if is_dd else warn).append(f"字幕超過一行 {maxc} 字：{len(long_)} 句，例 " + "；".join(long_[:4]))
    if punc:
        fail.append(f"選了不加標點，字幕還有標點：{len(punc)} 句，例 " + "；".join(punc[:4]))
    if ban:
        fail.append("字幕有中國用語（對外一律用台灣用語）：" + "；".join(ban[:6]) + (f"…共 {len(ban)} 處" if len(ban) > 6 else ""))
    if maybe:
        warn.append("字幕可能有中國用語（看情境，台灣通常用右邊）：" + "；".join(maybe[:6]))
    if lines and not (long_ or punc or ban):
        info.append(f"字幕 {len(lines)} 行：字數、標點、用語 OK")
    return fail, warn, info


def wrap_rule(cues, ch):
    """字幕斷行：cues＝[(時間, [每一行])]"""
    wrap = _sub(ch).get("wrap") if _sub(ch).get("on") else None
    if wrap not in ("一次一行", "最多兩行"):
        return [], []
    cap = 1 if wrap == "一次一行" else 2
    bad = [f"{t}「{(b[0] if b else '')[:10]}」{len(b)} 行" for t, b in cues if len(b) > cap]
    if bad:
        return [f"字幕斷行選了「{wrap}」，每句最多 {cap} 行，但有 {len(bad)} 句超過，例 " + "；".join(bad[:4])], []
    return [], [f"字幕斷行「{wrap}」OK"]


def reviewed(ir):
    """用戶在前置作業按過通過的項目（片名標題、字卡…）。"""
    return (T.load_json(Path(ir) / "進度.json", {}) or {}).get("reviewed") or []


def length_rule(ir, ch, sec):
    """成片長度（±20%）；腳本是用戶審過的就照腳本。sec 已經扣掉 Logo 片尾。"""
    want = _sec(ch)
    if not (want and sec):
        return [], [], []
    lo, hi = want * 0.8, want * 1.2
    ff = ch.get("footage_fill") or {}
    if ff.get("level") == "不夠" and ff.get("sources") == ["只用我拍的"]:
        lo = min(lo, max(5, float(ff.get("usable_sec") or 0) / 2) * 0.7)
    if lo <= sec <= hi:
        return [], [], [f"成片長度 {sec:.1f} 秒，符合選的 {want} 秒（±20%）"]
    if ir and "腳本" in reviewed(ir):
        return [], [f"成片長度 {sec:.1f} 秒，頁面選的是 {want} 秒：腳本是用戶在頁面上按過通過的，照腳本剪就好，不用為了湊秒數再改"], []
    return [f"成片長度 {sec:.1f} 秒，頁面選的是 {want} 秒，要在 {lo:.0f}～{hi:.0f} 秒內（超出 ±20%）：長度是用戶定的，不能自己決定剪短或叫用戶改。旁白不夠就用現場原音證據段、流程／時間軸圖卡、片頭收尾停留、出處卡、AI 補畫面補滿（剪法.md「片長照頁面設定做滿」）；太長就照「刪掉沒資訊量的畫面」砍"], [], []


def sfx_rule(ir, ch):
    if not _sfx(ch):
        return [], []
    r = T.load_json(Path(ir) / "配樂紀錄.json", [])
    r = r.get("files", []) if isinstance(r, dict) else r
    n = sum(1 for x in r if "音效" in str(x if isinstance(x, str) else (x or {}).get("path", "")))
    if n == 0 and "AI" not in str(ch.get("sfx_source") or ""):
        return [f"用戶選了音效「{ch.get('sfx')}」，但 _ir/配樂紀錄.json 裡一個音效都沒有：照選的程度從 core/cut/音效/ 放（最重要的地方咚一下、轉場咻一下），用到的每個音效檔路徑都記進配樂紀錄"], []
    return [], [f"音效有放（{n} 個）"] if n else []


def similar(a, b):
    """a 有多少字照順序出現在 b 裡（讀字常錯一兩個字：「聖証快樂」＝字卡「聖誕快樂」）。"""
    import check_lines as L
    return L.ratio(L.norm(a), L.norm(b))


def is_text(line, texts, need=0.5):
    """讀到的這一行是不是 texts 裡的某一段。只跟差不多長的一小段比，不然長一點的字串隨便都湊得到；
    英文、兩三個字的要更像才算（拍到的「Christmas」不能算成我們的字）。"""
    import check_lines as L
    c = L.norm(line)
    if len(c) < 2:
        return False
    cjk = re.findall(r"[\u4e00-\u9fff]", c)
    if len(cjk) < 2:
        for t in texts:
            for w in [L.norm(t)] + [L.norm(x) for x in re.findall(r"[A-Za-z0-9.%]+", t or "")]:
                if abs(len(w) - len(c)) <= max(1, len(c) * 0.25) and L.ratio(c, w) >= 0.8 and L.ratio(w, c) >= 0.8:
                    return True
        return False
    need = 0.75 if len(c) <= 3 else need
    n = len(c) + 2
    for t in texts:
        h = L.norm(t)
        if sum(x in h for x in c) < need * len(c):
            continue
        if any(L.ratio(c, h[k:k + n]) >= need for k in range(0, max(1, len(h) - n + 3), 2)):
            return True
    return False


def card_texts(ir):
    """字卡原始檔（html、js、json、py）裡寫的字，一段一段的。說明文字、註解也會收進來，沒關係：只用來認字是不是我們的。"""
    out = []
    ir = Path(ir)
    fs = [f for d in ("work", "自製") for e in ("*.html", "*.js", "*.py", "*.json") for f in (ir / d).rglob(e)
          if "node_modules" not in f.parts and "逐字稿" not in f.parts and not f.name.startswith(("字幕對時", "剪接清單"))]
    for f in fs[:200]:
        try:
            if f.stat().st_size > 3_000_000:
                continue
            s = re.sub(r"<!--.*?-->|/\*.*?\*/", " ", f.read_text(encoding="utf-8", errors="ignore"), flags=re.S)
        except Exception:
            continue
        out += [x.strip() for x in re.findall(r"[^<>\"'`{}\[\]\n]{2,60}", re.sub(r"<style.*?</style>", " ", s, flags=re.S)) if re.search(r"[\u4e00-\u9fff]{2}|[A-Za-z]{3}", x)]
    return list(dict.fromkeys(out))


def _grab(f, t, out, W, H, over):
    """疊圖第 t 秒那格，存成 out；透明的墊一層中灰，跟疊在畫面上差不多。"""
    f = Path(f)
    if f.is_dir():
        ps = sorted(f.glob("*.png"))
        if not ps:
            return False
        inp = ["-i", str(ps[min(len(ps) - 1, int(t * 30))])]
    elif f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        inp = ["-i", str(f)]
    else:
        inp = ["-ss", f"{t:.2f}", "-i", str(f)]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inp, "-frames:v", "1", "-filter_complex",
                    f"[0:v]setpts=PTS-STARTPTS,{over}format=rgba[a];color=0x707070:s={W}x{H}[b];[b][a]overlay=0:0:shortest=1,format=rgb24", "-frames:v", "1", str(out)], capture_output=True)
    return Path(out).is_file()


def moving(f, dur, see):
    """片名進場後有多少格在動（0～1）。透明的看 0～3 秒（底下的畫面不算），整張的看 1～3 秒（淡入不算）。"""
    import numpy as np
    f = Path(f)
    if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        return 0.0
    if f.is_dir():
        ps = sorted(f.glob("*.png"))
        if not ps:
            return 0.0
        pat = re.sub(r"(\d+)$", lambda m: f"%0{len(m.group(1))}d", ps[0].stem) + ".png"
        inp = ["-framerate", "30", "-start_number", re.search(r"(\d+)$", ps[0].stem).group(1), "-i", str(f / pat)]
    else:
        inp = ["-i", str(f)]
    r = subprocess.run(["ffmpeg", "-v", "error", *inp, "-t", "3.2", "-filter_complex",
                        "[0:v]fps=30,scale=96:54,format=rgba[a];color=0x707070:s=96x54:r=30[b];[b][a]overlay=shortest=1,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    fr = np.frombuffer(r.stdout[:len(r.stdout) // (96 * 54) * 96 * 54], np.uint8).reshape(-1, 54, 96).astype(np.float32)
    seg = fr[(0 if see else 30):90]
    if len(seg) < 6:
        return 0.0
    return float((np.abs(np.diff(seg, axis=0)).mean(axis=(1, 2)) > (0.1 if see else 0.3)).mean())


def cards(folder, tl, ch):
    """每張疊圖：讀兩格的字，量行距、離邊；片名量有沒有在動。量過、沒改的不重量。回 {檔: {行距, 切邊, 貼邊, 動, 字}}，不能讀字回 None。"""
    import ocr
    import quality
    import tempfile
    folder = Path(folder)
    ir = folder / "_ir"
    W, H = quality.DRAFT.get(ch.get("ratio"), (1280, 720))
    sf = ir / CARDS
    store = T.load_json(sf, {}) or {}
    res, texts = {}, None
    tmp = Path(tempfile.mkdtemp(prefix="dd_card_"))
    try:
        for o in tl["疊圖"]:
            f = Path(o["file"])
            if not f.exists() or "音效" in f.parts:
                continue
            st = f.stat()
            dur = max(o["t1"] - o["t0"], 0.1)
            sig = f"{st.st_size}|{st.st_mtime_ns}|{o['x']}|{o['y']}|{o['w']}|{round(dur, 1)}|{W}x{H}|{o['片名']}|3"
            old = store.get(str(f))
            if old and old.get("sig") == sig:
                res[str(f)] = old
                continue
            if o["滿版"]:
                over = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            else:
                over = f"scale={round(W * o['w'] / 2) * 2}:-2,pad={W * 3}:{H * 3}:{W}+{W * o['x']:.0f}-iw/2:{H}+{H * o['y']:.0f}-ih/2:color=black@0,crop={W}:{H}:{W}:{H},"
            got = []
            for k in (0.45, 0.7):
                img = tmp / f"{len(res)}_{k}.png"
                if _grab(f, dur * k, img, W, H, ("format=rgba," if o["透明"] else "") + over):
                    r = ocr.ocr_images([str(img)])
                    if r is None:
                        return None
                    got.append(next(iter(r.values()), []))
            if not got:
                continue
            if not o["透明"]:
                if texts is None:
                    texts = card_texts(ir) + [ch.get("title") or ""]
                got = [[l for l in ls if is_text(l["text"], texts)] for ls in got]
            strip = lambda x: re.sub(r"只隔.*|離邊.*", "", x)
            both = lambda fn: [x for x in fn(got[-1]) if len(got) < 2 or any(strip(x) == strip(y) or similar(x, y) > 0.8 for y in fn(got[0]))]
            edge = both(LC.edge_issues)
            near = [x for x in edge if (m := re.search(r"離邊 (-?[\d.]+)%", x)) and float(m.group(1)) < CUT_EDGE]
            res[str(f)] = store[str(f)] = {"sig": sig, "行距": both(LC.spacing_issues), "切邊": near, "貼邊": [x for x in edge if x not in near],
                                           "動": round(moving(f, dur, o["透明"]), 2) if o["片名"] else None, "字": list(dict.fromkeys(l["text"] for ls in got for l in ls))}
            sf.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        for x in tmp.glob("*"):
            x.unlink(missing_ok=True)
        tmp.rmdir()
    return res


def cards_check(folder, tl, ch):
    fail, ask = [], []
    ok = reviewed(Path(folder) / "_ir")
    got = cards(folder, tl, ch)
    if got is None:
        return None
    seen = {}
    for o in tl["疊圖"]:
        c, name = got.get(o["file"]), Path(o["file"]).name
        if o["滿版"] and not o["透明"] and o["t1"] - o["t0"] >= 1:

            rng = (o["src_in"], o["src_out"]) if "src_in" in o else None
            prev = seen.get(o["file"], [])
            dup = next((t for t, r in prev if rng is None or r is None or (rng[0] < r[1] and r[0] < rng[1])), None)
            if dup is not None:
                fail.append(f"同一張字卡／插入畫面用了兩次（{name}：{S.fmt(dup)}、{S.fmt(o['t0'])}），後面那次換一張")
            seen.setdefault(o["file"], []).append((o["t0"], rng))
        if not c:
            continue
        at = f"{name}（第 {o['t0']:.1f} 秒）"
        if c["切邊"]:
            fail.append(f"{at}字被切到畫面外（四邊至少留 {LC.EDGE_MIN * 100:.0f}%，整張往內移或縮小）：" + "；".join(c["切邊"][:3]))
        soft = c["行距"] + c["貼邊"]
        if soft:
            passed = ("片名標題" if o["片名"] else "字卡") in ok
            (ask if passed or not c["行距"] else fail).append(f"{at}" + "；".join(soft[:3]) + ("" if passed or not c["行距"] else ""))
    return fail, ask, got


def title_check(folder, tl, ch, got):
    """片名要會動：量疊圖檔本身，底下鏡頭在動不算數。"""
    if not _title(ch):
        return [], []
    t = next((o for o in tl["疊圖"] if o["片名"]), None)
    if not t or not got or t["file"] not in got:
        return None if not t or got is None else ([], [])
    mv = got[t["file"]].get("動") or 0.0
    if mv >= MOVE_MIN:
        return [], []
    msg = (f"片頭片名標題（{Path(t['file']).name}）進場後 1～3 秒幾乎不動（{mv * 100:.0f}% 的格有變化），看起來像字卡不像標題："
           "字逐一進場、光線掃過、底圖推進，要一直有東西在動")
    return ([], [msg]) if "片名標題" in reviewed(Path(folder) / "_ir") else ([msg], [])


def cut_check(tl, ch):
    """插入畫面、字卡蓋上去以後，每一段會不會太短（跟出片關卡量成片用同一個下限）。刻意的在疊圖那筆寫 "刻意"。"""
    if _beat(ch):
        return []
    lim = _lim(ch)
    sh = tl["鏡頭"]
    pts = {0.0, tl["總長"]} | {b["t0"] for a, b in zip(sh, sh[1:]) if a["src"] != b["src"]}
    lays = [o for o in tl["疊圖"] if o["滿版"] and not o["透明"]]
    inside = lambda t: any(o["t0"] + 0.02 < t < o["t1"] - 0.02 for o in lays)
    pts = {p for p in pts if not inside(p)} | {t for o in lays for t in (o["t0"], min(o["t1"], tl["總長"]))}
    pts = sorted(p for p in pts if p <= tl["總長"])
    bad = [(a, b) for a, b in zip(pts, pts[1:]) if 0.04 < b - a < lim - 0.05
           and not any(o["刻意"] and o["t0"] - 0.05 <= a and b <= o["t1"] + 0.05 for o in lays)
           and not any(s["刻意"] and s["t0"] - 0.05 <= a and b <= s["t1"] + 0.05 for s in sh if s["t1"] - s["t0"] <= b - a + 0.05)]
    return [f"插入畫面、字卡蓋上去以後，有 {len(bad)} 段停不到 {lim:.1f} 秒、太快：" + "、".join(f"{S.fmt(a)}（{b - a:.1f} 秒）" for a, b in bad[:5])
            + "。疊圖的起訖對齊鏡頭的換鏡點、放長一點，或整段蓋滿；真的是刻意的，在疊圖那筆寫 \"刻意\": \"原因\""] if bad else []


def split_word(folder, tl, plan):
    """英文單字被拆成兩句：稿裡連著寫、字幕卻斷在中間。"""
    out = []
    d = plan.get("字幕")
    text = ""
    if isinstance(d, dict) and d.get("稿"):
        try:
            import ddrender
            text = ddrender.draft_file(folder, d["稿"]).read_text(encoding="utf-8-sig")
        except (Exception, SystemExit):
            pass
    for (a, _, x), (_, _, y) in zip(tl["字幕"], tl["字幕"][1:]):
        m, n = re.search(r"([A-Za-z]+)$", x), re.match(r"([A-Za-z]+)", y)
        if m and n and ((m.group(1) + n.group(1)) in text or (not text and len(m.group(1)) == 1 and m.group(1) not in "AaI" and n.group(1)[0].islower())):
            out.append(f"{S.fmt(a)}「{x[-8:]}」「{y[:8]}」")
    return [f"英文單字被拆成兩句字幕：{'；'.join(out[:4])}。稿裡在那個英文字前面加逗號斷句"] if out else []


def silent(tl):
    """沒有旁白、沒有配樂、鏡頭也沒開原聲的地方：[(起, 訖)]"""
    if tl["配樂"]:
        return []
    out = [(s["t0"], s["t1"]) for s in tl["鏡頭"] if s["聲音"] <= 0 and not any(a <= s["t0"] + 0.5 and b >= s["t1"] - 0.5 for a, b in tl.get("音樂段", []))
           and not any(o["聲音"] > 0 and o["t0"] <= s["t0"] and o["t1"] >= s["t1"] for o in tl["疊圖"])]
    return out


def sig(folder):
    """輸出前查過的東西有沒有改過：清單、選項、審過的項目、字卡檔、字幕稿、逐字稿。"""
    folder = Path(folder)
    ir, h = folder / "_ir", hashlib.md5(b"1")
    plan = T.load_json(ir / "work" / "成片清單.json", {}) or {}
    h.update(json.dumps([plan, (T.load_json(ir / "session.json", {}) or {}).get("cut_helper"), reviewed(ir)], ensure_ascii=False, sort_keys=True).encode())
    import ddrender as D
    fs = [o.get("file") for o in plan.get("疊圖") or [] if isinstance(o, dict)]
    sub = plan.get("字幕")
    fs += [sub] if isinstance(sub, str) else [sub["稿"]] if isinstance(sub, dict) and sub.get("稿") else []
    for f in fs:
        p = D.P(folder, f) if f else None
        if p and p.exists():
            h.update(f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}".encode())
    return h.hexdigest()


def run(folder, ch):
    """回傳 (fail, 請用戶看的, 查過的項目)。沒有成片清單（自己寫程式輸出）就什麼都不查，留給出片關卡。"""
    folder = Path(folder)
    ir = folder / "_ir"
    plan = T.load_json(ir / "work" / "成片清單.json")
    if not isinstance(plan, dict) or not plan.get("鏡頭"):
        return [], [], []
    import ddrender as D
    try:
        tl = T.make(folder, plan)
    except D.Stop as e:
        return [str(e)], [], []
    fail, ask, done = [], [], []

    def item(name, fn):
        """一項一項查；這項自己出錯只跳過這項。過了才算查過，出片關卡就不再查。"""
        try:
            r = fn()
        except (Exception, SystemExit) as e:
            print(f"（{name}檢查出錯，跳過：{e}）")
            return
        if r is None:
            return
        f, a = r
        fail.extend(f)
        ask.extend(a)
        if not f:
            done.append(name)

    punct = bool(_sub(ch).get("punctuation"))
    lines = [(S.fmt(a)[:8], x) for a, _, t in tl["字幕"] for x in D.clean(t, punct).split("\n")]
    if tl["字幕"] and _sub(ch).get("on", True):
        def subs():
            f, w, _ = sub_rules(lines, ch)
            f2, _ = wrap_rule([(S.fmt(a)[:8], [x for x in t.split("\n") if x.strip()]) for a, _, t in tl["字幕"]], ch)
            return f + f2 + split_word(folder, tl, plan), w
        item("字幕規則", subs)
    if T.own_sound(tl):
        def own():
            import check_lines
            r = check_lines.check(tl, folder)
            if r is None:
                return None
            return ([f"字幕跟他實際講的對不上 {len(r[0])} 處（素材逐字稿比出來的）：" + "；".join(r[0][:5]) + "。漏掉的補進稿，不要的就把那段剪掉"] if r[0] else []), r[1]
        item("字幕對原聲", own)
    item("長度", lambda: (length_rule(ir, ch, tl["總長"])[0], []))
    item("音效", lambda: (sfx_rule(ir, ch)[0], []))
    item("插入畫面", lambda: (cut_check(tl, ch), []))

    def jump():
        import ddrender
        return ddrender.jump_check(folder, plan, ch), []
    item("跳接", jump)

    def picked():
        out, sh = [], plan.get("鏡頭") or []
        if _sub(ch).get("on") and _sub(ch).get("highlight_keywords") and tl["字幕"] and not any("〔" in t for _, _, t in tl["字幕"]):
            out.append("用戶選了重點字變色，字幕稿裡一個都沒標：把每 2～3 句最重要的那個詞用〔〕框起來（例：今天要去〔海邊〕），程式會變成重點色，字幕檔裡不會有〔〕")
        if _sub(ch).get("on") and plan.get("旁白") and not plan.get("字幕"):
            out.append('用戶要字幕，清單的「字幕」是空的：寫 {"稿": "_ir/work/旁白.txt"}')
        tn = str(ch.get("transition") or "")
        free = [i for i in range(1, len(sh)) if not sh[i].get("口說") and not sh[i - 1].get("口說")]
        if tn in ("柔和淡入淡出", "動感轉場", "閃白", "故障風") and len(free) >= 2 and not any(s.get("轉場") for s in sh):
            out.append(f'用戶選了轉場「{tn}」，清單裡一個都沒用：在換場景的鏡頭（後一鏡）寫 "轉場": "{tn}"，至少一兩處；講話的鏡頭前後不用')
        song = (plan.get("配樂") or {}).get("file") if isinstance(plan.get("配樂"), dict) else None
        if song and not _music(ch):
            out.append("用戶選了不要配樂，清單卻有「配樂」：拿掉")
        if not song and ch.get("music_source") and _music(ch) and not tl.get("音樂段") and "才藝" not in str(ch.get("form") or ""):
            out.append("用戶選了要配樂，清單沒有：寫「配樂」（只要現場原本的音樂，就把那段音樂放進「音效」）")
        if "不要" in str((ch.get("voice") or {}).get("type") or "") and plan.get("旁白"):
            out.append("用戶選了不要配音，清單卻有「旁白」：拿掉")
        up = ch.get("music_upload") or ch.get("music_pick")
        up = [up] if isinstance(up, (str, dict)) else up or []
        names = [os.path.splitext(os.path.basename(str((x.get("path") or x.get("file") or x.get("name") or "") if isinstance(x, dict) else x)))[0] for x in up]
        names = [n for n in names if n]
        used = " ".join([str(song or "")] + [str(x.get("file") or "") for x in plan.get("音效") or []])
        if names and _music(ch) and not any(n in used for n in names):
            out.append(f"用戶指定的音樂是「{'、'.join(names[:3])}」，清單沒有用到：配樂要用他挑的那首（自己混成一條的話，檔名留著原本的歌名）")
        return out, []
    item("選了有沒有做", picked)

    def eyes():
        import eyes_ears
        return eyes_ears.check(folder, plan), []
    item("畫面重複、音樂打架", eyes)
    if _music(ch):
        def music():
            gap = silent(tl)
            tot = sum(b - a for a, b in gap)
            return ([f"有 {len(gap)} 段沒有旁白、沒有配樂、也沒開原聲（共 {tot:.0f} 秒，第一段 {S.fmt(gap[0][0])}）：清單寫「配樂」，會自動從頭鋪到尾"] if tot >= 1 else []), []
        item("配樂蓋滿", music)

    def fx():
        import gate
        if not (ir / "特效紀錄.json").is_file():
            return None
        f, w, _ = gate.fx_rule(ir, ch, folder / "x.mp4", None)
        for x in w:
            print("△ " + x)
        return f, []
    item("特效 id", fx)
    got = {}

    def card():
        r = cards_check(folder, tl, ch)
        if r is None:
            return None
        got.update(r[2])
        return r[:2]
    if tl["疊圖"]:
        item("字卡排版", card)
        item("片名標題", lambda: title_check(folder, tl, ch, got))
    return fail, ask, done


def save(folder, ask, done, released=False):
    (Path(folder) / "_ir" / RESULT).write_text(json.dumps({"sig": sig(folder), "查過": done, "請用戶看": ask, "放行": released}, ensure_ascii=False, indent=1), encoding="utf-8")


def last(folder):
    """上一次輸出前檢查的結果；清單、字卡之後改過就不算（回 None）。"""
    r = T.load_json(Path(folder) / "_ir" / RESULT)
    return r if r and r.get("sig") == sig(folder) else None


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) < 3 or sys.argv[1] != "--清單":
        sys.exit(__doc__)
    print(brief((T.load_json(Path(sys.argv[2]) / "_ir" / "session.json", {}) or {}).get("cut_helper") or {}))

#!/usr/bin/env python3

"""點點剪寫稿檢查。
程式能判斷的（A 項）在這裡自動查；要人判斷的（B 項）在 寫稿審稿清單.md，寫稿提示詞會叫 AI 逐條自審。

看得懂兩種格式：
  對談稿：「### 段 3｜聲音B 單人鏡」＋「**聲音A**：台詞」「> 字卡：…」
  點點剪稿：「【段名（0:00–0:08）】」＋「旁白：」「畫面：」「字卡：」

用法：~/diandian-muse/py script_lint.py <腳本.md> [--分鐘 6-8] [--json]
  結束代碼：有「擋」＝1，只有「提醒」或全過＝0
  import：lint(文字, minutes=None) → [{"id","level","seg","line","msg"}]

A1 同一人連講兩段（含跨段）      擋（只查兩人以上的對談稿）
A2 單句太長（> 110 字）          提醒
A3 預估片長（中文字＋英文詞×1.5，每分鐘 220～280 字）  資訊；給 --分鐘 超出就提醒
A4 AI 腔開頭（「這個我認」「這點我認一半」「這個有」開頭）  擋
A5 預告式空話（「等一下會先講〇〇」）  擋
A6 數位人說「我們人類」          擋
A7 中國用語、「數字人」（check_terms.py）  擋／提醒
A8 相鄰兩段同一個單人鏡、接點沒標 B-roll（跳接）  提醒
A9 同一件事換講法（同義詞組，script_lint_terms.json）  提醒，要人看
A10 字卡用詞在那段台詞裡幾乎找不到（兩字詞出現不到 25%）  提醒
A11 備註引用的「段 N」不存在（改版重編號沒跟著改）  擋
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

NON_SPEECH = {"畫面", "字卡", "配樂", "音效", "影部", "聲部", "鏡頭", "備註", "B-roll", "B-Roll", "特效", "轉場"}
SPEECH_RE = re.compile(r"^\s*(?:\*\*)?([^\s*：:>#【]{1,12}?)(?:\*\*)?\s*[：:]\s*(.+)$")
SEG_RE = [re.compile(r"^#{2,4}\s*段\s*(\d+)\s*(?:[｜|]\s*(.+))?$"), re.compile(r"^【(.+?)】"),
          re.compile(r"^#{2,4}\s*(\d+)\s*[.、．]\s*(.+)$")]
AI_OPEN = ("這個我認", "這點我認一半", "這點我認", "這個有")
PREVIEW = re.compile(r"(等一下|等等|待會|接下來)(我|我們)?(會|要)(先)?(來)?(講|說|聊|介紹|分析)")
DIGITAL = {"聲音A", "聲音B", "貓", "法蘭克", "露米"}


def load_terms():
    try:
        return json.loads((HERE / "script_lint_terms.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def parse(text):
    """→ segs: [{"no", "name", "cam", "lines": [(行號, 說話者或標籤, 內容)]}], notes: [(行號, 內容)]"""
    segs, notes, cur = [], [], None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        m = SEG_RE[0].match(line)
        if m:
            cam = (m.group(2) or "").strip()
            cur = {"no": int(m.group(1)), "name": f"段 {m.group(1)}", "cam": cam, "lines": [], "at": n, "numbered": True}
            segs.append(cur)
            continue
        m = SEG_RE[2].match(line)
        if m:
            cur = {"no": int(m.group(1)), "name": m.group(2).strip(), "cam": "", "lines": [], "at": n, "numbered": True}
            segs.append(cur)
            continue
        m = SEG_RE[1].match(line)
        if m:
            cur = {"no": len(segs) + 1, "name": m.group(1), "cam": "", "lines": [], "at": n}
            segs.append(cur)
            continue
        if line.startswith(">"):
            body = line.lstrip("> ").strip()
            notes.append((n, body))
            if cur is not None:
                lm = re.match(r"(字卡|畫面|B-?[Rr]oll|備註)\s*[：:]\s*(.*)", body)
                if lm:
                    cur["lines"].append((n, lm.group(1), lm.group(2)))
            continue
        if cur is None:
            notes.append((n, line))
            continue
        m = SPEECH_RE.match(line)
        if m:
            who = m.group(1).strip("*").strip()
            cur["lines"].append((n, who, m.group(2).strip()))
        else:
            notes.append((n, line))
    return segs, notes


def speech(segs):
    return [(s, n, who, t) for s in segs for (n, who, t) in s["lines"] if who not in NON_SPEECH and not who.startswith("B-")]


def length_units(t):
    t = re.sub(r"[（(][^）)]*[）)]", "", t)
    cjk = len(re.findall(r"[一-鿿]", t))
    en = len(re.findall(r"[A-Za-z0-9]+(?:[.'][A-Za-z0-9]+)*", t))
    return cjk + en * 1.5


def lint(text, minutes=None):
    out = []
    add = lambda i, lv, seg, line, msg: out.append({"id": i, "level": lv, "seg": seg, "line": line, "msg": msg})
    segs, notes = parse(text)
    sp = speech(segs)
    people = {w for _, _, w, _ in sp if w != "旁白"}
    terms = load_terms()


    if len(people) >= 2:
        prev = None
        for s, n, who, t in sp:
            if prev and prev[2] == who and who != "旁白":
                where = f"{prev[0]['name']}→{s['name']}" if prev[0] is not s else s["name"]
                add("A1", "擋", s["name"], n, f"{who} 連講兩段（{where}）：中間要有人接話")
            prev = (s, n, who)

    for s, n, who, t in sp:

        L = len(re.sub(r"\s", "", t))
        if L > 110:
            add("A2", "提醒", s["name"], n, f"{who} 這句 {L} 字，太長，拆成兩三句")

        body = t.lstrip("「『（( ")
        if body.startswith(AI_OPEN):
            add("A4", "擋", s["name"], n, f"AI 腔開頭「{body[:6]}…」：直接講內容")

        m = PREVIEW.search(t)
        if m:
            add("A5", "擋", s["name"], n, f"預告式空話「{t[max(0, m.start() - 2):m.end() + 6]}」：直接講，不預告")

        if "我們人類" in t and (who in DIGITAL or who in set(terms.get("數位角色", []))):
            add("A6", "擋", s["name"], n, f"{who} 是數位角色，不能說「我們人類」")


    units = sum(length_units(t) for _, _, _, t in sp)
    lo, hi = units / 280, units / 220
    fmt = lambda m: f"{m * 60:.0f} 秒" if m < 2 else f"{m:.1f} 分鐘"
    rng = lambda x, y: (f"{x * 60:.0f}～{y * 60:.0f} 秒" if y < 2 else f"{x:.1f}～{y:.1f} 分鐘") if (x < 2) == (y < 2) else f"{fmt(x)}～{fmt(y)}"
    msg = f"台詞約 {units:.0f} 字（英文詞×1.5），預估 {rng(lo, hi)}"
    if minutes:
        a, b = minutes
        if hi < a or lo > b:
            add("A3", "提醒", "", 0, msg + f"，目標 {rng(a, b)}，" + ("太短" if hi < a else "太長：列可刪段落＋約省幾秒＋理由給使用者挑，不要自己刪"))
        else:
            add("A3", "資訊", "", 0, msg + f"，在目標 {rng(a, b)} 內")
    else:
        add("A3", "資訊", "", 0, msg)


    try:
        import check_terms
        for lv, w, rep, ln, line in check_terms.scan(text):
            add("A7", "擋" if lv == "擋" else "提醒", "", ln, f"「{w}」→「{rep}」")
    except Exception as e:
        add("A7", "提醒", "", 0, f"中國用語檢查跑不了：{e}")


    for a, b in zip(segs, segs[1:]):
        if a["cam"] and a["cam"] == b["cam"] and "單人" in a["cam"]:
            mark = any(re.search(r"B-?roll|畫面|插入|轉場", (w + t), re.I) for _, w, t in b["lines"]) or \
                   any(re.search(r"B-?roll|畫面|插入|轉場", (w + t), re.I) for _, w, t in a["lines"][-1:])
            if not mark:
                add("A8", "提醒", f"{a['name']}→{b['name']}", b["at"], f"兩段都是「{a['cam']}」，接點沒標 B-roll，會跳接：換鏡位或標 B-roll")


    alltalk = "\n".join(t for _, _, _, t in sp)
    for grp in terms.get("同義詞組", []):
        found = [w for w in grp if w in alltalk]
        if len(found) >= 2:
            add("A9", "提醒", "", 0, f"同一件事用了不同講法：{'、'.join(found)}（前後講的是同一件事就統一，不然觀眾會以為是兩回事）")


    for s in segs:
        talk = "".join(t for _, w, t in s["lines"] if w not in NON_SPEECH)
        if not talk:
            continue
        for n, w, t in s["lines"]:
            if w != "字卡":
                continue
            parts = [p.strip(" 「」『』") for p in re.split(r"[｜|／/、,，]", t) if p.strip()]
            words = [p for p in parts if re.search(r"[一-鿿]{2,}", p) and len(p) <= 12]
            def cover(p):
                bg = {p[i:i + 2] for i in range(len(p) - 1) if re.fullmatch(r"[一-鿿]{2}", p[i:i + 2])}
                return sum(b in talk for b in bg) / len(bg) if bg else 1
            miss = [p for p in words if p not in talk and cover(p) < 0.25]
            if words and len(miss) == len(words):
                add("A10", "提醒", s["name"], n, f"字卡「{t[:30]}」的用詞在這段台詞裡找不到：台詞和字卡用同一個講法")


    nos = {s["no"] for s in segs}
    if any(s.get("numbered") for s in segs):
        for n, body in notes + [(ln, t) for s in segs for ln, w, t in s["lines"] if w in NON_SPEECH]:
            for m in re.finditer(r"段\s*(\d+)", body):
                k = int(m.group(1))
                if nos and k not in nos:
                    add("A11", "擋", "", n, f"引用「段 {k}」但稿子裡沒有這一段（改版重編號沒跟著改？）")
    return out


def report(items):
    lines = []
    for lv in ("擋", "提醒", "資訊"):
        xs = [x for x in items if x["level"] == lv]
        if not xs:
            continue
        lines.append(f"【{lv}】{len(xs)} 項" if lv != "資訊" else "【資訊】")
        for x in xs:
            pos = " ".join(p for p in (x["seg"], f"第 {x['line']} 行" if x["line"] else "") if p)
            lines.append(f"  {x['id']} {pos}｜{x['msg']}")
    return "\n".join(lines) or "全部通過"


def main(argv):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if not argv:
        print(__doc__)
        return 2
    p = pathlib.Path(argv[0])
    minutes = None
    if "--分鐘" in argv:
        v = argv[argv.index("--分鐘") + 1]
        a, _, b = v.replace("～", "-").partition("-")
        minutes = (float(a), float(b or a))
    items = lint(p.read_text(encoding="utf-8-sig"), minutes)
    if "--json" in argv:
        print(json.dumps(items, ensure_ascii=False, indent=1))
    else:
        print(report(items))
    return 1 if any(x["level"] == "擋" for x in items) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

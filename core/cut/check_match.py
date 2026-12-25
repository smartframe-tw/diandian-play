"""畫面跟旁白有沒有對上

每句字幕取中間那格，交給本機看圖模型（Ollama qwen3.5:9b，不上雲，客戶未公開素材也能用），
連同這句和前後句旁白一起問：
  分數 2＝畫面就是旁白講的東西（或畫面上的字卡講的就是這句）
  分數 1＝同主題、同現場的一般畫面，說得過去
  分數 0＝跟旁白無關或矛盾（例：講「回填前篩測」卻放開會畫面）
另外問：這格是不是直接翻拍／截圖客戶的簡報頁、文件、密密麻麻小字的圖。

判定（給 gate.py 用）：
  ✗ 連續 2 句 0 分、或 0 分超過一成、或有客戶簡報頁畫面
  △ 單句 0 分（列時間給人看）
用素材原聲的片：
  聲音和畫面是同一段素材＝畫面就是講話的本人，不比、不問看圖模型；
  蓋在原聲上的插入畫面、字卡只問一次，對不上只提醒（講抽象道理配現場畫面是正常剪法），簡報頁照擋。
結果存在 _ir/畫面旁白比對.json，可以直接打開看每一句的判斷。

單獨跑：~/diandian-muse/py check_match.py <成片.mp4> <字幕.srt>
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import content_index as CI

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass

PROMPT = """你是影片審片員。這是一支宣導影片的一格畫面，下面是這格出現時的旁白。
上一句：{prev}
這一句：{cur}
下一句：{nxt}

請判斷畫面跟「這一句」旁白有沒有搭配，只回一行 JSON，不要其他字：
{{"類型": "從清單挑一個", "分數": 0或1或2, "簡報": true或false, "畫面": "15字內描述畫面", "理由": "20字內"}}
類型清單：開會、典禮合照、人物講話、施工作業、檢測採樣、實驗室、建築外觀、空拍風景、大字卡、圖表動畫、簡報文件、其他
分數 2＝畫面就是旁白講的東西，或畫面上的大字卡講的就是這句的內容
分數 1＝同主題、同類現場的一般畫面，觀眾看得懂關聯
分數 0＝跟旁白講的事無關或矛盾（例如旁白講土壤檢測，畫面卻是開會、典禮、城市街景、Logo）
簡報＝true 只在畫面是直接翻拍或截圖的簡報頁、公文、報告、海報（很多小字、表格、項目符號）；
影片自己做的大字卡、數字動畫、地圖動畫不算簡報。"""


def parse_srt(p):
    txt = pathlib.Path(p).read_text(encoding="utf-8-sig")
    out = []
    for blk in re.split(r"\n\s*\n", txt.strip()):
        ls = [x for x in blk.splitlines() if x.strip()]
        m = next((re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", x) for x in ls if "-->" in x), None)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = "".join(x for x in ls if "-->" not in x and not x.strip().isdigit())
        out.append((a, b, body))
    return out


PEOPLE_ONLY = ("開會", "典禮合照", "人物講話")
PEOPLE_OK = re.compile(r"會議|開會|討論|座談|說明會|簽署|合作|協力|攜手|共同|分工|跨部會|跨機關|機關|團隊|夥伴|居民|民眾|社區|溝通|表揚|典禮|致詞|首長|部長|署長|市長|局長|專家|委員|審查|監督|輔導|環境部|管理署|環管署|環保局|政府|巡檢|督導|把關|驗證|推動|深化|視察|稽查")


def rule(r, cur, ctx=""):

    if r.get("類型") in PEOPLE_ONLY and r["分數"] and not PEOPLE_OK.search(cur + ctx):
        r["理由"] = f"程式規則：旁白講事情，畫面只是{r['類型']}"
        r["分數"] = 0
    return r


def judge(png, prev, cur, nxt):
    raw = CI.ask_img(png, PROMPT.format(prev=prev or "（無）", cur=cur, nxt=nxt or "（無）"))
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except Exception:
        d = {}
    try:
        sc = int(d.get("分數"))
    except Exception:
        sc = None
    return rule(dict(類型=str(d.get("類型", "")), 分數=sc, 簡報=bool(d.get("簡報")) or d.get("類型") == "簡報文件", 畫面=str(d.get("畫面", ""))[:40], 理由=str(d.get("理由", ""))[:40], 原文=raw[:200] if sc is None else ""), cur, (prev or "") + (nxt or ""))


def check(video, srt, out_json=None, log=print, tl=None, own=False, deadline=None, memo=None):
    """tl＝成片時間軸（timeline.py）、own＝聲音是素材原聲、memo＝上次問過的結果。給了 deadline 就回 (結果, 沒問完幾句)。"""
    import time
    import timeline as T
    cues = parse_srt(srt)
    res, left, memo, asked = [], 0, {} if memo is None else memo, {}
    for i, (a, b, body) in enumerate(cues):
        t = (a + b) / 2
        key = None
        if tl:
            s, c = T.shot(tl, t), T.cover(tl, t)
            if s and T.talking(tl, t) and not c:
                res.append(dict(類型="原聲本人", 分數=1, 簡報=False, 畫面="講話的人本人", 理由="聲音和畫面是同一段素材", 原文="", 秒=round(t, 1), 旁白=body))
                continue
            if s:
                src, st = (c["file"], t - c["t0"]) if c else (s["src"], s["in"] + (t - s["t0"]) * s["速度"])
                part = "" if own else "|".join([f"{st:.1f}", cues[i - 1][2] if i else "", body, cues[i + 1][2] if i + 1 < len(cues) else ""])
                key = f"{src}|{round((c or s)['t1'] - (c or s)['t0'], 1)}|{s['in']}|{part}"
                if key in asked or (key in memo and pathlib.Path(src).exists() and memo[key].get("改") == pathlib.Path(src).stat().st_mtime_ns):
                    r = dict(asked.get(key) or memo[key])
                    r.update(秒=round(t, 1), 旁白=body)
                    if key not in asked or not own:
                        res.append(r)
                    asked[key] = r
                    continue
        if deadline and time.time() > deadline:
            left += 1
            continue
        png = CI.grab(video, t, w=768)
        if not png:
            continue
        r = judge(png, cues[i - 1][2] if i else "", body, cues[i + 1][2] if i + 1 < len(cues) else "")
        r.update(秒=round(t, 1), 旁白=body)
        if own:
            r["插入"] = True
            if r["類型"] == "人物講話" and r["分數"] == 0:
                r["分數"], r["理由"] = 1, "素材原聲，畫面是講話的人"
        if key:
            asked[key] = r
            try:
                memo[key] = {**r, "改": pathlib.Path(src).stat().st_mtime_ns}
            except OSError:
                pass
        res.append(r)
        log(f"{t:7.1f}s {r['分數']} {'簡報 ' if r['簡報'] else ''}{body[:14]}｜{r['畫面']}｜{r['理由']}")
    if out_json:
        pathlib.Path(out_json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res if deadline is None else (res, left)


def verdict(res):
    """回傳 (fail[], warn[], info[])"""
    fail, warn, info = [], [], []
    if not res:
        warn.append("畫面旁白比對：沒有抓到任何字幕格，跳過")
        return fail, warn, info
    soft = [r for r in res if r["分數"] == 0 and r.get("插入")]
    zero = [r for r in res if r["分數"] == 0 and not r.get("插入")]
    runs, cur = [], []
    for r in res:
        if r["分數"] == 0 and not r.get("插入"):
            cur.append(r)
        else:
            if len(cur) >= 2:
                runs.append(cur)
            cur = []
    if len(cur) >= 2:
        runs.append(cur)
    fmt = lambda r: f"{int(r['秒'] // 60)}:{r['秒'] % 60:04.1f}「{r['旁白'][:12]}」畫面是{r['畫面']}"
    if runs:
        fail.append("畫面跟旁白連續對不上：" + "；".join(fmt(x[0]) + f" 起連續 {len(x)} 句" for x in runs[:4]))
    if len(zero) > max(1, len(res) * 0.10):
        fail.append(f"畫面跟旁白對不上的句子有 {len(zero)}/{len(res)} 句（超過一成）：" + "；".join(fmt(x) for x in zero[:5]))
    elif zero and not runs:
        warn.append("這幾句畫面跟旁白可能對不上，請人看一下：" + "；".join(fmt(x) for x in zero[:6]))
    if soft:
        warn.append("插入畫面跟他講的可能不搭，看一下：" + "；".join(fmt(x) for x in soft[:5]))
    ppt = [r for r in res if r["簡報"]]
    if ppt:
        fail.append("畫面直接用了簡報頁／文件截圖：" + "；".join(f"{int(r['秒'] // 60)}:{r['秒'] % 60:04.1f}{r['畫面']}" for r in ppt[:5]))
    bad_parse = sum(1 for r in res if r["分數"] is None)
    if bad_parse > len(res) * 0.3:
        warn.append(f"看圖模型有 {bad_parse} 句回答讀不懂，比對結果不完整")
    me = sum(1 for r in res if r.get("類型") == "原聲本人")
    if me == len(res):
        info.append(f"畫面旁白比對：{me} 句都是講話的人本人（素材原聲），不用比")
    elif not fail:
        n2 = sum(1 for r in res if r["分數"] == 2)
        info.append(f"畫面旁白比對 {len(res)} 句：完全對上 {n2} 句、同主題 {len(res) - n2 - len(zero)} 句、對不上 {len(zero)} 句")
    return fail, warn, info


if __name__ == "__main__":
    v, s = sys.argv[1], sys.argv[2]
    out = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else pathlib.Path(v).with_name(pathlib.Path(v).stem + "_畫面旁白比對.json")
    r = check(v, s, out)
    f, w, i = verdict(r)
    for x in f:
        print("✗", x)
    for x in w:
        print("△", x)
    for x in i:
        print("✓", x)
    sys.exit(1 if f else 0)

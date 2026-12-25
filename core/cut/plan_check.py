
"""點點剪｜輸出前檢查。

gate_hook.py 在 AI 跑 `_ir/work/render.py`（不含 --final）之前自動呼叫；沒過就擋，不用輸出就知道哪裡要改：
  1. 剪接清單：`_ir/work/剪接清單.json` 要有，列出成片用到的每個素材鏡頭（字卡、動畫不用列）：
       [{"src": "素材檔（相對主資料夾或絕對路徑）", "in": 起秒, "out": 迄秒, "刻意": "（可省）刻意的晃、快切等原因",
         "播放秒數": （可省）成片裡實際停幾秒（慢動作時比 out-in 長）,
         "口說": （可省）true＝訪談、口說的 A-roll 鏡頭（同機位本來就長一樣，不比畫面相似、只比時間重疊）}]
  2a. 放慢超過 1.5 倍（沒補幀）、用到素材自己的疊化轉場 → 擋
  2. 鏡頭跨過素材原本的換鏡點（_ir/素材剪點.json），切出來的小段太短 → 擋（成片會一閃而過）
  2b. 起訖離素材換鏡點不到 0.08 秒、用到素材自己的白閃（flashes）→ 擋
  3. 鏡頭太短（比節奏下限短）→ 擋；卡點剪輯、照參考片節奏不擋
  4. 鏡頭用到失焦、太晃的秒數（_ir/qc.json 的 bad）→ 擋，除非寫了「刻意」
  6. 不用看成片就知道的出片規則：字幕字數／標點／用語、字幕對素材原聲、長度、音效、配樂蓋滿、特效 id、
     字卡行距和離邊、片名會不會動、插入畫面剩下的碎段。過了的記在 _ir/輸出前檢查_結果.json，出片關卡不再查一次
  5. 配音重聽（_ir/配音紀錄.json 每個配音檔，用出片關卡同一支逐句覆核）：咬字聽不清楚的句子 → 擋，
     重配或加讀音後會自動重聽；重配還是一樣，在 _ir/配音覆核.json 那個檔的「處理」寫你做了什麼，就放行（出片關卡還會再聽一次）
用法：~/diandian-muse/py plan_check.py "<素材資料夾>"   → 印報告；沒過退出碼 1
"""
import json
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import footage

CUT_MARGIN = 0.08
EDGE = 0.04
SLOW_MAX = 1.5
SLOW_MAX_INTERP = 2.0
MERGE = 0.1
VOICE_BUDGET = 600
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic"}
STILL_MAX = 2.0
SHAKE_SAVE = 20
BAD_SEC = 0.5


def load(p, default=None):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def find_entry(table, src, folder):
    """素材剪點.json／qc.json 的 key 可能是相對路徑或檔名。"""
    if not table:
        return None
    p = pathlib.Path(src)
    f = p if p.is_absolute() else folder / p
    keys = [str(p), p.as_posix(), footage.key(f if f.exists() else footage.find(folder, src) or f, folder) or str(p)]
    try:
        keys.append(str((folder / p).resolve().relative_to(folder)) if not p.is_absolute() else str(p.resolve().relative_to(folder)))
    except Exception:
        pass
    keys.append(p.name)
    for k in keys:
        if k in table:
            return table[k]
    low = {pathlib.Path(k).name.lower(): v for k, v in table.items()}
    return low.get(p.name.lower())


def shots_check(folder, sess):
    import check_shots as S
    fail = []
    plan = load(folder / "_ir" / "work" / "剪接清單.json")
    if isinstance(plan, dict):
        plan = plan.get("shots")
    if not isinstance(plan, list):
        return ["還沒寫 `_ir/work/剪接清單.json`：輸出前先把成片用到的每個素材鏡頭列出來（字卡、動畫不用列），格式 "
                '[{"src": "素材檔", "in": 起秒, "out": 迄秒}]，render.py 照這份剪。程式會先查鏡頭有沒有跨過原片換鏡點、'
                "有沒有太短、有沒有用到失焦太晃的地方，沒問題才輸出。"]
    ch = sess.get("cut_helper") or {}
    rhythm, learned = S.rhythm_of(folder / "_ir" / "session.json")
    beat = "卡點" in str(ch.get("form", "")) or "卡點" in str(ch.get("track", ""))
    lim = S.MIN_SHOT.get(rhythm, 2.0)
    cuts = (load(folder / "_ir" / "素材剪點.json", {}) or {}).get("files", {})
    qc = (load(folder / "_ir" / "qc.json", {}) or {}).get("files", {})
    ch_ = (load(folder / "_ir" / "session.json", {}) or {}).get("cut_helper") or {}
    said = " ".join(str(ch_.get(k) or "") for k in ("must_have", "extra_note", "talk_points", "segments_text"))
    shake_ok = bool(re.search(r"(保留|故意|刻意|喜歡|想要|要有).{0,10}(晃|手持)", said))
    for i, s in enumerate(plan, 1):
        try:
            src, a, b = s["src"], float(s["in"]), float(s["out"])
        except Exception:
            fail.append(f"剪接清單第 {i} 個格式不對（要有 src、in、out）：{str(s)[:80]}")
            continue
        name = pathlib.Path(src).name
        tag = f"第 {i} 個鏡頭 {name} {a:.1f}–{b:.1f} 秒"

        on = float(s.get("播放秒數") or (b - a))
        if (on < S.FLASH and not beat) or (on < lim and not (beat or learned)):
            fail.append(f"{tag}：成片只停 {on:.1f} 秒，節奏「{rhythm}」每個鏡頭至少 {lim} 秒")
            continue
        if pathlib.Path(src).suffix.lower() in IMG_EXT:
            if on > STILL_MAX and not (s.get("動態") or s.get("刻意")) and can_i2v():
                fail.append(f"{tag}：照片在成片停 {on:.1f} 秒只靠推進。"
                            "用圖生影片做成會動的鏡頭，剪接清單改用做好的影片；"
                            "真的只能用照片（例如文件、證書），在這個鏡頭寫 \"刻意\": \"原因\"")
            continue
        ratio0 = on / max(b - a, 1e-6)
        if ratio0 > SLOW_MAX and not s.get("補幀"):
            fail.append(f"{tag}：放慢 {ratio0:.1f} 倍（素材 {b - a:.1f} 秒拉成 {on:.1f} 秒），超過 {SLOW_MAX} 倍畫面會一格一格卡"
                        "。換一段夠長的素材、縮短播放秒數，或用 minterpolate 補幀後在這個鏡頭寫 \"補幀\": true"
                        f"（補幀也不要超過 {SLOW_MAX_INTERP} 倍）")
        elif ratio0 > SLOW_MAX_INTERP:
            fail.append(f"{tag}：放慢 {ratio0:.1f} 倍，補幀也撐不住（最多 {SLOW_MAX_INTERP} 倍），換夠長的素材")
        e = find_entry(cuts, src, folder)
        if e and not s.get("刻意"):
            fd = [(x, y) for x, y in e.get("fades", []) if min(b, y) - max(a, x) > 0.1]
            if fd:
                fail.append(f"{tag}：用到素材自己的疊化轉場（{'、'.join(f'{x:.1f}–{y:.1f}' for x, y in fd[:3])} 秒，兩個畫面疊在一起，"
                            "審片叫「熔接」），起訖避開這幾秒")
        if e and not s.get("刻意"):
            fl = [(x, y) for x, y in e.get("flashes", []) if min(b, y) - max(a, x) > -0.2]
            if fl:
                fail.append(f"{tag}：用到素材自己的白閃（{'、'.join(f'{x:.1f}–{y:.1f}' for x, y in fl[:3])} 秒，上次片被抓三次），"
                            "整顆鏡頭避開那幾秒（前後各留 0.2 秒），不要只縮短一點")
        if e:
            near = [c for c in e.get("cuts", []) if EDGE < min(abs(c - a), abs(c - b)) < CUT_MARGIN]
            if near and not s.get("刻意"):
                fail.append(f"{tag}：起訖離素材原本的換鏡點太近（{'、'.join(f'{c:.2f}' for c in near[:3])} 秒），"
                            f"至少要隔 {CUT_MARGIN} 秒，不然頭尾會閃到上一個／下一個鏡頭的一兩格。剪點表可能漏抓，頭尾逐格看")
            raw = sorted(c for c in e.get("cuts", []) if a + EDGE < c < b - EDGE)
            inside = [c for k, c in enumerate(raw) if k == 0 or c - raw[k - 1] > MERGE]
            edges = [a] + inside + [b]
            pieces = [(edges[k], edges[k + 1]) for k in range(len(edges) - 1)]
            ratio = on / max(b - a, 1e-6)
            loose = beat or learned or s.get("刻意")
            short = [(x, y) for x, y in pieces if (y - x) * ratio < S.FLASH and not beat
                     or ((y - x) * ratio < lim and not loose)]
            if inside and short:
                x, y = short[0]
                fail.append(f"{tag}：跨過素材原本的換鏡點（{'、'.join(f'{c:.2f}' for c in inside)} 秒），"
                            f"切出成片 {(y - x) * ratio:.1f} 秒的小段（素材 {x:.1f}–{y:.1f}），成片會一閃而過。起訖移到換鏡點上或整段換掉"
                            "（刻意的快切寫 \"刻意\": \"原因\"，就只擋不到 1 秒的）")
        q = find_entry(qc, src, folder)
        if q and (not s.get("刻意") or not shake_ok):
            hit = [(x, y, why) for x, y, why in q.get("bad", []) if min(b, y) - max(a, x) >= BAD_SEC
                   and ("失焦" in why or "太晃" in why)]
            secs = {int(x.get("t", -1)): float(x.get("jitter") or 0) for x in q.get("seconds", []) if isinstance(x, dict)}
            if secs:
                worst = max((secs.get(k, 0) for k in range(int(a), int(b) + 1) if min(b, k + 1) - max(a, k) >= BAD_SEC), default=0)
                if worst < SHAKE_SAVE:
                    hit = [(x, y, w.replace("、太晃", "").replace("太晃", "")) for x, y, w in hit if "失焦" in w]
            good = [(x, y) for x, y, *_ in q.get("usable", []) if y - x >= 1]
            if s.get("刻意") and not any("太晃" in w for *_, w in hit):
                hit = []
            elif s.get("刻意") and hit and not (good or s.get("口說")):
                hit = []
            if hit and s.get("刻意"):
                fail.append(f"{tag}：這段太晃（{'、'.join(f'{x:.0f}–{y:.0f}' for x, y, _ in hit[:3])} 秒），用戶沒說要保留晃動，不能自己寫「刻意」放行。"
                            + (f"這支穩的是 {'、'.join(f'{x:.0f}–{y:.0f}' for x, y in good[:4])} 秒，換過去；" if good else "")
                            + "聲音一定要留的，用「蓋畫面」把這幾秒換成別的鏡頭")
            elif hit:
                fail.append(f"{tag}：用到{hit[0][2]}的地方（{'、'.join(f'{x:.0f}–{y:.0f}' for x, y, _ in hit[:3])} 秒），"
                            "從 qc.json 的 best／usable 換一段；真的是刻意的（空拍、跑步、夜景），在這個鏡頭寫 \"刻意\": \"原因\"")
    try:
        fail += dup_check(folder, plan)
    except Exception as e:
        print(f"（重複畫面檢查出錯，跳過：{e}）")
    try:
        fail += gap_check(folder, plan)
    except Exception as e:
        print(f"（連續鏡頭跳格檢查出錯，跳過：{e}）")
    return fail


def gap_check(folder, plan):
    """同一段素材剪成前後兩鏡，中間不能偷掉幾秒。
    前後兩鏡同一個檔、後一鏡的 in 比前一鏡的 out 晚 0.2～3 秒，而且接點兩邊畫面幾乎一樣（中間沒有換鏡）→ 擋。
    口說的不在這裡查，看 ddrender.jump_check；真的要跳接，在後一鏡寫 "跳接": "刻意"。"""
    import check_shots as S
    import numpy as np
    W, H = 32, 18

    def frame(p, t):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", str(p), "-frames:v", "1",
                            "-vf", f"scale={W}:{H},format=gray", "-f", "rawvideo", "-"], capture_output=True)
        v = np.frombuffer(r.stdout, np.uint8).astype(float)
        return v if v.size == W * H else None
    out = []
    for i in range(1, len(plan)):
        a, b = plan[i - 1], plan[i]
        try:
            if a.get("口說") or b.get("口說") or b.get("跳接") or a.get("照片") or b.get("照片"):
                continue
            pa, pb = pathlib.Path(a["src"]), pathlib.Path(b["src"])
            pa, pb = (pa if pa.is_absolute() else folder / pa), (pb if pb.is_absolute() else folder / pb)
            if pa.resolve() != pb.resolve():
                continue
            gap = float(b["in"]) - float(a["out"])
            if not 0.2 < gap <= 3.0:
                continue
            u, v = frame(pa, float(a["out"]) - 0.04), frame(pb, float(b["in"]) + 0.02)
            if u is None or v is None or float(np.abs(u - v).mean()) >= S.DUP:
                continue
            out.append(f"第 {i} 和第 {i + 1} 個鏡頭是同一段連續畫面（{pa.name}），中間跳掉 {gap:.1f} 秒（{float(a['out']):.2f}→{float(b['in']):.2f}），"
                       "畫面會跳一下。改法：後一鏡的 in 改成前一鏡的 out（首尾相接），兩鏡速度設一樣；"
                       "真的要跳接，在後一鏡寫 \"跳接\": \"刻意\"")
        except Exception:
            continue
    return out


def dup_check(folder, plan):
    """同一個畫面不能用兩次：同一支素材時間重疊，或兩個鏡頭畫面幾乎一樣，都擋。"""
    import check_shots as S
    out, items = [], []
    for i, s in enumerate(plan, 1):
        try:
            p = pathlib.Path(s["src"])
            items.append((i, p if p.is_absolute() else folder / p, float(s["in"]), float(s["out"]), bool(s.get("口說"))))
        except Exception:
            pass
    for x in range(len(items)):
        for y in range(x + 1, len(items)):
            i, p, a, b, _ = items[x]
            j, q, c, d, _ = items[y]
            if p.resolve() == q.resolve() and min(b, d) - max(a, c) >= 0.5:
                out.append(f"第 {i} 和第 {j} 個鏡頭用到同一段畫面（{p.name} {max(a, c):.1f}–{min(b, d):.1f} 秒），後面那個換別的鏡頭")
    try:
        import numpy as np
        W, H = 32, 18

        def frame(p, t):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1",
                                "-vf", f"scale={W}:{H},format=gray", "-f", "rawvideo", "-"], capture_output=True)
            v = np.frombuffer(r.stdout, np.uint8).astype(float)
            return v if v.size == W * H and v.std() >= S.FLAT else None

        fs = [[] if talk else [f for f in (frame(p, a + (b - a) * k) for k in (0.3, 0.7)) if f is not None]
              for _, p, a, b, talk in items]
        seen = {tuple(sorted(m.group(1, 2))) for m in (re.search(r"第 (\d+) 和第 (\d+) 個", o) for o in out) if m}
        for x in range(len(items)):
            for y in range(x + 2, len(items)):
                if not fs[x] or not fs[y] or tuple(sorted((str(items[x][0]), str(items[y][0])))) in seen:
                    continue
                dd = min(float(np.abs(u - v).mean()) for u in fs[x] for v in fs[y])
                if dd < S.DUP:
                    out.append(f"第 {items[x][0]} 和第 {items[y][0]} 個鏡頭畫面幾乎一樣（{items[x][1].name} {items[x][2]:.0f} 秒、"
                               f"{items[y][1].name} {items[y][2]:.0f} 秒），同一個畫面不能用兩次，後面那個換掉"
                               "（訪談、口說同一個機位的鏡頭，在剪接清單標 \"口說\": true）")
    except ImportError:
        pass
    return out


HEAVY = re.compile(r"[\w\-]*(?:Heavy|Black|ExtraBold|UltraBold|W9|W1[0-4])[\w\-]*\.(?:otf|ttf|ttc)", re.I)


def font_check(folder, ch):
    """字卡字太粗太黑。用戶自己指定的字型不管。"""
    f = ch.get("title_card_font")
    if ch.get("card_learned") or ch.get("title_learned"):
        return []
    if isinstance(f, dict) or (isinstance(f, str) and f not in ("", "AI 看著辦", "看著辦")):
        return []
    hit = set()
    work = folder / "_ir" / "work"
    for py in [x for ext in ("*.py", "*.html", "*.json", "*.css", "*.ass", "*.sh") for x in work.glob(ext)]:
        try:
            hit |= set(HEAVY.findall(py.read_text(encoding="utf-8", errors="ignore")))
        except Exception:
            pass
    if hit:
        return [f"字卡用了太粗的字（{'、'.join(sorted(hit))}），整片會粗大粗黑：大數字、標題最粗用 Bold，其他字用 Medium 或 Regular"
                "（例：SourceHanSansTC-Bold／-Medium／-Regular）"]
    return []


REMOVED_FX = "審片刪掉的動畫.json"


def fx_ids(ir):
    """特效紀錄裡的 id 清單（讀不懂回空清單）。"""
    try:
        d = json.loads((ir / "特效紀錄.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(d, dict):
        d = d.get("ids", d.get("用到"))
    return [x.get("id") if isinstance(x, dict) else x for x in d] if isinstance(d, list) else []


def note_removed_fx(ir, before):
    """審片修改前後比對特效紀錄，少掉的 id 記進 審片刪掉的動畫.json（用戶自己刪的，關卡不再要求補）。"""
    from collections import Counter
    gone = list((Counter(before) - Counter(fx_ids(ir))).elements())
    if not gone:
        return []
    p = ir / REMOVED_FX
    try:
        old = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        old = []
    p.write_text(json.dumps(old + gone, ensure_ascii=False), encoding="utf-8")
    return gone


def _plain(s):
    return re.sub(r"[\s〔〕「」『』，。！？、；：,.!?;:…—\-~～\"'（）()]", "", s or "")


def voice_sub_mismatch(folder):
    """字幕跟配音對不上的句子。
    只查用配音的片（_ir/配音紀錄.json 有正式配音）；字幕每一行都要出現在配音的稿裡。"""
    ir = pathlib.Path(folder) / "_ir"
    try:
        recs = json.loads((ir / "配音紀錄.json").read_text(encoding="utf-8"))
        res = json.loads((ir / "成片.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    recs = [r for r in (recs if isinstance(recs, list) else [recs]) if isinstance(r, dict) and not r.get("sample") and r.get("text")]
    srt = res.get("srt") if isinstance(res, dict) else None
    if not recs or not srt or not pathlib.Path(srt).is_file():
        return []
    said = "".join(_plain(r["text"]) for r in recs)
    bad = []
    for blk in re.split(r"\n\s*\n", pathlib.Path(srt).read_text(encoding="utf-8-sig")):
        lines = [l for l in blk.strip().splitlines() if l.strip() and "-->" not in l and not l.strip().isdigit()]
        t = _plain("".join(re.sub(r"<[^>]+>|\{[^}]*\}", "", l) for l in lines))
        if t and t not in said:
            bad.append("".join(lines).strip())
    return bad


def anim_check(ir, ch, seconds):
    """選了動畫特效（看著辦或某個風格），就要真的做到一定數量。
    _ir/特效紀錄.json 每用一次寫一筆 {"id": …, "at": 成片秒數}；字卡（card_ids）、片名標題不算動畫。"""
    mf = ch.get("motion_fx")
    if not mf or mf == "不要":
        return []
    need = max(2, int(round((seconds or 60) / 60)))
    try:
        d = json.loads((ir / "特效紀錄.json").read_text(encoding="utf-8"))
    except Exception:
        d = None
    if isinstance(d, dict):
        d = d.get("ids", d.get("用到"))
    if not isinstance(d, list):
        return [f"還沒寫 `_ir/特效紀錄.json`：用戶選了動畫特效「{mf}」，輸出前先把要做的動畫列出來，每用一次一筆 "
                '{"id": "F19", "at": 成片第幾秒}' + f"，這支片至少 {need} 個動畫（字卡、片名標題不算）"]
    cards = set(ch.get("card_ids") or []) | set(ch.get("title_ids") or [])
    fx = set(ch.get("fx_ids") or [])
    if not fx:
        return []
    anim = [x for x in d if (x.get("id") if isinstance(x, dict) else x) in fx - cards]

    try:
        gone = json.loads((ir / REMOVED_FX).read_text(encoding="utf-8"))
    except Exception:
        gone = []
    need = max(0, need - len([x for x in gone if x in fx - cards]))

    beat = "卡點" in str(ch.get("form", "")) or "卡點" in str(ch.get("track", ""))
    low = 2.0 if (seconds or 60) <= 20 else 3.0
    short, nolen = [], []
    for x in anim:
        if not isinstance(x, dict) or beat or x.get("刻意") or x.get("轉場"):
            continue
        if x.get("長") is None:
            nolen.append(str(x.get("id")))
        elif float(x["長"]) < low:
            short.append(f"{x.get('id')}（第 {float(x.get('at') or 0):.1f} 秒，只停 {float(x['長']):.1f} 秒）")
    if short:
        return [f"動畫一閃就過，觀眾來不及看：{'、'.join(short)}。每個動畫在畫面上至少要停 {low:.0f} 秒"
                "（20 秒以內的短片 2 秒、其他 3 秒）；拉長動畫或延後收掉。真的是刻意的快閃，在特效紀錄那筆加 \"刻意\": \"原因\""]
    if nolen:
        return [f"特效紀錄的動畫沒寫停幾秒：{'、'.join(nolen)}。每筆加 \"長\": 畫面上停的秒數"
                "（用內建 ddrender 會自動寫；自己合成的要自己填），程式要查動畫有沒有一閃就過"]
    if len(anim) < need:
        return [f"用戶選了動畫特效「{mf}」，特效紀錄只有 {len(anim)} 個動畫（字卡、片名標題不算），這支片至少要 {need} 個："
                "開場、換段、講數據、講流程的地方，從 session 的 fx_ids 挑做成動畫（數字跳動、地圖、流程圖動起來、推鏡、粒子…），"
                '每用一次在特效紀錄寫一筆 {"id": …, "at": 秒}']
    return []


def split_sents(text):
    return [s.strip() for s in re.split(r"(?<=[。！？!?；;\n])", text or "") if s.strip()]


def voice_check(folder):
    import gate
    fail = []
    recs = [r for r in (load(folder / "_ir" / "配音紀錄.json", []) or []) if not r.get("sample") and r.get("text")]
    if not recs:
        return fail
    tool = gate.fx_tool("逐句覆核.py")
    try:
        import faster_whisper
    except ImportError:
        tool = None
    if not tool:
        return fail
    store_p = folder / "_ir" / "配音覆核.json"
    store = load(store_p, {}) or {}
    rd = {}
    for p in (HERE / "讀音表.json", folder / "_ir" / "讀音.json"):
        rd.update(load(p, {}) or {})
    import time
    work = folder / "_ir" / "work"
    blob = ""
    for x in [x for ext in ("*.py", "*.json", "*.sh", "*.txt") for x in work.glob(ext)]:
        try:
            blob += x.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            pass
    used = [r for r in recs if pathlib.Path(r["out"]).name in blob]
    if used:
        recs = used
    t0, left = time.time(), 0
    for r in recs:
        wav = pathlib.Path(r["out"])
        if not wav.is_file():
            continue
        st = wav.stat()
        sig = f"{st.st_size}|{int(st.st_mtime)}"
        old = store.get(str(wav))
        if (not old or old.get("sig") != sig) and time.time() - t0 > VOICE_BUDGET:
            left += 1
            continue
        if not old or old.get("sig") != sig:
            sents = split_sents(r["text"])
            dur = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                capture_output=True, text=True).stdout.strip()
            dur = float(dur or 0)
            total = sum(len(s) for s in sents) or 1
            outd = folder / "_ir" / "配音覆核" / wav.stem
            outd.mkdir(parents=True, exist_ok=True)
            cues, t = [], 0.0
            for s in sents:
                d = dur * len(s) / total
                cues.append({"start": round(t, 2), "end": round(t + d, 2), "text": s})
                t += d
            cj = outd / "句子.json"
            cj.write_text(json.dumps(cues, ensure_ascii=False), encoding="utf-8")
            print(f"重聽配音 {wav.name}（{dur:.0f} 秒）…", flush=True)
            code, txt = gate.run_fx(tool, [str(wav), str(cj), "--out", str(outd)],
                                    timeout=max(60, int(VOICE_BUDGET + 240 - (time.time() - t0))))
            issues = []
            if code == 1:
                keep, _ = gate.fx_filter(outd, rd)
                for n, sec, cap, why in (keep or []):
                    parts = [x for x in why.split("；") if not x.startswith("不同步")]
                    if any(x.startswith(gate.BLOCK_KINDS) for x in parts):
                        issues.append(f"「{cap}」{'；'.join(parts)[:90]}")
            old = {"sig": sig, "issues": issues, "report": str(outd / "逐句覆核.md"), "ran": code is not None and code in (0, 1)}
            store[str(wav)] = old
            store_p.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
        if old.get("issues") and not old.get("處理"):
            fail.append(f"配音 {wav.name} 重聽有 {len(old['issues'])} 句聽不清楚（出片關卡一定會擋）：" + "；".join(old["issues"][:3])
                        + "。先在 _ir/讀音.json 加讀音（字→同音好念的字）或改用好念的說法（不能改腳本意思），用 voice.py 重配這幾句；"
                        f"重配後會自動再聽（用同一個 --out 覆蓋原檔最省事）。試過還是一樣，就在 {store_p.name} 這個檔的「處理」寫你做了什麼，放行")
    if left:
        fail.append(f"配音還有 {left} 支沒重聽完（一次最多聽 {VOICE_BUDGET // 60} 分鐘）：再跑一次輸出指令就會接著聽，聽過的不會重聽")
    return fail


def check(folder):
    folder = pathlib.Path(folder).resolve()
    sess = load(folder / "_ir" / "session.json", {}) or {}
    fail, done, ask = [], [], []
    try:
        import ddrender
        ddrender.sync_records(folder)
    except Exception as e:
        print(f"（從成片清單寫紀錄出錯，跳過：{e}）")
    try:
        bad = shots_check(folder, sess)
        fail += bad
        done += [] if bad else ["鏡頭"]
    except Exception as e:
        print(f"（剪接清單檢查出錯，跳過：{e}）")
    try:
        ch = sess.get("cut_helper") or {}
        import gate
        sec = gate.length_seconds(ch.get("length"))
        bad = anim_check(folder / "_ir", ch, sec)
        fail += bad
        done += [] if bad else ["動畫數量"]
    except Exception as e:
        print(f"（動畫數量檢查出錯，跳過：{e}）")
    try:
        fail += font_check(folder, sess.get("cut_helper") or {})
    except Exception as e:
        print(f"（字重檢查出錯，跳過：{e}）")
    try:
        fail += voice_check(folder)
    except Exception as e:
        print(f"（配音重聽出錯，跳過：{e}）")
    try:
        ch = sess.get("cut_helper") or {}
        ta = ch.get("title_anim", "沒有這欄")
        if isinstance(ta, dict) or (ta == "沒有這欄" and ch.get("title") and "口播" not in str(ch.get("form", ""))):
            recs = load(folder / "_ir" / "特效紀錄.json", []) or []
            if not any(isinstance(r, dict) and r.get("片名") for r in recs):
                fail.append(f"還沒做片頭片名標題：片名「{ch.get('title')}」要做成會動的標題動畫（從 title_ids 挑範本，跟資訊字卡看得出不一樣），"
                            "在 _ir/特效紀錄.json 加一筆 {\"id\": \"<範本 id>\", \"at\": <成片秒數>, \"片名\": true}" + "。用戶親口說不要片名標題，就把 _ir/session.json 的 title_anim 改成 null，這項就不查")
    except Exception as e:
        print(f"（片名標題檢查出錯，跳過：{e}）")
    try:
        fail += review_check(folder)
    except Exception as e:
        print(f"（審片意見對照出錯，跳過：{e}）")
    try:
        fail += bed_check(folder)
    except Exception as e:
        print(f"（配樂底檢查出錯，跳過：{e}）")
    try:
        import precheck
        f2, ask, d2 = precheck.run(folder, sess.get("cut_helper") or {})
        if f2 and any((folder / "_審片意見").glob("*/審片意見_*.md")):
            print("△ 照用戶意見改的就不用管，不是的話順手修：\n" + "\n".join(f2))
            f2 = [x for x in f2 if "會像跳接" in x or x.startswith(("畫面重複：", "音樂打架："))]
        fail += [x for x in f2 if x not in fail]
        precheck.save(folder, ask, done + d2, released=not fail)
        for x in ask:
            print("◎ 請用戶審片時看一下：" + x)
    except Exception as e:
        print(f"（出片規則先查出錯，跳過，出片關卡還會查：{e}）")
    return fail


def can_i2v():
    """這台電腦能不能做圖生影片：這台做不了，照片用推進。"""
    import shutil
    return False


def review_check(folder):
    """：同一條意見講三次還沒改（熔接、原片字卡）。最新一份審片意見的每一條，都要在 _ir/修改對照.json 寫怎麼改，才准重新輸出。"""
    mds = sorted((folder / "_審片意見").glob("*/審片意見_*.md"), key=lambda x: x.stat().st_mtime)
    if not mds:
        return []
    md = mds[-1]
    text = md.read_text(encoding="utf-8", errors="ignore")
    items = re.findall(r"^(\d+)\. \[(\d+:\d+(?:\.\d+)?)\]", text, re.M)
    if not items:
        return []
    marks = re.findall(r"畫記圖：(畫記_[^（\s]+\.jpg)", text)
    rec = load(folder / "_ir" / "修改對照.json", {}) or {}
    mine = rec.get(md.parent.name + "/" + md.name) or {}
    miss = [f"{n}（{t}）" for n, t in items if len(str(mine.get(n, "")).strip()) < 6]
    out = []
    if miss:
        out.append(f"用戶這次審片意見 {len(items)} 條（{md.parent.name}\\{md.name}），還有 {len(miss)} 條沒寫怎麼改：{'、'.join(miss[:12])}。"
                   f"每一條在 _ir/修改對照.json 寫一句「改了什麼、改在哪」，格式 {{\"{md.parent.name}/{md.name}\": {{\"1\": \"…\", \"2\": \"…\"}}}}；"
                   "有畫記圖的要先打開畫記圖看紅圈。之前講過的同類問題（例如熔接、原片字卡）整支片都要一起找、一起改，不是只改標的那一秒。"
                   "真的做不到的那條也要寫原因，交片時跟用戶講。")
    seen = load(folder / "_ir" / "審查" / "已看.json", None)
    if isinstance(seen, list) and marks:
        unseen = [m for m in marks if not any(str(x).endswith(m) and md.parent.name in str(x) for x in seen)]
        if unseen:
            out.append(f"畫記圖還有 {len(unseen)} 張沒打開看：{'、'.join(unseen[:8])}（在 {md.parent}）。紅圈就是用戶要改的位置，先用 Read 打開看再改。")
    return out


def bed_check(folder):
    """有旁白又有配樂的片，配樂底要用 music_bed.py 做。"""
    ir = folder / "_ir"
    songs = load(ir / "配樂紀錄.json", None)
    ch = (load(ir / "session.json", {}) or {}).get("cut_helper") or {}
    if "不要" in str(ch.get("music_source") or ""):
        return []
    songs = [s for s in songs if "音效" not in str(s)] if isinstance(songs, list) else songs
    if not songs or not (ir / "配音紀錄.json").exists():
        return []
    bed = load(ir / "配樂底.json", None)
    cmd = f'~/diandian-muse/py "{HERE / "music_bed.py"}" "{folder}" --song <歌> --length <片長秒數> --out _ir/work/配樂底.wav'
    if not bed:
        return []
    if not bed.get("ok"):
        return [f"配樂底還有太小聲的地方（{'、'.join(f'{t:.0f} 秒' for t, _ in bed.get('low', [])[:4])}），換一首或用 --loop-from 跳過再做一次：{cmd}"]
    return []


MAX_GATE = 2


def repeat_count(folder, fail):
    """輸出前檢查：每一項擋過幾次（同一項＝去掉數字後前 30 個字一樣）。回傳已經擋過 MAX_GATE 次以上的項目。"""
    f = folder / "_ir" / "輸出前檢查_次數.json"
    try:
        cnt = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        cnt = {}
    keys = {re.sub(r"[\d.]+", "#", x)[:30]: x for x in fail}
    cnt = {k: cnt.get(k, 0) + 1 for k in keys}
    try:
        f.write_text(json.dumps(cnt, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return [keys[k][:60] for k, n in cnt.items() if n >= MAX_GATE]


def report(fail):
    if not fail:
        return "輸出前檢查：鏡頭、配音都 OK"
    return "輸出前檢查沒過（不用輸出就知道會被出片關卡擋）：\n" + "\n".join(f"✗ {x}" for x in fail[:12]) + (
        f"\n…共 {len(fail)} 項" if len(fail) > 12 else "")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    f = check(sys.argv[1])
    print(report(f))
    sys.exit(1 if f else 0)

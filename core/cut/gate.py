"""點點剪｜出片關卡：開點點審（審片）之前自動檢查，沒過就擋，修好才放行。

檢查（✗＝擋、△＝提醒）：
  1. 聲音和畫面總長度差 > 0.1 秒                         ✗
  2. 嘴型對不上（check_lipsync.py）                       ✗（只有一段像錯位＝△）
  3. 切太快、一閃而過（check_shots.py 的規則）            點點剪的片 ✗；卡點、參考片勾節奏、沒有 session 的片 △
  4. 響度：整支約 −14 LUFS（−16～−12）                    點點剪的片 ✗；其他 △
  5. 字幕字級跟 session 的 subtitles.px 差 5% 以上        ⚠ 只提醒（看成品旁的 <片名>_字幕樣式.json）
  6. 字幕每行字數超過 max_chars、選了不加標點卻有標點      ✗（沒有 session 只 △）
  7. 字幕有中國用語（check_terms.py：約上千條，分擋／提醒） ✗／△
  8. 成品旁有字幕檔卻沒附 --srt                           ✗
  9. 點點剪的片沒先跑畫質篩選（_ir/qc.json）              ✗
 10. 配音一致（AI 配音）                                     ✗
 11. 公司直式片結尾要接 3.5 秒 Logo 片尾（客戶片、用戶的片不查）  ✗
 12. 公司直式片品管安全區：字幕寬度 x 140～940、字幕底緣 y 1500 內  ✗（用戶的片 △）
 13. 逐句覆核（內建 逐句覆核.py：重聽成片對字幕，缺字／多字／重講／不同步）  ✗（程式沒有、沒裝 faster-whisper、跑不了、沒字幕＝△跳過）
 14. 剪點重聽（內建 剪點重聽.py：每一刀頭尾字有沒有被吃）  只 △（要 _ir/edl.json 和 _ir/原始音軌.*，沒有就不跑）
 15. 特效 id：_ir/特效紀錄.json 用到的 id 不在 session 的允許清單（card_ids、fx_ids、轉場的特效 id、效果字典挑的 dict_picks）；dict_picks 每一個都要用到  ✗
 16. 用戶、客戶的片用了公司限定（company_only＝可給外部 false）的特效 id  ✗（公司自己的片可以）
 16b. 正方形、橫式的片用了特效目錄寫「直式專用」的範本  △
 17. session 有 tone_filter（不是原色）但 _ir/色調紀錄.json 沒有 apply_look.py 留下的成功紀錄、或濾鏡對不上  ✗
 18. 成片長度：session 的 length（15／30／60 秒、自己輸入的「X 分 Y 秒」）換算秒數，超出 ±20% 擋；「AI 決定」「照素材」「整支…」跳過  ✗（公司直式片扣掉 3.5 秒片尾再比）
 19. 成片比例：session 的 ratio（直式 9:16／橫式 16:9／正方形 1:1）跟成片實際寬高比差 3% 以上  ✗
 20. 字幕斷行：session 有 subtitles.wrap 時，「一次一行」每句字幕只能 1 行、「最多兩行」最多 2 行（每行字數照第 6 項 max_chars）；「跳字」、沒有字幕＝跳過  ✗
 21. 畫面跟旁白對不對得上（check_match.py，本機看圖模型）  ✗
 22. 畫面閃白  ✗（刻意的寫 拍板.json「白閃」）
 23. 畫面邊緣一條素色（裁切沒填滿、殘留原片標籤）  △
 24. 空拍嫌疑（字卡先走、只剩模糊背景）  △
 25. 每秒一格總表：存到 _ir/審查/總表_<片名>_N.jpg，交審前整支掃一遍  ✓
 26. 讀畫面上的字（layout_check／ocr，要 RapidOCR）：行距太擠 ✗、字貼畫面邊 △
 27. 原片燒進去的字沒蓋掉：畫面上的大字不是字幕、片名、我們做的字卡 → ✗；小字 △（招牌、衣服上的字可能是真的）
 29. 有引用（網路素材紀錄、參考網址、網路素材鏡頭）：片尾 8 秒要有出處卡（讀到「來源／出處」）✗；出處卡有網址 ✗；網路素材紀錄沒寫片名、出處卡沒片名 ✗；來源名稱漏列 △
（上次：關卡看錯 5 項，AI 又改又重輸出又重查，多花 30 分鐘）：
  - 有把握是錯的才擋（✗），沒把握的列「◎ 請用戶看」，審片時順便看，不叫 AI 改。
  - 不用看成片就知道的，輸出前就查（precheck.py、plan_check.py）；查過、之後沒改的，這裡不再查。
  - 用時間軸（timeline.py）分清楚字是我們疊的還是拍到的、講話的是不是畫面上這個人、素材是自己拍的還是剪過的。
  - 重的項目同時跑，有時間上限（3 分鐘內的片 2 分鐘）；時間到，剩下的列「沒查完」提醒，不擋。每項花幾秒寫在報告最後一行。
  - 看圖的結果記在 _ir/關卡記錄.json，修完再查只問改過的地方。
結果暫存在系統暫存資料夾，同一支片、同一份字幕沒改過就不重跑。
公司片＝成片在品牌資料夾底下、不在「2 客戶專案部」底下、也不是點點剪用戶的片；可用 --公司片／--客戶片 強制指定。

用法：
  ~/diandian-muse/py gate.py "<成片>" [--srt "<字幕>"] [--session "<_ir/session.json>"] [--無字幕參數] [--公司片|--客戶片]
  通過結束代碼 0；沒過印出要修的地方，結束代碼 1。
"""
import concurrent.futures
import contextlib
import hashlib
import json
import os
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
PRIVATE_MUSIC_DIR = "_只限私人用"
sys.path.insert(0, str(HERE))
VERSION = "2026-12-25a"
BRAND_ROOT = "\0"
OUTRO = HERE / "沒有片尾.mp4"
OUTRO_SEC = 3.5
SAFE_X = (140, 940)
SAFE_Y = 1500
CACHE = pathlib.Path(tempfile.gettempdir()) / "diandian_gate"
DECIDE_FILE = "拍板.json"
DECIDE_MAX = 5
DECIDE_MIN_REASON = 8
LIMIT = 120
MEMO = "關卡記錄.json"


def load_decide(session):
    """_ir/拍板.json：{"逐句覆核": {"12": "原因"}, "畫面旁白": {"95.5": "原因"}}；原因太短的不算。"""
    if not session:
        return {}
    try:
        d = json.loads((pathlib.Path(session).parent / DECIDE_FILE).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {k: {str(n): str(w).strip() for n, w in (v or {}).items() if len(str(w).strip()) >= DECIDE_MIN_REASON}
            for k, v in d.items() if isinstance(v, dict)}


FX_CHECK_DIR = HERE
import check_terms
import look_map
import precheck
import timeline as T
FX_CATALOG_FILES = [pathlib.Path.home() / ".cut-helper" / "素材" / "特效" / "特效目錄.json",
                    pathlib.Path.home() / ".cut-helper" / "我的效果" / "特效目錄.json"]
SUB_FRAME_W = {"直式 9:16": 1080, "正方形 1:1": 1080, "橫式 16:9": 1920}
PUNC = re.compile(r"[，。：；、,.;:](?!\d)")


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe(f):
    r = run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height:format=duration",
             "-of", "json", str(f)])
    try:
        return json.loads(r.stdout)
    except Exception:
        return {}


def find_session(video):
    """這支片是哪個專案的：從影片那層往上找，越近的越優先；找不到回 None，不拿別案的來用。
    往上最多三層看那一層自己的 _ir；旁邊資料夾的 _ir 只看影片同層和上一層，上一層要剛好只有一個才算。磁碟根目錄不找。"""
    d = video.resolve().parent
    for i in range(4):
        if d.parent == d:
            break
        own = d / "_ir" / "session.json"
        if own.is_file():
            return own
        if i < 2:
            near = [c for c in d.glob("*/_ir/session.json") if c.is_file()]
            if near and (i == 0 or len(near) == 1):
                return max(near, key=lambda c: c.stat().st_mtime)
        d = d.parent
    return None


def side_srt(video):
    """成品旁的字幕檔：同名 .srt，或片名的前段（例：xxx_字卡版.mp4 → xxx.srt）。"""
    hits = []
    for s in video.parent.glob("*.srt"):
        if s.stem == video.stem or video.stem.startswith(s.stem + "_"):
            hits.append(s)
    return hits


def srt_lines(p):
    out = []
    try:
        text = pathlib.Path(p).read_text(encoding="utf-8-sig", errors="ignore")
    except Exception:
        return out
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        ls = [x.strip() for x in block.split("\n") if x.strip()]
        ts = next((x for x in ls if "-->" in x), None)
        if not ts:
            continue
        for x in ls[ls.index(ts) + 1:]:
            out.append((ts.split("-->")[0].strip()[:8], re.sub(r"<[^>]+>|\{[^}]+\}", "", x)))
    return out


def srt_cues(p):
    """每一句字幕（cue）的行清單：[(開始時間, [每一行文字])]"""
    out = []
    try:
        text = pathlib.Path(p).read_text(encoding="utf-8-sig", errors="ignore")
    except Exception:
        return out
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        ls = [x.strip() for x in block.split("\n") if x.strip()]
        ts = next((x for x in ls if "-->" in x), None)
        if not ts:
            continue
        body = [re.sub(r"<[^>]+>|\{[^}]+\}", "", x) for x in ls[ls.index(ts) + 1:]]
        out.append((ts.split("-->")[0].strip()[:8], body))
    return out


def length_seconds(v):
    """session 的 length 字串換算成秒；AI 決定、照素材、整支…這類沒有數字的回 None（跳過）"""
    if not isinstance(v, str) or v.startswith("整支"):
        return None
    m = re.search(r"(\d+)\s*分", v)
    x = re.search(r"(\d+)\s*秒", v)
    if not (m or x):
        return None
    return (int(m.group(1)) * 60 if m else 0) + (int(x.group(1)) if x else 0) or None


def loudness(f):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"])
    m = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", r.stderr)
    return float(m[-1]) if m else None


def is_company_path(video):
    p = str(pathlib.Path(video).resolve()).replace("\\", "/").lower()
    return p.startswith(BRAND_ROOT) and "/2 客戶專案部" not in p


def small_frame(f, t):
    """取 t 秒那格，縮成 32x56 灰階的位元組；t 太靠近片尾抓不到就往前退一點；失敗回 None。"""
    for back in (0, 0.1, 0.2, 0.4):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t - back, 0):.3f}", "-i", str(f), "-frames:v", "1",
                            "-vf", "scale=32:56,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        if len(r.stdout) == 32 * 56:
            return r.stdout
    return None


def outro_diff(video, dur):
    """成片最後 3.5 秒對 Logo 片尾檔：抽 5 格，各錯開 -1、-0.5、0、+0.5、+1 秒比。
    回傳 {偏移秒: 平均差（0～255）}；沒錯開（偏移 0）最像、而且差距夠小，才算片尾接在剛好的位置。"""
    import numpy as np
    pts = (0.5, 0.9, 1.3, 1.7, 3.0)
    ref = [small_frame(OUTRO, t) for t in pts]
    if any(r is None for r in ref):
        return None
    res = {}
    for sh in (-1.0, -0.5, 0.0, 0.5, 1.0):
        ds = []
        for t, a in zip(pts, ref):
            b = small_frame(video, min(max(dur - OUTRO_SEC + t + sh, 0), dur - 0.1))
            if b is None:
                return None
            ds.append(float(np.abs(np.frombuffer(a, np.uint8).astype(int) - np.frombuffer(b, np.uint8).astype(int)).mean()))
        res[sh] = sum(ds) / len(ds)
    return res


def fx_tool(name):
    """逐句覆核.py／剪點重聽.py：先找 core/cut 底下同名檔，沒有用 內建的，都沒有回 None。"""
    for d in (HERE, FX_CHECK_DIR):
        if (d / name).is_file():
            return d / name
    return None


def run_fx(tool, args, timeout=1800):
    """跑 內建的檢查程式，回傳 (退出碼, 輸出文字)；跑不起來退出碼 None。"""
    exe = [sys.executable] if sys.executable else ["py", "-3"]
    try:
        r = subprocess.run(exe + ["-X", "utf8", str(tool)] + args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, cwd=str(tool.parent))
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return None, str(e)


def fx_lines(out, kw=("要改", "要聽", "待聽")):
    return [x.strip() for x in out.splitlines() if x.strip().startswith(kw)]


def find_glossary(video, session):
    dirs = [video.parent] + ([session.parent.parent] if session else [])
    for d in dirs + [x.parent for x in dirs]:
        for n in ("客戶詞表.txt", "詞表.txt"):
            if (d / n).is_file():
                return d / n
    return None


BLOCK_KINDS = ("缺字", "字幕多字", "替換", "不同步", "重複", "字幕外")


def fx_filter(outd, readings=None):
    """逐句覆核的誤判過濾：
    1. 「重複」：兩處字幕本來就寫一樣的話（腳本故意重複）→ 不算重講。
    2. 「替換」：字幕那段含讀音表的字詞（配音故意念同音字）→ 改成待聽。
    回傳 (還要改的 [(句, 秒, 字幕, 說明)], 濾掉的說明清單)。"""
    import csv
    from difflib import SequenceMatcher
    try:
        rows = list(csv.DictReader((pathlib.Path(outd) / "逐句覆核.csv").open(encoding="utf-8-sig")))
    except Exception:
        return None, []
    norm = lambda t: re.sub(r"[^\w]", "", t or "").replace("_", "")
    cues = [(float(r["起秒"] or 0), float(r["迄秒"] or 0), r["字幕"]) for r in rows if r.get("字幕")]

    def near(t):
        return norm("".join(c for a, b, c in cues if b >= t - 1.5 and a <= t + 3))

    keep, dropped = [], []
    for r in rows:
        if r.get("判定") != "要改":
            continue
        parts = [x for x in (r.get("說明") or "").split("；") if x.strip()]
        left = []
        for x in parts:
            m = re.match(r"重複：「(.+?)」在 ([\d.]+) 秒和 ([\d.]+) 秒", x)
            if m:
                A, B = near(float(m.group(2))), near(float(m.group(3)))
                lcs = SequenceMatcher(None, A, B).find_longest_match(0, len(A), 0, len(B)).size if A and B else 0
                if lcs >= 5:
                    dropped.append(f"第 {r['句']} 句「{m.group(1)}」腳本本來就講兩次")
                    continue
            if x.startswith("替換") and readings and any(k in (r.get("字幕") or "") for k in readings):
                dropped.append(f"第 {r['句']} 句配音念同音字（讀音表），聽過就好")
                continue
            left.append(x)
        if any(x.startswith(BLOCK_KINDS) for x in left):
            keep.append((r["句"], r.get("起秒"), r.get("字幕"), "；".join(left)))
    return keep, sorted(set(dropped))


def text_w(s):
    """字串寬度（以字級為 1）：中日韓全形 1，其他約 0.55。"""
    return sum(1.0 if ord(c) > 0x2E80 else 0.55 for c in s)


def key(video, srt, session):
    h = hashlib.sha1(VERSION.encode())
    for p in (video, srt, session, __file__, OUTRO, HERE / "check_lipsync.py", HERE / "check_shots.py", HERE / "banned_words.json", HERE / "terms_tw.json", HERE / "check_terms.py", HERE / "check_match.py", HERE / "check_lines.py", HERE / "precheck.py", HERE / "timeline.py", HERE / "ocr.py", HERE / "layout_check.py", session and pathlib.Path(session).parent / T.DIR / f"{pathlib.Path(video).stem}.json", fx_tool("逐句覆核.py"), fx_tool("剪點重聽.py"), session and pathlib.Path(session).parent / "配樂紀錄.json", session and pathlib.Path(session).parent / "特效紀錄.json", session and pathlib.Path(session).parent / "色調紀錄.json", session and pathlib.Path(session).parent / DECIDE_FILE, look_map.MAP_PATH):
        if p and pathlib.Path(p).exists():
            st = pathlib.Path(p).stat()
            h.update(f"{pathlib.Path(p).resolve()}|{st.st_size}|{st.st_mtime_ns}".encode())
    return h.hexdigest()


def fx_record_ids(rec):
    """_ir/特效紀錄.json：id 清單，或 [{"id":…}]，或 {"ids":[…]}；讀不懂回 None。"""
    try:
        d = json.loads(rec.read_text(encoding="utf-8"))
    except Exception:
        return None
    if isinstance(d, dict):
        d = d.get("ids", d.get("用到"))
    if not isinstance(d, list):
        return None
    out = []
    for x in d:
        i = x.get("id") if isinstance(x, dict) else x
        if not isinstance(i, str):
            return None
        out.append(i.strip())
    return out


def fx_catalogs():
    """id → 可給外部（True／False），兩份特效目錄都讀（沒有的就空）。"""
    out = {}
    for f in FX_CATALOG_FILES:
        try:
            for it in json.loads(f.read_text(encoding="utf-8")).get("items", []):
                out[it["id"]] = bool(it.get("可給外部"))
        except Exception:
            pass
    return out


def fx_layout():
    """id → 特效目錄的「直橫」說明。"""
    out = {}
    for f in FX_CATALOG_FILES:
        try:
            for it in json.loads(f.read_text(encoding="utf-8")).get("items", []):
                out[it["id"]] = str(it.get("直橫") or "")
        except Exception:
            pass
    return out


def is_cached(video, srt=None, session=None, company=None):
    """這支片的關卡結果有沒有快取。"""
    video = pathlib.Path(video)
    if not video.exists():
        return True
    session = pathlib.Path(session) if session else find_session(video)
    sess = {}
    if session:
        try:
            sess = json.loads(session.read_text(encoding="utf-8")).get("cut_helper", {}) or {}
        except Exception:
            sess = {}
    if not srt:
        ss = side_srt(video)
        srt = ss[0] if ss else None
    if company is None:
        company = (not bool(sess)) and is_company_path(video)
    return (CACHE / (key(video, srt, session) + ("C" if company else "N") + ".json")).exists()


def _lock(video):
    return CACHE / ("running_" + hashlib.md5(str(pathlib.Path(video).resolve()).encode("utf-8")).hexdigest() + ".lock")


def _alive(pid):
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def bg_running(video):
    """背景關卡還在跑嗎（鎖檔記 pid；程式已經結束或當掉就清掉鎖，不會卡 25 分鐘）。"""
    lk = _lock(video)
    try:
        if _alive(int(lk.read_text(encoding="utf-8").split()[0])):
            return True
    except Exception:
        pass
    lk.unlink(missing_ok=True)
    return False


def start_bg(video, srt=None):
    """在背景跑關卡：python.exe＋CREATE_NO_WINDOW，ffmpeg 沿用隱形視窗、不跳黑框；試著脫離 hook 的工作群組。"""
    if bg_running(video):
        return False
    exe = pathlib.Path(sys.executable)
    exe = exe.with_name("python.exe") if exe.with_name("python.exe").exists() else exe
    cmd = [str(exe), "-X", "utf8", str(HERE / "gate.py"), str(video)] + (["--srt", str(srt)] if srt else [])
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=str(HERE))
    pr = None
    if os.name == "nt":
        for fl in (0x08000000 | 0x01000000 | 0x00000200, 0x08000000 | 0x00000200):
            try:
                pr = subprocess.Popen(cmd, creationflags=fl, **kw)
                break
            except OSError:
                continue
    else:
        pr = subprocess.Popen(cmd, start_new_session=True, **kw)
    if not pr:
        return False
    CACHE.mkdir(parents=True, exist_ok=True)
    _lock(video).write_text(str(pr.pid), encoding="utf-8")
    return True


def _ours(srt, session, sess):
    """我們自己放上去的字：字幕、片名、_ir 裡字卡的 html／json／py 裡的中文。"""
    txt = [sess.get("title") or ""]
    if session:

        for f in [x for e in ("*.html", "*.js", "*.py") for x in (session.parent / "work").rglob(e) if "node_modules" not in x.parts] + [session.parent / "特效紀錄.json"]:
            try:
                if f.stat().st_size < 3_000_000:
                    txt.append(f.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                pass
    import ocr
    return ocr.clean("".join(txt))


def text_on_screen(video, srt, session, sess, tl=None, done=(), deadline=None):
    """讀成片上的字：我們疊的字有沒有切到邊、太擠；剪過的素材有沒有透出原片燒進去的字；字幕真的有燒上去。
    拍到的招牌、裝飾字、杯子上的字不是我們放的，不量。
    有時間軸就只讀需要的那幾秒，沒有才每秒一格。回傳 (fail, warn, 沒把握的)。"""
    import layout_check as L
    import ocr
    import check_shots as S
    fail, warn, look = [], [], []
    dur = tl["總長"] if tl else S.cuts(video)[1]
    ch = (sess.get("cut_helper") or sess) if isinstance(sess, dict) else {}
    folder = session.parent.parent if session else None
    every = [float(t) for t in range(int(dur)) if t < dur - 0.3]
    cues = T_cues(srt)
    sample = []
    if (ch.get("subtitles") or {}).get("on") and cues:
        pick = [max(cues, key=lambda c: len(c[2])), cues[0], cues[len(cues) // 2], cues[-1]]
        sample = sorted({round((a + b) / 2, 1) for a, b, _ in pick})
    if tl:
        kind = {f: T.raw(folder, f) for f in [x["src"] for x in tl["鏡頭"]] + [o["file"] for o in tl["疊圖"]]}

        def raw_at(t):
            c, x = T.cover(tl, t), T.shot(tl, t)
            f = c["file"] if c else x["src"] if x else None
            return kind.get(f) is True
        secs = [t for t in every if not raw_at(t)]
        if "字卡排版" not in done:
            secs += [round(o["t0"] + (o["t1"] - o["t0"]) * k, 1) for o in tl["疊圖"] for k in (0.45, 0.7)]
    else:
        plan = T.load_json(session.parent / "work" / "剪接清單.json", []) if session else []
        plan = plan.get("shots", []) if isinstance(plan, dict) else plan
        srcs = [x.get("src") for x in plan if isinstance(x, dict) and x.get("src")]
        all_raw = bool(srcs) and all(T.raw(folder, x) is True for x in srcs)
        raw_at = lambda t: all_raw
        secs = list(every)
    secs = sorted({t for t in secs + sample if 0 <= t < dur - 0.05})
    got = ocr.frames_text(video, secs, deadline=deadline)
    if got is None:
        return [], ["讀畫面上的字：這台電腦沒裝 RapidOCR（~/diandian-muse/py -m pip install rapidocr_onnxruntime），行距、原片字卡沒查"], []
    if len(got) < len(secs):
        warn.append(f"讀畫面上的字：時間到，{len(secs)} 格只讀了 {len(got)} 格")
    ours = _ours(srt, session, sess)
    mine = precheck.card_texts(session.parent) if session else []
    mine += [ch.get("title") or ""]
    store = T.load_json(session.parent / precheck.CARDS, {}) if session else {}
    okd = load_decide(session).get("原片字", {})
    style = T.load_json(video.with_name(video.stem + "_字幕樣式.json"), {}) or {}
    crowd, edge, src_big, src_small, crowd_seen, burned = [], [], {}, {}, {}, {}
    card_ok = "字卡" in precheck.reviewed(session.parent) if session else False
    for t, lines in got.items():
        subs = [x for a, b, x in cues if a - 0.6 <= t <= b + 0.6]
        cards = mine + ([w for o in T.overlays(tl, t, 0.6) for w in (store.get(o["file"]) or {}).get("字", [])] if tl else [])
        is_sub = {id(l) for l in lines if precheck.is_text(l["text"], subs)}
        own = [l for l in lines if id(l) not in is_sub and precheck.is_text(l["text"], cards)]
        if t in sample and subs:
            y = float(style.get("位置") or 0) / 100
            burned[t] = any(id(l) in is_sub for l in lines), any(abs(l["y"] + l["h"] / 2 - y) < 0.08 for l in lines) if y else True
            for x in L.edge_issues([l for l in lines if id(l) in is_sub]):
                if (m := re.search(r"離邊 (-?[\d.]+)%", x)) and float(m.group(1)) < precheck.CUT_EDGE:
                    edge.append(f"{S.fmt(t)} 字幕{x}")
        if "字卡排版" not in done:
            for x in L.spacing_issues(own):
                crowd_seen.setdefault(re.sub(r"只隔.*", "", x), []).append(t)
            for x in L.edge_issues(own):
                if not any(re.sub(r"離邊.*", "", x) in e for e in edge):
                    edge.append(f"{S.fmt(t)} {x}")
        if raw_at(t):
            continue
        for l in lines:
            cjk = re.sub(r"[^\u4e00-\u9fff]", "", ocr.clean(l["text"]))
            if len(cjk) < 4 or l["h"] < 0.035 or id(l) in is_sub or l in own:
                continue
            hit = sum(1 for c in cjk if c in ours) / len(cjk)
            if hit >= 0.5 or any(k in cjk or cjk in k for k in okd):
                continue
            (src_big if l["h"] >= 0.05 else src_small).setdefault(cjk, t)
    for k, ts in crowd_seen.items():
        if len(ts) >= 2:
            crowd.append(f"{S.fmt(ts[0])} {k.strip()}")
    if crowd:
        (look if card_ok else fail).append(f"字卡行距太擠 {len(crowd)} 張：" + "；".join(crowd[:6]))
    cut = [e for e in edge if (m := re.search(r"離邊 (-?[\d.]+)%", e)) and float(m.group(1)) < precheck.CUT_EDGE]
    if cut:
        fail.append(f"字被切到畫面外 {len(cut)} 處（字卡整張往內移或縮小，四邊至少留 3%）：" + "；".join(cut[:5]))
        edge = [e for e in edge if e not in cut]
    if edge:
        warn.append(f"字卡的字貼到畫面邊 {len(edge)} 處（往內移）：" + "；".join(edge[:5]))
    if len(burned) >= 2 and not any(a or b for a, b in burned.values()):
        fail.append("字幕沒有燒到畫面上：" + "、".join(S.fmt(t) for t in burned) + " 該有字幕的地方都沒有字")
    if src_big and not ch.get("has_footage", True):
        src_small.update(src_big)
        src_big = {}
    if src_big:
        fail.append(f"畫面上有 {len(src_big)} 段大字不是字幕、片名、我們的字卡，可能是原片燒進去的字卡沒蓋掉："
                    + "、".join(f"{S.fmt(t)}「{k}」" for k, t in list(src_big.items())[:8])
                    + "。用不透明、直角、比原字大一圈的卡從第 0 格整塊蓋住，或換沒有字的鏡頭；確定是畫面本來就該有的（招牌、設備），在 _ir/拍板.json 寫 {\"原片字\": {\"那段字\": \"原因\"}}")
    if src_small:
        warn.append("畫面上有小字不是我們放的（看一下是不是原片字卡）：" + "、".join(f"{S.fmt(t)}「{k}」" for k, t in list(src_small.items())[:6]))
    return fail, warn, look


def T_cues(srt):
    """字幕：[(起, 訖, 字)]；沒有回空清單。"""
    try:
        import ddrender
        return ddrender.read_srt(srt) if srt else []
    except Exception:
        return []


def same_subs(srt, tl):
    """字幕檔跟輸出時的一樣（標點除外）：輸出前查過的就不用再查。"""
    n = lambda x: re.sub(r"[\W_]", "", x)
    return bool(tl) and [n(x) for _, _, x in T_cues(srt)] == [n(x) for _, _, x in tl["字幕"]]


class TooSlow(Exception):
    pass


class Jobs:
    """重的檢查同時跑，到時間就不等了。"""
    def __init__(self, seconds):
        self.t0 = time.time()
        self.end = self.t0 + seconds
        self.ex = concurrent.futures.ThreadPoolExecutor(max(2, min(5, (os.cpu_count() or 4) // 3)))
        self.f, self.took = {}, {}

    def go(self, name, fn, *a, **k):
        def job():
            t = time.time()
            if t > self.end:
                raise TooSlow()
            try:
                return fn(*a, **k)
            finally:
                self.took[name] = time.time() - t
        self.f[name] = self.ex.submit(job)

    def get(self, name):
        try:
            return self.f[name].result(max(0.1, self.end + 5 - time.time()))
        except concurrent.futures.TimeoutError:
            raise TooSlow()


URL_RE = re.compile(r"https?:|www\.|youtu\.be|youtube\.com|\.(com|tw|net|org|io|cc)\b|[a-z0-9]+/[A-Za-z0-9_-]{4,}", re.I)


def cited_sources(session, sess):
    """這支片有沒有引用別人的東西：網路素材紀錄、頁面貼的參考網址、清單裡用到 網路素材/ 的鏡頭。回傳來源名稱清單（可能空）；沒引用回 None。"""
    names, cited = [], False
    ir = pathlib.Path(session).parent if session else None
    if ir:
        try:
            rec = json.loads((ir / "網路素材紀錄.json").read_text(encoding="utf-8"))
            for x in rec if isinstance(rec, list) else []:
                cited = True
                if x.get("來源"):
                    names.append(str(x["來源"]))
                if not x.get("片名"):
                    names.append("__缺片名__" + str(x.get("來源") or x.get("url") or "?"))
                else:
                    names.append("__片名__" + str(x["片名"]))
        except Exception:
            pass
        try:
            plan = json.loads((ir / "work" / "成片清單.json").read_text(encoding="utf-8"))
            if "網路素材" in json.dumps(plan.get("鏡頭", []), ensure_ascii=False):
                cited = True
        except Exception:
            pass
    ch = (sess or {}).get("cut_helper", sess or {})
    if ch.get("source_urls"):
        cited = True
    return names if cited else None


def citation_check(video, session, sess, total, outro):
    """29 引用來源：有引用就要在片尾放出處卡，只寫來源名稱，不放網址。"""
    names = cited_sources(session, sess)
    if names is None:
        return [], [], []
    import ocr
    end = total - outro
    secs = [round(end - k * 0.5, 2) for k in range(1, 17) if end - k * 0.5 > 0]
    got = ocr.frames_text(video, secs)
    if got is None:
        return [], ["引用來源：這台電腦沒裝 RapidOCR，片尾出處卡沒查"], []
    raw = " ".join(l.get("text", "") for ls in got.values() for l in ls)
    fail, warn, info = [], [], []
    if not any(k in raw for k in ("源", "出處", "引用")):
        fail.append("有引用別人的影片／網路素材／參考資料，片尾 8 秒內沒有出處卡：片尾加一張「畫面來源」卡，列出每個來源名稱")
    else:
        u = URL_RE.search(raw)
        if u:
            fail.append(f"片尾出處卡有網址（讀到「{u.group(0)}」）：只寫「頻道＋片名」（例：〇〇頻道《片名》），網址不用附，影片裡點不進去")
        cl = ocr.clean(raw)
        no_title = [n[len("__缺片名__"):] for n in names if n.startswith("__缺片名__")]
        if no_title:
            fail.append("_ir/網路素材紀錄.json 沒寫引用影片的「片名」：" + "、".join(no_title) + "。每筆加 \"片名\"，片尾出處卡寫「頻道＋片名」，只寫頻道不夠")
        titles = [n[len("__片名__"):] for n in names if n.startswith("__片名__")]
        bad_t = [x for x in titles if ocr.clean(x)[:4] and ocr.clean(x)[:4] not in cl]
        if bad_t:
            fail.append("片尾出處卡沒看到片名：" + "、".join(bad_t) + "（寫「頻道＋片名」；OCR 讀錯的話自己看片尾那格確認，在 _ir/拍板.json 寫原因）")
        names = [n for n in names if not n.startswith("__")]
        miss = [n for n in names if ocr.clean(n)[:2] and ocr.clean(n)[:2] not in cl]
        if miss:
            warn.append("片尾出處卡可能漏了來源：" + "、".join(miss) + "（看片尾那格確認；來源太多就列名稱就好）")
        if not fail:
            info.append("片尾有出處卡、沒放網址")
    return fail, warn, info


CLOCK, LATE = {}, []


@contextlib.contextmanager
def part(warn, name):
    """關卡裡的一項：這項自己出錯只跳過這項，其他照查、報告照出。"""
    t = time.time()
    try:
        yield
    except TooSlow:
        LATE.append(name)
    except ImportError as e:
        warn.append(f"{name}：沒裝 {e.name}，跳過（~/diandian-muse/py -m pip install {e.name}，免費）")
    except (Exception, SystemExit) as e:
        warn.append(f"{name}：檢查出錯，跳過（{type(e).__name__}: {e}）")
    finally:
        CLOCK[name] = CLOCK.get(name, 0) + time.time() - t


def gate(video, srt=None, session=None, srt_given=True, company=None):
    try:
        return _gate(video, srt, session, srt_given, company)
    except Exception as e:
        return dict(ok=False, fail=[f"出片關卡程式自己出錯，這支還沒查完（{type(e).__name__}: {e}）：再跑一次，還是一樣就回報給點點剪"], warn=[], info=[], decide=[],
                    session=str(session) if session else None, srt=str(srt) if srt else None)


def fx_rule(ir, sess, video, company_arg=None):
    """特效 id 對不對（輸出前檢查、出片關卡共用）。回傳 (fail, warn, info)。"""
    fail, warn, info = [], [], []
    rec = ir / "特效紀錄.json"
    if rec.is_file():
        internal = company_arg is True or (company_arg is None and is_company_path(video))
        used = fx_record_ids(rec)
        if used is None:
            fail.append("_ir/特效紀錄.json 讀不懂：要寫成 id 清單，例 [\"F05\", \"F28\"]")
        else:
            tr = sess.get("transition_spec") or {}
            trids = []
            for sp in ([tr] + list((tr.get("choose_from") or {}).values())) if isinstance(tr, dict) else []:
                if isinstance(sp, dict):
                    trids += list(sp.get("特效id", [])) + (list(sp.get("公司限定特效id", [])) if internal else [])
            has_list = "card_ids" in sess or "fx_ids" in sess
            allowed = set(sess.get("card_ids") or []) | set(sess.get("fx_ids") or []) | set(trids)
            allowed |= set(sess.get("title_ids") or look_map.title_union()[0])
            picks = [x for x in (sess.get("dict_picks") or []) if isinstance(x, dict)]
            for x in picks:
                allowed |= set(x.get("ids") or [])
            miss = [x.get("名稱", "") + (f"・{x['款式']}" if x.get("款式") else "") for x in picks
                    if x.get("ids") and not set(x["ids"]) & set(used)]
            if miss:
                fail.append(f"用戶在效果字典指定一定要用、但特效紀錄裡沒有：{'、'.join(miss)}（照 session 的 dict_picks 做進片子，款式、字照它寫的）")
            info_map = look_map.id_info()
            cats = fx_catalogs()
            notin = [i for i in used if has_list and i not in allowed and not str(i).startswith("M")]
            if notin:
                fail.append(f"特效紀錄用了不在這支片 session 允許清單的 id：{'、'.join(notin)}（字卡只能從 card_ids、動畫特效只能從 fx_ids、片名標題只能從 title_ids 挑；要用就請用戶在頁面改選項重送）")
            elif not has_list:
                warn.append("session 沒有 card_ids／fx_ids（舊版頁面送出的），特效 id 只能查有沒有公司限定")
            unknown = [i for i in used if i not in cats and i not in info_map and not str(i).startswith("MY:")]
            if unknown:
                fail.append(f"特效紀錄有目錄裡找不到的 id：{'、'.join(unknown)}")
            if not internal:
                only = [i for i in used if i in cats and not cats[i] or (i not in cats and i in info_map and not (isinstance(info_map[i], dict) and info_map[i].get("可給外部")))]
                if only:
                    fail.append(f"用戶／客戶的片不能用公司限定特效（剪輯課素材、可給外部＝false）：{'、'.join(only)}，改用公司自製庫（F 開頭）的")
            if used and not notin and not unknown and not (not internal and only):
                info.append(f"特效 id 都在允許清單內（{len(used)} 個）" + ("" if internal else "，沒有公司限定的"))

            if (sess.get("ratio") or "").startswith(("正方形", "橫式")):
                vo = [i for i in used if "直式專用" in fx_layout().get(i, "")]
                if vo:
                    warn.append(f"這支是{sess.get('ratio')}，用了直式專用的範本 {'、'.join(vo)}：正方形、橫式會變成中間一條直的，換別的效果，或確認畫面兩邊有東西")
    return fail, warn, info


def lipsync(video, tl, end):
    """嘴型：有時間軸就只看講話的鏡頭（被插入畫面蓋住的不看）。"""
    import check_lipsync as L
    win = None
    if tl and T.own_sound(tl):
        win = []
        for x in tl["鏡頭"]:
            if not (x["口說"] and x["聲音"] > 0):
                continue
            a = x["t0"]
            for o in sorted((o for o in tl["疊圖"] if o["滿版"] and not o["透明"] and o["t0"] < x["t1"] and o["t1"] > x["t0"]), key=lambda o: o["t0"]):
                win.append((a, o["t0"]))
                a = o["t1"]
            win.append((a, x["t1"]))
        keep = []
        for a, b in sorted(w for w in win if w[1] - w[0] > 0.05):
            if keep and a - keep[-1][1] < 2.5:
                keep[-1][1] = b
            else:
                keep.append([a, b])
        win = [w for w in keep if w[1] - w[0] >= L.MIN_SHOT]
    return L.check(str(video), win, end)


def match_rows(video, srt, session, tl, own, end, memo):
    import check_match
    out_j = (session.parent if session else pathlib.Path(video).parent) / "畫面旁白比對.json"
    return check_match.check(str(video), str(srt), out_j, log=lambda *_: None, tl=tl, own=own, deadline=end, memo=memo.setdefault("看圖", {}))


def relisten(video, srt, session, k, end):
    """成片重聽一次對字幕（內建的 逐句覆核.py）。回傳 (退出碼, 文字, 輸出資料夾)；沒有程式回 None。"""
    tool = fx_tool("逐句覆核.py")
    if not tool:
        return None
    import faster_whisper
    outd = CACHE / ("fx_" + k)
    args = [str(video), str(srt), "--out", str(outd)]
    g = find_glossary(video, session)
    if g:
        args += ["--glossary", str(g)]
    code, txt = run_fx(tool, args, timeout=max(5, end - time.time()))
    if code is None and time.time() >= end - 1:
        raise TooSlow()
    return code, txt, outd


def _gate(video, srt=None, session=None, srt_given=True, company=None):
    video = pathlib.Path(video)
    if not video.exists():
        return dict(ok=True, fail=[], warn=[f"找不到影片 {video}，關卡跳過"])
    session = pathlib.Path(session) if session else find_session(video)
    sess = {}
    if session:
        try:
            sess = json.loads(session.read_text(encoding="utf-8")).get("cut_helper", {}) or {}
        except Exception:
            sess = {}
    is_dd = bool(sess)
    company_arg = company
    if not srt:
        ss = side_srt(video)
        srt = ss[0] if ss else None
    if company is None:
        company = (not is_dd) and is_company_path(video)
    k = key(video, srt, session) + ("C" if company else "N")
    cf = CACHE / (k + ".json")
    if cf.exists():
        try:
            return json.loads(cf.read_text(encoding="utf-8"))
        except Exception:
            pass

    fail, warn, info, decide, look = [], [], [], [], []
    dec = load_decide(session)
    CLOCK.clear()
    LATE.clear()
    pr = probe(video)
    streams = pr.get("streams", [])
    vd = next((float(s["duration"]) for s in streams if s.get("codec_type") == "video" and s.get("duration")), None)
    ad = next((float(s["duration"]) for s in streams if s.get("codec_type") == "audio" and s.get("duration")), None)
    width = next((int(s["width"]) for s in streams if s.get("codec_type") == "video" and s.get("width")), None)
    height = None
    for s in streams:
        if s.get("codec_type") == "video":
            try:
                height = int(s.get("height") or 0) or None
            except Exception:
                pass
    vertical = bool(width and height and height > width and abs(width / height - 9 / 16) < 0.03)
    total = float(pr.get("format", {}).get("duration") or vd or 0)

    tl = None
    with part(warn, "時間軸"):
        tl = T.load(video, session, total) if is_dd else None
    done, seen = set((tl or {}).get("輸出前查過") or []), []
    own = T.own_sound(tl) if tl else (is_dd and (sess.get("voice") or {}).get("type") == "用素材的原音")
    folder = session.parent.parent if session else None
    memo_f = session.parent / MEMO if session and is_dd else None
    memo = (T.load_json(memo_f, {}) or {}) if memo_f else {}
    same_srt = same_subs(srt, tl)
    import check_shots as S
    J = Jobs(LIMIT + max(0, total - 180) * 0.5)
    J.go("換鏡點", S.cuts, video)
    if ad:
        J.go("嘴型", lipsync, video, tl, J.end)
        J.go("響度", loudness, video)
        if tl:
            J.go("原聲對位", lambda: __import__("check_lines").audio_match(video, tl))
    if is_dd:
        J.go("畫面卡住", S.freeze_issues, video)
        J.go("字卡底塊", S.dark_panels, video)
        J.go("白閃", S.white_flashes, video)
        J.go("邊條", S.edge_strips, video)
        J.go("空拍", S.blur_gaps, video)
        J.go("總表", S.contact_sheet, video, (session.parent if session else video.parent) / "審查")
        J.go("讀字", text_on_screen, video, srt, session, sess, tl, done, J.end)
        if srt:
            J.go("看圖", match_rows, video, srt, session, tl, own, J.end, memo)
        if session:
            J.go("配樂連續", S.music_gaps, video)
    if ad and srt and not (own and tl):
        J.go("逐句覆核", relisten, video, srt, session, k, J.end)


    with part(warn, "聲音畫面長度"):
        if vd and ad:
            if abs(vd - ad) > 0.1:
                fail.append(f"聲音 {ad:.2f} 秒、畫面 {vd:.2f} 秒，差 {abs(vd - ad):.2f} 秒：每一刀聲音畫面要切成一樣長再接（trim=end_frame＋apad/atrim）")
            else:
                info.append("聲音畫面長度一致")


    if ad:
        with part(warn, "嘴型"):
            import check_lipsync as L
            r = J.get("嘴型")
            msg = L.describe(r)
            (info if r["ok"] else fail).append(msg)
            if r["ok"] and r.get("warn"):
                (look if own else warn).append(msg)
            if r.get("late"):
                LATE.append("嘴型")
        if tl and T.own_sound(tl):
            with part(warn, "原聲對位"):
                am = J.get("原聲對位")
                off = [x for x in am if x[2] >= 0.5 and (x[1] <= -0.07 or x[1] >= 0.1)]
                gone = [x for x in am if x[2] < 0.2]
                if off:
                    fail.append(f"聲音跟畫面錯開 {len(off)} 個鏡頭（跟素材原聲比）：" + "、".join(f"{S.fmt(a)} 聲音{'晚' if d > 0 else '早'} {abs(d):.2f} 秒" for a, d, _ in off[:5]))
                if gone:
                    look.append("這幾段幾乎聽不到原本講話的聲音（可能被配樂蓋過）：" + "、".join(S.fmt(a) for a, _, _ in gone[:5]))
                if am and not off and not gone:
                    info.append(f"原聲都在、沒有錯開（{len(am)} 個講話的鏡頭）")


    with part(warn, "切換速度"):
        ts, dur = J.get("換鏡點")
        rhythm, learned = S.rhythm_of(session) if session else ("中", False)
        beat = "卡點" in str(sess.get("form", "")) or "卡點" in str(sess.get("track", ""))
        lim = S.MIN_SHOT.get(rhythm, 2.0)
        edges = [0.0] + ts + [dur]
        shots = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1) if edges[i + 1] - edges[i] > 0.04]
        flash = [(s, e) for s, e in shots if e - s < S.FLASH]
        short = [(s, e) for s, e in shots if S.FLASH <= e - s < lim]
        lst = "、".join(f"{S.fmt(s)}（{e - s:.1f} 秒）" for s, e in (flash + short)[:6])
        if flash or short:
            msg = f"切太快：{len(flash)} 個不到 1 秒、{len(short)} 個短於 {lim} 秒（節奏「{rhythm}」）：{lst}"
            hard = is_dd and not beat and (flash or (short and not learned))
            if "插入畫面" in done and "鏡頭" in done and not flash:
                hard = False
            (fail if hard else warn).append(msg + ("" if hard else "（卡點、照參考片、清單算過夠長、或非點點剪的片，只提醒）"))
        else:
            info.append(f"鏡頭長度 OK（{len(shots)} 個鏡頭）")


    if "鏡頭" in done and (not tl["疊圖"] or "字卡排版" in done):
        seen.append("重複畫面")
    elif is_dd:
        with part(warn, "重複畫面"):
            dups = S.dup_shots(video, *J.get("換鏡點"))
            try:
                plan = json.loads((session.parent / "work" / "剪接清單.json").read_text(encoding="utf-8")) if session else []
                talk = any(isinstance(x, dict) and x.get("口說") for x in (plan.get("shots", []) if isinstance(plan, dict) else plan))
            except Exception:
                talk = False
            if dups:

                (warn if talk else fail).append(f"同一個畫面重複用了 {len(dups)} 次：" + "、".join(f"{S.fmt(a)} 跟 {S.fmt(b)}" for a, b, _ in dups[:6])
                            + "。後面那次換成別的鏡頭（素材不夠就用字卡、動畫，或把前一個鏡頭放長）")
            else:
                info.append("沒有重複用的畫面")


    if is_dd:
        with part(warn, "卡頓／底塊"):
            dk = dec.get("卡頓", {})
            fz = []
            for a, b, kind in J.get("畫面卡住"):
                why = next((w for k_, w in dk.items() if abs(float(k_) - a) < 1.0), None)
                if why:
                    decide.append(f"卡頓 {S.fmt(a)}（{kind} {b - a:.1f} 秒）：{why}")
                else:
                    fz.append((a, b, kind))
            if fz:
                fail.append(f"畫面卡住 {len(fz)} 處：" + "；".join(f"{S.fmt(a)} {k}{b - a:.1f} 秒" for a, b, k in fz[:6])
                            + "。「卡住」＝會動的畫面停住又接著動（素材不夠長被補格、慢動作補不出來）：換夠長的鏡頭或縮短；"
                            f"「停一下就切」＝推鏡頭／影片停不到 {S.HOLD_OK:.0f} 秒就切：要嘛推到底直接切，要嘛停滿 2～3 秒再切。"
                            f"看過確定是動畫本來的停頓，在 _ir/{DECIDE_FILE} 寫 {{\"卡頓\": {{\"秒數\": \"原因\"}}}}")
            else:
                info.append("畫面沒有卡住")
            pn = S.runs(J.get("字卡底塊"))
            edge = [x for x in pn if x[2][2]]
            if edge:
                fail.append("字卡底塊切到畫面邊邊：" + "；".join(f"{S.fmt(a)}～{S.fmt(b)}" for a, b, _ in edge[:5])
                            + "。字卡整塊放進畫面裡、四邊留白，放不下就縮字")
            big = [x for x in pn if not x[2][2]]
            if big:
                warn.append(f"深色實心底塊有 {len(big)} 段：" + "；".join(f"{S.fmt(a)}～{S.fmt(b)}（佔畫面 {r[1] * 100:.0f}%）" for a, b, r in big[:6])
                            + "。嫌「傻大粗黑」：抽這幾格看，底塊改半透明或細框、字別用最粗的，"
                            "素材本來就有字要蓋掉的，盡量用小一點、貼齊原本的字")


    with part(warn, "響度"):
        if ad:
            lu = J.get("響度")
            if lu is not None:
                lo, hi = (-15, -13) if (company and vertical) else (-16, -12)
                if lo <= lu <= hi:
                    info.append(f"響度 {lu:.1f} LUFS")
                else:
                    (fail if (is_dd or (company and vertical)) else warn).append(
                        f"響度 {lu:.1f} LUFS，要在 {hi}～{lo} 以內（目標 −14，用 loudnorm=I=-14:TP=-1.5:LRA=11）".replace(f"{hi}～{lo}", f"−{abs(lo)}～−{abs(hi)}"))


    sub = sess.get("subtitles") if isinstance(sess.get("subtitles"), dict) else {}
    style = None
    with part(warn, "字幕字級"):
        px = (sub.get("px") or {}).get("字級") if sub.get("on") else None
        style = video.with_name(video.stem + "_字幕樣式.json")
        if not style.exists():
            st = [p for p in video.parent.glob("*_字幕樣式.json") if video.stem.startswith(p.name[:-len("_字幕樣式.json")])]
            style = st[0] if st else None
        if px and width:
            want = px * width / SUB_FRAME_W.get(sess.get("ratio") or "", width)
            if style:
                try:
                    sj = json.loads(style.read_text(encoding="utf-8"))
                    got = float(sj.get("燒字級") or sj.get("字級"))
                    if abs(got - want) / want > 0.05:
                        warn.append(f"字幕字級 {got:.0f}px，頁面選的換算是 {want:.0f}px（差 5% 以上），確認是不是故意改的")
                    else:
                        info.append(f"字幕字級 {got:.0f}px 符合")
                except Exception:
                    warn.append("字幕樣式檔讀不到字級")
            else:
                warn.append(f"成品旁沒有 <片名>_字幕樣式.json，沒辦法核對字幕字級（應為 {want:.0f}px）")


    with part(warn, "字幕檔"):
        if srt:
            if not srt_given:
                fail.append(f"成品旁有字幕檔 {pathlib.Path(srt).name}，開點點審要加 --srt \"{pathlib.Path(srt).resolve()}\"，用戶才能直接改字幕")
            if "字幕規則" in done and same_srt:
                seen.append("字幕字數、標點、用語、斷行")
            else:
                f_, w_, i_ = precheck.sub_rules(srt_lines(srt), sess, is_dd)
                fail += f_; warn += w_; info += i_


    with part(warn, "畫質篩選"):
        if is_dd and session and not (session.parent / "qc.json").exists():
            fail.append(f"點點剪的片要先跑畫質篩選：~/diandian-muse/py \"{HERE / 'qc_focus_shake.py'}\" \"{session.parent.parent}\"，挑鏡頭從 qc.json 的 best 選")


    with part(warn, "配樂用途"):
        if is_dd and session and sess.get("music_use") != "私人":
            used = [sess.get("music_pick")] + list(sess.get("mood_tracks") or [])
            rec = session.parent / "配樂紀錄.json"
            try:
                r = json.loads(rec.read_text(encoding="utf-8")) if rec.is_file() else []
                used += [x if isinstance(x, str) else (x or {}).get("path", "") for x in (r.get("files", []) if isinstance(r, dict) else r)]
            except Exception:
                pass
            if any(PRIVATE_MUSIC_DIR in str(u or "") for u in used):
                fail.append("這支是公司用，不能用 私人 做的音樂，換成可商用的")


    with part(warn, "音效"):
        if "音效" in done:
            seen.append("音效")
        elif is_dd and session:
            f_, i_ = precheck.sfx_rule(session.parent, sess)
            fail += f_; info += i_


    if is_dd and session and not any(k in str(sess.get("music_source") or "") for k in ("不要", "不用", "無")):
        with part(warn, "配樂連續"):
            gaps = J.get("配樂連續")
            tot = sum(y - x for x, y in gaps)
            if tot >= 1.0:
                fail.append(f"配樂斷掉：有 {len(gaps)} 處連配樂都沒聲音（共 {tot:.0f} 秒，第一處 {S.fmt(gaps[0][0])}"
                            + (f"，最後一處 {S.fmt(gaps[-1][0])}" if len(gaps) > 1 else "") + "）。配樂要從頭鋪到尾不斷："
                            "整支接好後再鋪一條連續的配樂（不要每場各自配、也不要只配第一場），不夠長就循環或接第二首，"
                            "旁白時壓低音量（ducking）但不要停。只要重做混音（畫面用 -c:v copy），不用整支重輸出")
            else:
                info.append("配樂從頭到尾沒斷")


    with part(warn, "配音一致"):
        if is_dd and session and (sess.get("voice") or {}).get("type") == "AI 配音":
            lg = session.parent / "配音紀錄.json"
            try:
                recs = [r for r in json.loads(lg.read_text(encoding="utf-8")) if not r.get("sample")] if lg.is_file() else []
            except Exception:
                recs = []
            if not recs:
                fail.append(f"AI 配音要用 ~/diandian-muse/py \"{HERE / 'voice.py'}\" 做（聲音、平台照頁面選的，整篇一次配完），找不到配音紀錄")
            else:
                bad = [r for r in recs if not r.get("ok")]
                if bad:
                    fail.append("配音聲音前後不一致（音高 " + "、".join(f"{r.get('low_hz')}～{r.get('high_hz')} Hz" for r in bad[:3])
                                + "，可能男女聲混在一起），用 voice.py 重配")
                else:
                    info.append(f"配音：{recs[-1].get('voice')}（{recs[-1].get('platform')}），聲音一致")
                for r in recs:
                    if r.get("ref_ok") is False:
                        warn.append("配音：" + (r.get("ref_note") or "跟存的樣本差很多") + "（提醒，不擋出片）")


    if company and vertical:
        if not OUTRO.exists():
            warn.append(f"找不到 Logo 片尾檔 {OUTRO}，片尾檢查跳過")
        elif total < OUTRO_SEC + 1:
            fail.append(f"公司直式片要在結尾接 3.5 秒 Logo 片尾，這支才 {total:.1f} 秒：接上 {OUTRO}（最後硬切接上，片尾自帶聲音，上面不再鋪配樂）")
        else:
            try:
                d = outro_diff(video, total)
                if d is None:
                    warn.append("Logo 片尾：抽格失敗，跳過檢查")
                elif d[0.0] <= 10 and d[0.0] <= min(d.values()) + 0.5:
                    info.append("結尾有接 3.5 秒 Logo 片尾")
                else:
                    fail.append(f"公司直式片結尾沒接 Logo 片尾（或長度不是 3.5 秒、位置不在最後）：把 {OUTRO} 硬切接在成片最後，片尾自帶聲音，上面不再鋪配樂（比對差 "
                                + "／".join(f"{k:+.1f}秒:{v:.0f}" for k, v in d.items()) + "）")
            except ImportError:
                warn.append("Logo 片尾：沒裝 numpy，跳過檢查（~/diandian-muse/py -m pip install numpy）")
            except Exception as e:
                warn.append(f"Logo 片尾：檢查出錯，跳過（{e}）")


    with part(warn, "安全區"):
        if vertical and style and (company or is_dd):
            sink = fail if company else warn
            try:
                sj = json.loads(style.read_text(encoding="utf-8"))
                fs = float(sj.get("字級")) * 1080 / width
                pos = float(sj.get("位置"))
                pos = pos / 100 if pos > 1 else pos
                bottom = pos * 1920 + fs / 2
                if bottom > SAFE_Y:
                    sink.append(f"字幕位置太低：字幕底緣約 y {bottom:.0f}，品管安全區要在 y {SAFE_Y} 以內（位置 {pos * 100:.0f}% 往上調）")
                else:
                    info.append(f"字幕位置在安全區（底緣約 y {bottom:.0f}）")
                cap = SAFE_X[1] - SAFE_X[0]
                over = []
                for t, x in srt_lines(srt) if srt else []:
                    w = text_w(re.sub(r"\s", "", x)) * fs
                    if w > cap:
                        over.append(f"{t}「{x[:12]}」約 {w:.0f}px")
                if over:
                    sink.append(f"字幕超出安全區（x {SAFE_X[0]}～{SAFE_X[1]}，寬度要在 {cap}px 內，字級 {fs:.0f}px）：{len(over)} 句，例 " + "；".join(over[:4]) + "；超過就拆成兩行")
                elif srt:
                    info.append(f"字幕寬度都在 x {SAFE_X[0]}～{SAFE_X[1]} 內")
                else:
                    warn.append("沒有字幕檔，沒辦法核對字幕 x 範圍")
            except Exception as e:
                warn.append(f"安全區：字幕樣式檔讀不到字級或位置，跳過（{e}）")
        if company and vertical:
            warn.append("品管安全區：臉、標籤等重要內容要在 y 1500 以內，這項程式判不出來，出片前人工看一眼")


    with part(warn, "逐句覆核"):
        r_ = None
        if own and tl and srt:
            if "字幕對原聲" in done and same_srt:
                seen.append("字幕對原聲")
                r_ = True
            else:
                import check_lines
                r_ = check_lines.check({**tl, "字幕": [list(c) for c in T_cues(srt)]}, folder)
                if r_ and r_[0]:
                    fail.append(f"字幕跟他實際講的對不上 {len(r_[0])} 處（素材逐字稿比出來的）：" + "；".join(r_[0][:5]) + "。漏掉的補進稿，不要的就把那段剪掉")
                if r_ and r_[1]:
                    look.append("字幕可能跟他講的不一樣，請聽一下：" + "；".join(r_[1][:5]))
                if r_ and not r_[0]:
                    info.append(f"逐句覆核：{r_[2]} 句字幕跟素材逐字稿對得上")
            if r_ is None:
                J.go("逐句覆核", relisten, video, srt, session, k, J.end)
        if r_ is None and ad and srt:
            got_ = J.get("逐句覆核")
            if got_ is None:
                warn.append("逐句覆核：找不到 逐句覆核.py（core/cut 和 內建都沒有），跳過")
            elif got_[0] == 0:
                info.append("逐句覆核：成片重聽跟字幕逐句相符")
            elif got_[0] == 1:
                _, txt, outd = got_
                rd = T.load_json(session.parent / "讀音.json", {}) if session else {}
                rd = {**(T.load_json(HERE / "讀音表.json", {}) or {}), **(rd or {})}
                keep, dropped = fx_filter(outd, rd)
                if keep and tl:
                    import check_lines
                    ok_ = {str(a) for a, b, c, d in keep if c and check_lines.supported(tl, folder, float(b or 0), c)}
                    dropped += [f"第 {a} 句素材逐字稿對得上" for a, *_ in keep if str(a) in ok_]
                    keep = [x for x in keep if str(x[0]) not in ok_]
                if keep and own:
                    big = lambda d: any(len(re.sub(r"[^\u4e00-\u9fff]", "", m)) >= 6 for m in re.findall(r"缺字：字幕「∅」→ 成片聽到「(.+?)」", d))
                    soft = [x for x in keep if not big(x[3])]
                    keep = [x for x in keep if big(x[3])]
                    if soft:
                        look.append(f"字幕有 {len(soft)} 句跟重聽的不一樣，多半是口音、現場音聽錯，請聽一下：" + "；".join(f"約 {float(b or 0):.0f} 秒「{c}」" for a, b, c, d in soft[:5] if c))
                if dropped:
                    info.append(f"逐句覆核：{len(dropped)} 處不算錯（{'；'.join(dropped[:4])}）")
                if keep is None:
                    ls = fx_lines(txt)
                    fail.append(f"逐句覆核沒過：{len(ls)} 句要改，聽過再改字幕或剪點，報告在 {outd}\\逐句覆核.md；例 " + "；".join(ls[:3]))
                if keep:
                    dk = dec.get("逐句覆核", {})
                    decide += [f"逐句覆核第 {a} 句「{c}」：{dk[str(a)]}" for a, b, c, d in keep if str(a) in dk]
                    keep = [x for x in keep if str(x[0]) not in dk]
                    if not keep:
                        info.append("逐句覆核：剩下的都列進「要你拍板」")
                if keep:
                    fail.append(f"逐句覆核沒過：{len(keep)} 句要改，聽過再改字幕或剪點（不要為了過關改腳本的字），報告在 {outd}\\逐句覆核.md；例 "
                                + "；".join(f"第 {a} 句「{c}」{d[:60]}" for a, b, c, d in keep[:3])
                                + f"。確定是辨識聽錯（自己量過、聽過）才在 _ir/{DECIDE_FILE} 寫 {{\"逐句覆核\": {{\"句號\": \"為什麼是對的\"}}}}，會改列「要你拍板」")
                elif keep is not None and not decide:
                    info.append("逐句覆核：扣掉腳本本來就重複、同音字、口音之後，逐句相符")
            else:
                warn.append("逐句覆核：程式跑不了，跳過（" + (got_[1].strip().splitlines() or ["沒有訊息"])[0][:120] + "）")
        elif ad and not srt:
            info.append("逐句覆核：沒有字幕檔，略過")


    with part(warn, "剪點重聽"):
        if is_dd and session:
            edl = session.parent / "edl.json"
            raw = next(iter(sorted(session.parent.glob("原始音軌.*"))), None)
            if edl.is_file() and raw:
                tool = fx_tool("剪點重聽.py")
                if not tool:
                    warn.append("剪點重聽：找不到 剪點重聽.py（core/cut 和 內建都沒有），跳過")
                else:
                    try:
                        import faster_whisper
                        outd = CACHE / ("fx_" + k)
                        args = [str(edl), str(raw), "--out", str(outd)]
                        g = find_glossary(video, session)
                        if g:
                            args += ["--glossary", str(g)]
                        code, txt = run_fx(tool, args)
                        if code == 0:
                            info.append("剪點重聽：每一刀頭尾字都在")
                        elif code == 1:
                            warn.append(f"剪點重聽：{len(fx_lines(txt))} 刀頭尾字可能被吃，要聽過才算（可能誤報），報告在 {outd}\\剪點重聽.md")
                        else:
                            warn.append("剪點重聽：程式跑不了，跳過")
                    except ImportError:
                        warn.append("剪點重聽：沒裝 faster-whisper，跳過")


    with part(warn, "特效 id"):
        if "特效 id" in done:
            seen.append("特效 id")
        elif is_dd and session:
            f_, w_, i_ = fx_rule(session.parent, sess, video, company_arg)
            fail += f_; warn += w_; info += i_


    with part(warn, "片名標題"):
        if "片名標題" in done:
            seen.append("片名標題")
        elif is_dd and session:
            ta = sess.get("title_anim", "沒有這欄")
            want_title = isinstance(ta, dict) or (ta == "沒有這欄" and sess.get("title") and "口播" not in str(sess.get("form", "")))
            if want_title:
                try:
                    recs = json.loads((session.parent / "特效紀錄.json").read_text(encoding="utf-8"))
                except Exception:
                    recs = []
                tr_ = [r for r in recs if isinstance(r, dict) and r.get("片名")]
                how = (f"片頭要有片名標題動畫（字就是「{(ta.get('text') if isinstance(ta, dict) else None) or sess.get('title')}」{'＋「' + ta['series'] + '」' if isinstance(ta, dict) and ta.get('series') else ''}，只出現一次）：照 session 的 title_anim 風格、從 title_ids 挑範本做，"
                       "跟一般資訊字卡要看得出不一樣（字逐一進場、光線掃過、底圖推進這類），做好在 _ir/特效紀錄.json 加一筆 "
                       "{\"id\": \"<用的範本 id>\", \"at\": <成片第幾秒開始>, \"片名\": true}" + "。用戶親口說不要片名標題，就把 _ir/session.json 的 title_anim 改成 null，這項就不查")
                if not tr_:
                    fail.append("沒有片頭片名標題。" + how)
                else:
                    try:
                        import check_shots as S
                        t0 = float(tr_[0].get("at") or 0)
                        seg = S._gray_frames(f"{video}", 96, 54, start=t0 + 1.0, length=2.0)
                        import numpy as np
                        moving = float((np.abs(np.diff(seg, axis=0)).mean(axis=(1, 2)) > 0.3).mean()) if len(seg) > 5 else 0.0
                        if moving < 0.3:
                            (look if "片名標題" in precheck.reviewed(session.parent) else fail).append(f"片頭片名標題（{S.fmt(t0)} 起）進場後 1～3 秒幾乎不動（{moving * 100:.0f}% 的格有變化），看起來像字卡不像標題。" + how)
                        else:
                            info.append(f"片頭片名標題有做、有動（{S.fmt(t0)} 起）")
                    except Exception as e:
                        warn.append(f"片名標題動態：檢查出錯，跳過（{e}）")


    if "動畫數量" in done:
        seen.append("動畫數量")
    elif is_dd and session:
        try:
            import plan_check
            for x in plan_check.anim_check(session.parent, sess, length_seconds(sess.get("length"))):
                fail.append(x)
        except Exception as e:
            warn.append(f"動畫數量：檢查出錯，跳過（{e}）")


    with part(warn, "色調"):
        if is_dd and session and sess.get("tone_filter") not in (None, "", "null"):
            rp = session.parent / "色調紀錄.json"
            try:
                recs = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else []
            except Exception:
                recs = []
            good = [r for r in recs if isinstance(r, dict) and r.get("成功") and r.get("session_tone_filter") == sess.get("tone_filter")]
            if good:
                info.append(f"色調「{sess.get('tone')}」已用 apply_look.py 套過（{len(good)} 筆紀錄）")
            else:
                fail.append(f"用戶選的色調「{sess.get('tone')}」沒有用 apply_look.py 套（_ir/色調紀錄.json 沒有成功紀錄）：~/diandian-muse/py \"{HERE / 'apply_look.py'}\" <成片或片段> \"{session}\" --out <輸出>；剪片不能自己調色")


    with part(warn, "成片長度"):
        if "長度" in done:
            seen.append("長度")
        elif is_dd and total:
            f_, w_, i_ = precheck.length_rule(session.parent if session else None, sess, total - (OUTRO_SEC if (company and vertical) else 0))
            fail += f_; warn += w_; info += i_


    with part(warn, "成片比例"):
        ratio_wh = {"直式 9:16": 9 / 16, "橫式 16:9": 16 / 9, "正方形 1:1": 1.0}.get(sess.get("ratio") or "") if is_dd else None
        if ratio_wh and width and height:
            if abs(width / height - ratio_wh) / ratio_wh <= 0.03:
                info.append(f"成片比例 {width}x{height} 符合「{sess.get('ratio')}」")
            else:
                fail.append(f"成片是 {width}x{height}，頁面選的是「{sess.get('ratio')}」，比例對不上：照選的比例輸出（直式 1080x1920、橫式 1920x1080、正方形 1080x1080）")


    with part(warn, "字幕斷行"):
        if is_dd and srt and not ("字幕規則" in done and same_srt):
            f_, i_ = precheck.wrap_rule(srt_cues(srt), sess)
            fail += f_; info += i_


    if is_dd and srt:
        with part(warn, "畫面旁白比對"):
            import check_match
            rows, left = J.get("看圖")
            dk = dec.get("畫面旁白", {})
            for r_ in rows or []:
                hit = next((w for k_, w in dk.items() if r_.get("分數") == 0 and abs(float(k_) - r_["秒"]) < 0.6), None) if dk else None
                if hit:
                    decide.append(f"畫面旁白 {int(r_['秒'] // 60)}:{r_['秒'] % 60:04.1f}「{r_['旁白'][:12]}」看圖模型說畫面是{r_['畫面']}：{hit}")
                    r_["分數"] = 1
            f2, w2, i2 = check_match.verdict(rows)
            if f2:
                f2 = [x + f"。看圖模型看錯的（自己看過那格）才在 _ir/{DECIDE_FILE} 寫 {{\"畫面旁白\": {{\"秒數\": \"為什麼是對的\"}}}}，會改列「要你拍板」" for x in f2[:1]] + f2[1:]
            fail += f2; look += w2; info += i2
            if left:
                LATE.append(f"畫面旁白比對（還有 {left} 句）")


    if is_dd:
        with part(warn, "白閃／邊條／空拍"):
            dk = dec.get("白閃", {})
            fl = []
            for a, b in J.get("白閃"):
                why = next((w for k_, w in dk.items() if abs(float(k_) - a) < 1.0), None)
                (decide.append(f"白閃 {S.fmt(a)}：{why}") if why else fl.append((a, b)))
            if fl:
                fail.append(f"畫面閃白 {len(fl)} 處：" + "、".join(f"{S.fmt(a)}～{S.fmt(b)}" for a, b in fl[:6])
                            + "。多半是素材尾巴自己的白閃轉場或 logo 淡入：整顆鏡頭避開那幾秒（不要只縮短一點），"
                            f"刻意的閃白在 _ir/{DECIDE_FILE} 寫 {{\"白閃\": {{\"秒數\": \"原因\"}}}}")
            es = S.runs(J.get("邊條"))
            if es:
                warn.append(f"畫面邊緣有一條素色 {len(es)} 段：" + "；".join(f"{S.fmt(a)}～{S.fmt(b)}（{r[1]}邊）" for a, b, r in es[:6])
                            + "。抽這幾格看四邊：裁切後沒填滿、殘留原片標籤一角就放大一點或換鏡頭；本來就是設計的底色不用改")
            bg = sorted(J.get("空拍"), key=lambda x: x[0] - x[1])
            if bg:
                warn.append(f"空拍嫌疑 {len(bg)} 處（只剩模糊背景、字卡先走了；最長的先列）：" + "、".join(f"{S.fmt(a)}（{b - a:.1f} 秒）" for a, b in bg[:8])
                            + "。：「空拍」＝空掉的拍子。字卡第 0 格就要有內容、撐到換鏡才走，動畫進場前、退場後都不能留空；一般疊化轉場不用改")
        with part(warn, "總表"):
            sheets = J.get("總表")
            info.append(f"每秒一格總表 {len(sheets)} 張（交審前整支掃一遍：原片字／logo 有沒有透出、有沒有空拍、字卡是不是公司效果）：" + "、".join(str(p) for p in sheets))


    if is_dd:
        with part(warn, "讀畫面上的字"):
            f_, w_, l_ = J.get("讀字")
            fail += f_; warn += w_; look += l_


    if is_dd and total:
        try:
            f29, w29, i29 = citation_check(video, session, sess, total, OUTRO_SEC if (company and vertical) else 0)
            fail += f29
            warn += w29
            info += i29
        except Exception as e:
            warn.append(f"引用來源：檢查出錯，跳過（{e}）")


    if is_dd:
        try:
            import habits
            fail_, warn_ = habits.run(video, srt, session)
            fail += fail_
            warn += warn_
        except Exception as e:
            warn.append(f"你的習慣：檢查出錯，跳過（{e}）")

    if len(decide) > DECIDE_MAX:
        fail.append(f"要你拍板的項目有 {len(decide)} 項（最多 {DECIDE_MAX} 項）：太多代表不是辨識看錯，是片子真的要修，先修到剩 {DECIDE_MAX} 項以內")
    if seen:
        info.append("輸出前查過、之後沒改，不再查：" + "、".join(seen))
    if LATE:
        warn.append("時間到，這幾項沒查完（不擋，審片時順便看）：" + "、".join(dict.fromkeys(LATE)))
    if memo_f and memo:
        try:
            memo_f.write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    CLOCK.update({f"{n}*": v for n, v in J.took.items()})
    J.ex.shutdown(wait=False, cancel_futures=True)
    cost = dict(總共=round(time.time() - J.t0, 1), 各項={n: round(v, 1) for n, v in sorted(CLOCK.items(), key=lambda x: -x[1]) if v >= 0.5})
    res = dict(ok=not fail, fail=fail, warn=warn, info=info, decide=decide, look=look, cost=cost, session=str(session) if session else None,
               srt=str(srt) if srt else None)
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return res


def report(r, video):
    out = [f"【點點剪出片關卡】{pathlib.Path(video).name}：" + ("通過" if r["ok"] else f"沒過，{len(r['fail'])} 項要修")]
    out += [f"  ✗ {x}" for x in r["fail"]]
    out += [f"  △ {x}" for x in r["warn"]]
    out += [f"  ？ 要你拍板：{x}" for x in r.get("decide", [])]
    out += [f"  ◎ 請用戶看：{x}" for x in r.get("look", [])]
    out += [f"  ✓ {x}" for x in r.get("info", [])]
    c = r.get("cost")
    if c:
        out.append(f"  ⏱ 共 {c['總共']:.0f} 秒：" + "、".join(f"{n} {v:.0f}" for n, v in c["各項"].items()))
    return "\n".join(out)


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    a = sys.argv[1:]
    if not a or a[0].startswith("-"):
        sys.exit(__doc__)
    try:
        import speed
        speed.low_priority((find_session(pathlib.Path(a[0])) or pathlib.Path(a[0])).parent)
    except Exception:
        pass
    srt = a[a.index("--srt") + 1] if "--srt" in a else None
    ses = a[a.index("--session") + 1] if "--session" in a else None
    comp = True if "--公司片" in a else (False if "--客戶片" in a else None)
    if "--wait" in a:
        t0 = time.time()
        while bg_running(a[0]) and time.time() - t0 < 1800:
            time.sleep(5)
    r = gate(a[0], srt, ses, srt_given="--無字幕參數" not in a, company=comp)
    try:
        if _lock(a[0]).read_text(encoding="utf-8").split()[0] == str(os.getpid()):
            _lock(a[0]).unlink()
    except Exception:
        pass
    print(report(r, a[0]))
    sys.stdout.flush()
    os._exit(0 if r["ok"] else 1)

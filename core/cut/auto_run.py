#!/usr/bin/env python3

"""開剪前要給用戶看哪些東西、每一樣怎麼做（ask_user.py、ddrender.py 用）。"""
import json
import os
import re
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import time
import uuid
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERIES_DIR = Path.home() / ".cut-helper" / "系列"
PLUGIN = HERE.parent.parent
GATE_TRIES = 2
sys.path.insert(0, str(HERE))
import quality
import habits
import footage
from finish import base as finish_base
REVIEW_PORT = 8792
SAMPLE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm")

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass


def not_reviewed(folder):
    """對話模式：開剪前要給用戶看、還沒在頁面按通過的項目。1.1.4 以前送出的片沒有這個記號，照舊"""
    try:
        p = json.loads((Path(folder) / "_ir" / "進度.json").read_text(encoding="utf-8"))
        if p.get("mode") != "對話" or not p.get("page_review"):
            return []
        r = Run(Path(folder), 0)
        return [k for k in r.checks() if k not in r.reviewed]
    except Exception:
        return []


def learn_steps(folder):
    """越用越像你：三段提示詞，背景模式和對話模式共用。內容照「檢討報告提示詞.txt」，只是改成在頁面上看"""
    folder = Path(folder)
    cp = folder / "_ir" / "審查"
    base = (HERE / "檢討報告提示詞.txt").read_text(encoding="utf-8").strip()
    return {
        "整理": ("使用者按了「越用越像你」。照下面的檢討提示詞做**第一、二、三步**：把第三步要給他看的清單寫到 "
               f"{cp / '學習清單.md'}（白話、一行一件事、開頭「・」，分「以後都會照做」「自動檢查」「要回報給點點剪」三組，沒有的組不寫；不寫檔案路徑和程式名稱；收尾時已經自動整理進「我的習慣」的也列出來，他說不要的再拿掉）。"
               "他會在對話裡看，**不要在對話裡問他，也先不要動手存**，寫完就結束這一輪。\n\n" + base),
        "重整": f"使用者在頁面上看了清單，要改：（改好存回 {cp / '學習清單.md'}，一樣先不要動手存）\n",
        "存": ("使用者在頁面上按了「好，照這樣記」。照檢討提示詞第四、五步做。D 類回報：寫到 "
              f"{cp / '回報.md'}，跑 `~/diandian-muse/py \"{HERE / 'feedback.py'}\" --摘要 \"一句話\" --內容 \"{cp / '回報.md'}\" --資料夾 \"{folder}\" --預覽`"
              "（會產生 _送出全文.txt，頁面會給他看、他按「送出」程式才會送）；**你不要跑 --送出**。沒有要回報的就不要寫回報.md。"),
    }


def learn_form(text):
    return {"title": "這次學到的，要照這樣記嗎？", "text": text, "options": ["好，照這樣記", "先不要記"], "note": True,
            "hint": "有哪一條不對、要刪，寫在下面再按「好，照這樣記」，它會改好再給你看一次。", "placeholder": "例如：第二條不要、字幕再大一點那條只限這支片"}


def report_form(text):
    return {"title": "這些要回報給點點剪團隊嗎？", "text": text, "options": ["送出", "不要送"], "note": False,
            "hint": "這是會送出去的全部內容，沒有影片、照片和金鑰。"}


def load_json(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load_list(p):
    """內容是清單的 json（load_json 只收 {…}，清單會被當成空的）"""
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def swap(tmp, dst):
    """存檔換上去。Windows 上別的程式正好在讀這個檔（進度頁每 2 秒讀一次）就會被拒絕：等一下再換，不能整支片停掉"""
    for i in range(60):
        try:
            return os.replace(tmp, dst)
        except PermissionError:
            if i == 59:
                raise
            time.sleep(0.1)


class AskStop(Exception):
    """背景對話停住了，要用戶處理"""


class Run:
    def __init__(self, folder: Path, port: int):
        self.last_out = ""
        self.folder = folder
        self.ir = folder / "_ir"
        self.port = port
        self.prog = self.ir / "進度.json"
        self.sess = json.loads((self.ir / "session.json").read_text(encoding="utf-8"))
        self.title = self.sess.get("title") or folder.name
        old = self.read_prog()


        sent = self.sess.get("cut_helper", {}).get("sent_at") or ""
        if old.get("mode") == "對話" and not old.get("sent_at"):
            old["sent_at"] = sent
        if old and old.get("sent_at") != sent:
            old = {}
            self.prog.write_text("{}", encoding="utf-8")
        self.sent_at = sent
        self.sid = old.get("session_id") or str(uuid.uuid4())
        self.versions = old.get("versions", [])
        self.round = old.get("round", 0)
        self.started = bool(old.get("started"))
        self.told = old.get("told") is not False
        self.cpdir = self.ir / "審查"
        self.reviewed = old.get("reviewed", [])
        self.reviewed_once = bool(old.get("reviewed_once"))
        self.pending_fix = old.get("pending_fix")
        self.gated = old.get("gated")
        self.log = (self.ir / "背景總管.log").open("a", encoding="utf-8")


    def read_prog(self):
        try:
            return json.loads(self.prog.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def set(self, **kw):
        d = self.read_prog()
        d.update(kw)
        d.update(session_id=self.sid, sent_at=self.sent_at, versions=self.versions, round=self.round, title=self.title,
                 started=self.started, told=self.told, reviewed=self.reviewed, reviewed_once=self.reviewed_once, pending_fix=self.pending_fix, gated=self.gated,
                 updated=time.strftime("%H:%M:%S"))
        tmp = self.prog.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        swap(tmp, self.prog)
        self.stage = d.get("stage")
        self.say(f"[進度] {kw}")

    def say(self, s):
        self.log.write(time.strftime("%m-%d %H:%M:%S ") + s + "\n")
        self.log.flush()


    def learned_rule(self):
        """學來的風格：選了就照那份範本做；參考影片勾了要學的，過案後存成新選項。"""
        ch = self.sess.get("cut_helper") or {}
        t = ""
        for k, label in (("card", "字卡"), ("title", "片頭片名標題"), ("fx", "動畫特效"), ("trans", "轉場")):
            g = ch.get(k + "_learned")
            if isinstance(g, dict) and g.get("dir"):
                t += (f"- {label}選了用戶自己學來的風格「{g['name']}」：照 {g['dir']} 的 風格.json「做法」和範本檔做，長得要跟樣張一樣；"
                      f"特效紀錄的 id 寫「MY:{g['name']}」（每用一次一筆）。\n")
        import style_lib
        want = style_lib.wanted(self.sess)
        if want:
            t += ("- 參考影片勾了要學" + "、".join(want) + "：做的時候就把這幾樣做成**可以重複用的範本**（html／py＋設定，不寫死這支片的路徑和文字），"
                  "放在 _ir/work/學來的風格/<種類>/；審片過案後背景總管會叫你存進風格庫，下次在那一題變成新選項。\n")
        return t

    def title_how(self):
        """片頭片名標題怎麼做。"""
        ch = self.sess.get("cut_helper") or {}
        ta = ch.get("title_anim", "沒有這欄")
        if ta == "沒有這欄" and ch.get("title") and "口播" not in str(ch.get("form", "")):
            ta = {}
        if not isinstance(ta, dict):
            return ""
        m = (__import__("look_map").load() or {}).get("片名標題") or {}
        st, pos = ta.get("style") or "AI 幫你搭", ta.get("pos") or "AI 決定"
        return (f"片頭片名標題：字就是片名「{ch.get('title') or self.title}」（太長照語意分 2～3 行，不改字）"
                + (f"，加系列標示：系列名「{ta.get('series_name') or '（沒填）'}」、這集是第 {ta['episode']} 集（集數照填的寫，不要自己改；系列名小字＋「第 {ta['episode']} 集／EP.{ta['episode']}」標籤，每集同一個版型）"
                   if ta.get("episode") is not None else (f"，加系列標示「{ta['series']}」（系列名小字＋第幾集標籤，每集同一個版型）" if ta.get("series") else ""))
                + f"。風格「{st}」：{((m.get('風格') or {}).get(st) or {}).get('說明', '')}；位置「{pos}」：{(m.get('位置') or {}).get(pos, '')}。"
                "動畫只能從 session.json 的 title_ids 挑範本做（用戶的片和客戶片只能用 title_ids_external），用到的 id 寫進 _ir/特效紀錄.json；"
                "背景用片頭真的會用的畫面，顏色字型跟這支片的字卡風格搭，兩行以上照 textcard.py 的行距。"
                "片名標題和字卡是兩回事：片名只在片頭出現一次，字卡不要再拿片名來做；片名要一直有動態（字進場、光掃過、底圖推進），不能淡入後就靜止（出片關卡會量）。"
                "特效紀錄那筆要加 \"片名\": true。"
                + ("**片名動畫要做成可以重複用的版型**：範本檔、字型、圖全部放 _ir/work/片名標題/，"
                   "片名、系列名、集數、背景畫面路徑、顏色、字型、位置寫在那裡的 設定.json，範本只從 設定.json 讀，不寫死這支片的絕對路徑；做法.md 寫怎麼重新輸出（一行指令）。"
                   if st == "系列第幾集" else "")
                + ("**這個系列做過，版型已經從上一集複製到 _ir/work/片名標題/**：先讀 做法.md，只改 設定.json 的片名、集數，背景換成這一集片頭的畫面，照做法重新輸出；"
                   "動畫、顏色、字型、位置都不准改，也不換範本。" if (SERIES_DIR / self.series_name() / "片名標題").is_dir() and self.series_name() else ""))

    def series_name(self):
        ta = (self.sess.get("cut_helper") or {}).get("title_anim")
        n = (ta.get("series_name") or "").strip() if isinstance(ta, dict) and ta.get("style") == "系列第幾集" else ""
        return re.sub(r'[\\/:*?"<>|]', "_", n)

    def series_seed(self):
        """這個系列做過：把上一集存的片名標題版型複製進這支片（程式做，不靠 AI 記）。回傳 True＝有沿用。"""
        n = self.series_name()
        src, dst = SERIES_DIR / n / "片名標題", self.folder / "_ir" / "work" / "片名標題"
        if not n or not src.is_dir():
            return False
        if not dst.is_dir():
            shutil.copytree(src, dst)
            self.say(f"[系列] 沿用「{n}」上一集的片名標題版型")
        return True

    def series_save(self):
        """片名標題做好、審過：存成這個系列的版型，下一集沿用。已經有的不覆蓋（第一次定下來的就是系列樣子）。"""
        n = self.series_name()
        src, dst = self.folder / "_ir" / "work" / "片名標題", SERIES_DIR / n / "片名標題"
        if not n or not src.is_dir() or not any(src.iterdir()):
            return
        try:
            if not dst.is_dir():
                shutil.copytree(src, dst)
                self.say(f"[系列] 存好「{n}」的片名標題版型，下一集會沿用")
            rec = SERIES_DIR / n / "做過的集數.json"
            done = json.loads(rec.read_text(encoding="utf-8")) if rec.is_file() else []
            ep = ((self.sess.get("cut_helper") or {}).get("title_anim") or {}).get("episode")
            done = [d for d in done if d.get("folder") != str(self.folder)] + [{"episode": ep, "title": self.title, "folder": str(self.folder)}]
            rec.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            self.say(f"[系列] 存版型失敗：{e!r}")


    def main_rule(self):
        """好幾份腳本時哪份是定稿"""
        ch = self.sess.get("cut_helper") or {}
        files = ch.get("script_files") or []
        main = ch.get("script_main")
        if main:
            rest = [x for x in files if x != main]
            return (f"- **定稿腳本是「{main}」**（使用者自己上傳指定的），只照這份剪；"
                    + (f"資料夾裡其他的（{'、'.join(rest)}）是舊版或參考資料，不要拿舊版的旁白、段落來用；"
                       "定稿寫「簡報 p.4」這類出處時，才去對應的參考檔找。\n" if rest else "\n"))
        if len(files) > 1:
            return ("- 資料夾裡有好幾份腳本、資料檔：檔名有「腳本」、修改時間最新（或檔名有 rev、版本號較大）的那份是定稿，只照它做；"
                    "其他（舊版腳本、訪綱、簡報）是參考資料，不要拿舊版的旁白來用；定稿寫「簡報 p.4」就去那份簡報的轉檔找第 4 頁。"
                    "在 _ir/背景備註.md 寫一行「這次用的定稿：檔名」給使用者確認。\n")
        return ""

    def docx_rule(self):
        """Word／PDF 腳本先轉成 .md。"""
        files = [self.folder / n for n in ((self.sess.get("cut_helper") or {}).get("script_files") or [])
                 if str(n).lower().endswith((".docx", ".pdf"))]
        out = []
        for f in files:
            if not f.is_file():
                continue
            try:
                import docx_script
                md = self.ir / "腳本轉檔" / (f.stem + ".md")
                if not md.is_file() or md.stat().st_mtime < f.stat().st_mtime:
                    md = docx_script.convert_to(f, self.ir / "腳本轉檔")
                out.append(f"{f.name} → {md}")
            except Exception as e:
                self.say(f"[Word 轉檔失敗] {f.name}：{e}")
        if not out:
            return self.main_rule()
        return self.main_rule() + ("- 使用者的 Word／PDF 腳本已經轉好，**讀轉好的 .md，不要自己開原檔**：" + "；".join(out) + "。"
                "表格一列＝一段，「影部：」是畫面、「聲部：」是聲音；聲部已經有旁白就照原句配音，不要改寫。"
                "［參考圖N：路徑］是客戶放的示意圖："
                "每張都用 Read 打開看，照圖找最像的素材鏡頭，**不要把參考圖直接放進成片**；"
                "那段素材裡真的沒有、一定要那張圖的內容，就重製（本機重做成 1080p 等級的畫面），並在 _ir/背景備註.md 寫哪一段是重製的、哪一段找不到對應畫面。"
                "［影片N：路徑］是客戶內嵌的影片、［影片連結：網址］是客戶指定的影片：先看懂內容，判斷是參考還是要剪進去的素材，判斷不了就當參考，寫進背景備註。"
                "這是客戶未公開素材：不要送 Gemini 這類免費、會拿去訓練的服務；"
                "要做圖生影片時，這台電腦有 Colab 雲端顯卡（雲端H3.py）就可以送，沒有就用本機。"
                + "\n")


    def checks(self):
        """要先給用戶看的項目。用戶自己給腳本就不審腳本；沒選字卡／特效就不做那一項（程式判斷，不靠 AI 記）。"""
        ch = self.sess.get("cut_helper") or {}
        want = ch.get("checkpoints") or []
        out = []
        if "腳本" in want and (self.is_news() or not (ch.get("script_files") or ch.get("script_audio"))):
            out.append("腳本")
        if "配音" in want and (ch.get("voice") or {}).get("type") == "AI 配音":
            out.append("配音")
        if "片名標題" in want and ch.get("title_anim"):
            out.append("片名標題")
        if "字卡" in want and ch.get("title_cards") not in (None, "不要字卡"):
            out.append("字卡")
        if "動畫特效" in want and ch.get("motion_fx") not in (None, "不要"):
            out.append("動畫特效")
        if want and (("腳本" in out and self.is_news()) or ch.get("source_urls")):
            out.append("素材")
        return out

    def is_news(self):
        """新聞、時事類才需要上網查證、核對來源、確認網路素材。"""
        ch = self.sess.get("cut_helper") or {}
        return ch.get("form") == "新聞快報" or "時事評論" in str(ch.get("no_footage_source") or "")


    def talk_cut(self):
        """用自己講話的素材剪、又沒給腳本：腳本＝剪哪裡、留哪裡，不幫他另外寫旁白"""
        ch = self.sess.get("cut_helper") or {}
        return bool(ch.get("has_footage") and not (ch.get("script_text") or ch.get("script_files") or ch.get("script_audio"))
                    and (ch.get("voice") or {}).get("type") == "用素材的原音" and not self.is_news())

    def script_prompt(self):
        if self.talk_cut():
            return ("\n現在是【前置作業：剪輯腳本】使用者用自己講話的素材剪，沒有另外給腳本；他要先看過成片會講什麼、配什麼畫面才開剪。這一輪**只寫剪輯腳本，不要剪片**。\n"
                    "先把素材逐字聽寫（聽寫用 core/engine/assets/transcribe.py），再寫到 _ir/審查/腳本.md。**全部用他的原話，不要幫他另寫旁白、不改說法、不加他沒講的事**。格式照這個（頁面會排成影部／聲部兩欄表格）：\n"
                    "・第一行寫「素材共多長 → 預計剪成多長」。只寫這一行，其他說明都放最後的附註。\n"
                    "・之後照成片的順序一段一段寫：第一行「【段名（0:00–0:08）】」（成片裡的時間），接著一行一種、開頭寫標籤："
                    "影部用「畫面：檔名 起–迄」（素材裡的時間，例：IMG_01.MP4 0:12–0:20）「字卡：」（畫面上出現的大字）；"
                    "聲部只寫成片會聽到的：「講話：他的原話」（知道是誰就寫名字或身分，例「牧師：」；同一段連成通順的一段，補好標點，不加引號、不逐句換行；聽錯的同音字照前後文改對，贅字直接不寫）、「配樂：哪一首或什麼感覺」。"
                    "每一段一定有畫面，加上講話或配樂。**段落裡不准寫「留」「剪掉」「原因」「贅字幾處」，也不准放任何解釋**：用戶要一眼看懂片子長什麼樣子。畫面一行一個鏡頭，括號裡最多 6 個字。段跟段之間空一行。\n"
                    "・最後寫「【附註】」，所有說明都放這裡，一行一筆「・」開頭、短句：先寫要他決定或確認的（最多 3 點），再寫拿掉的重要內容「・拿掉：檔名 起–迄 講什麼」（最多 8 點，零碎的不用列）。不用 Markdown 表格、#、**。寫完就結束這一輪。\n"
                    + ("・他有說想講什麼、從什麼角度切（session.json 的 talk_points）：照他的切點挑段落和排順序。\n" if (self.sess.get("cut_helper") or {}).get("talk_points") else "")
                    + (footage.note(self.folder) or f"素材資料夾：{self.folder}"))
        return ("\n現在是【前置作業：腳本】使用者要先看過腳本才開剪。這一輪**只寫腳本，不要剪片、不要配音、不要生成畫面**"
                         "（可以看素材、上網查資料）。把完整腳本寫到 _ir/審查/腳本.md，用用戶看得懂的白話，格式照這個（頁面會排成影部／聲部兩欄表格）：\n"
                         "・第一行寫預計長度。要用戶先知道的事（查不到的說法、待查）寫在最前面，最多 3 點，短句。\n"
                         "・之後每一段：第一行「【段名（0:00–0:08）】」，接著一行一種、開頭寫標籤：影部（看到的）用「畫面：」「字卡：」（畫面上出現的大字、標籤、資料來源），"
                         "聲部（聽到的）用「旁白：」「配樂：」「音效：」。每段一定有畫面和旁白，其他沒有就不寫；字幕＝旁白自動上，不另外寫。段跟段之間空一行。"
                         "畫面行不寫旁白、旁白行不寫畫面。\n"
                         "・資料來源放最後「【資料來源】」，一行一筆「・事實（來源：媒體 網址）」。不用 Markdown 表格、#、**。寫完就結束這一輪。\n"
                         + ("・這是新聞／時事類：旁白、字卡裡每一件事實都要真的用 WebFetch 打開網頁讀過，網址填你讀過的那一頁（不是首頁、不是搜尋結果頁）；"
                            "程式會一筆一筆打開網址核對，對不上的會標給使用者看。查不到出處的說法不要寫進旁白。\n"
                            "・除了網頁，也上 YouTube 找相關影片（新聞台報導、記者會、演講）：搜尋用 `yt-dlp \"ytsearch10:關鍵字\" --flat-playlist --print \"%(title)s | %(channel)s | %(url)s\"`；"
                            "要知道影片講什麼，用 `yt-dlp --skip-download --write-auto-subs --write-subs --sub-langs \"zh.*\" --sub-format vtt <網址>` 抓字幕來讀，不要整支下載。"
                            "從影片來的事實，來源寫「頻道名 YouTube 網址」；程式也會讀那支影片的字幕核對。\n" if self.is_news() else "")
                         + ("・使用者自己有給腳本（session.json 的 script_text、script_files、script_audio）：照他的內容、順序和觀點，不改說法、不加他沒講的事，只整理成上面的格式；"
                            "旁白盡量用他的原句。每一件事實幫他上網找出處放進【資料來源】，找不到出處的列在最前面「要用戶先知道的事」，不要自己改掉。\n")
                         + ("・使用者沒給腳本，但說了想講什麼、從什麼角度切（session.json 的 talk_points）：照他的切點和觀點寫，不換成你自己的角度；"
                            "內容從他的素材和參考網址找，他沒講到的細節可以補，但結論、立場照他的。\n"
                            if (self.sess.get("cut_helper") or {}).get("talk_points") else "")
                         + ("・使用者給了參考資料網址（session.json 的 source_urls）：每一個都要用 WebFetch 打開讀過（YouTube 用上面的 yt-dlp 抓字幕讀），"
                            "腳本內容優先從這些資料來，出處就寫這些網址；打不開、讀不到的列在最前面「要用戶先知道的事」。\n"
                            if (self.sess.get("cut_helper") or {}).get("source_urls") else "")
                         + f"・寫完照 {HERE / '寫稿審稿清單.md'} 逐條自審（B1–B14）再存檔；程式也會自動檢查 AI 腔開頭、預告式空話、中國用語、長度這些。\n"
                         + (footage.note(self.folder) or f"素材資料夾：{self.folder}"))


    def target_minutes(self):
        """session 的 length（15／30／60 秒、「2 分 30 秒」）→ 長度檢查的範圍（±20%）；AI 決定或整支就不檢查。"""
        t = str(self.sess.get("length") or "")
        m = re.search(r"(\d+(?:\.\d+)?)\s*分(?:\s*(\d+)\s*秒)?", t)
        sec = float(m.group(1)) * 60 + float(m.group(2) or 0) if m else None
        if sec is None:
            m = re.search(r"(\d+)\s*秒", t)
            sec = float(m.group(1)) if m else None
        return (sec / 60 * 0.8, sec / 60 * 1.2) if sec else None


    def same_as_given(self, script_md):
        """用戶貼的文字被 AI 幾乎原封不動當旁白（≥ 80% 一樣）＝用戶自己給的腳本。只是想法、大綱就會差很多。"""
        import difflib
        given = (self.sess.get("cut_helper") or {}).get("script_text") or ""
        norm = lambda t: re.sub(r"[\W_]", "", t)
        narr = "".join(re.findall(r"(?:旁白|字幕)[^：:\n]*[：:]\s*(.+)", script_md)) or script_md
        g, n = norm(given), norm(narr)
        if len(g) < 20 or not n:
            return False
        return difflib.SequenceMatcher(None, g, n).ratio() >= 0.8

    def pre_voice(self):
        """配音試聽：程式直接用 voice.py 念兩句（不經 AI），用戶聽完通過、換聲音、或存成我的聲音。"""
        import voice as V

        def save_ai(ai):
            self.sess.setdefault("cut_helper", {}).setdefault("voice", {})["ai"] = ai
            sp = self.ir / "session.json"
            full = json.loads(sp.read_text(encoding="utf-8"))
            full["cut_helper"] = self.sess["cut_helper"]
            sp.write_text(json.dumps(full, ensure_ascii=False, indent=1), encoding="utf-8")
        f, old, back, oops = self.cpdir / "配音.wav", self.cpdir / "_上一個配音.wav", None, ""
        while True:
            if back is not None and f.is_file():
                os.replace(f, old)
            self.set(stage="前置作業", pct=30, label="正在做配音試聽")
            for _try in range(2):
                r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "voice.py"), str(self.folder), "--sample"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   creationflags=0x08000000 if os.name == "nt" else 0)
                if (self.cpdir / "配音.wav").is_file():
                    break
                self.say("[配音試聽] 第一次失敗，再試一次：" + (r.stderr or "")[-400:])
            self.say("[配音試聽] " + (r.stdout or "")[-600:])
            if not f.is_file():
                err = next((l[7:] for l in (r.stdout or "").splitlines() if l.startswith("ERROR: ")), "配音試聽沒做出來")
                if back is not None and old.is_file():
                    save_ai(back)
                    os.replace(old, f)
                    os.utime(f)
                    back, oops = None, f"⚠ 剛剛換的沒做成：{err}。下面是原本的聲音"
                else:
                    (self.ir / "背景備註.md").open("a", encoding="utf-8").write(f"- 配音試聽：{err}\n")
                    return False
            else:
                oops = oops if back is None else ""
                old.unlink(missing_ok=True)
            ch = self.sess.get("cut_helper") or {}
            kind, label, *_ = V.pick_of(ch)
            lib = {"company": [{"key": k} for k in V.company_voices() if k not in ("女", "男")],
                   "mine": [{"name": k} for k in V.my_voices()]}
            opts = [{"pick": None, "label": "同一個聲音，只換情緒"}, {"pick": {"kind": "gemini"}, "describe": True, "label": "自己描述想要的聲音"}]
            opts += [{"pick": {"kind": "company", "key": c["key"]}, "label": "公司：" + c["key"]} for c in lib.get("company", [])]
            opts += [{"pick": {"kind": "mine", "name": m["name"]}, "label": "我的：" + m["name"]} for m in lib.get("mine", [])]
            opts += [{"pick": {"kind": "gemini"}, "gender": g, "tone": t, "label": f"{g}・{t}"}
                     for g in ("男聲", "女聲") for t in V.TONES]
            ref_note = ""
            try:
                rec = json.loads((self.ir / "配音紀錄.json").read_text(encoding="utf-8"))
                ref_note = (rec[-1].get("ref_note") or "") if rec else ""
            except Exception:
                pass
            if oops:
                label = f"{label}（{oops}）"
            elif ref_note:
                label = f"{label}（⚠ {ref_note}）"
            d = self.wait_reply("配音", "配音試聽好了，聽一下這個聲音可不可以",
                                cp_items=[{"name": "配音", "file": "配音.wav", "t": int(f.stat().st_mtime), "voice": label, "mood": V.mood_of(ch),
                                           "moods": list(V.MOODS), "can_save": kind != "company", "options": opts}])
            it = (d.get("items") or {}).get("配音") or {}
            if it.get("ok", d.get("ok")):
                return True
            ch_ = it.get("change") or {}
            back = dict((self.sess["cut_helper"].get("voice") or {}).get("ai") or {})
            ai = {**back, "platform": "Gemini"}
            if ch_.get("mood"):
                ai["mood"], ai["mood_note"] = ch_["mood"], ch_.get("mood_note") or None
            if ch_.get("pick"):
                ai["pick"] = {**ch_["pick"], **({"desc": ch_["desc"]} if ch_.get("desc") else {})}
            if ch_.get("gender"):
                ai["gender"], ai["tone"] = ch_["gender"], ch_.get("tone") or ai.get("tone")
            save_ai(ai)

    def sample(self, k):
        fs = [p for p in self.cpdir.glob(f"{k}.*") if p.suffix.lower() in SAMPLE_EXT]
        return max(fs, key=lambda p: p.stat().st_mtime) if fs else None

    def sample_how(self):
        return {"片名標題": "片名標題 → _ir/審查/片名標題.mp4：片頭 3～5 秒的片名動畫。" + self.title_how(),
                "字卡": "字卡 → _ir/審查/字卡.png：一張完整畫面（比例照 session.json），用腳本裡真的會出現的一句字卡文字（片中的重點、數字、段落小標，**不要拿片名來做**，片名是另一關），照頁面選的字卡風格和字型。",
                "動畫特效": "動畫特效 → _ir/審查/動畫特效.mp4：3～5 秒示範，照頁面選的動畫特效風格，用真的素材或腳本內容。"}


    MATERIAL_HOW = ("把剪片會用到、**不是使用者自己的素材**（新聞照片、網站／新聞截圖、政府公告截圖、YouTube 或新聞台影片片段、AI 示意圖）先準備好，放進 _ir/審查/素材/；"
        "影片片段只下載要用的那幾秒（yt-dlp --download-sections \"*開始-結束\"），每段 15 秒內。"
        "寫 _ir/審查/素材清單.json：[{\"file\": \"檔名\", \"type\": \"新聞照片／網站錄影／影片片段／AI 示意圖\", \"source\": \"來源網址（AI 示意圖寫 AI 生成）\", "
        "\"credit\": \"畫面上要標的來源，例：圖／民視新聞\", \"use\": \"用在腳本哪一段、配哪句旁白\"}]。"
        "照片截圖只挑評論需要的幾張，不拿來當封面主視覺；圖片來源要是你真的打開過的那一頁。完全不需要外部素材就寫 []。")



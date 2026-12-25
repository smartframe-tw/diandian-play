#!/usr/bin/env python3
"""對話模式：把要給用戶看、要問他的事，直接放到點點剪頁面上，他在頁面上按、打字或用講的回。

一律**背景執行**：用戶按了才會結束，最後印出「OK -> …」和接下來要做的事，AI 照著做就好。

  ~/diandian-muse/py ask_user.py "<素材資料夾>" 要審什麼                 印出這支片開剪前要給他看的東西、每一樣怎麼做（不用背景）
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 腳本                     _ir/審查/腳本.md 寫好後
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 素材                     _ir/審查/素材清單.json 寫好後
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 配音                     不用先做，程式自己念兩句給他試聽
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 樣張                     片名標題、字卡、動畫特效，做好一樣就跑一次
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 問題 --題 "…" --選 "A" --選 "B" [--說明 "…" 或 --檔 說明.md]
                                                                  其他任何要他決定、同意的事（要花錢、二選一、看剪輯預覽）
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 學習                     過案、finish.py 跑完後：等他按「越用越像你」
  ~/diandian-muse/py ask_user.py "<素材資料夾>" 對話已回 腳本 "他的原話"    他剛好在對話裡先講了可以，補登記
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import auto_run as A

SAMPLES = ("片名標題", "字卡", "動畫特效")


class Page(A.Run):
    """借背景總管的審查畫面用；AI 是外面這個對話，所以不能從這裡叫 AI"""

    def set(self, **kw):
        self.reviewed = list(dict.fromkeys((self.read_prog().get("reviewed") or []) + self.reviewed))
        super().set(**kw)

    def wait_reply(self, name, label, **show):
        """Muse：沒有頁面可以按。做好的東西由你傳到對話給他看，他回了再登記。"""
        fs = [str(self.cpdir / Path(str(x["file"]))) for x in show.get("cp_items") or [] if x.get("file")]
        if show.get("cp_text") is not None:
            fs = [str(self.cpdir / "腳本.md")]
        form = show.get("cp_form")
        names = [x.get("name") for x in show.get("cp_items") or []] or [name]
        self.set(stage="等你審", label=label)
        print(f"給用戶看 -> {label}")
        if form:
            print("在對話問他：" + str(form.get("title") or "") + ("\n" + form["text"] if form.get("text") else "") + "\n選項：" + "／".join(form.get("options") or []))
        for f in fs:
            print("傳給他：" + f)
        for x in show.get("cp_lint") or []:
            print("（寫稿檢查：" + str(x.get("text") or x.get("msg") or x) + "）")
        for x in show.get("cp_sources") or []:
            print("（來源核對：" + json.dumps(x, ensure_ascii=False) + "）")
        if name in ("腳本", "素材", "配音", "樣張"):
            print("他說可以，就登記他的原話（每一樣各跑一次）：")
            for n in (names if name == "樣張" else [name]):
                print(f'  ~/diandian-muse/py ask_user.py "{self.folder}" 對話已回 {n} "<他的原話>"')
            print("他要改：改好存回同一個檔，再跑一次這支給他看。")
        sys.exit(0)

    def ask(self, prompt):
        raise RuntimeError("對話模式不從這裡叫 AI")

    def todo(self):
        return [k for k in self.checks() if k not in self.reviewed]

    def passed(self, *names):
        self.reviewed = list(dict.fromkeys(self.reviewed + [n for n in names if n]))
        left = self.todo()
        self.set(stage="剪輯中" if not left else "前置作業", pct=5, phase="正式剪片" if not left else "前置作業",
                 label="都看過了，開始正式剪片" if not left else "收到，接著準備" + "、".join(left), pre_done=not left)
        print("OK -> 通過：" + "、".join(names))
        print("接下來：" + ("還有 " + "、".join(left) + " 要給他看，做法跑「要審什麼」" if left else "全部通過，開始正式剪片。腳本以 _ir/審查/腳本.md 為準（他可能直接改過字），不要再改內容"))

    def redo(self, what, notes):
        self.set(stage="前置作業", pct=5, label=f"收到你的意見，正在重做{what}")
        print(f"改 -> {what}：\n{notes}\n改好存回同一個檔，再跑一次 ask_user.py 給他看。")

    def start(self):
        self.cpdir.mkdir(parents=True, exist_ok=True)
        self.set(phase="前置作業", phases=["前置作業", "正式剪片"], paste=None)


def turn(folder):
    """同一支片排隊用的鎖；程式結束（或被關掉）系統會自己放開"""
    d = folder / "_ir" / "審查"
    d.mkdir(parents=True, exist_ok=True)
    f = open(d / "_排隊.lock", "a+")
    while True:
        try:
            if sys.platform == "win32":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            time.sleep(1)


def page_alive(folder):
    return False


def how(r):
    """開剪前要給他看什麼、每一樣怎麼做"""
    t = r.todo()
    if not t:
        print("沒有要先給他看的，直接剪。\n\n" + will_check(r))
        return
    r.start()
    r.set(stage="前置作業", pct=3, label=("先排好腳本給你看" if r.talk_cut() else "先寫腳本給你看") + "，你按通過才會開始剪" if "腳本" in t
          else "先做" + "、".join(t) + "給你看，你按通過才會開始剪")
    print("開剪前要先給他看：" + "、".join(t) + "。照順序做，做好一樣就用背景執行跑一次 ask_user.py；全部通過才能正式輸出（程式會擋）。\n")
    if "腳本" in t:
        print("== 腳本（做好跑：ask_user.py \"<素材資料夾>\" 腳本）" + r.script_prompt() + "\n")
    if "素材" in t:
        urls = (r.sess.get("cut_helper") or {}).get("source_urls") or []
        print("== 素材（做好跑：… 素材）\n" + r.MATERIAL_HOW + ("\n他給的參考網址用 url_shots.py 錄成捲動畫面放進清單：" + "、".join(urls) if urls else "") + "\n")
    if "配音" in t:
        print("== 配音（腳本通過後直接跑：… 配音，不用先做）\n")
    s = [k for k in SAMPLES if k in t]
    if s:
        h = r.sample_how()
        print("== 樣張（做好一樣就先跑一次：… 樣張，不要等全部做完）\n- " + "\n- ".join(h[k] for k in s))
    print("\n== 都通過、開剪之前先看\n" + will_check(r))


def will_check(r):
    """出片會查什麼（跟輸出前檢查、出片關卡同一份）：開剪前先給 AI，不要剪完才修"""
    import precheck
    return precheck.brief(r.sess.get("cut_helper") or {})


def script(r):
    f = r.cpdir / "腳本.md"
    if not f.is_file():
        sys.exit("還沒有 _ir/審查/腳本.md，先寫好再跑。做法跑「要審什麼」")
    import script_lint
    old = f.read_text(encoding="utf-8")
    mine = r.talk_cut() or bool((r.sess.get("cut_helper") or {}).get("script_text"))
    items = [] if r.talk_cut() else script_lint.lint(old, r.target_minutes())
    bad = [x for x in items if x["level"] == "擋"]
    tried = r.cpdir / "寫稿檢查_次數.txt"
    n = int(tried.read_text()) if tried.is_file() else 0
    if bad and not mine and n < 2:
        tried.write_text(str(n + 1))
        sys.exit("先修這幾項再給他看（只改這些地方和前後句）：\n" + script_lint.report(bad))
    show = {"cp_text": old, "cp_news": r.is_news(), "cp_sources": None, "cp_lint": [x for x in items if x["level"] in ("擋", "提醒", "資訊")]}
    if r.is_news():
        r.set(stage="前置作業", pct=20, label="正在一筆一筆打開資料來源核對")
        try:
            import source_check
            show["cp_sources"] = source_check.check_script(old)
        except Exception as e:
            print(f"（來源核對跑不了：{e}）")
    d = r.wait_reply("腳本", "腳本寫好了，看一下可不可以", **show)
    txt = (d.get("text") or "").strip()
    if txt and txt != old.strip():
        f.write_text(txt + "\n", encoding="utf-8")
        print("（他直接在頁面上改過字，_ir/審查/腳本.md 已經是他改好的版本，請重新讀。）")
    if d.get("ok"):
        return r.passed("腳本")
    note = (d.get("note") or "").strip()
    if d.get("research"):
        return r.redo("腳本", "要再上網查：" + (note or "還沒有出處、核對標 ⚠️／❌ 的說法") + "。真的打開網頁讀過才算；查不到的寫在最前面「要用戶先知道的事」")
    r.redo("腳本", note or "（沒寫原因）換一個寫法")


def materials(r):
    md, lst = r.cpdir / "素材", r.cpdir / "素材清單.json"
    try:
        items = [x for x in json.loads(lst.read_text(encoding="utf-8")) if isinstance(x, dict) and (md / Path(str(x.get("file", ""))).name).is_file()]
    except Exception:
        items = []
    if not items:
        print("沒有要確認的外部素材。")
        return r.passed("素材")
    try:
        import source_check
        chk = source_check.check_urls([x.get("source", "") for x in items if str(x.get("source", "")).startswith("http")])
    except Exception:
        chk = {}
    show = []
    for x in items:
        fn = Path(str(x["file"])).name
        ok, why = chk.get(x.get("source", ""), (None, "AI 生成，沒有來源網址" if "AI" in str(x.get("type", "")) else "沒附來源網址"))
        show.append({"name": fn, "file": "素材/" + fn, "t": int((md / fn).stat().st_mtime), "type": x.get("type", ""), "source": x.get("source", ""),
                     "credit": x.get("credit", ""), "use": x.get("use", ""), "src_ok": ok, "src_why": why})
    its = r.wait_reply("素材", "網路素材找好了，看一下能不能用", cp_items=show).get("items") or {}
    drop = [s["name"] for s in show if (its.get(s["name"]) or {}).get("drop")]
    if drop:
        (md / "_不用").mkdir(exist_ok=True)
        for n in drop:
            (md / n).replace(md / "_不用" / n)
        lst.write_text(json.dumps([x for x in items if Path(str(x["file"])).name not in drop], ensure_ascii=False, indent=1), encoding="utf-8")
        print("他拿掉、不要用的：" + "、".join(drop))
    bad = [f"- {s['name']}：{(its.get(s['name']) or {}).get('note') or '換一張更貼切的'}" for s in show
           if s["name"] not in drop and not (its.get(s["name"]) or {}).get("ok")]
    r.redo("素材", "\n".join(bad)) if bad else r.passed("素材")


def samples(r):
    todo = [k for k in SAMPLES if k in r.todo()]
    if not todo:
        return r.passed()
    fs = {k: v for k in todo for v in [r.sample(k)] if v}
    if not fs:
        sys.exit("還沒做：" + "、".join(todo) + "。放在 _ir/審查/，檔名就是那一樣的名字。做法跑「要審什麼」")
    want = list(fs)
    show = [{"name": k, "file": v.name, "t": int(v.stat().st_mtime)} for k, v in fs.items()]
    its = r.wait_reply("樣張", "樣張做好了，看一下風格對不對", cp_items=show).get("items") or {}
    ok = [k for k in want if (its.get(k) or {}).get("ok")]
    bad = [k for k in want if k not in ok]
    if ok:
        r.passed(*ok)
    if "片名標題" in ok:
        r.series_save()
    if bad:
        r.redo("樣張", "\n".join(f"- {k}：{(its.get(k) or {}).get('note') or '（沒寫原因）換一種風格'}" for k in bad)
               + "\n意見寫「換成效果字典的…（範本 F／FX 編號）」＝到特效庫找那個編號的 template.html 做，正式剪也用這一種。只重做這幾樣")


def question(r, a):
    text = a.說明 or (Path(a.檔).read_text(encoding="utf-8") if a.檔 else "")
    keep = {k: r.read_prog().get(k) for k in ("stage", "pct", "label")}
    d = r.wait_reply("問題", "有件事要你決定", cp_form={"title": a.題, "text": text, "options": a.選 or ["好，就這樣"], "note": True,
                                                "placeholder": "想補充、都不要、或有別的想法，寫在這裡（也可以按 🎤 用講的）"})
    if a.通過:
        r.passed(a.通過)
    r.set(stage=keep["stage"] if keep["stage"] not in (None, "等你審", "請回對話看一下") else "剪輯中", pct=keep["pct"] or 5, label="收到，AI 繼續做")
    print(f"OK -> 他選：{d.get('choice') or '（沒選，只寫了意見）'}" + (f"\n他寫：{d['note'].strip()}" if (d.get("note") or "").strip() else ""))


def learn(r):
    """完成頁按「越用越像你」：整理、看清單、送回報都在頁面上"""
    r.cpdir.mkdir(parents=True, exist_ok=True)
    st = A.learn_steps(r.folder)
    lst, out = r.cpdir / "學習清單.md", r.cpdir / "_送出全文.txt"
    step = r.read_prog().get("learn") or ""
    if not step:
        rp = r.cpdir / "學習_回覆.json"
        rp.unlink(missing_ok=True)
        r.set(can_learn=True)
        t0 = time.time()
        while not rp.is_file():
            time.sleep(3)
            if time.time() - t0 > 7200 or not page_alive(r.folder):
                print("他沒有按，頁面已經關了。不用再做什麼。")
                return
        r.set(stage="整理中", can_learn=False, learn="清單", label="正在整理這次學到的事")
        print(st["整理"] + "\n\n寫好再跑一次：ask_user.py \"<素材資料夾>\" 學習")
    elif step == "清單":
        if not lst.is_file():
            sys.exit("還沒有 _ir/審查/學習清單.md，先寫好")
        d = r.wait_reply("學習清單", "整理好了，看一下要不要照這樣記", cp_form=A.learn_form(lst.read_text(encoding="utf-8")))
        if d.get("choice") == "先不要記":
            r.set(stage="完成", learn="好了", label="完成！這次先不記。")
            print("OK -> 他說先不要記。到這裡就好。")
        elif (d.get("note") or "").strip():
            r.set(stage="整理中", label="照你的意見重新整理")
            print(st["重整"] + d["note"].strip() + "\n改好再跑一次：… 學習")
        else:
            out.unlink(missing_ok=True)
            r.set(stage="整理中", learn="存", label="記下來，下次剪得更像你")
            print("OK -> 他按了好。" + st["存"] + "\n做完再跑一次：… 學習")
    elif step == "存":
        if out.is_file():
            d = r.wait_reply("回報", "有幾件事可以回報給點點剪，看一下要不要送", cp_form=A.report_form(out.read_text(encoding="utf-8")))
            if d.get("choice") == "送出":
                print(f"OK -> 他按了送出。跑：~/diandian-muse/py \"{HERE / 'feedback.py'}\" --摘要 \"一句話\" --內容 \"{r.cpdir / '回報.md'}\" --資料夾 \"{r.folder}\" --送出")
            else:
                print("OK -> 他不要送，內容留在電腦就好。")
        r.set(stage="完成", learn="好了", label="完成！學到的都記好了，下一支會照著做。")
        print("到這裡就全部好了。")
    else:
        print("這支片已經整理過了。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("what", choices=["要審什麼", "腳本", "素材", "配音", "樣張", "問題", "學習", "對話已回"])
    ap.add_argument("more", nargs="*")
    ap.add_argument("--題", default="")
    ap.add_argument("--選", action="append")
    ap.add_argument("--說明", default="")
    ap.add_argument("--檔")
    ap.add_argument("--通過", help="他回答完就把這一樣（例如 配音）記成已通過")
    a = ap.parse_args()
    folder = Path(a.folder).resolve()
    if not (folder / "_ir" / "session.json").is_file():
        sys.exit(f"這個資料夾還沒有送出過點點剪：{folder}")
    if a.what not in ("要審什麼", "對話已回", "學習"):
        hold = turn(folder)
    r = Page(folder, 0)
    if a.what == "要審什麼":
        how(r)
    elif a.what == "腳本":
        r.start()
        script(r)
    elif a.what == "素材":
        r.start()
        materials(r)
    elif a.what == "配音":
        r.start()
        ok = r.pre_voice()
        if not ok:
            r.set(stage="剪輯中", label="AI 正在想配音要怎麼辦")
            print("配音試聽沒通過或沒做出來，原因在 _ir/背景備註.md。用「問題」問他要怎麼做，並加 --通過 配音，他回答後才能往下剪，例如：\n"
                  "… 問題 --題 \"配音要怎麼辦？\" --說明 \"<白話原因>\" --選 \"就用這個聲音\" --選 \"改用素材原音\" --選 \"先不要配音\" --通過 配音")
        else:
            r.passed("配音")
    elif a.what == "樣張":
        r.start()
        samples(r)
    elif a.what == "問題":
        if not a.題:
            sys.exit("要寫 --題")
        r.cpdir.mkdir(parents=True, exist_ok=True)
        question(r, a)
    elif a.what == "學習":
        learn(r)
    elif a.what == "對話已回":
        if len(a.more) < 2:
            sys.exit("要寫哪一樣、他的原話")
        r.cpdir.mkdir(parents=True, exist_ok=True)
        with open(r.ir / "背景備註.md", "a", encoding="utf-8") as f:
            f.write(f"- {a.more[0]}：用戶在對話裡回覆「{' '.join(a.more[1:])}」\n")
        r.passed(a.more[0])


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    main()

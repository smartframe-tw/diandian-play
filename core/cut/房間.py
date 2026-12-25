"""房間資料：用電腦版同一批程式產生 dd_report 要的 patch 和 files，和處理用戶的回答。用法在 backend/進度資料.md。"""
import json, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("DIANDIAN_HOME") or Path(__file__).resolve().parent)
sys.path.insert(0, str(ROOT / "core" / "cut"))
sys.stdout.reconfigure(encoding="utf-8")
F, WHAT = Path(sys.argv[1]).expanduser().resolve(), sys.argv[2]
CP, OUT = F / "_ir" / "審查", F / "_ir" / "房間"
MEDIA = {".mp4", ".mov", ".m4v", ".mts", ".mkv", ".webm", ".avi", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".wav", ".mp3", ".m4a", ".docx", ".pdf", ".txt", ".pptx"}


def give(ask=None, files=(), **patch):
    if ask:
        ask["id"] = f"{ask.get('type') or ask['kind']}{int(time.time())}"
        patch.update(stage="等你回答", ask=ask)
    print(json.dumps({"patch": patch, "files": [{"key": k, "path": str(p)} for k, p in files if p]}, ensure_ascii=False))


def stop(m):
    print("ERROR: " + m)
    sys.exit(1)


def load(p, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def dump(p, d):
    Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def run():
    import ask_user
    return ask_user.Page(F, 0)


def quiet(fn, *a):
    """核對程式會自己印訊息，不能混進要交出去的那一行 JSON"""
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a)


def pic(src, name, sec=0.3):
    OUT.mkdir(parents=True, exist_ok=True)
    o = OUT / name
    for ss in (sec, 0):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(ss), "-i", str(src), "-frames:v", "1", "-vf", "scale=640:-2", str(o)])
        if o.is_file():
            return o


def script_extra(it, files, i):
    """腳本：影部／聲部兩欄用的截圖、寫稿檢查、新聞類的來源核對"""
    import script_lint
    t, r = it["text"], run()
    it.update(news=r.is_news(), shots=[], lint=[] if r.talk_cut() else [x for x in script_lint.lint(t, r.target_minutes()) if x["level"] in ("擋", "提醒", "資訊")])
    if it["news"]:
        import source_check
        it["sources"] = quiet(source_check.check_script, t)
    seen = set()
    for n in re.findall(r"[^\s，。、：:；;「」『』（）()\[\]]+?\.(?:mp4|mov|m4v|mkv|webm|avi|mts|jpe?g|png|heic|webp)", t, re.I):
        src = next((p for p in F.rglob(n) if p.is_file()), None)
        if src and n not in seen and len(seen) < 40:
            seen.add(n)
            o = pic(src, f"截圖{len(seen)}.jpg")
            if o:
                files.append((f"ask.items.{i}.shots.{len(it['shots'])}.url", o))
                it["shots"].append({"name": n})


def voice_extra(it):
    import voice as V
    ch = (load(F / "_ir/session.json", {}) or {}).get("cut_helper") or {}
    kind, label, *_ = V.pick_of(ch)
    opts = [{"pick": None, "label": "同一個聲音，只換情緒"}, {"pick": {"kind": "gemini"}, "describe": True, "label": "自己描述想要的聲音"}]
    opts += [{"pick": {"kind": "mine", "name": n}, "label": "我的：" + n} for n in V.my_voices()]
    opts += [{"pick": {"kind": "gemini"}, "gender": g, "tone": t, "label": f"{g}・{t}"} for g in ("男聲", "女聲") for t in V.TONES]
    it.update(file="配音.wav", voice=label, mood=V.mood_of(ch), moods=list(V.MOODS), can_save=kind != "company", options=opts)


def material_items(items, files):
    import source_check
    md = CP / "素材"
    L = [x for x in load(CP / "素材清單.json", []) or [] if isinstance(x, dict) and (md / Path(str(x.get("file", ""))).name).is_file()]
    chk = quiet(source_check.check_urls, [x["source"] for x in L if str(x.get("source", "")).startswith("http")]) if L else {}
    for x in L:
        n = Path(str(x["file"])).name
        ok, why = chk.get(x.get("source", ""), (None, "AI 生成，沒有來源網址" if "AI" in str(x.get("type", "")) else "沒附來源網址"))
        files.append((f"ask.items.{len(items)}.{'video' if n.lower().endswith(('.mp4', '.mov', '.webm', '.m4v')) else 'image'}", md / n))
        items.append({"name": n, "group": "素材", **{k: x.get(k, "") for k in ("type", "source", "credit", "use")}, "src_ok": ok, "src_why": why})


def log_items(items, files):
    import log_restore as L
    vids = [(p.name, str(p)) for p in sorted(F.iterdir()) if p.suffix.lower() in (".mp4", ".mov", ".m4v", ".mts", ".mkv")]
    st = {}
    L.survey(vids, st)
    OUT.mkdir(parents=True, exist_ok=True)
    dump(OUT / "log.json", st)
    for i, g in enumerate(st.get("groups") or []):
        both = OUT / f"log{i}.jpg"
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "core/cut/log_restore.py"), "--圖", dict(vids)[g["sample"]], str(both), g["kind"]], capture_output=True)
        for k, x in (("before", "0"), ("image", "iw/2")):
            o = OUT / f"log{i}_{k}.jpg"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(both), "-vf", f"crop=iw/2:ih:{x}:0", str(o)])
            if o.is_file():
                files.append((f"ask.items.{len(items)}.{k}", o))
        items.append({"key": g["key"], "name": "灰灰的素材：" + g["名稱"], "label": g["名稱"], "group": "Log", "count": len(g["files"]), "sure": g["state"] == "sure", "kind": g["kind"], "options": g["options"]})


def before_cut():
    """dd.sh 給看 的內容，加上房間要的截圖、檢查結果、聲音選項、網路素材、Log 對照。還是同一個 ask、只問一次"""
    r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "core/muse.py"), "給看", str(F)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    line = next((x for x in r.stdout.splitlines() if x.startswith('{"patch"')), None)
    if not line:
        print(r.stdout.strip() or r.stderr[-500:])
        sys.exit(r.returncode)
    d = json.loads(line)
    ask, files = d["patch"]["ask"], [(x["key"], x["path"]) for x in d["files"]]
    for i, it in enumerate(ask["items"]):
        if it["name"] == "腳本" and it.get("text"):
            script_extra(it, files, i)
        if it["name"] == "配音":
            voice_extra(it)
    material_items(ask["items"], files)
    log_items(ask["items"], files)
    d["files"] = [{"key": k, "path": str(p)} for k, p in files]
    print(json.dumps(d, ensure_ascii=False))


def drive(url):
    import gdrive
    try:
        d = gdrive.listing(url, MEDIA)
    except gdrive.DriveError as e:
        stop(str(e))
    F.mkdir(parents=True, exist_ok=True)
    dump(F / "雲端清單.json", d)
    give({"kind": "素材", "type": "挑素材", "title": f"「{d['title']}」裡有這些，要用哪些？", "more": d["more"],
          "items": [{"id": x["id"] or str(i), "name": x["name"], "text": x["name"], "dir": x["dir"], "size": x["size"], "ok": x["ok"], "why": x.get("why", "")} for i, x in enumerate(d["files"])]})


def habits_info():
    import habits, style_lib
    d = {"habits": [], "checks": [], "tools": habits.tools_list(), "learned": []}
    if habits.MD.is_file():
        d["habits"] = [x.strip().lstrip("-*0123456789.、） ").strip() for x in habits.MD.read_text(encoding="utf-8").splitlines() if x.strip() and not x.lstrip().startswith("#")]
    for f in sorted(habits.CHK.glob("*.py")) if habits.CHK.is_dir() else []:
        d["checks"].append(check_name(f))
    files = []
    for i, x in enumerate(style_lib.list_all()):
        d["learned"].append({"kind": x["kind"], "name": x["name"], "summary": x["summary"], "url": ""})
        files.append((f"habits.learned.{i}.url", style_lib.LIB / x["kind"] / style_lib.safe(x["name"]) / x["preview"]))
    give(None, files, habits=d)


def check_name(f):
    m = re.search(r'^NAME\s*=\s*["\'](.+?)["\']', f.read_text(encoding="utf-8", errors="ignore"), re.M)
    return m.group(1) if m else f.stem


def habit(d):
    import habits, style_lib
    act, cat, n = d.get("動作"), d.get("類別"), str(d.get("名稱") or "").strip()
    if act == "整理這支":
        return print("照 做法 寫好 _ir/審查/學習清單.md，全文用 dd_report 放進 habits_todo（{\"text\":全文}），房間的「越用越像你」會給他看。先不要存")
    if act in ("照這樣記", "先不要記", "送出回報", "不送回報"):
        import auto_run
        w = str(d.get("內容") or "").strip()
        print("先把 habits_todo、report_todo 改成 null。")
        if act == "照這樣記" and w:
            return print(auto_run.learn_steps(F)["重整"] + w + "\n改好再放進 habits_todo 給他看一次")
        return print({"照這樣記": auto_run.learn_steps(F)["存"] + "\n有要回報的：把 _送出全文.txt 放進 report_todo 給他看；存好跑「習慣」寫回房間", "先不要記": "不要存，到這裡就好",
                      "送出回報": f"跑 feedback.py --摘要 \"一句話\" --內容 \"{CP / '回報.md'}\" --資料夾 \"{F}\" --送出", "不送回報": "不要送，內容留著就好"}[act])
    if act == "新增" and cat == "習慣" and n:
        habits.HOME.mkdir(parents=True, exist_ok=True)
        t = habits.MD.read_text(encoding="utf-8").rstrip() if habits.MD.is_file() else ""
        habits.MD.write_text((t + "\n" if t else "") + "- " + n + "\n", encoding="utf-8")
        return print("OK -> 加好了" + ("。已經超過 30 條，合併或刪掉最舊的" if len(habits.MD.read_text(encoding="utf-8").splitlines()) > habits.MAX_LINES else ""))
    if act == "新增" and cat == "自製工具":
        return print("要做一支工具：" + n)
    done = False
    if act == "刪掉" and cat == "習慣" and habits.MD.is_file():
        L = habits.MD.read_text(encoding="utf-8").splitlines()
        keep = [x for x in L if x.strip().lstrip("-*0123456789.、） ").strip() != n]
        done = len(keep) < len(L)
        habits.MD.write_text("\n".join(keep) + "\n", encoding="utf-8")
    elif act == "刪掉" and cat == "自動檢查":
        for f in list(habits.CHK.glob("*.py")):
            if check_name(f) == n:
                f.unlink()
                done = True
    elif act == "刪掉" and cat == "自製工具":
        f = habits.TOOLS / Path(n.split("：")[0]).name
        if f.is_file():
            f.unlink()
            done = True
    elif act == "刪掉" and cat == "學來的風格":
        done = style_lib.remove(d.get("kind") or "", n)
    elif act == "刪掉" and cat == "我的聲音":
        import voice
        voice.delete_voice(n)
        done = True
    print(("OK -> 刪掉了：" if done else "沒有找到，可能已經刪了：") + n + "。再跑「習慣」把新的清單寫回房間")


def take(p):
    d = load(p) or stop("讀不到回答")
    if d.get("種類") == "整理習慣":
        return habit(d)
    a = d.get("回覆") or {}
    its, note, todo = a.get("items") or {}, (a.get("note") or "").strip(), []
    CP.mkdir(parents=True, exist_ok=True)
    if a.get("picks") or not its:
        return print(("他說可以" if a.get("ok") else "他要改") + ("\n他寫：" + note if note else "") + ("\n勾選：" + "、".join(map(str, a.get("picks") or [])) if a.get("picks") else ""))
    sp, md = F / "_ir/session.json", CP / "素材"
    s, logs, drop = load(sp), {}, []
    for k, x in its.items():
        if x.get("text") is not None:
            f = CP / "腳本.md"
            t = x["text"].strip()
            if t and (not f.is_file() or t != f.read_text(encoding="utf-8").strip()):
                f.write_text(t + "\n", encoding="utf-8")
                print("他直接改過腳本，腳本.md 已經是他改好的版本，請重新讀")
        if "還原" in x:
            logs[x.get("key")] = x.get("種類") if x["還原"] else ""
        if x.get("drop"):
            drop.append(k)
        if x.get("save"):
            import voice
            print(voice.save_voice(F, x["save"]["name"], x["save"].get("mood") or "平靜")[1])
        c = x.get("change")
        if c:
            ai = {**((s["cut_helper"].get("voice") or {}).get("ai") or {}), "platform": "Gemini"}
            if c.get("mood"):
                ai["mood"], ai["mood_note"] = c["mood"], c.get("mood_note") or None
            if c.get("pick"):
                ai["pick"] = {**c["pick"], **({"desc": c["desc"]} if c.get("desc") else {})}
            if c.get("gender"):
                ai["gender"], ai["tone"] = c["gender"], c.get("tone") or ai.get("tone")
            s["cut_helper"].setdefault("voice", {})["ai"] = ai
            todo.append(f"{k}：聲音設定已經換好，重念試聽（voice.py \"<片>\" --sample）")
        if x.get("research"):
            todo.append(f"{k}：再上網查 " + (x.get("note") or "還沒有出處、核對標 ⚠️／❌ 的說法") + "，真的打開網頁讀過才算")
        elif x.get("note"):
            todo.append(f"{k}：{x['note']}")
        elif "drop" in x and not x.get("ok") and not x["drop"]:
            todo.append(f"{k}：換一張更貼切的")
    if logs:
        import log_restore as L
        s["cut_helper"]["log_restore"] = L.fields(load(OUT / "log.json", {}), logs)
    dump(sp, s)
    if drop:
        (md / "_不用").mkdir(parents=True, exist_ok=True)
        for n in drop:
            if (md / Path(n).name).is_file():
                (md / Path(n).name).replace(md / "_不用" / Path(n).name)
        dump(CP / "素材清單.json", [x for x in load(CP / "素材清單.json", []) if Path(str(x.get("file", ""))).name not in drop])
        print("他不要用的：" + "、".join(drop))
    if a.get("ok"):
        words = "可以" + ("；" + note if note else "")
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "core/muse.py"), "已看過", str(F), words], capture_output=True)
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "core/cut/ask_user.py"), str(F), "對話已回", "素材", words], capture_output=True)
        print("OK -> 全部通過，直接剪到成片，不要再問" + ("。剪的時候照他寫的做：\n- " + "\n- ".join(todo) if todo else ""))
    else:
        print("改 -> 只改這幾樣，改好跑「給看」再給他看一次：\n- " + "\n- ".join(todo or [note or "（沒寫原因）換一種做法"]))


DO = {"給看": before_cut, "習慣": habits_info}
if WHAT in DO:
    DO[WHAT]()
elif WHAT == "挑素材":
    drive(sys.argv[3])
elif WHAT == "收":
    take(sys.argv[3])
else:
    stop("不認得：" + WHAT)

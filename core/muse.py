# -*- coding: utf-8 -*-
"""點點剪指令。

  dd.sh 開始 <剪片單.txt> <素材檔或資料夾…>     建好這支片的資料夾、session.json，檢查畫質、聽寫、做素材總覽圖
  dd.sh 特效 …                                  動畫字卡、動畫特效、片名標題（看 core/cut/fx_render.py 開頭）
  dd.sh 給看 "<這支片的資料夾>"                  開剪前要用戶看的，全部合成一次給他看；少一樣、沒內容就不給送
  dd.sh 已看過 "<這支片的資料夾>" "<他的原話>"   他按了可以：一次登記全部通過
  dd.sh 出片 "<這支片的資料夾>"                  輸出前檢查 → 出審片版 → 出片關卡
  dd.sh 意見 "<這支片的資料夾>" <意見.txt>       記下用戶的審片意見，下一次出片版號才會往上加
  dd.sh 過案 "<這支片的資料夾>"                  輸出高畫質 → 出片關卡 → 收尾
  dd.sh 複製聲音 "<這支片的資料夾>"              用戶選了「複製我的聲音」：拿他傳的兩段錄音做（用他自己的 Gemini 金鑰）
  dd.sh 試配音 [聲音檔]                          金鑰接好後先念一句，確定能用；用安全連接的，把念好的那句給它
  dd.sh 金鑰                                    看 Gemini 金鑰設好沒有（只回有或沒有）
  dd.sh 模型 [壓縮檔]                            裝聽寫模型；下載不了時可以給模型壓縮檔
  dd.sh 自檢                                    裝好後的檢查，會真的剪一支 6 秒的測試片
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

CORE = Path(__file__).resolve().parent
ROOT = CORE.parent
CUT = CORE / "cut"
sys.path.insert(0, str(CUT))
FILMS = Path(os.environ.get("DIANDIAN_FILMS") or ROOT / "影片")
VIDEO = {".mp4", ".mov", ".m4v", ".mts", ".mkv", ".webm", ".avi", ".3gp"}
PHOTO = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac"}
SCRIPT = {".docx", ".pdf", ".txt", ".md"}
SLIDE = {".pptx", ".ppt", ".key", ".odp"}
FONT = {".ttf", ".otf", ".ttc"}
SUB_FRAME = {"直式 9:16": (1080, 1920, 7.5), "正方形 1:1": (1080, 1080, 5.0), "橫式 16:9": (1920, 1080, 4.6)}


def stop(m):
    print("ERROR: " + m, flush=True)
    sys.exit(1)


def py(*a, **k):
    return subprocess.run([sys.executable, "-X", "utf8", *map(str, a)], **k)


def live(*a, cwd=None):
    """跑一支程式，邊跑邊印它的訊息，回傳結束代碼。"""
    p = subprocess.Popen([sys.executable, "-u", "-X", "utf8", *map(str, a)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    for ln in p.stdout:
        print(ln, end="", flush=True)
    return p.wait()


def out(*a):
    return subprocess.run([str(x) for x in a], capture_output=True, text=True, encoding="utf-8", errors="replace")


def read(p, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def sheet(f):
    """【點點剪 …】後面那一段 JSON。貼上時前後多了字、多了 ``` 都沒關係。"""
    t = Path(f).read_text(encoding="utf-8-sig")
    m = re.search(r"【點點剪\s*([^】]*)】", t)
    dec, i = json.JSONDecoder(), t.find("{")
    while i >= 0:
        try:
            d = dec.raw_decode(t[i:])[0]
            if isinstance(d, dict):
                return (m[1].strip() if m else ""), d
        except ValueError:
            pass
        i = t.find("{", i + 1)
    stop(f"{f} 裡讀不到資料，可能沒有貼完整。請用戶回房間再按一次複製，整段貼上")


def fill(ch):
    """選項換成確定的數字和做法：字幕像素、字卡最小字級、色調濾鏡、轉場做法、能用的特效範本。"""
    import look_map
    import style_lib
    w, h, base = SUB_FRAME.get(ch.get("ratio") or "", SUB_FRAME["直式 9:16"])
    sub = ch.get("subtitles") if isinstance(ch.get("subtitles"), dict) else None
    if sub and sub.get("on"):
        pct, pos = sub.get("size_pct") or 100, sub.get("pos_from_top") or 70
        sub["px"] = {"畫面": f"{w}x{h}", "字級": round(w * base / 100 * pct / 100), "字幕中心離上緣": round(h * pos / 100), "算法": f"畫面寬{w} × {base}% × {pct}%"}
    if ch.get("title_cards") and ch["title_cards"] not in ("不要字卡", "不要"):
        fs = ((sub or {}).get("px") or {}).get("字級") or round(w * base / 100)
        ch["title_cards_px"] = {"字幕字級": fs, "角落小標題最小字級": round(fs * 1.4), "中間大字卡最小字級": round(fs * 2.2)}
    ch.update(look_map.resolve(ch))
    lr = style_lib.resolve(ch)
    if lr:
        ch.update(lr)
    if not isinstance(ch.get("log_restore"), dict) or "groups" not in ch["log_restore"]:
        ch["log_restore"] = {"groups": []}
    return ch


def dims(f):
    r = out("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", f)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return {"秒": float(d.get("format", {}).get("duration") or 0), "寬": v.get("width"), "高": v.get("height"),
            "聲": any(s.get("codec_type") == "audio" for s in d.get("streams", []))}


def new_film(ch, title):
    import footage
    title = re.sub(r'[\\/:*?"<>|]', "_", title).strip() or "我的影片"
    base, n = footage.safe_name(title) or "我的影片", 2
    name = base
    while (FILMS / name).exists():
        name = f"{base} {n}"
        n += 1
    f = FILMS / name
    (f / "_ir" / "work").mkdir(parents=True)
    ch["title"], ch["folder"] = name, str(f)
    return f


def save_session(f, ch):
    s = {"cut_helper": ch, "title": ch["title"], "stage": "剪片小幫手已送出", "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
    for k in ("length", "mood", "track"):
        if ch.get(k):
            s[k] = ch[k]
    write(f / "_ir" / "session.json", s)
    write(f / "_ir" / "進度.json", {"mode": "對話", "stage": "準備中", "pct": 0, "title": ch["title"], "page_review": True, "sent_at": ch.get("sent_at") or "", "label": "開始"})


def sent_place(d):
    """房間寫的「一起傳的檔案」：檔名 → 放到這支片資料夾裡的哪裡。只收資料夾裡面的相對位置。"""
    got = {}
    for x in d.get("一起傳的檔案") or []:
        to = Path(str((x or {}).get("放到") or ""))
        if x.get("檔名") and to.parts and not to.is_absolute() and ".." not in to.parts and ":" not in str(to):
            got[Path(str(x["檔名"])).name] = to
    return got


def start(a):
    if len(a) < 1:
        stop('用法：dd.sh 開始 <剪片單.txt> <素材檔或資料夾…>')
    kind, d = sheet(a[0])
    ch = d.get("cut_helper") if isinstance(d.get("cut_helper"), dict) else d
    if "意見" in kind or "過案" in kind or "form" not in ch:
        stop(f"這不是剪片單（{kind or '沒有標題'}）。意見用 dd.sh 意見，過案用 dd.sh 過案")
    place, clone = sent_place(d), d.get("複製聲音") if isinstance(d.get("複製聲音"), dict) else None
    ch.setdefault("sent_at", time.strftime("%Y/%m/%d %H:%M:%S"))
    files = []
    for x in map(Path, a[1:]):
        if x.is_dir():
            files += [p for p in sorted(x.rglob("*")) if p.is_file() and not p.name.startswith((".", "_"))]
        elif x.is_file():
            files.append(x)
        else:
            stop(f"找不到素材：{x}")
    media = [p for p in files if p.suffix.lower() in VIDEO | PHOTO and p.name not in place]
    if ch.get("has_footage") and not media:
        stop("用戶選了「有素材」，但沒有給影片或照片。請他傳到對話，或給雲端硬碟連結（知道連結的人都能看），下載好再跑一次")
    f = new_film(ch, str(ch.get("title") or (Path(ch["script_files"][0]).stem if ch.get("script_files") else "") or "我的影片"))
    scripts, slides, bad, voice, songs, fonts = [], [], [], [], [], []
    rec = (ch.get("voice") or {}).get("type") == "我自己錄"
    for p in files:
        e, to = p.suffix.lower(), f
        if p.name in place:      # 用戶在房間說好用途的，照他說的放；不是素材
            to = f / place[p.name]
            top = place[p.name].parts[-1]
            if e in AUDIO and "配樂" in top:
                songs.append(p.name)
            elif e in AUDIO and "配音" in top and not clone:
                voice.append(p.name)
            elif e in SLIDE or "簡報" in top:
                slides.append(p.name)
            elif e in FONT:
                fonts.append(p.name)
            elif e in SCRIPT:
                scripts.append(p.name)
        elif e in AUDIO:
            to = f / "_ir" / "配音_自己錄" if rec and not voice else f / "配樂_自己上傳"
            (voice if rec and not voice else songs).append(p.name)
        elif e in FONT:
            to = f / "_ir" / "字型"
            fonts.append(p.name)
        elif e in SLIDE:
            to = f / "簡報"
            slides.append(p.name)
        elif e in SCRIPT:
            scripts.append(p.name)
        elif p.name == ch.get("tone_ref"):
            to = f / "_ir" / "色調參考"
        elif p.name in ((ch.get("animation") or {}).get("my_style_refs") or []):
            to = f / "_ir" / "動畫風格參考"
        elif e not in VIDEO | PHOTO:
            continue
        to.mkdir(parents=True, exist_ok=True)
        q, n = to / p.name, 2
        while q.exists():
            q = to / f"{p.stem}_{n}{p.suffix}"
            n += 1
        if e in (".heic", ".heif"):
            q = q.with_suffix(".jpg")
            if out("ffmpeg", "-nostdin", "-y", "-v", "error", "-i", p, "-frames:v", "1", "-q:v", "2", q).returncode or not q.is_file():
                bad.append(p.name + "（HEIC 轉不了，請用戶改傳 JPG）")
            continue
        shutil.copy2(p, q)
        if e in VIDEO | PHOTO and to == f and not (dims(q) or {}).get("寬"):
            bad.append(p.name + "（打不開）")
            q.unlink()
    if voice:
        ch["voice"]["file"] = voice[0]
    if songs and ch.get("music_source") == "上傳自己的音樂":
        ch["music_upload"] = songs[0]
    if scripts:
        ch["script_files"] = scripts
    if isinstance(ch.get("slides"), dict) and slides:
        ch["slides"]["files"] = slides
    save_session(f, fill(ch))
    if clone:
        write(f / "_ir" / "複製聲音.json", clone)
    py(CUT / "ddrender.py", "--init", f, stdout=subprocess.DEVNULL)
    print(f"OK -> {f}")
    if clone:
        print(f'用戶要複製自己的聲音「{clone.get("名字")}」：確認他有 Gemini 金鑰（dd.sh 金鑰），再跑 dd.sh 複製聲音 "{f}"，念一句給他聽，他說像才往下')
    lost = [n for n in place if n not in {p.name for p in files}]
    if lost:
        print("用戶說會一起傳、但還沒收到：" + "、".join(lost) + "。請他傳來再跑一次開始")
    if bad:
        print("這幾個素材用不了，跟用戶說：" + "、".join(bad))
    missing = [n for n, ok in (("自己錄的聲音檔", not rec or voice), ("自己的配樂", ch.get("music_source") != "上傳自己的音樂" or songs),
                               ("色調參考圖", not ch.get("tone_ref") or (f / "_ir" / "色調參考").is_dir()), ("簡報檔", not isinstance(ch.get("slides"), dict) or "上傳" not in str(ch["slides"].get("source")) or slides)) if not ok]
    if missing:
        print("用戶選了但還沒傳：" + "、".join(missing) + "。請他傳來，放進這支片的資料夾")
    scan(f, ch)


def scan(f, ch):
    """AI 開剪前要看的：畫質、剪點、逐字稿、總覽圖。跑過的不重跑。"""
    vids = [p for p in f.iterdir() if p.suffix.lower() in VIDEO]
    if ch.get("has_footage"):
        if vids:
            print("檢查畫質（失焦、太晃的秒數會標出來）…", flush=True)
            py(CUT / "qc_focus_shake.py", f, stdout=subprocess.DEVNULL)
            py(CUT / "src_cuts.py", f, stdout=subprocess.DEVNULL)
            if any((dims(v) or {}).get("聲") for v in vids):
                print("聽寫素材裡的講話（這台沒有顯卡，大約是素材長度的一到兩倍時間）…", flush=True)
                r = py(CORE / "engine" / "assets" / "transcribe.py", f, "--all", capture_output=True, text=True, encoding="utf-8", errors="replace")
                print("  " + ((r.stdout.strip().splitlines() or ["聽寫沒有跑成：" + r.stderr[-300:]])[-1]))
        r = py(CUT / "overview.py", f, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("素材總覽圖（先看這幾張）：\n" + r.stdout.strip())
        for t in sorted((f / "_ir").glob("*.transcript.json")):
            print("逐字稿：" + str(t))
    print("\n接下來：讀 core/cut/SESSION_FORMAT.md 和 core/cut/剪法.md 裡這種片型那一段，再跑\n"
          f'  ~/diandian-muse/py ask_user.py "{f}" 要審什麼')


LOOK = {"預覽片": (".mp4",), "腳本": (".md", ".txt"), "片名標題": (".mp4", ".png"), "字卡": (".png", ".jpg", ".mp4"), "動畫特效": (".mp4", ".png"), "配音": (".wav", ".mp3", ".m4a")}


SCRIPT_FORM = """每一段照這樣寫，段跟段空一行：
【開場（0:00–0:08）】
畫面：看到什麼（用素材就寫檔名和秒數）
字卡：畫面上的大字（沒有就不寫）
旁白：講的話（用他原本的聲音就寫「講話：」或名字）
配樂：…
音效：…"""


def script_bad(t):
    """腳本要分段、分影部和聲部，房間才排得成兩欄（跟電腦版一樣）。回傳哪裡不對，沒問題就是空的。"""
    t = re.sub(r"[*#`]", "", t)
    segs, out, cur = [], [], None
    for ln in t.splitlines():
        m = re.match(r"\s*【(.+)】\s*$", ln)
        if m:
            cur = [m[1], []]
            segs.append(cur)
        elif cur:
            cur[1].append(ln)
        else:
            out.append(ln)
    tag = lambda L, k: any(re.match(rf"\s*({k})[^：:\n]{{0,6}}[：:]", x) for x in L)
    see = [s for s in segs if tag(s[1], "畫面")]
    if not see:
        return "沒有分段，也沒有分影部、聲部"
    if tag(out, "旁白|畫面"):
        return "旁白或畫面寫在段落外面，要拆進每一段"
    hear = r"\s*(?!畫面|字卡|字幕|備註|說明)[A-Za-z\u4e00-\u9fff][^：:\n]{0,14}[：:]\s*\S"
    no = [s[0] for s in see if not any(re.match(hear, x) for x in s[1])] + [s[0] for s in segs if s not in see and tag(s[1], "旁白")]
    return "這幾段少了畫面或聲音：" + "、".join(no) if no else ""


def style_check(f, files):
    """選了「做成動畫」：樣張跟他選的畫風圖比過、登記過才准給用戶看（跟電腦版同一支 style_ref.py）。"""
    import style_ref
    mine = [Path(x["path"]) for x in files if Path(x["path"]).suffix.lower() in (".png", ".jpg", ".mp4")]
    bad = style_ref.check(f, files=mine) if mine else []
    if bad:
        stop("還不能給用戶看：" + bad[0])


def look(a):
    """印出 dd_report 要用的內容：一個 ask，裡面每一樣都有真的東西。缺一樣就停，不准拿空的去問用戶。"""
    f = plan(a[0])
    ch = read(f / "_ir" / "session.json")["cut_helper"]
    want = [k for k in ch.get("checkpoints") or [] if k in LOOK]
    if (ch.get("voice") or {}).get("type") != "AI 配音":
        want = [k for k in want if k != "配音"]
    if ch.get("title_cards") in ("不要字卡", "不要"):
        want = [k for k in want if k != "字卡"]
    if ch.get("motion_fx") in ("不要", "不要動畫"):
        want = [k for k in want if k != "動畫特效"]
    if not want:
        return print("不用給他看，直接剪到成片")
    items, files, lack = [], [], []
    if (f / "_ir" / "審查" / "預覽片.mp4").is_file():      # 先剪了一版預覽：放最前面，跟其他樣一起給他看
        want = ["預覽片", *want]
    for k in want:
        hit = next((p for e in LOOK[k] for p in [f / "_ir" / "審查" / (k + e)] if p.is_file() and p.stat().st_size > (20 if e in (".md", ".txt") else 2000)), None)
        if not hit:
            lack.append(f"{k}（放 _ir/審查/{k}{LOOK[k][0]}）")
        elif hit.suffix in (".md", ".txt"):
            t = hit.read_text(encoding="utf-8-sig").strip()
            bad = script_bad(t) if k == "腳本" else ""
            if bad:
                stop(f"腳本還不能給用戶看：{bad}。{SCRIPT_FORM}")
            items.append({"name": k, "text": t})
        else:
            kind = "video" if hit.suffix == ".mp4" else "audio" if hit.suffix in (".wav", ".mp3", ".m4a") else "image"
            files.append({"key": f"ask.items.{len(items)}.{kind}", "path": str(hit.resolve())})
            items.append({"name": k})
    if lack:
        stop("還不能給用戶看，這幾樣還沒做好：" + "、".join(lack) + "。全部做好再一次給他看，不要一樣一樣問")
    style_check(f, files)
    n = len(list((f / "_ir" / "審查").glob("問過_*.json"))) + 1
    d = {"patch": {"stage": "等你回答", "label": "開剪前請你看一次", "ask": {"id": f"開剪前{n}", "kind": "開剪前確認", "title": "開剪前看一次，按一次就好", "items": items}}, "files": files}
    write(f / "_ir" / "審查" / f"問過_{n}.json", d)
    print("把這一段原封不動給 dd_report（補上 job_id）：")
    print(json.dumps(d, ensure_ascii=False))


def seen_all(a):
    if len(a) < 2 or not a[1].strip():
        stop('用法：dd.sh 已看過 "<這支片的資料夾>" "<他的原話，按「可以」就寫：可以>"')
    f = plan(a[0])
    if not list((f / "_ir" / "審查").glob("問過_*.json")):
        stop("還沒有給他看過（dd.sh 給看），不能登記通過")
    for k in read(f / "_ir" / "session.json")["cut_helper"].get("checkpoints") or []:
        py(CUT / "ask_user.py", f, "對話已回", k, a[1], stdout=subprocess.DEVNULL)
    print("✓ 全部登記通過，直接剪到成片，不要再問")


def plan(f):
    f = Path(f).resolve()
    if not (f / "_ir" / "session.json").is_file():
        stop(f"這不是點點剪的片子資料夾：{f}")
    return f


def result(f):
    d = read(f / "_ir" / "成片.json", {})
    v = Path(d.get("video") or "")
    if not v.is_file():
        stop("沒有輸出影片")
    return v, d.get("srt")


def gate(f):
    v, srt = result(f)
    print("出片關卡…", flush=True)
    return v, srt, live(CUT / "gate.py", v, *(["--srt", srt] if srt else ["--無字幕參數"]), "--session", f / "_ir" / "session.json", cwd=str(f))


def for_room(patch, files):
    print("\n把這一段原封不動給 dd_report（補上 job_id），房間就會自己顯示：")
    print(json.dumps({"patch": patch, "files": [{"key": k, "path": str(Path(p).resolve())} for k, p in files if p and Path(p).is_file()]}, ensure_ascii=False))


def render(a):
    f = plan(a[0])
    import plan_check
    bad = plan_check.check(f)
    if bad and "--照出" not in a:
        print(plan_check.report(bad))
        print("ERROR: 輸出前檢查沒過，還沒有輸出。照上面改 _ir/work/成片清單.json 再跑。\n真的有理由不能改，加 --照出，並把原因跟用戶說。")
        sys.exit(1)
    if live(CUT / "ddrender.py", f):
        sys.exit(1)
    v, srt, rc = gate(f)
    import face_cover
    cover = face_cover.check(f)
    for x in cover:
        print("  ✗ " + x)
    rc = rc or bool(cover)
    print(f"\n成片：{v}" + (f"\n字幕：{srt}" if srt else ""))
    if rc:
        print("ERROR: 出片關卡有 ✗。修到過才能給用戶，沒改到的鏡頭不會重做。改兩次還過不了，就跟用戶說清楚卡在哪一項，讓他決定。")
        sys.exit(1)
    print("✓ 出片關卡通過。自己先抽幾格看過，沒問題再放進房間；有 △ 的寫進 did 跟他講。")
    r = py(CUT / "審片資料.py", v, f, capture_output=True, text=True, encoding="utf-8", errors="replace")
    data = f / "_ir" / f"審片資料_{v.stem}.js"
    if r.returncode or not data.is_file():
        print("△ 審片用的波形和字幕資料沒算出來，還是可以審：" + (r.stderr or r.stdout)[-300:])
    m = re.search(r"_v(\d+)$", v.stem)
    for_room({"stage": "等你審片", "pct": 100, "label": "剪好了，請看影片", "ask": None, "error": "", "video_version": int(m[1]) if m else 1}, [("video_url", v), ("review_url", data)])


def seen(f, name):
    p = f / "_ir" / "看過的版本.json"
    d = read(p, [])
    write(p, list(dict.fromkeys((d if isinstance(d, list) else []) + [name])))


def notes(a):
    if len(a) < 2:
        stop('用法：dd.sh 意見 "<這支片的資料夾>" <意見.txt>')
    f = plan(a[0])
    kind, d = sheet(a[1])
    v, _ = result(f)
    stem = v.stem
    k = re.fullmatch(r"(.+)_v(\d+)", stem)
    if k and str(d.get("看的版本") or "").isdigit() and int(d["看的版本"]) != int(k[2]):
        print(f"注意：他看的是 v{d['看的版本']}，最新的是 v{k[2]}")
        stem = f"{k[1]}_v{d['看的版本']}"
    src = f / f"{stem}.mp4"
    if d.get("修改清單") and src.is_file():      # 房間審片頁送來的完整資料：寫成跟電腦版一樣的清單、畫記圖、改好的字幕，輸出前會一條一條查
        jf = f / "_ir" / "work" / "送出的意見.json"
        write(jf, d)
        if live(CUT / "審片資料.py", "--意見", jf, src):
            sys.exit(1)
        seen(f, stem)
        return print("照上面的清單逐條改 _ir/work/成片清單.json，改完跑 dd.sh 出片。做了什麼、沒做到的原因，一條一條寫進 dd_report 的 did。")
    lines = [f"- {x.get('秒', '')} 秒：{x.get('要改什麼', '')}" + (f"（圈起來的位置：{x['圈起來的位置']}）" if x.get("圈起來的位置") else "") for x in d.get("意見") or []]
    if not lines:
        stop("這份意見是空的。用戶沒標修改就送出＝可以了，跑 dd.sh 過案")
    p = f / "_審片意見" / stem
    p.mkdir(parents=True, exist_ok=True)
    (p / "修改清單.md").write_text(f"# {stem} 的修改\n" + "\n".join(lines) + "\n", encoding="utf-8")
    seen(f, stem)
    print(f"記下 {len(lines)} 條：{p / '修改清單.md'}\n" + "\n".join(lines))
    print("逐條改 _ir/work/成片清單.json（字、時間、疊圖、配樂…），改完跑 dd.sh 出片。每一條都要跟用戶交代做了什麼；沒做到的寫原因。")


def approve(a):
    f = plan(a[0])
    v, _ = result(f)
    seen(f, v.stem)
    import quality
    if not quality.is_full(v):
        if live(CUT / "ddrender.py", f, "--final"):
            sys.exit(1)
    v, srt, rc = gate(f)
    if rc:
        stop(f"高畫質版的出片關卡有 ✗，先修好再跑一次：{v}")
    print(f"✓ 高畫質成片：{v}" + (f"\n字幕：{srt}" if srt else ""), flush=True)
    for_room({"stage": "完成", "pct": 100, "label": "高畫質做好了", "ask": None, "error": ""}, [("final_url", v), ("final_srt", srt)])
    if live(CUT / "finish.py", v) == 3:
        print("（影片已經可以傳給用戶。上面那段「越用越像你」做完再跑一次 dd.sh 過案，就會清掉暫存。）")


def clone_me(a):
    if not a:
        stop('用法：dd.sh 複製聲音 "<這支片的資料夾>"')
    import voice
    f = plan(a[0])
    c = read(f / "_ir" / "複製聲音.json")
    if not c:
        stop("這支片沒有選「複製我的聲音」")
    try:
        for part, k in (("source", "聲音檔"), ("consent", "同意聲明檔")):
            hit = next((p for p in f.rglob(Path(str(c.get(k) or "?")).name) if p.is_file()), None)
            if not hit:
                stop(f"找不到{k}：{c.get(k)}。請用戶傳來，放進 {f / '_ir' / '配音_自己錄'}")
            print(f"{k}：{voice.take_recording(part, hit.read_bytes())} 秒", flush=True)
        name = voice.clone_voice(c.get("名字"))
    except voice.Fail as e:
        stop(str(e))
    s = read(f / "_ir" / "session.json")
    s["cut_helper"]["voice"].setdefault("ai", {})["pick"] = {"kind": "mine", "name": name}
    write(f / "_ir" / "session.json", s)
    print(f'✓ 做好了：{name}。接著念一句給用戶聽：~/diandian-muse/py voice.py "{f}" --sample')


def key(_):
    import voice
    if voice.has_key():
        print("有")
    elif voice.linked():
        print("有（在你的安全連接裡：配音時跑 voice.py，它會印出設定，你用連接配好再加 --配好的檔 收進來）")
    else:
        print("沒有。用你的安全連接（連接器）讓用戶自己貼金鑰，不要貼在對話、不要存成檔案；接好用它念一句，再跑：dd.sh 試配音 <那句的聲音檔>")
        sys.exit(1)


def try_key(a):
    """接好後先念一句，確定真的能用；大約花 0.05 元。給聲音檔＝用安全連接念的那一句。"""
    import voice
    to = ROOT / "自檢" / "試配音.wav"
    to.parent.mkdir(exist_ok=True)
    if a:
        d = dims(a[0])
        if not d or d["秒"] < 1:
            stop("這個聲音檔打不開或沒有聲音，用連接重念一次")
        write(voice.LINK, {"試念過": time.strftime("%Y-%m-%d %H:%M"), "說明": "金鑰在 Muse 的安全連接裡，這裡沒有金鑰"})
        return print(f"✓ AI 配音可以用（念了 {d['秒']:.1f} 秒）。把這個聲音檔傳給用戶聽，他聽得到才算好")
    if not voice.has_key():
        stop("這台沒有金鑰檔：用你的安全連接念一句「" + voice.TRY_TEXT + "」（聲音 Leda），再跑 dd.sh 試配音 <聲音檔>")
    try:
        voice.load_key()
        voice.gemini_direct(voice.TRY_TEXT, to, "Leda", voice.with_mood(voice.BASE_TONE, "平靜"), 1, None, 2)
    except voice.ApiError as e:
        stop(voice.plain_error(e))
    except voice.Fail as e:
        stop(str(e))
    d = dims(to)
    if not d or d["秒"] < 1:
        stop("Google 有回應，但沒有聲音，再跑一次")
    print(f"✓ AI 配音可以用（念了 {d['秒']:.1f} 秒）：{to}\n把這個聲音檔傳給用戶聽，他聽得到才算好")


def model(a):
    """聽寫模型 small：4 核、沒顯卡也跑得動。先從官方位置下載；公司網路擋住時換鏡像檔也行（放好就不再下載）。"""
    try:
        from faster_whisper import WhisperModel, download_model
    except ImportError as e:
        stop(f"語音辨識套件沒裝好（{e}）")
    if a:      # 用戶另外給的模型壓縮檔：放進模型的快取位置
        import zipfile
        hub = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
        hub.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(a[0]) as z:
            ns = [n for n in z.namelist() if n.startswith("models--Systran--faster-whisper-small/") and ".." not in n]
            if not ns:
                stop("這個壓縮檔裡沒有語音辨識模型")
            z.extractall(hub, ns)
    err = ""
    for n in range(4):
        try:
            p = download_model("small", local_files_only=n == 0)
            WhisperModel(p, device="cpu", compute_type="int8", cpu_threads=2)
            return print("✓ 語音辨識模型裝好了")
        except Exception as e:
            err = str(e)[:300]
            if n:
                print(f"  下載沒成功，{n * 5} 秒後再試", flush=True)
                time.sleep(n * 5)
            else:
                print("  下載中…", flush=True)
    stop(f"模型下載不了（來源 huggingface.co）：{err}")


def check(_):
    import hashlib
    import chrome
    t0, bad = time.time(), []

    def item(name, fn):
        t = time.time()
        try:
            r = fn()
            print(f"✓ {name}" + (f"：{r}" if r else "") + f"（{time.time() - t:.0f} 秒）", flush=True)
        except (Exception, SystemExit) as e:
            bad.append(name)
            print(f"✗ {name}：{e}", flush=True)

    def files():
        n = 0
        for ln in (ROOT / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
            h, p = ln.split("  ", 1)
            if hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != h:
                raise RuntimeError(f"檔案跟原本的不一樣：{p}。重新下載一次")
            n += 1
        return f"{n} 個檔都對"

    def tools():
        if not chrome.path():
            raise RuntimeError("沒有做動畫用的瀏覽器")
        r = out("node", "-e", "require('playwright-core');console.log(process.version)")
        if r.returncode:
            raise RuntimeError("node 或 playwright-core 找不到")
        return out("ffmpeg", "-version").stdout.split("\n")[0][:40]

    def stuff():
        r = py(CUT / "get_assets.py", "--檢查", capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise RuntimeError(r.stdout.strip())

    global FILMS
    FILMS = ROOT / "自檢"
    shutil.rmtree(FILMS, ignore_errors=True)
    src = FILMS / "_測試畫面"
    src.mkdir(parents=True)

    def cut():
        for i, (v, tone) in enumerate((("testsrc2", 330), ("smptehdbars", 440), ("mandelbrot", 550)), 1):
            r = out("ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i", f"{v}=s=1080x1920:r=30", "-f", "lavfi", "-i", f"sine=f={tone}:r=48000",
                    "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", src / f"測試{i}.mp4")
            if r.returncode:
                raise RuntimeError(r.stderr[-300:])
        ch = {"has_footage": True, "form": "vlog 生活紀錄", "track": "A+B", "ratio": "直式 9:16", "voice": {"type": "用素材的原音"}, "live_sound": "全部關掉", "music_source": "AI 幫我挑",
              "mood": "看著辦", "sfx": "不要音效", "rhythm": "AI 看著辦", "tone": "原色", "transition": "直接切", "title_cards": "AI 幫你搭", "motion_fx": "看著辦", "length": "6 秒",
              "subtitles": {"on": True, "size_pct": 100, "pos_from_top": 70, "max_chars": 12, "punctuation": False, "highlight_keywords": True, "font": "黑體"},
              "title_anim": {"text": "點點剪", "style": "AI 幫你搭", "pos": "AI 決定"}, "checkpoints": [], "sent_at": time.strftime("%Y/%m/%d %H:%M:%S")}
        f = new_film(ch, "自檢")
        for p in src.glob("*.mp4"):
            shutil.copy2(p, f)
        save_session(f, fill(ch))
        r = py(CUT / "fx_render.py", f, "F05", "--字", "點點剪|黃", "--秒", "2", "--名", "字卡", capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise RuntimeError("字卡：" + (r.stdout + r.stderr)[-400:])
        songs = Path.home() / ".cut-helper" / "素材" / "配樂"
        song = songs / read(songs / "配樂庫目錄.json")[0]["path"]
        py(CUT / "ddrender.py", "--init", f, stdout=subprocess.DEVNULL)
        (f / "_ir" / "work" / "字幕.srt").write_text("1\n00:00:00,200 --> 00:00:02,800\n這是〔點點剪〕的自檢。\n\n2\n00:00:03,000 --> 00:00:05,800\n字幕和字卡都正常。\n", encoding="utf-8")
        write(f / "_ir" / "work" / "成片清單.json", {
            "片名": "自檢成片", "字幕": "_ir/work/字幕.srt", "配樂": {"file": str(song), "db": -16},
            "鏡頭": [{"src": f"測試{i}.mp4", "in": 0.5, "out": 2.5} for i in (1, 2, 3)], "疊圖": [{"file": "_ir/work/fx/字卡", "at": 2.5, "id": "F05"}]})
        r = py(CUT / "ddrender.py", f, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise RuntimeError((r.stdout + r.stderr)[-600:])
        v, _ = result(f)
        d = dims(v)
        if (d["寬"], d["高"]) != (720, 1280) or abs(d["秒"] - 6) > 0.2 or not d["聲"]:
            raise RuntimeError(f"成片不對：{d}")
        if "字幕字型：黑體" not in r.stdout:
            raise RuntimeError("字幕字型沒有對上：" + r.stdout[-400:])
        return str(v)
    if (ROOT / "SHA256SUMS.txt").is_file():
        item("檔案完整", files)
    item("工具", tools)
    item("素材包", stuff)
    if os.environ.get("DD_NOHEAR"):
        print("△ 語音辨識模型還沒裝：自動聽寫講話不能用，其他照常", flush=True)
    else:
        item("語音辨識模型", lambda: model([]))
    item("剪一支 6 秒的測試片（字卡動畫、字幕、配樂）", cut)
    shutil.rmtree(src, ignore_errors=True)
    if bad:
        print("ERROR: 這幾項沒過：" + "、".join(bad) + "。照 README_安裝說明.md「裝不起來」做")
        sys.exit(1)
    print(f"OK -> 裝好了（自檢 {time.time() - t0:.0f} 秒）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    CMD = {"開始": start, "給看": look, "已看過": seen_all, "出片": render, "意見": notes, "過案": approve, "複製聲音": clone_me, "金鑰": key, "試配音": try_key, "模型": model, "自檢": check}
    if len(sys.argv) < 2 or sys.argv[1] not in CMD:
        print(__doc__)
        sys.exit(0 if len(sys.argv) < 2 or sys.argv[1] == "說明" else 1)
    if sys.argv[1] in ("出片", "過案", "給看", "已看過") and len(sys.argv) < 3:
        stop(f'用法：dd.sh {sys.argv[1]} "<這支片的資料夾>"')
    CMD[sys.argv[1]](sys.argv[2:])

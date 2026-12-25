#!/usr/bin/env python3
"""點點剪｜用戶選了「做成動畫」：畫風一定要是他選的那一種。

  ~/diandian-muse/py style_ref.py "<素材資料夾>" 怎麼做             這支片的畫風、參考圖、做法
  ~/diandian-muse/py style_ref.py "<素材資料夾>" 對照 [檔案…]       把參考圖和做好的畫面排成一張 _ir/審查/畫風對照.jpg（不給檔案＝成片清單的鏡頭和樣張）
  ~/diandian-muse/py style_ref.py "<素材資料夾>" 像 "<哪裡像>"      打開對照圖看過、真的像才登記；沒登記，樣張不給看、成片不輸出

14 種都是程式畫的，不用 AI 生圖。「扁平說明」「輕 3D」用內建範例；其他 12 種照 Lemo-Opuscar（github.com/lemomo-ai/lemo-opuscar，99 種程式動畫畫風）
的做法：第一次用時從它的官方 GitHub 下載到 ~/lemo-opuscar（說明檔是 CC BY-NC，不能包進點點剪；用它做的影片可以商用，不用標示）。
  ~/diandian-muse/py style_ref.py "<素材資料夾>" 裝畫風庫          下載、裝好它的工具，印出這個畫風要看的檔
"""
import json
import os
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = {"13_扁平說明": "扁平動畫/範例_喝水.html", "14_輕3D": "輕3D/範例_存錢.html"}
LEMO = {"01_彩色鉛筆": "colored-pencil", "02_視覺筆記": "sketchnote", "03_火柴人講解": "stick-explainer", "04_黑板粉筆": "chalkboard", "05_波普藝術": "pop-art",
        "06_旅行海報": "silkscreen-poster", "07_等角小人": "isometric-picture-book", "08_像素3D": "hd-2d", "09_水彩": "watercolor", "10_紙片立體書": "paper-popup",
        "11_微縮模型": "tilt-shift", "12_積木玩具": "brick-toy"}
LIB = Path(os.environ.get("LEMO_OPUSCAR_HOME") or Path.home() / "lemo-opuscar")
REPO = "https://github.com/lemomo-ai/lemo-opuscar.git"
SEEN = (".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".webp")
SAMPLES = ("動畫特效", "字卡")
OUT, REC = "畫風對照.jpg", "畫風對照.json"


def load(p, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return d


def info(folder, ch=None):
    """(顯示名稱, 參考圖, 是不是程式畫的)；沒選做成動畫、或交給 AI 挑，回 None"""
    folder = Path(folder)
    ch = ch if ch is not None else (load(folder / "_ir" / "session.json", {}) or {}).get("cut_helper") or {}
    an = ch.get("animation")
    if not isinstance(an, dict) or ch.get("has_footage"):
        return None
    f = Path(str(an.get("builtin_folder") or "")).name
    if f and (HERE / "動畫風格" / (f + ".jpg")).is_file():
        return an.get("style") or f, HERE / "動畫風格" / (f + ".jpg"), f in CODE or f in LEMO
    d = folder / "_ir" / "動畫風格參考"
    mine = sorted(p for p in d.glob("*") if p.suffix.lower() in SEEN) if d.is_dir() else []
    return ("用戶自己的風格", mine[0], True) if mine else None


def rule(folder, ch=None):
    """給剪片 AI 的規定；不是動畫片就空的"""
    x = info(folder, ch)
    if not x:
        return ""
    name, ref, code = x
    me = f'"{sys.executable}" -X utf8 "{HERE / "style_ref.py"}" "{folder}"'
    if ref.stem in CODE:
        how = f"這種用程式畫：複製 {HERE / CODE[ref.stem]} 改題目，用 flat_render.py 輸出（做法看 SKILL.md）。"
    elif ref.stem in LEMO:
        slug = LEMO[ref.stem]
        how = (f"**用程式畫，不用 AI 生圖**，照 Lemo-Opuscar 的「{slug}」：先跑 {me} 裝畫風庫，再讀 {LIB}/styles/{slug}/STYLE.md 和 {LIB}/TECHNIQUE.md 的算圖部分，"
               f"參考 {LIB}/styles/{slug}/demo 的手法（只學手法，角色、故事、文字都用用戶自己的）。它的 STYLE.md 寫的材質、光影、鏡頭、動態要真的做出來，"
               "**不可以簡化成平面卡通**。跟點點剪接起來：畫面大小照 session 的比例（審片版大小，30 格），一段做一支 mp4（沒有聲音、沒有字幕），放進成片清單的「鏡頭」；"
               "旁白、字幕、配樂、響度一律用點點剪的 ddrender，不用它的配音和字幕流程，也不用照它的流程問用戶。先出幾張靜態圖看對了再算整段；電腦慢就把景深、取樣降低，不要換畫風。")
    else:
        how = ("用戶自己給的參考圖：先拆它的材質、線條、配色、光影，再用程式畫出同樣的畫法；"
               f"可以從 {LIB}/styles/README.md 找最接近的一種照著做（先跑 {me} 裝畫風庫）。只學畫法，不抄參考圖的角色和文字。")
    return (f"- **畫風：用戶選「{name}」，參考圖 {ref}**。先打開參考圖看材質、厚度、光影、線條、配色、鏡頭角度，再動手。{how}"
            f"先只做一張（或一段）試畫，跑 {me} 對照 <檔案>，打開 _ir/審查/{OUT} 看（最左邊是參考圖），像了再做其他段；全部做好再跑一次 {me} 對照，"
            f"真的像才跑 {me} 像 \"<哪裡像>\"。沒登記，輸出前會擋。\n")


def install():
    """第一次用：從官方 GitHub 下載畫風庫（只抓說明和工具），裝算圖要的套件。裝過就只檢查。"""
    git = shutil.which("git")
    ok = (LIB / "AGENTS.md").is_file() and (LIB / "core" / "render").is_dir()
    if not ok:
        if not git:
            raise SystemExit("要先裝 git 才能下載畫風庫：Windows 跑 winget install Git.Git，Mac 跑 xcode-select --install")
        if LIB.exists() and any(LIB.iterdir()):
            raise SystemExit(f"{LIB} 已經有別的東西，不敢蓋掉；先請用戶看一下")
        print("第一次用這種畫風，下載畫風庫（約 1 分鐘）…", flush=True)
        r = subprocess.run([git, "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", "--branch", "main", REPO, str(LIB)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise SystemExit("畫風庫下載失敗（網路？）：" + r.stderr[-300:])
        subprocess.run([git, "-C", str(LIB), "sparse-checkout", "set", "--no-cone", "/*", "!/styles/*/demo/", "!/styleboard/", "!/docs/readme/", "!/docs/cover.jpg", "!/styles/*/poster.jpg"], capture_output=True)
        subprocess.run([git, "-C", str(LIB), "config", "lemo.managed", "true"], capture_output=True)
    if not (LIB / "node_modules" / "playwright-core").is_dir():
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("要先裝 Node.js 20 以上才能畫（點點剪安裝時就要裝的）")
        print("裝算圖工具（第一次約 2～5 分鐘）…", flush=True)
        r = subprocess.run([npm, "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=LIB, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            raise SystemExit("算圖工具裝不起來：" + (r.stderr or r.stdout)[-300:])
    r = subprocess.run([shutil.which("node") or "node", "node_modules/playwright-core/cli.js", "install", "chromium-headless-shell"], cwd=LIB, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit("算圖用的瀏覽器裝不起來：" + (r.stderr or r.stdout)[-300:])


def library(ref):
    install()
    slug = LEMO.get(ref.stem)
    if slug and not (LIB / "styles" / slug / "demo").is_dir():
        subprocess.run(["git", "-C", str(LIB), "sparse-checkout", "add", f"/styles/{slug}/demo/"], capture_output=True)
    print(f"OK -> {LIB}")
    if slug:
        print(f"看這幾個檔：\n  {LIB / 'styles' / slug / 'STYLE.md'}\n  {LIB / 'TECHNIQUE.md'}（算圖、輸出）\n  {LIB / 'styles' / slug / 'demo'}（手法範例，不用算它）")


def key(p):
    s = Path(p).stat()
    return f"{Path(p).name}|{s.st_size}|{int(s.st_mtime)}"


def pictures(folder):
    """成片清單用到的畫面（同一個檔只算一次）"""
    folder = Path(folder)
    plan = load(folder / "_ir" / "work" / "成片清單.json", {}) or {}
    got = []
    for s in plan.get("鏡頭") or []:
        p = Path(str((s or {}).get("src") or ""))
        p = p if p.is_absolute() else folder / p
        if p.is_file() and p.suffix.lower() in SEEN and p.resolve() not in got:
            got.append(p.resolve())
    return got


def samples(folder):
    d = Path(folder) / "_ir" / "審查"
    return [p for k in SAMPLES for x in SEEN for p in [d / (k + x)] if p.is_file()]


def missing(folder, files):
    """還沒跟參考圖比過的檔"""
    ok = set((load(Path(folder) / "_ir" / "審查" / REC, {}) or {}).get("像") or {})
    return [p for p in files if key(p) not in ok]


def check(folder, ch=None, files=None):
    """輸出前檢查用。回錯誤清單"""
    x = info(folder, ch)
    if not x:
        return []
    no = missing(folder, pictures(folder) if files is None else files)
    if not no:
        return []
    return [f"用戶選的畫風是「{x[0]}」，這 {len(no)} 個畫面還沒跟參考圖比過：{'、'.join(p.name for p in no[:4])}{'…' if len(no) > 4 else ''}。"
            f'跑 "{sys.executable}" -X utf8 "{HERE / "style_ref.py"}" "{folder}" 對照，打開 _ir/審查/{OUT} 看；不像就重畫，不准用平面卡通代替，像才登記']


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0


def sheet(folder, files):
    x = info(folder)
    d = Path(folder) / "_ir" / "審查"
    d.mkdir(parents=True, exist_ok=True)
    files = files[:11]
    pics = [x[1], *files]
    cols = min(4, len(pics))
    rows = -(-len(pics) // cols)
    cmd, flt = ["ffmpeg", "-nostdin", "-y", "-v", "error"], ""
    for i, p in enumerate(pics):
        if p.suffix.lower() in (".mp4", ".mov", ".webm"):
            cmd += ["-ss", f"{dur(p) / 2:.2f}"]
        cmd += ["-i", str(p)]
        flt += f"[{i}:v]scale=480:480:force_original_aspect_ratio=decrease,pad=488:488:(ow-iw)/2:(oh-ih)/2:{'red' if i == 0 else 'black'},setsar=1,trim=end_frame=1[v{i}];"
    if len(pics) == 1:
        raise SystemExit("還沒有做好的畫面可以比：先做一張，把檔案路徑接在後面")
    lay = "|".join(f"{(i % cols) * 488}_{(i // cols) * 488}" for i in range(len(pics)))
    cmd += ["-filter_complex", flt + "".join(f"[v{i}]" for i in range(len(pics))) + f"xstack=inputs={len(pics)}:layout={lay}:fill=black[o]", "-map", "[o]", "-frames:v", "1", "-q:v", "3", str(d / OUT)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit("對照圖做不出來：" + r.stderr[-300:])
    rec = load(d / REC, {}) or {}
    rec["這次比的"] = [key(p) for p in files]
    (d / REC).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK -> {d / OUT}\n紅框是用戶選的「{x[0]}」，其他是做好的畫面（{rows} 排）。看材質、厚度、光影、線條像不像：\n"
          f'不像就重畫；真的像才跑："{sys.executable}" -X utf8 "{HERE / "style_ref.py"}" "{folder}" 像 "<哪裡像，具體寫>"')


def main(a):
    if len(a) < 2:
        sys.exit(__doc__)
    folder = Path(a[0]).resolve()
    x = info(folder)
    if not x:
        print("這支片沒有指定畫風，不用比")
        return
    if a[1] == "怎麼做":
        print(rule(folder))
    elif a[1] == "裝畫風庫":
        library(x[1])
    elif a[1] == "對照":
        fs = [Path(p).resolve() for p in a[2:]] or missing(folder, pictures(folder) + samples(folder)) or pictures(folder)
        bad = [str(p) for p in fs if not p.is_file()]
        if bad:
            sys.exit("找不到檔案：" + "、".join(bad))
        sheet(folder, fs)
    elif a[1] == "像":
        rec = load(folder / "_ir" / "審查" / REC, {}) or {}
        why = " ".join(a[2:]).strip()
        if not rec.get("這次比的"):
            sys.exit("還沒跑過「對照」，不能登記")
        if len(why) < 8:
            sys.exit("要寫哪裡像：材質、光影、線條各是什麼樣子")
        rec.setdefault("像", {}).update({k: why for k in rec.pop("這次比的")})
        (folder / "_ir" / "審查" / REC).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        no = missing(folder, pictures(folder))
        print("✓ 記好了" + (f"，還有 {len(no)} 個畫面沒比過，再跑一次「對照」" if no else ""))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])

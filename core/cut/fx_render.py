# -*- coding: utf-8 -*-
"""動畫字卡、動畫特效、片名標題：特效範本（~/.cut-helper/素材/特效/F〇〇）→ 透明畫格，直接放進成片清單的「疊圖」。

  dd.sh 特效 --清單 "<這支片的資料夾>" [--找 數字]          這支片能用的範本（照 session 選的風格）
  dd.sh 特效 --說明 F05                                    這個範本有哪些設定、「--字」每一格填什麼
  dd.sh 特效 "<這支片的資料夾>" F05 --字 "第一行、第二行|黃"   做成 _ir/work/fx/F05_1/，印出「疊圖」要貼的那一行
      --秒 3        做幾秒（不寫＝範本自己的長度）        --名 開場   資料夾取名
      --出 檔案     改成輸出樣張給用戶看：_ir/審查/字卡.png、_ir/審查/片名標題.mp4、_ir/審查/動畫特效.mp4
      --底 圖或影片  樣張墊在哪個畫面上（用這支片真的素材）
      --設定 '{"x": 300, "video": "口播.mp4@12.5"}'   直接改範本的任何一個設定；素材寫檔名，@ 後面是從第幾秒開始
範本要用到人物或照片的（主角定格、分割畫面、金句卡…），一定要用 --設定 給這支片自己的素材。
大小照 session 的比例自動做；「直式專用」的範本不能用在正方形、橫式。
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import chrome  # noqa: E402

LIBS = [Path.home() / ".cut-helper" / "素材" / "特效", Path.home() / ".cut-helper" / "我的效果"]
FPS = 30


def die(m):
    print("ERROR: " + m)
    sys.exit(1)


def items():
    out = {}
    for d in LIBS:
        try:
            for i in json.loads((d / "特效目錄.json").read_text(encoding="utf-8"))["items"]:
                out[i["id"]] = {**i, "_dir": d / i["path"]}
        except (OSError, ValueError, KeyError):
            continue
    if not out:
        die("找不到特效範本，素材包沒裝好：重跑 bash ~/diandian-muse/安裝.sh")
    return out


def choices(folder):
    try:
        return json.loads((Path(folder) / "_ir" / "session.json").read_text(encoding="utf-8")).get("cut_helper") or {}
    except (OSError, ValueError):
        die(f"讀不到 {folder}/_ir/session.json")


def allowed(ch):
    return {k: ch.get(f"{p}_ids_external") or [] for k, p in (("片名標題", "title"), ("字卡", "card"), ("動畫特效", "fx"))}


def shoot(html, out, sec, W, H, text, still=False, jobs=2):
    """一格一格截透明圖，開兩頁一起截。範本要的字型沒載到就停，不會默默換成系統字型。"""
    from playwright.sync_api import sync_playwright
    u = html.resolve().as_uri() + ("" if (W, H) == (1080, 1920) else f"?w={W}&h={H}") + ("#" + quote(text, safe="|、，。！？：") if text else "")
    out.mkdir(parents=True, exist_ok=True)
    n = 1 if still else max(1, round(sec * FPS))
    bad, take, lock = [], iter(range(n)), threading.Lock()

    def work():
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(args=chrome.ARGS)
                pg = b.new_page(viewport={"width": W, "height": H})
                errs = []
                pg.on("pageerror", lambda e: errs.append("程式錯誤 " + str(e)))
                pg.on("requestfailed", lambda r: errs.append("讀不到 " + r.url.split("/")[-1]) if re.search(r"\.(otf|ttf|js)$", r.url) else None)
                pg.goto(u)
                pg.wait_for_function("typeof window.setT==='function'", timeout=20000)
                pg.evaluate("document.fonts.ready.then(()=>1)")
                no = pg.evaluate("window.__bad||[]")
                if no:
                    raise RuntimeError(f"沒有這幾個設定：{'、'.join(no)}。有的是：{'、'.join(pg.evaluate('window.__keys'))}")
                demo = re.findall(r'"(\w+)":"[^"]*示範素材[^"]*"', pg.evaluate("window.__cfg||''"))
                if demo:
                    raise RuntimeError(f"這個範本要用這支片的素材，請用 --設定 給 {'、'.join(dict.fromkeys(demo))}。寫法先看 --說明，例：--設定 '{{\"{demo[0]}\": \"口播.mp4@12.5\"}}'")
                pg.wait_for_timeout(500)
                while not bad and not errs:
                    with lock:
                        i = next(take, None)
                    if i is None:
                        break
                    pg.evaluate("t=>Promise.race([setT(t),new Promise((_,no)=>setTimeout(()=>no(new Error('這一格畫不出來，等了 40 秒')),40000))])", sec * 0.6 if still else i / FPS)
                    pg.screenshot(path=str(out / f"f{i:04d}.png"), omit_background=True)
                b.close()
                if errs:
                    bad.append(errs[0][:300])
        except Exception as e:
            bad.append(str(e)[:400])
    ts = [threading.Thread(target=work) for _ in range(1 if n < 10 else jobs)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if bad:
        shutil.rmtree(out, ignore_errors=True)
        die("動畫做不出來：" + bad[0])
    return n


def cfg_of(html):
    m = re.search(r"const CFG\s*=\s*\{.*?\n\};", html, re.S)
    return m or die("這個範本沒有設定區")


def explain(it):
    s = (it["_dir"] / "template.html").read_text(encoding="utf-8")
    m = cfg_of(s)
    a = s.rfind("<script>", 0, m.start())
    print(f"{it['id']} {it['名稱']}：{it.get('簡介', '')}\n設定（--設定 可以改）：\n{s[a + 8:m.end()].strip()}")
    for ln in s.splitlines():
        if "location.hash" in ln:
            print("\n--字 的寫法（p[0] 是第一格，用 | 分開）：\n" + ln.strip())
        elif ln.strip().startswith("const LABEL"):
            print(ln.strip())
    if "location.hash" not in s:
        print("\n這個範本沒有 --字，全部用 --設定 改。")
    t = it["_dir"] / "示範.txt"
    if t.is_file():
        print("\n--字 的例子：\n" + t.read_text(encoding="utf-8").strip())


def media(v, film, tmp, sec, html):
    """設定裡寫的素材檔名 → 網頁讀得到的東西。這顆瀏覽器不能放 mp4：影片先拆成畫格（範本本來就認），或轉成 webm。"""
    m = re.fullmatch(r"(.+?\.(?:mp4|mov|m4v|webm|mkv|jpe?g|png|webp))(?:@([\d.]+))?", v, re.I)
    if not m:
        return v
    f = next((x for x in (Path(m[1]), film / m[1], film / Path(m[1]).name) if x.is_file()), None)
    if not f:
        die(f"--設定 裡的素材找不到：{m[1]}")
    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return f.resolve().as_uri()
    d = Path(tempfile.mkdtemp(prefix="src_", dir=tmp))
    fit = "scale=1080:-2" if "FX.src" in html else "scale=720:-2"
    to = [str(d / "b%04d.jpg"), "-start_number", "0", "-q:v", "3"] if "FX.src" in html else [str(d / "a.webm"), "-c:v", "libvpx", "-b:v", "6M", "-deadline", "realtime", "-g", "1"]
    r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", m[2] or "0", "-t", str(sec + 0.5), "-i", str(f), "-an", "-vf", f"fps={FPS},{fit}", *to[1:], to[0]],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        die(f"素材讀不了：{f.name}：{r.stderr[-300:]}")
    return d.resolve().as_uri() + "/" if "FX.src" in html else (d / "a.webm").resolve().as_uri()


def settle(html, sets, film, tmp, sec):
    """把 --設定 寫進範本的副本；原本的範本不動。"""
    s = html.read_text(encoding="utf-8")
    m = cfg_of(s)

    def conv(v):
        return media(v, film, tmp, sec, s) if isinstance(v, str) else [conv(x) for x in v] if isinstance(v, list) else {k: conv(x) for k, x in v.items()} if isinstance(v, dict) else v
    sets = {k: conv(v) for k, v in sets.items()}
    n = round((sec + 0.5) * FPS)
    js = json.dumps(sets, ensure_ascii=False)
    add = f"\n{{const _s={js};window.__bad=Object.keys(_s).filter(k=>!(k in CFG));window.__keys=Object.keys(CFG);Object.assign(CFG,_s);window.__cfg=JSON.stringify(CFG)}}" + (f"{{const o=FX.src;FX.src=(p,q={{}})=>o(p,{{frames:{n},...q}})}}" if "FX.src" in s else "")
    out = html.with_name(f"_暫用_{tmp.name}.html")
    out.write_text(s[:m.end()] + add + s[m.end():], encoding="utf-8")
    return out


def visible(d, n):
    """真的有畫出東西：抽幾格看透明度。整支都是空的，多半是字的寫法不對。"""
    from PIL import Image
    return any(Image.open(d / f"f{i:04d}.png").convert("RGBA").getchannel("A").getextrema()[1] > 40 for i in {0, n // 3, n // 2, n * 2 // 3, n - 1})


def main():
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("folder", nargs="?")
    ap.add_argument("id", nargs="?")
    ap.add_argument("--清單", action="store_true")
    ap.add_argument("--找", default="")
    ap.add_argument("--字", default="")
    ap.add_argument("--秒", type=float)
    ap.add_argument("--名")
    ap.add_argument("--設定", default="")
    ap.add_argument("--說明", metavar="編號")
    ap.add_argument("--底")
    ap.add_argument("--出")
    a = ap.parse_args()
    all_ = items()
    if a.說明:
        return explain(all_.get(a.說明) or die(f"沒有 {a.說明} 這個範本"))
    try:
        sets = json.loads(a.設定) if a.設定 else {}
    except ValueError as e:
        die(f"--設定 不是正確的 JSON（{e}）")
    if a.清單 or not a.id:
        ok = allowed(choices(a.folder)) if a.folder else {}
        for i, it in all_.items():
            use = [k for k, v in ok.items() if i in v]
            if (ok and not use) or a.找 not in json.dumps({k: v for k, v in it.items() if k != "_dir"}, ensure_ascii=False):
                continue
            print(f"{i} {it['名稱']}｜{'、'.join(use) or it.get('類別', '')}｜{it.get('秒數', '')}｜{it.get('情境', '')}" + ("｜直式專用" if "直式專用" in str(it.get("直橫")) else "")
                  + ("｜要先去背，這台做不到" if it.get("要人物遮罩") is True else ""))
        return
    it = all_.get(a.id) or die(f"沒有 {a.id} 這個範本，先跑 --清單")
    html = it["_dir"] / "template.html"
    if not html.is_file():
        die(f"{a.id} 沒有 template.html：{html}")
    ch = choices(a.folder)
    ok = allowed(ch)
    if a.id not in sum(ok.values(), []) and not a.id.startswith("M"):
        die(f"{a.id} 不在這支片能用的範本裡（照用戶選的風格）：" + "；".join(f"{k} {'、'.join(v[:40])}" for k, v in ok.items() if v))
    if not a.字 and not sets:
        die(f"沒有寫字：會把範本裡的示範文字做進片子。先跑 --說明 {a.id}，再用 --字 或 --設定 給內容")
    lim = {**(ch.get("card_styles") or {}), **(ch.get("fx_styles") or {}), **(ch.get("title_styles") or {})}.get(a.id)
    if lim:
        print(f"提醒：這支片選的風格，{a.id} 只能用這幾款：{'、'.join(lim)}")
    import quality
    W, H = quality.FULL[ch.get("ratio") if ch.get("ratio") in quality.FULL else "直式 9:16"]
    if W >= H and "直式專用" in str(it.get("直橫")):
        die(f"{a.id} 是直式專用，這支片是 {ch.get('ratio')}，換一個範本")
    m = re.search(r"\btotal\s*:\s*([\d.]+)", html.read_text(encoding="utf-8"))
    sec = a.秒 or (float(m[1]) if m else 3.0)
    ir = Path(a.folder).resolve() / "_ir"
    tmp = Path(tempfile.mkdtemp(prefix="fx_", dir=ir))
    page = None
    try:
        if m and a.秒 and "total" not in sets:
            sets["total"] = a.秒
        page = settle(html, sets, ir.parent, tmp, sec)
        make(a, page, ir, tmp, sec, W, H)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if page:
            page.unlink(missing_ok=True)


def make(a, html, ir, tmp, sec, W, H):
    if a.出:
        still = a.出.lower().endswith((".png", ".jpg"))
        n = shoot(html, tmp / "f", sec, W, H, a.字, still)
        out = Path(a.出)
        out = out if out.is_absolute() else ir.parent / out
        out.parent.mkdir(parents=True, exist_ok=True)
        cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
        if a.底:
            bg = Path(a.底) if Path(a.底).is_file() else ir.parent / a.底
            pre = ["-loop", "1", "-t", str(sec), "-i", str(bg)] if bg.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else ["-t", str(sec), "-i", str(bg)]
        else:
            pre = ["-f", "lavfi", "-t", str(sec), "-i", f"color=0x1c2b26:s={W}x{H}:r={FPS}"]
        r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *pre, "-framerate", str(FPS), "-i", str(tmp / "f" / "f%04d.png"),
                            "-filter_complex", f"[0:v]{cover},fps={FPS}[a];[a][1:v]overlay=0:0:format=auto" + ("" if still else ",format=yuv420p"),
                            *(["-frames:v", "1", "-update", "1"] if still else ["-t", f"{n / FPS:.3f}", "-an", "-c:v", "libx264", "-crf", "20", "-preset", "veryfast"]), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            die("樣張合不起來：" + r.stderr[-400:])
        print(f"OK -> {out}")
        return
    root = ir / "work" / "fx"
    base = re.sub(r'[\\/:*?"<>|\s]+', "_", a.名 or "")
    if not base:
        k = 1
        while (root / f"{a.id}_{k}").exists():
            k += 1
        base = f"{a.id}_{k}"
    out = root / base
    shutil.rmtree(out, ignore_errors=True)
    n = shoot(html, out, sec, W, H, a.字)
    if not visible(out, n):
        die(f"{a.id} 做出來是空白的：字的寫法不對，先跑 --說明 {a.id}")
    print(f"OK -> {out}（{n} 格、{n / FPS:.2f} 秒）")
    print("成片清單「疊圖」加這一行（at 改成要出現的秒數）：")
    print(json.dumps({"file": f"_ir/work/fx/{base}", "at": 0, "id": a.id}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

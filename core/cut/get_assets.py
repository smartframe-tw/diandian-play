# -*- coding: utf-8 -*-
"""下載點點剪素材包（配樂 155 首、特效範本 66 個、字型 24 個）：約 1.2 GB，不用登入。

  get_assets.py            已經裝好就只檢查；沒裝就下載 → 核對 SHA256 → 解壓到 ~/.cut-helper/素材/ → 刪掉壓縮檔 → 接好字型
  get_assets.py --檢查     只檢查裝好的有沒有缺
  get_assets.py --zip 檔案  已經自己下載好的壓縮檔
斷線可以直接重跑，會從斷掉的地方接著下載。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
USER_DIR = Path.home() / ".cut-helper"
DEST = USER_DIR / "素材"
INFO = json.loads((HERE / "素材包下載.json").read_text(encoding="utf-8"))
_T = os.environ.get("DIANDIAN_ASSET_URL", "")
TEST_URL = _T if re.match(r"http://127\.0\.0\.1:\d+/", _T) else ""


def say(*a):
    print(*a, flush=True)


def stop(m):
    say("ERROR: " + m)
    sys.exit(1)


def link():
    m = re.search(r"/d/([\w-]{20,})", INFO["url"])
    return TEST_URL or (f"https://drive.usercontent.google.com/download?id={m[1]}&export=download&confirm=t" if m else INFO["url"])


def room(need):
    free = shutil.disk_usage(USER_DIR).free
    if free < need:
        stop(f"硬碟空間不夠：還需要約 {need / 1e9:.1f} GB，現在剩 {free / 1e9:.1f} GB。清出空間再跑一次，會從這裡接著做。")


def download(part):
    size, last, quiet = INFO["size"], -1, 0
    while True:
        got = part.stat().st_size if part.is_file() else 0
        if got > size:
            part.unlink()
            got = 0
        if got == size:
            return
        req = urllib.request.Request(link(), headers={"User-Agent": "Mozilla/5.0", **({"Range": f"bytes={got}-"} if got else {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if "text/html" in (r.headers.get("Content-Type") or ""):
                    stop("下載不了：雲端硬碟回的是網頁，多半是今天下載次數太多。等一兩個小時再跑一次；"
                         f"或請用戶用瀏覽器打開 {INFO['url']} 下載，傳給你之後跑 get_assets.py --zip <檔案>")
                with open(part, "ab" if got and r.status == 206 else "wb") as fh:
                    if r.status != 206:
                        got = 0
                    for b in iter(lambda: r.read(1 << 20), b""):
                        fh.write(b)
                        got += len(b)
                        if got * 20 // size != last:
                            last = got * 20 // size
                            say(f"  下載中 {got * 100 // size}%（{got / 1e6:.0f} / {size / 1e6:.0f} MB）")
            quiet = 0 if got > 0 else quiet + 1
        except (urllib.error.URLError, OSError) as e:
            quiet += 1
            if quiet > 8:
                stop(f"網路一直斷（{e}）。已經下載的留著，等一下再跑一次會接著下載。")
            say(f"  斷線了，{min(30, 3 * quiet)} 秒後從 {got / 1e6:.0f} MB 接著下載")
            time.sleep(min(30, 3 * quiet))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def tidy(d):
    """示範片多包了一層（動畫風格/動畫風格/）就攤平；特效範本用 ../fonts/ 找字型，接到 字型/。"""
    for x in list(d.iterdir()):
        inner = x / x.name
        if x.is_dir() and inner.is_dir():
            for f in list(inner.iterdir()):
                if not (x / f.name).exists():
                    f.replace(x / f.name)
            shutil.rmtree(inner, ignore_errors=True)
    fonts, src = d / "特效" / "fonts", d / "字型"
    if fonts.is_symlink() or fonts.exists():
        if (fonts / "SourceHanSansTC-Bold.otf").is_file():
            return
        fonts.unlink() if fonts.is_symlink() else shutil.rmtree(fonts)
    try:
        fonts.symlink_to("../字型", target_is_directory=True)
        if (fonts / "SourceHanSansTC-Bold.otf").is_file():
            return
        fonts.unlink()
    except OSError:
        pass
    fonts.mkdir(exist_ok=True)
    for f in src.iterdir():
        try:
            os.link(f, fonts / f.name)
        except OSError:
            shutil.copy2(f, fonts / f.name)


def lack(d):
    """缺了什麼；都在就回空清單。範本裡寫到的每個字型檔都要真的找得到。"""
    out = []
    try:
        fx = json.loads((d / "特效" / "特效目錄.json").read_text(encoding="utf-8"))["items"]
        out += [f"特效 {i['id']}" for i in fx if not (d / "特效" / i["path"] / "template.html").is_file()]
        songs = json.loads((d / "配樂" / "配樂庫目錄.json").read_text(encoding="utf-8"))
        out += [f"配樂 {s['path']}" for s in songs if not (d / "配樂" / s["path"]).is_file()]
        for f in [*(d / "特效").glob("*/template.html"), *(d / "特效" / "_工具").glob("*.js")]:
            for n in re.findall(r"[\w.\-]+\.(?:otf|ttf)", f.read_text(encoding="utf-8", errors="ignore")):
                if not (d / "特效" / "fonts" / n).is_file():
                    out.append(f"字型 {n}（{f.parent.name}）")
    except (OSError, ValueError, KeyError) as e:
        out.append(f"目錄檔讀不到（{e}）")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip")
    ap.add_argument("--檢查", action="store_true")
    a = ap.parse_args()
    USER_DIR.mkdir(parents=True, exist_ok=True)
    mark = DEST / "版本.txt"
    if DEST.is_dir() and not a.zip:
        tidy(DEST)
        if mark.is_file() and mark.read_text(encoding="utf-8").strip() == INFO["version"] and not lack(DEST):
            say(f"✓ 素材包裝好了（配樂 {INFO['內容']['配樂']} 首、特效 {INFO['內容']['特效']} 個、字型 {INFO['內容']['字型']} 個）")
            return
    if a.檢查:
        stop("素材包還沒裝好：" + "、".join(lack(DEST)[:8]))
    part = USER_DIR / (INFO["file"] + ".part")
    if a.zip:
        zp = Path(a.zip)
        room(INFO["size"] * 1.1)
    else:
        zp = part
        have = part.stat().st_size if part.is_file() else 0
        room(INFO["size"] * 2.1 - have)
        say(f"下載素材包：{INFO['size'] / 1e9:.1f} GB（配樂、特效範本、字型）" + ("，接著上次的" if have else ""))
        download(part)
    say("核對檔案…")
    if sha(zp) != INFO["sha256"]:
        if not a.zip:
            zp.unlink()
        stop("素材包跟原本的不一樣，已經刪掉。再跑一次會重新下載。" if not a.zip else "這個壓縮檔不完整，或不是這一版的素材包。")
    say("解壓縮…")
    new = USER_DIR / "素材.new"
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(zp) as z:
        root = new.resolve()
        for i in z.infolist():
            if not (new / i.filename).resolve().is_relative_to(root):
                stop("壓縮檔裡有不該有的路徑，停下來")
        z.extractall(new)
    tidy(new)
    bad = lack(new)
    if bad:
        stop("素材包解開後少東西：" + "、".join(bad[:8]))
    (new / "版本.txt").write_text(INFO["version"], encoding="utf-8")
    shutil.rmtree(DEST, ignore_errors=True)
    new.replace(DEST)
    if not a.zip:
        zp.unlink(missing_ok=True)
    say(f"✓ 素材包裝好了：{DEST}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()

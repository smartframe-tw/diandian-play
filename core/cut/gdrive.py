"""點點剪｜貼 Google 雲端硬碟的分享連結拿素材

不用登入、不用 API：連結要先打開「知道連結的任何人」。單一檔案、整個資料夾（含子資料夾）都可以，抓的是原檔。
- 列資料夾：讀 Google 給網頁嵌入用的清單頁（embeddedfolderview）。這不是正式 API，Google 改版可能失效，失效時頁面會請用戶改貼單一檔案的連結。
- 下載：跟素材包（get_assets.py）同一條路；斷線從斷掉的地方接著抓，大小對了才放進素材資料夾。
只用 Python 內建套件。
"""
import html
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "Mozilla/5.0"}
LIST_URL = "https://drive.google.com/embeddedfolderview?id={id}{key}#list"
FILE_URL = "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t{key}"
MAX_FILES, MAX_DIRS, MAX_DEPTH = 1000, 100, 8

HOW_SHARE = "這個連結還沒打開分享，點點剪看不到裡面的檔案"
MSG = {
    "share": HOW_SHARE,
    "gone": "找不到這個檔案或資料夾：可能刪掉了，或連結沒複製完整，請到雲端硬碟重新複製連結",
    "busy": "Google 說這個檔案太多人下載，暫時擋住了，通常 24 小時內恢復。急的話，在雲端硬碟對檔案按右鍵選「建立副本」，改貼副本的連結",
    "net": "連不到 Google 雲端硬碟：看一下網路有沒有通，再試一次",
    "odd": "Google 回的不是檔案：請確認這個檔案允許下載。資料夾連結不行的話，改貼單一檔案的連結試試",
}


class DriveError(Exception):
    def __init__(self, kind):
        super().__init__(MSG[kind])
        self.kind = kind


def is_drive(url):
    return bool(re.match(r"https?://(drive|docs)\.google\.com/", url, re.I))


def parse(url):
    """分享連結 → (種類 folder／file, 編號, resourcekey)；認不得回 None。文件、試算表不是素材，也回 None"""
    k = re.search(r"[?&]resourcekey=([\w-]+)", url)
    key = k.group(1) if k else ""
    m = re.search(r"/folders/([\w-]{10,})", url)
    if m:
        return "folder", m.group(1), key
    if re.search(r"docs\.google\.com/(document|spreadsheets|presentation|forms)/", url):
        return None
    m = re.search(r"/file/(?:u/\d+/)?d/([\w-]{10,})", url)
    if m:
        return "file", m.group(1), key
    m = re.search(r"[?&]id=([\w-]{10,})", url)
    if m:
        return ("folder" if "folderview" in url else "unknown"), m.group(1), key
    return None


def _open(url, headers=None, timeout=40):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(headers or {})}), timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise DriveError("share")
        if e.code == 404:
            raise DriveError("gone")
        if e.code in (403, 429):
            body = e.read(200000).decode("utf-8", "replace").lower() if e.fp else ""
            raise DriveError("busy" if e.code == 429 or "quota" in body or "too many" in body else "share")
        raise DriveError("net")
    except (urllib.error.URLError, OSError):
        raise DriveError("net")


def _not_a_file(r):
    """回的是網頁不是檔案：分清楚是沒開分享、太多人下載，還是別的"""
    if "accounts.google.com" in r.geturl():
        return DriveError("share")
    body = r.read(200000).decode("utf-8", "replace").lower()
    if "quota" in body or "too many users" in body:
        return DriveError("busy")
    return DriveError("odd")


def _key(key):
    return f"&resourcekey={key}" if key else ""


def head(fid, key=""):
    """只要開頭 1 個位元組，問出檔名和大小"""
    with _open(FILE_URL.format(id=fid, key=_key(key)), {"Range": "bytes=0-0"}) as r:
        if "text/html" in (r.headers.get("Content-Type") or "") and not r.headers.get("Content-Disposition"):
            raise _not_a_file(r)
        cd = r.headers.get("Content-Disposition") or ""
        size = r.headers.get("Content-Range", "").rpartition("/")[2] or (r.headers.get("Content-Length") if r.status == 200 else "")
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I)
    if m:
        name = urllib.request.unquote(m.group(1))
    else:
        m = re.search(r'filename="((?:[^"\\]|\\.)*)"', cd)
        name = m.group(1) if m else ""
        try:
            name = name.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return name, int(size) if str(size).isdigit() else None


def _entries(fid, key=""):
    with _open(LIST_URL.format(id=fid, key=_key(key))) as r:
        if "accounts.google.com" in r.geturl():
            raise DriveError("share")
        s = r.read().decode("utf-8", "replace")
    t = re.search(r"<title>(.*?)</title>", s, re.S)
    out = []
    for m in re.finditer(r'<div class="flip-entry" id="entry-([\w-]+)".*?<a href="([^"]+)".*?class="flip-entry-title">(.*?)</div>', s, re.S):
        out.append((html.unescape(m.group(3)).strip(), html.unescape(m.group(2))))
    if not out and "flip-" not in s:
        raise DriveError("odd")
    return html.unescape(t.group(1)).strip() if t else "", out


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def safe_name(name, fallback="素材"):
    """雲端上的名字是別人取的：拿掉路徑符號和 Windows 不能用的字；開頭的 _ 和 . 也拿掉（點點剪會略過這種檔）"""
    n = _BAD.sub("_", name or "").strip().lstrip("._ ").rstrip(". ")
    stem, dot, ext = n.rpartition(".")
    if not dot or len(ext) > 5:
        stem, ext = n, ""
    stem = stem[:80].rstrip(". ")
    if not stem:
        stem = fallback
    if _RESERVED.match(stem):
        stem = "素材_" + stem
    return stem + ("." + ext if ext else "")


def listing(url, want_ext, progress=None):
    """→ {"title", "files": [{id, key, name, dir, size, ok}], "more": 有沒有超過上限}。ok=False＝不是素材，不能下載"""
    p = parse(url)
    if not p:
        raise DriveError("odd")
    kind, fid, key = p
    if kind == "unknown":
        try:
            _entries(fid, key)
            kind = "folder"
        except DriveError as e:
            if e.kind == "net":
                raise
            kind = "file"
    if kind == "file":
        name, size = head(fid, key)
        n = safe_name(name)
        return {"title": n, "single": True, "more": False,
                "files": [{"id": fid, "key": key, "name": n, "dir": "", "size": size, "ok": _ext(n) in want_ext}]}
    files, seen, more, title = [], {fid}, False, None
    queue = [(fid, key, "", 0)]
    while queue:
        d, k, rel, depth = queue.pop(0)
        t, ents = _entries(d, k)
        if title is None:
            title = safe_name(t, "雲端素材") if t else "雲端素材"
        for name, href in ents:
            q = parse(href)
            if q and q[0] == "folder":
                if q[1] in seen:
                    continue
                if depth + 1 > MAX_DEPTH or len(seen) >= MAX_DIRS:
                    more = True
                    continue
                seen.add(q[1])
                queue.append((q[1], q[2], (rel + "/" if rel else "") + safe_name(name, "資料夾"), depth + 1))
                continue
            if len(files) >= MAX_FILES:
                more = True
                break
            n = safe_name(name)
            files.append({"id": q[1] if q else None, "key": q[2] if q else "", "name": n, "dir": rel, "size": None,
                          "ok": bool(q) and _ext(n) in want_ext})
        if progress:
            progress(len(files))
    ask = [x for x in files if x["ok"]]

    def one(x):
        try:
            x["size"] = head(x["id"], x["key"])[1]
        except DriveError as e:
            x["ok"], x["why"] = False, str(e)

    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, ask))
    return {"title": title, "single": False, "files": files, "more": more}


def _ext(n):
    return "." + n.rpartition(".")[2].lower() if "." in n else ""


def fetch(x, part, tick, stop: threading.Event, tries=6):
    """下載一個檔到 part（.part）；接著上次斷掉的地方抓。抓完、大小對了回 True，用戶按停回 False"""
    size, fail = x["size"], 0
    while True:
        got = part.stat().st_size if part.exists() else 0
        if size is not None and got > size:
            part.unlink()
            got = 0
        if size is not None and got == size:
            return True
        try:
            with _open(FILE_URL.format(id=x["id"], key=_key(x["key"])), {"Range": f"bytes={got}-"} if got else None) as r:
                if "text/html" in (r.headers.get("Content-Type") or "") and not r.headers.get("Content-Disposition"):
                    raise _not_a_file(r)
                if got and r.status != 206:
                    got = 0
                with open(part, "ab" if got else "wb") as fh:
                    while True:
                        if stop.is_set():
                            return False
                        b = r.read(1 << 18)
                        if not b:
                            break
                        fh.write(b)
                        got += len(b)
                        fail = 0
                        tick(got)
            if size is None or got == size:
                return True
        except DriveError as e:
            if e.kind != "net":
                raise
        except OSError as e:
            if getattr(e, "errno", None) == 28:
                raise
        fail += 1
        if fail >= tries:
            raise DriveError("net")
        if stop.wait(min(2 ** fail, 20)):
            return False


if __name__ == "__main__":
    import json
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    try:
        d = listing(sys.argv[1], {".mp4", ".mov", ".jpg", ".png", ".txt", ".pptx"})
        print(json.dumps({**d, "files": d["files"][:6]}, ensure_ascii=False, indent=1), len(d["files"]), f"{time.time() - t0:.1f} 秒")
    except DriveError as e:
        print("✗", e.kind, e)

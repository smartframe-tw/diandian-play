# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

NEW_FOLDER = "全部"
MARK = "素材來源.json"
VIDEO = {".mp4", ".mov", ".m4v", ".mts", ".mkv", ".webm", ".avi"}
SKIP_DIRS = {"配樂_自己上傳", "簡報"}
OUTPUT = re.compile(r"_v\d+(?:_[^.]*)?\.\w+$", re.I)


def _load(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def mark(folder):
    return _load(Path(folder) / "_ir" / MARK)


def is_project(d):
    return bool(mark(d).get("來源"))


def source_of(folder):
    m = mark(folder)
    if not m.get("來源"):
        return None
    src, up = Path(m["來源"]), Path(folder).resolve().parent
    if not m.get("暫放") and src != up and any((up / n).exists() for n in m.get("例") or []):
        return up
    return src if src.is_dir() else None


def only_of(folder):
    x = mark(folder).get("只用")
    return x if isinstance(x, list) else None


def find(folder, x):
    src = source_of(folder)
    n = str(x).replace("\\", "/")
    p = src and src / (n[3:] if n.startswith("../") else n)
    return p if p and p.exists() else None


def key(p, folder):
    src = source_of(folder)
    try:
        return "../" + Path(p).resolve().relative_to(src).as_posix() if src else None
    except ValueError:
        return None


def owns(folder, media):
    k, only = key(media, folder), only_of(folder)
    return bool(k) and (only is None or k[3:] in only)


def transcript_for(media):
    media = Path(os.path.abspath(media))
    if any(mark(d) for d in media.parents):
        return None
    here = [d for d in (Path.cwd(), *Path.cwd().parents) if owns(d, media)]
    ps = here[:1]
    for up in list(media.parents)[:6]:
        ps = ps or [d for d in films_in(up) if owns(d, media)]
    if not ps:
        return None
    t = lambda d: (d / "_ir" / "session.json").stat().st_mtime if (d / "_ir" / "session.json").is_file() else 0
    d = max(ps, key=t)
    if not here and t(media.parent) > t(d):
        return None
    return d / "_ir" / (key(media, d)[3:].replace("/", "_") + ".transcript.json")


def material(folder):
    folder = Path(folder)
    if not (folder / "_ir").is_dir() and films_in(folder):
        folder = max(films_in(folder), key=lambda d: (d / "_ir" / "session.json").stat().st_mtime)
    return source_of(folder) or folder, only_of(folder), folder / "_ir"


def films_in(d):
    try:
        return [x for x in Path(d).iterdir() if x.is_dir() and is_project(x) and (x / "_ir" / "session.json").is_file()]
    except OSError:
        return []


def outputs(d):
    ir = Path(d) / "_ir"
    if not ir.is_dir():
        return set()
    out = {f.name[:-len("_字幕樣式.json")] + ".mp4" for f in Path(d).glob("*_字幕樣式.json")}
    pj = _load(ir / "進度.json")
    vs = pj.get("versions")
    out |= {Path(str(v)).name for v in [*(vs if isinstance(vs, list) else []), pj.get("final"), _load(ir / "成片.json").get("video")] if v}
    fs = _load(ir / "work" / "高畫質輸出紀錄.json").get("files")
    out |= set(fs) if isinstance(fs, dict) else set()
    return {n.lower() for n in out}


def walk(folder, exts, app=True):
    folder, files, mine = Path(folder), [], outputs(folder)
    for root, dirs, names in os.walk(folder):
        top = Path(root) == folder
        dirs[:] = sorted(d for d in dirs if d != "_ir" and not (app and (d.startswith(("_", ".")) or d in SKIP_DIRS)) and not is_project(Path(root) / d))
        for n in sorted(names):
            if Path(n).suffix.lower() in exts and not (app and n.startswith(("_", "."))) and not (top and n.lower() in mine):
                files.append(Path(root) / n)
    return files


def top(folder, exts):
    mine = outputs(folder)
    try:
        return sorted((f for f in Path(folder).iterdir() if f.suffix.lower() in exts and not f.name.startswith(("_", ".")) and f.name.lower() not in mine and f.is_file()),
                      key=lambda f: f.name.lower())
    except OSError:
        return []


def videos(folder, extra=(), exts=VIDEO):
    folder, src = Path(folder), source_of(folder)
    out = walk(folder, exts, app=False)
    if src:
        only = only_of(folder)
        out += walk(src, exts) if only is None else [src / n for n in only if Path(n).suffix.lower() in exts and (src / n).is_file()]
    for d in map(Path, extra):
        if d.is_dir() and not (src and d.resolve() == src):
            out += walk(d, exts, app=False)
    return sorted(f for f in dict.fromkeys(out) if not is_ours(f))


def is_ours(f):
    m = OUTPUT.search(f.name)
    if not m:
        return False
    stems = {f.stem, re.match(r".*?_v\d+", f.stem, re.I).group(0) if re.match(r".*?_v\d+", f.stem, re.I) else f.stem}
    try:
        title = json.loads((f.parent / "_ir" / "session.json").read_text(encoding="utf-8")).get("title")
        if title and re.match(re.escape(safe_name(title, 200)) + r"_v\d+", f.stem):
            return True
    except (OSError, ValueError, AttributeError):
        pass
    return any((f.parent / f"{s}_字幕樣式.json").is_file() or (f.parent / "_ir" / "時間軸" / f"{s}.json").is_file() for s in stems)


def _known(guid):
    if os.name != "nt":
        return None
    try:
        import ctypes
        import uuid
        buf, g = ctypes.c_wchar_p(), (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
        f = ctypes.windll.shell32.SHGetKnownFolderPath
        f.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]
        ok = f(ctypes.byref(g), 0, None, ctypes.byref(buf)) == 0
        p = Path(buf.value) if ok and buf.value else None
        ctypes.windll.ole32.CoTaskMemFree(buf)
        return p
    except Exception:
        return None


def big_place(p):
    p = Path(os.path.abspath(Path(p).expanduser()))
    home = Path.home()
    names = [("桌面", home / "Desktop"), ("桌面", _known("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")),
             ("下載夾", home / "Downloads"), ("下載夾", _known("374DE290-123F-4565-9164-39C4925E467B")), ("家目錄", home)]
    for x in dict.fromkeys((p, p.resolve())):
        for n, d in names:
            if d and (x == d or x == Path(d).resolve()):
                return n
        if x.parent == x or os.path.ismount(x) and len(x.parts) <= 3:
            return (x.drive.rstrip(":") + " 槽") if re.fullmatch("[A-Za-z]:", x.drive) else x.name or "磁碟最上層"
        if str(x) == "/Volumes" or x == home.parent:
            return x.name
    return None


def safe_name(s, limit=40):
    s = unicodedata.normalize("NFC", str(s or ""))
    s = "".join(" " if c in "\t\r\n" else c for c in s if c in "\t\r\n\u200d" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn"))
    s = re.sub(r'[\\/:*?"<>|]', "_", s)
    s = re.sub(r" {2,}", " ", s).strip().lstrip("._ ")[:limit].rstrip(". \u200d")
    if re.match(r"(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)\s*(\.|$)", s, re.I):
        s = "片_" + s
    return s if re.search(r"[^_\s.]", s) else ""


def new_dir(where, name):
    where = Path(where)
    name = safe_name(name, min(40, max(12, 150 - len(str(where))))) or "片子"
    n, d = 1, where / name
    while True:
        try:
            d.mkdir()
            return d
        except FileExistsError:
            n += 1
            d = where / f"{name}_{n}"


def note(folder):
    src = source_of(folder)
    if not src:
        return ""
    only = only_of(folder)
    return (f"原始素材在 {src}（檔名寫「../檔名」，從 {Path(folder)} 看出去就對得到），**不搬、不改、不複製，也不在那裡寫任何檔**；"
            f"這支片產生的東西（_ir、成片、字幕）全部放 {Path(folder)}。"
            + (f"那裡是{big_place(src) or '共用的地方'}，**只能用這 {len(only)} 個檔，其他檔案、資料夾不要看也不要掃**：" + "、".join("../" + x for x in only[:60]) + "。" if only is not None else ""))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(note(sys.argv[1]) or "素材和成片在同一個資料夾")

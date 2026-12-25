#!/usr/bin/env python3

"""點點剪｜過案後清暫存的規則。
finish.py（過案收尾）和 clean_old.py（清以前的舊片）共用這一份，刪不刪只在這裡判斷。

原則：安全比清得多重要，刪錯救不回來。
- 只刪「認得出來、能從素材＋成片清單重做」的；分不出來的一律留，算進報告的數字。
- 先核對成片（打得開、長度對、真的是這支片的），任何一條不成立就整個不刪，講一句原因。
- 每個檔刪之前再核對一次：不是捷徑、解開後真的在這支片的 _ir 裡、不是素材、清單沒有用到。
- 字卡、動畫的逐格畫面（疊圖寫的是資料夾）內建沒辦法自動從範本重做，所以壓成一個小檔留著、清單改指到它，確認畫面一樣才刪逐格圖。
"""
import functools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import nowin
except ImportError:
    pass
import quality

PLAN = "成片清單.json"
BACKUP = "成片清單_收尾前.json"
KEPT = "疊圖留底"
VID = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
AUD = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
FONT = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}
H12 = "[0-9a-f]{12}"

TMP_MEDIA = re.compile(rf"(base[^/]*\.mp4|chain_\d+_{H12}\.mp4|seg/\d{{4,}}_{H12}\.mp4|疊層_.+_{H12}\.mov|mix\.wav|配樂底\.wav|旁白_接好\.wav)", re.I)
TMP_SMALL = re.compile(rf"(旁白_接好\.sig|旁白_接好\.wav\.transcript\.json|疊層_{H12}\.txt|接\.txt|字幕\.ass|字型試燒\.ass|fonts/[^/]+\.(ttf|otf|ttc))", re.I)
KEEP_DIRS = {"片名標題", "學來的風格", KEPT}
PAID = re.compile(r"生成|生圖|ai圖|ai_|對嘴|數位人|數位角色|avatar|heygen|seedance|veo|kling|sora|runway|hailuo|suno|付費|下載|網路|自己錄|錄音|上傳", re.I)
SHOT = re.compile(r"總表|check|檢查|截圖|screenshot|shot|snap|frame|preview|預覽|對照|縮圖|contact|sheet", re.I)
SAMPLES = re.compile(r"(片名標題|字卡|動畫特效)$")
DRAFTS = {"回報.md", "_送出全文.txt", "學習清單.md"}
NO_LENGTH = "沒有審片版也沒有成片清單，沒辦法核對成片長度"
OTHER = "成片跟 _ir/成片.json 記的不是同一支（確定是同一支的話，把 成片.json 的 video 改成這支成片，再執行一次）"
NEWER = "這個素材資料夾又在剪另一支片了，暫存是那一支的"


def lp(p):
    """Windows 超過 260 字的路徑要加前綴才讀得到"""
    s = os.path.abspath(str(p))
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return s
    return "\\\\?\\UNC" + s[1:] if s.startswith("\\\\") else "\\\\?\\" + s


def _bare(s):
    return "\\\\" + s[8:] if s.startswith("\\\\?\\UNC\\") else s[4:] if s.startswith("\\\\?\\") else s


def real(p):
    """解開所有捷徑後的真正位置（比對用，不分大小寫）"""
    return os.path.normcase(_bare(os.path.realpath(lp(p))))


def is_link(p):
    """捷徑（symlink、junction）。OneDrive 的雲端檔也有標記，但不是指到別處，不算。"""
    try:
        st = os.lstat(lp(p))
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400 and getattr(st, "st_reparse_tag", 0) & 0x20000000)


def inside(child, parent):
    """兩個都是 real() 過的字串；同一個也算"""
    return child == parent or child.startswith(parent.rstrip("\\/") + os.sep)


def exists(p):
    return os.path.exists(lp(p))


def isdir(p):
    return os.path.isdir(lp(p))


def walk(root, stop=None):
    """一個一個列出檔案 (Path, stat)，遇到捷徑就跳過、不走進去"""
    todo = [Path(root)]
    while todo:
        if stop and time.time() > stop:
            raise TimeoutError
        d = todo.pop()
        try:
            es = list(os.scandir(lp(d)))
        except OSError:
            continue
        for e in es:
            p = d / e.name
            if is_link(p):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    todo.append(p)
                else:
                    yield p, os.lstat(lp(p))
            except OSError:
                continue


def load(p, default=None):
    try:
        with open(lp(p), encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def mb(n):
    return f"{n / 1073741824:.2f} GB" if n >= 1073741824 else f"{n / 1048576:.0f} MB" if n >= 10485760 else f"{n / 1048576:.1f} MB"


def run(cmd):
    try:
        return subprocess.run([str(c) for c in cmd], capture_output=True, stdin=subprocess.DEVNULL)
    except OSError as e:
        return subprocess.CompletedProcess(cmd, 1, b"", str(e).encode())


def by_ffmpeg(p):
    """檔案裡有 ffmpeg 留的記號，才算我們做出來的（手機、相機拍的原檔沒有）"""
    try:
        with open(lp(p), "rb") as f:
            head = f.read(1 << 20)
            f.seek(max(0, os.fstat(f.fileno()).st_size - (1 << 20)))
            b = head + f.read()
        return any(k in b for k in (b"Lavf", b"Lavc", b"x264"))
    except OSError:
        return False


class Film:
    def __init__(self, final, ir):
        self.final, self.ir, self.folder = Path(final), Path(ir), Path(ir).parent
        self.work, self.cp, self.tmp = self.ir / "work", self.ir / "審查", self.ir / "work" / "_輸出暫存"
        s = load(self.ir / "session.json", {})
        self.sess = s if isinstance(s, dict) else {}
        ch = self.sess.get("cut_helper")
        self.ch = ch if isinstance(ch, dict) else {}
        p = load(self.ir / "進度.json", {})
        self.prog = p if isinstance(p, dict) else {}
        self.reload()
        try:
            st = os.stat(lp(self.ir))
            self.born = getattr(st, "st_birthtime", st.st_ctime)
        except OSError:
            self.born = 0

    def reload(self):
        d = load(self.work / PLAN)
        self.plan = d if isinstance(d, dict) and isinstance(d.get("鏡頭"), list) and d["鏡頭"] else None

    def path(self, x):
        """清單寫的路徑 → 檔案，跟 ddrender.P 同一套"""
        x = Path(str(x))
        if x.is_absolute():
            return x
        return next((b / x for b in (self.folder, HERE) if exists(b / x)), self.folder / x)

    def overlays(self):
        o = (self.plan or {}).get("疊圖")
        return [x for x in o if isinstance(x, dict) and x.get("file")] if isinstance(o, list) else []


def words(x):
    """清單、紀錄裡所有像檔名的字串"""
    if isinstance(x, str):
        if 0 < len(x) < 400 and "\n" not in x:
            yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if k != "原畫格":
                yield from words(v)
    elif isinstance(x, list):
        for v in x:
            yield from words(v)


class Keep:
    """絕對不刪的：素材、清單和紀錄用到的檔（用真正位置和檔案編號比，換個寫法、硬連結也認得）"""

    def __init__(self, film):
        self.files, self.ids, self.dirs, f = set(), set(), [], film
        self.ir = real(f.ir)
        rec = load(f.ir / "配樂底.json", {})
        lists = [f.plan or load(f.work / PLAN), load(f.work / "剪接清單.json"), load(f.ir / "成片.json"), load(f.ir / "配音紀錄.json"),
                 load(f.ir / "配樂紀錄.json"), rec.get("song") if isinstance(rec, dict) else None, load(f.ir / "網路素材紀錄.json"),
                 load(f.ir / "雲端素材紀錄.json"), load(f.cp / "素材清單.json"), load(f.ir / "segments.json"), load(f.ir / "highlights.json"), f.ch]
        whole = {real(x) for x in (f.work, f.cp, f.tmp)}
        for x in {w for y in lists for w in words(y)}:
            if not x.strip(" ./\\"):
                continue
            for b in (f.folder, f.work, f.ir, f.cp / "素材", HERE):
                try:
                    p = Path(x) if Path(x).is_absolute() else b / x
                    if exists(p) and not (isdir(p) and real(p) in whole):
                        self.add(p)
                except (OSError, ValueError):
                    pass
        extra = f.ch.get("extra_folders")
        for d in [f.cp / "素材", *(Path(str(x)) for x in (extra if isinstance(extra, list) else []))]:
            if exists(d):
                self.add(d)
        self.add(f.final)

    def add(self, p):
        r = real(p)
        if isdir(p):
            if r == self.ir or not inside(self.ir, r):
                self.dirs.append(r)
            return
        self.files.add(r)
        try:
            st = os.stat(lp(p))
            if st.st_ino:
                self.ids.add((st.st_dev, st.st_ino))
        except OSError:
            pass

    def has(self, p):
        r = real(p)
        if r in self.files or any(inside(r, d) for d in self.dirs):
            return True
        try:
            st = os.stat(lp(p))
            return bool(st.st_ino) and (st.st_dev, st.st_ino) in self.ids
        except OSError:
            return True


@functools.lru_cache(maxsize=None)
def opens(video):
    """整支讀一遍（抓只有半截的檔），頭、中、尾各解幾格。回 None＝沒問題，否則回原因。"""
    w, _, dur = quality.size(video)
    if not w or dur <= 0:
        return "成片打不開（檔案是空的或壞了）"
    r = run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-map", "0", "-c", "copy", "-f", "null", "-"])
    if r.returncode or re.search(rb"partial file|invalid|truncat|corrupt|error reading", r.stderr or b"", re.I):
        return "成片不完整（檔案只有一部分或壞了）"
    for at in (0, dur / 2, max(0, dur - 1.0)):
        r = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ss", f"{at:.3f}", "-i", video, "-map", "0:v:0", "-t", "0.5", "-f", "framemd5", "-"])
        if r.returncode or not [x for x in (r.stdout or b"").splitlines() if x and not x.startswith(b"#")]:
            return f"成片第 {at:.0f} 秒的畫面讀不出來"
    return None


def plan_length(film):
    """照清單應該多長；算不出來回 None"""
    if not film.plan:
        return None
    try:
        if film.plan.get("長度"):
            return float(film.plan["長度"])
        cuts = load(film.work / "剪接清單.json")
        if not isinstance(cuts, list) or len(cuts) != len(film.plan["鏡頭"]):
            return None
        return sum(float(c["播放秒數"]) if c.get("播放秒數") else float(c["out"]) - float(c["in"]) for c in cuts)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def film_problem(final, reviews=(), film=None):
    """成片能不能放心當唯一的一份。回 None 或一句原因。reviews＝還在的審片版。"""
    why = opens(final)
    if why:
        return why
    dur, checked = quality.size(final)[2], False
    want = plan_length(film) if film else None
    if want:
        checked = True
        if abs(dur - want) > 0.5:
            return f"成片 {dur:.1f} 秒，跟成片清單的 {want:.1f} 秒對不上"
    vs = {v: quality.size(v)[2] for v in reviews if exists(v)}
    vs = {v: d for v, d in vs.items() if d > 0}
    if vs:
        num = lambda v: int((re.findall(r"v(\d+)", Path(v).stem, re.I) or ["0"])[-1])
        last = max(vs, key=lambda v: (num(v), os.stat(lp(v)).st_mtime))
        checked = True
        if abs(dur - vs[last]) > 0.5:
            return f"成片 {dur:.1f} 秒，跟最後一版審片版 {Path(last).name} 的 {vs[last]:.1f} 秒對不上"
    return None if checked else NO_LENGTH


def another_film(film):
    """同一個素材資料夾又送出剪第二支：_ir 已經換成新的那支，不能照舊的收尾"""
    rec = load(film.work / "高畫質輸出紀錄.json", {})
    if isinstance(rec, dict) and rec.get("files"):
        return str(rec.get("sent_at") or "") != str(film.ch.get("sent_at") or "")
    try:
        return time.mktime(time.strptime(str(film.sess.get("updated")), "%Y-%m-%d %H:%M:%S")) > os.stat(lp(film.final)).st_mtime + 2
    except (ValueError, OverflowError, OSError):
        return False


def owner_problem(film):
    """這個 _ir 現在是不是這支片的。回 None 或一句原因。"""
    if another_film(film):
        return NEWER
    f, st = film.final, os.stat(lp(film.final))
    same = real(f.parent) == real(film.folder)
    rec = load(film.work / "高畫質輸出紀錄.json", {})
    files = rec.get("files") if isinstance(rec, dict) and isinstance(rec.get("files"), dict) else {}
    if same and files.get(f.name) == [st.st_size, st.st_mtime_ns]:
        return None
    now = load(film.ir / "成片.json", {})
    now = now.get("video") if isinstance(now, dict) else None
    title = lambda s: re.sub(r"([ _-]*審片版|[ _-]*(v\d+|第\d+版|修改\d*)|_成片\d*)+$", "", s, flags=re.I)
    if now:
        n = film.path(now)
        if real(n) == real(f) or same and real(n.parent) == real(f.parent) and title(n.stem) == title(f.stem):
            return None
        return OTHER
    if film.prog.get("final") and real(film.prog["final"]) == real(f):
        return None
    if same and title(f.stem) in (film.sess.get("title"), (film.plan or {}).get("片名")):
        return None
    return "認不出這個 _ir 是不是這支片的"


def redo_problem(film):
    """刪掉以後能不能照清單重做。回 None 或一句原因。"""
    for d in (film.ir, film.work, film.cp, film.tmp, film.work / "fx"):
        if is_link(d):
            return f"「{d.name}」是指到別的地方的捷徑"
    if real(film.ir) != os.path.normcase(os.path.join(_bare(os.path.realpath(lp(film.folder))), film.ir.name)):
        return "「_ir」的位置怪怪的（可能是捷徑）"
    if not film.plan:
        return "成片清單讀不到，刪掉暫存就沒辦法重做" if exists(film.tmp) or exists(film.work / PLAN) else None
    if os.stat(lp(film.work / PLAN)).st_mtime > os.stat(lp(film.final)).st_mtime + 2:
        return "成片輸出以後，成片清單又改過，兩個可能不一樣了（重新輸出高畫質再收尾）"
    v, sub = film.plan.get("旁白"), film.plan.get("字幕")
    need = [("素材", s.get("src") if isinstance(s, dict) else None) for s in film.plan["鏡頭"]]
    need += [("旁白", x) for x in (v if isinstance(v, list) else [v] if v else [])]
    need += [("字幕", sub.get("稿") if isinstance(sub, dict) else sub)] if sub else []
    for kind, x in need:
        p = film.path(x or "?")
        if not x or not os.path.isfile(lp(p)) or os.stat(lp(p)).st_size == 0:
            return f"{kind}「{Path(str(x)).name}」不在原本的位置，刪掉暫存就沒辦法重做"
    for o in film.overlays():
        p = film.path(o["file"])
        if not exists(p) and not old_layers(film, p):
            return f"疊圖「{Path(str(o['file'])).name}」不在原本的位置，刪掉暫存就沒辦法重做"
    return None


def pngs(d):
    return sorted(Path(d).glob("*.png")) if isdir(d) and not is_link(d) else []


def old_layers(film, d):
    """這個畫格資料夾以前轉好的透明疊層（1.1.4 收尾會刪逐格圖、留疊層，舊片就只剩這一份），新的排前面"""
    if Path(d).suffix or not exists(film.tmp) or is_link(film.tmp):
        return []
    pat = re.compile(rf"疊層_{re.escape(Path(d).name)}_{H12}\.mov", re.I)
    return sorted((x for x in film.tmp.iterdir() if pat.fullmatch(x.name) and not is_link(x)), key=lambda x: -os.stat(lp(x)).st_mtime)


def frame_dirs(film):
    """疊圖裡寫資料夾的：[(資料夾, [清單那幾筆])]。不在 _ir 裡的不碰。"""
    out = {}
    for o in film.overlays():
        p = film.path(o["file"])
        if inside(real(p), real(film.ir)) and (isdir(p) or not exists(p) and old_layers(film, p)):
            out.setdefault(real(p), (p, []))[1].append(o)
    return list(out.values())


def _info(p):
    r = run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
             "stream=nb_read_packets,width,height:format=duration", "-of", "json", p])
    try:
        d = json.loads(r.stdout)
        s = d["streams"][0]
        return int(s["nb_read_packets"]), s["width"], s["height"], float(d["format"]["duration"])
    except Exception:
        return None


def _pixels(p):
    """每一格的指紋（含透明度）"""
    r = run(["ffmpeg", "-nostdin", "-v", "error", "-i", p, "-map", "0:v:0", "-pix_fmt", "rgba", "-f", "framemd5", "-"])
    return None if r.returncode else [x.rsplit(b",", 1)[-1] for x in r.stdout.splitlines() if x and not x.startswith(b"#")]


def _opaque(p, a):
    """整支每一點都不透明？"""
    pr = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", str(p), "-vf", "format=rgba,alphaextract", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    n, ok = 0, True
    while ok:
        b = pr.stdout.read(1 << 22)
        if not b:
            break
        n += len(b)
        ok = b.count(255) == len(b)
    pr.stdout.close()
    pr.wait()
    return ok and n == a[0] * a[1] * a[2]


def shrink(src, base, fps, frames=0):
    """透明疊層 src → 同樣畫面的小檔 base.mp4／.mov，回傳路徑。
    整張不透明的（整個畫面都是範本畫的，最肥）用高畫質 H.264；有透明的用無損、一格一格核對。驗不過回 None。"""
    a = _info(src)
    if not a or a[0] < max(1, frames):
        return None

    def same_len(p):
        b = _info(p)
        return bool(b and a[:3] == b[:3] and abs(a[3] - b[3]) < 0.5 / fps)

    base = str(base)
    if _opaque(src, a):
        o = Path(base + ".mp4")
        r = run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", src, "-c:v", "libx264rgb", "-preset", "medium", "-crf", "10", "-r", fps, o])
        if not r.returncode and same_len(o):
            r = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", o, "-i", src, "-lavfi", "[0:v]format=gbrp[a];[1:v]format=gbrp[b];[a][b]ssim", "-f", "null", "-"])
            m = re.search(rb"All:([\d.]+)", r.stderr or b"")
            if m and float(m[1]) >= 0.98:
                return o
        o.unlink(missing_ok=True)
    want = _pixels(src)
    if not want:
        return None
    best = Path(base + "_0.mov")
    shutil.copyfile(src, best)
    for i, enc in enumerate((["-c:v", "qtrle", "-pix_fmt", "argb"], ["-c:v", "ffv1", "-level", "3", "-pix_fmt", "bgra"]), 1):
        o = Path(f"{base}_{i}.mov")
        r = run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", src, *enc, "-r", fps, o])
        if not r.returncode and o.is_file() and o.stat().st_size < best.stat().st_size and same_len(o) and _pixels(o) == want:
            best.unlink()
            best = o
        else:
            o.unlink(missing_ok=True)
    if _pixels(best) != want:
        best.unlink()
        return None
    o = Path(base + ".mov")
    os.replace(best, o)
    return o


def pack_frames(film, say=print):
    """清單用到的逐格畫面壓成小檔、清單改指到它。回傳壓好的畫格資料夾（可以刪逐格圖了）；壓不成的照原樣留。"""
    todo, keep = frame_dirs(film), film.work / KEPT
    if not todo or is_link(keep):
        return []
    fps, done, names = int(film.plan.get("fps") or 30), [], [d.name for d, _ in todo]
    st = os.stat(lp(film.work / PLAN))
    say(f"字卡、動畫的逐格畫面壓成小檔（{len(todo)} 個，要等一下）…")
    for d, rows in todo:
        try:
            keep.mkdir(exist_ok=True)
            fs = pngs(d)
            if fs:
                import ddrender
                src = ddrender.frames_to_mov(d, fps, film.tmp if exists(film.tmp) else keep)
            elif not isdir(d) and names.count(d.name) == 1:
                src = old_layers(film, d)[0]
            else:
                say(f"「{d.name}」的逐格畫面不見了，疊層照原樣留著")
                continue
            n, name = 1, d.name
            while any(exists(keep / (name + x)) for x in (".mp4", ".mov")):
                n += 1
                name = f"{d.name}_{n}"
            out = shrink(src, keep / name, fps, len(fs))
            if src.parent == keep:
                src.unlink(missing_ok=True)
        except Exception as e:
            say(f"「{d.name}」壓不了，照原樣留著（{type(e).__name__}）")
            continue
        if not out:
            say(f"「{d.name}」壓完跟原本不一樣，照原樣留著")
            continue
        for o in rows:
            o["原畫格"], o["file"] = o["file"], out.relative_to(film.folder).as_posix()
        done.append(d)
    if done:
        plan, new = film.work / PLAN, film.work / (PLAN + ".tmp")
        if not exists(film.work / BACKUP):
            shutil.copy2(plan, film.work / BACKUP)
        new.write_text(json.dumps(film.plan, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(new, plan)
        os.utime(plan, ns=(st.st_atime_ns, st.st_mtime_ns))
        film.reload()
    return done


def lib_copies():
    """電腦裡本來就有的字型、特效示範素材：{檔名: {大小…}}。複製來的才刪，用戶自己放的留。"""
    import ddrender
    home = Path.home() / ".cut-helper"
    cfg = load(home / "設定.json", {})
    libs = cfg.get("fx_libs") if isinstance(cfg, dict) else None
    libs = [HERE / "特效", home / "素材" / "特效", Path.home() / ".cut-helper" / "素材" / "特效",
            *(Path(str(x)) for x in (libs if isinstance(libs, list) else []))]
    out = {}
    for d in [*ddrender.FONT_DIRS, *libs]:
        for p, st in walk(d) if exists(d) else []:
            if p.suffix.lower() in FONT or "示範素材" in p.parts:
                out.setdefault(p.name.lower(), set()).add(st.st_size)
    return out


def mentions(film):
    """(清單和範本, 程式) 裡寫到的字，拿檔名去找就知道有沒有用到"""
    skip = {"進度.json", "已看.json", "色調紀錄.json", "配樂底.json", "字幕對時.json", "輸出前檢查.json", BACKUP}
    code, lists = [], []
    for p, st in walk(film.ir):
        ext = p.suffix.lower()
        if ext not in (".py", ".js", ".mjs", ".json", ".html", ".htm", ".css") or st.st_size > 3 << 20 or p.name in skip or film.tmp in p.parents:
            continue
        try:
            with open(lp(p), encoding="utf-8", errors="ignore") as f:
                t = f.read()
        except OSError:
            continue
        if "\\u" in t:
            t += re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), t)
        (code if ext in (".py", ".js", ".mjs") else lists).append(t)
    return "\n".join(lists).lower(), "\n".join(code).lower()


def series(files):
    """逐格截圖：同一個資料夾、同樣開頭、3 位以上連號、24 張以上"""
    g = {}
    for p in files:
        m = re.fullmatch(r"(.*?)(\d{3,})", p.stem)
        if m:
            g.setdefault((p.parent, m[1], len(m[2]), p.suffix.lower()), []).append((int(m[2]), p))
    return {p for v in g.values() if len(v) >= 24 and max(v)[0] - min(v)[0] < len(v) * 1.05 for _, p in v}


def deletable(film, packed=(), guess=False):
    """可以刪的檔 ([(Path, 大小)], Keep)。packed＝已經壓好的畫格資料夾；guess＝只是列清單（還沒壓，先當作會壓）。"""
    keep, out, frames = Keep(film), [], [d for d, _ in frame_dirs(film)]
    done = {real(d) for d in (frames if guess else packed)}
    keep.dirs = [d for d in keep.dirs if d not in done]
    for d in frames:
        if real(d) not in done and not pngs(d):
            for x in old_layers(film, d):
                keep.add(x)
    mus = (film.plan or {}).get("配樂")
    if isinstance(mus, dict) and mus.get("file") and not exists(film.path(mus["file"])):
        for x in ("配樂底.wav", "mix.wav"):
            if exists(film.tmp / x):
                keep.add(film.tmp / x)
    (lists, code), libs = mentions(film), None
    alls = [x for root in (film.work, film.cp, film.ir / "剪片小幫手_縮圖", film.ir / "小檔", film.ir / "總覽", *film.ir.glob("審查_上一支_*")) if exists(root) and not is_link(root) for x in walk(root)]
    seq = series([p for p, _ in alls if p.suffix.lower() in IMG])
    for p, st in alls:
        parts, ext, name = p.relative_to(film.ir).parts, p.suffix.lower(), p.name.lower()
        if p.name in DRAFTS or KEEP_DIRS & set(parts[:-1]) or keep.has(p):
            continue
        ours = st.st_mtime >= film.born - 2
        in_tmp, top = film.tmp in p.parents, len(parts) == 2
        t = p.relative_to(film.tmp).as_posix() if in_tmp else ""
        ok = False
        if parts[0] == "小檔":
            ok = len(parts) == 2 and ext == ".mp4" and ours and exists(p.with_suffix(".json"))
        elif parts[0] == "總覽":
            ok = len(parts) == 2 and ours and p.name.startswith("總覽_")
        elif ext == ".png" and real(p.parent) in done:
            ok = True
        elif in_tmp and film.plan and (TMP_SMALL.fullmatch(t) or TMP_MEDIA.fullmatch(t)):
            ok = bool(TMP_SMALL.fullmatch(t)) or by_ffmpeg(p)
        elif PAID.search("/".join(parts[1:])):
            ok = False
        elif "示範素材" in parts or ext in FONT:
            if libs is None:
                libs = lib_copies()
            ok = st.st_size in libs.get(name, ())
        elif not ours:
            ok = False
        elif ext in IMG and name not in lists and name not in code:
            ok = (p in seq or parts[0] == "剪片小幫手_縮圖" or bool(SHOT.search(p.stem))
                  or top and parts[0].startswith("審查") and bool(SAMPLES.match(p.stem)))
        elif {"fx", "_clips"} <= set(parts[1:-1]):
            ok = ext in VID | AUD | IMG and by_ffmpeg(p)
        elif ext in VID and top and (parts[0].startswith("審查") or name.startswith("s_")):
            ok = name not in lists and (bool(film.plan) or name not in code) and by_ffmpeg(p)
        if ok:
            out.append((p, st.st_size))
    return out, keep


def remove(film, items, keep):
    """真的刪。每個檔刪之前再核對一次。回傳 (刪幾個, 騰出多少, [刪不掉的])"""
    root, n, freed, bad, dirs = real(film.ir), 0, 0, [], set()
    for p, _ in items:
        try:
            parts = p.relative_to(film.ir).parts
            chain = [p, *p.parents][:len(parts) + 1]
            if any(is_link(x) for x in chain) or real(p) != os.path.normcase(os.path.join(root, *parts)):
                continue
            if keep.has(p) or p.name in DRAFTS:
                continue
            st = os.lstat(lp(p))
            if not stat.S_ISREG(st.st_mode):
                continue
            os.unlink(lp(p))
            n += 1
            freed += st.st_size if st.st_nlink <= 1 else 0
            dirs.update(chain[1:-2])
        except (OSError, ValueError):
            bad.append(p)
    for d in sorted(dirs, key=lambda x: -len(x.parts)):
        try:
            if not is_link(d):
                os.rmdir(lp(d))
        except OSError:
            pass
    return n, freed, bad


NOTE = """這支片過案了，能從素材重做的暫存已經清掉。

還要改這支片（給接手的 AI）：
1. 改 _ir/work/成片清單.json，照常跑 _ir/work/render.py 出審片版、加 --final 出高畫質。接好的鏡頭、混音、字型會自動從素材重做，第一次比較久。
2. 字卡、動畫：逐格畫面已經壓成一個檔放在 _ir/work/疊圖留底/，清單的「疊圖」指到那裡，不用重做就能出片。
   要改字、改樣子才需要重做：用範本（_ir/work/ 裡的 html，或特效目錄同編號的 template.html）重新輸出逐格畫面，再把清單那一筆的 file 改成新的資料夾。
   「原畫格」記的是原本的資料夾名；改之前的清單備份在 _ir/work/成片清單_收尾前.json。
3. 範本缺字型、示範素材、_clips 影片片段：字型和示範素材從特效庫重新複製，片段從原始素材重新剪。
4. 配音、生成的畫面和圖、音樂、網路素材、版型、設定、紀錄都還在，不要重做（有的要花錢）。
"""


def sizes(film):
    """量實際大小：原素材、成片、其他（_ir、舊版、審片紀錄）、其他裡面做不回來的。素材資料夾太大（整顆硬碟）原素材就是 None。"""
    f, root, ir = film.final, os.path.normcase(str(film.folder)), os.path.normcase(str(film.ir))
    fin = [x for x in (f, f.with_suffix(".srt"), f.with_name(f.stem + "_字幕樣式.json")) if exists(x)]
    names = {os.path.normcase(str(x)) for x in fin}
    b, keep, a, c, paid, big = sum(os.stat(lp(x)).st_size for x in fin), Keep(film), 0, 0, 0, {}
    for p, st in walk(film.ir):
        c += st.st_size
        rel = p.relative_to(film.ir).parts
        if keep.has(p) or KEEP_DIRS & set(rel) or PAID.search("/".join(rel)):
            paid += st.st_size
        else:
            big[p.parent] = big.get(p.parent, 0) + st.st_size
    try:
        for p, st in walk(film.folder, time.time() + 20):
            r = os.path.normcase(str(p))
            if inside(r, ir) or r in names:
                continue
            old = p.name.endswith("_字幕樣式.json") or p.relative_to(film.folder).parts[0] in ("_審片意見", "舊版") \
                or p.suffix.lower() in (".mp4", ".srt") and exists(p.with_name(p.stem + "_字幕樣式.json"))
            if old:
                c += st.st_size
            else:
                a += st.st_size
    except TimeoutError:
        a = None
    return {"原素材": a, "成片": b, "其他": c, "做不回來": paid, "最肥": sorted(big.items(), key=lambda x: -x[1])[:3],
            "全部": None if a is None else a + c + (b if inside(os.path.normcase(str(f)), root) else 0)}


def examine(final, ir, reviews=()):
    """全部核對一次。回 (Film, 成片有問題所以什麼都不能刪的原因, _ir 暫存不能清的原因)，沒問題就是 None"""
    film = Film(final, ir) if ir else None
    try:
        who = owner_problem(film) if film else None
        if who in (NEWER, OTHER):
            return film, who, who
        stop = film_problem(final, reviews, film)
        if stop:
            return film, None if stop == NO_LENGTH else stop, stop
        if not film:
            return None, None, "沒有 _ir"
        return film, None, (None if quality.is_full(final) else "成片不是高畫質版") or who or redo_problem(film)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        why = f"核對時出錯（{type(e).__name__}：{e}）"
        return film, why, why


def clean(film, say=print):
    """examine 過了才可以叫。壓畫格 → 刪暫存 → 寫說明。回傳 (刪幾個, 騰出多少)"""
    before = sum(st.st_size for _, st in walk(film.ir))
    packed = pack_frames(film, say) if film.plan else []
    items, keep = deletable(film, packed)
    n, freed, bad = remove(film, items, keep)
    if packed:
        freed = max(0, before - sum(st.st_size for _, st in walk(film.ir)))
    note = film.work / "已清理.txt"
    if n and exists(film.work) and not is_link(note):
        note.write_text(NOTE.format(t=time.strftime("%Y-%m-%d"), size=mb(freed)), encoding="utf-8")
    if bad:
        say(f"有 {len(bad)} 個檔刪不掉（正在使用中或設成唯讀），例如 {bad[0].name}。關掉正在用它的程式，再執行一次就會繼續清。")
    return n, freed


def summary(film, freed):
    """收尾最後那一行白話"""
    s = sizes(film)
    did = f"清掉 {mb(freed)}" if freed >= 104858 else "暫存已經很乾淨"
    if s["全部"] is None:
        t = f"{did}，_ir 現在 {mb(s['其他'])}（素材資料夾太大，沒有整個量）"
    else:
        t = f"{did}，資料夾現在 {mb(s['全部'])}（原素材 {mb(s['原素材'])}、成片 {mb(s['成片'])}、其他 {mb(s['其他'])}）"
    if s["做不回來"] >= 1048576:
        t += f"。其他裡面 {mb(s['做不回來'])} 是配音、字卡動畫、網路素材這類刪了做不回來的，所以留著"
    if s["其他"] - s["做不回來"] > 100 << 20:
        t += "\n分不出能不能重做、先留著的，最大的在：" + "、".join(f"{p.relative_to(film.folder).as_posix()}（{mb(n)}）" for p, n in s["最肥"])
    return t

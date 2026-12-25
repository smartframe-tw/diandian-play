#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""影片審查要的資料先算好（給房間的審片頁用）；用戶送出的意見寫成檔案。Linux、沒有顯卡可以跑。

  審片資料.py "<審片版影片>" ["<這支片的資料夾>"] [--出 <檔案.js>]
      輸出一個檔：字幕、標點、字幕樣式、聲音波形、換鏡點、影片小圖、審片提醒。沒給 --出 就放在 _ir/審片資料_<影片檔名>.js。
      副檔名寫 .json 就是純 JSON；寫 .js 是同一份 JSON 外面包一層，房間不管檔案放哪裡都讀得到（建議用 .js）。
  審片資料.py --意見 <送出的資料.json> "<審片版影片>"
      寫成 _審片意見/<影片檔名>/：審片意見_月日_時分.md、畫記_XX.jpg（從原片截圖，畫上他圈的紅線）、字幕_修改後.srt。

欄位說明：backend/審片資料.md。
中間這些函式跟電腦版點點審（core/review/review_server.py）一樣，改了要兩邊一起改。
"""
import array
import base64
import difflib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAFE_NAME = re.compile(r"^[\w一-鿿\-\.]+\.(jpg|srt|md)$")
FONT_DIRS = [Path.home() / ".cut-helper" / "素材" / "字型", HERE / "fonts"]
CHARS = HERE.parents[1] / "room" / "assets" / "審片" / "字集.txt"   # 房間的字型檔裡有哪些字


def say(*a):
    print(*a, flush=True)


def font_file(stem):
    for d in FONT_DIRS:
        hit = next((f for f in sorted(d.glob((stem or "?") + ".*")) if f.suffix.lower() in (".otf", ".ttf", ".ttc")), None)
        if hit:
            return hit
    return None


def find_tool(name):
    """找 ffmpeg／ffprobe：先找系統的；用戶電腦沒有的話，用剪輯技能裝的 static-ffmpeg。"""
    p = shutil.which(name)
    if p:
        return p
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths(weak=True)
        p = shutil.which(name)
        if p:
            return p
    except Exception:
        pass
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass
    return None


def parse_srt(path):
    txt = Path(path).read_text(encoding="utf-8-sig", errors="replace").replace("\r", "")
    cues = []
    pat = re.compile(r"(\d+):(\d+):(\d+)[,\.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,\.](\d+)")
    for block in re.split(r"\n\s*\n", txt):
        lines = [l for l in block.split("\n") if l.strip() != ""]
        for i, l in enumerate(lines):
            m = pat.search(l)
            if m:
                g = [int(x) for x in m.groups()]
                st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                text = "\n".join(lines[i + 1:]).strip()
                if text:
                    cues.append({"start": round(st, 3), "end": round(en, 3), "text": text})
                break
    return cues


def find_srt(video: Path):
    """成品旁邊找字幕：同名 .srt；字卡版就找乾淨版的 .srt。"""
    cands = [video.with_suffix(".srt")]
    stem = video.stem
    for tail in ("_字卡版", "_手機版", "_字幕版"):
        if stem.endswith(tail):
            cands.append(video.with_name(stem[: -len(tail)] + ".srt"))
    for c in cands:
        if c.exists():
            return c
    return None


def compute_peaks(ffmpeg, video: Path, box):
    """每 10 毫秒一個音量值（0~255），給前端畫波形。"""
    try:
        p = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "8000",
             "-f", "s16le", "-"], capture_output=True)
        raw = p.stdout
        a = array.array("h")
        a.frombytes(raw[: len(raw) // 2 * 2])
        if sys.byteorder != "little":
            a.byteswap()
        step = 80
        peaks = []
        for i in range(0, len(a), step):
            seg = a[i:i + step]
            peaks.append(max(max(seg), -min(seg)))
        top = max(peaks) if peaks else 1
        top = max(top, 1)
        box["peaks"] = [min(255, int(v * 255 / top)) for v in peaks]
        box["rate"] = 100
    except Exception as e:  # 沒有聲音軌或 ffmpeg 壞了：波形留空，其他功能照常
        box["peaks"] = []
        box["rate"] = 100
        box["error"] = str(e)
    finally:
        box["done"].set()


def compute_cuts(ffmpeg, video: Path, box):
    """找影片裡換畫面的地方（剪接點，秒），給「這裡加轉場」對齊用。縮小到 160 寬再比畫面，結果存暫存資料夾重複用。"""
    try:
        cache = Path(tempfile.gettempdir()) / "點點審_剪接點" / f"{video.stem}_{int(video.stat().st_mtime)}.json"
        if cache.is_file():
            box["cuts"] = json.loads(cache.read_text(encoding="utf-8"))
            return
        p = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video), "-an", "-vf", "scale=160:-2,select='gt(scene,0.3)',showinfo",
                            "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        cuts = []
        for t in re.findall(r"pts_time:([\d.]+)", p.stderr):
            t = round(float(t), 2)
            if t > 0.3 and (not cuts or t - cuts[-1] > 0.4):   # 連續幾格都在變（快閃、轉場本身）只算一個
                cuts.append(t)
        box["cuts"] = cuts
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(cuts), encoding="utf-8")
    except Exception as e:
        box["cuts"] = []
        box["cuts_error"] = str(e)
    finally:
        box["cuts_done"].set()


def probe_duration(video: Path):
    ffprobe = find_tool("ffprobe")
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", str(video)], capture_output=True, text=True)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def probe_size(video):
    """畫面的 (寬, 高)，讀不到回 (0, 0)"""
    try:
        r = subprocess.run([find_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True)
        w, h = r.stdout.strip().split()[0].split(",")[:2]
        return int(w), int(h)
    except Exception:
        return 0, 0


def find_ir(video: Path):
    """這支片的 _ir（點點剪的紀錄資料夾）：成片旁邊，或往上幾層"""
    return next((d / "_ir" for d in list(video.parents)[:4] if (d / "_ir").is_dir()), None)


def font_em(name):
    """.ass 的字型名 → (點點剪的字型名稱, 字級換算比例)。.ass 的字級是整行高，網頁的是字身高，要照字型檔換算。"""
    key = re.sub(r"[\s\-_]", "", name or "").lower()
    table = [("sourcehansanstcheavy", "粗黑", "SourceHanSansTC-Heavy"), ("sourcehansans", "黑體", "SourceHanSansTC-Medium"),
             ("notosanstc", "黑體", "SourceHanSansTC-Medium"), ("gensenrounded", "圓體", "GenSenRounded2TW-B"),
             ("genryumin", "明體", "GenRyuMin2TW-B"), ("lxgwwenkai", "手寫楷書", "LXGWWenKaiTC-Medium"),
             ("chirongoround", "綜藝粗圓", "ChironGoRoundTC-900H"), ("cubic", "像素", "Cubic"),
             ("gensekigothic", "特粗黑", "GenSekiGothic2TW-H"), ("sourcehanserif", "粗明體", "SourceHanSerifTC-Heavy"),
             ("openhuninn", "粉圓", "jf-openhuninn-2.1"), ("lxgwmarker", "漫畫黑", "LXGWMarkerGothic-Regular"),
             ("naikai", "手寫內海", "NaikaiFont-Bold"), ("chenyuluoyan", "手寫細字", "ChenYuluoyan-2.0-Thin")]
    label, stem = next(((v, s) for k, v, s in table if key.startswith(k)), (name or None, None))
    ratio = 0.8
    try:
        with open(font_file(stem), "rb") as fh:
            d = fh.read()
        o = struct.unpack(">I", d[12:16])[0] if d[:4] == b"ttcf" else 0
        t = {d[i:i + 4]: struct.unpack(">I", d[i + 8:i + 12])[0]
             for i in range(o + 12, o + 12 + 16 * struct.unpack(">H", d[o + 4:o + 6])[0], 16)}
        upm = struct.unpack(">H", d[t[b"head"] + 18:t[b"head"] + 20])[0]
        ratio = upm / sum(struct.unpack(">HH", d[t[b"OS/2"] + 74:t[b"OS/2"] + 78]))
    except Exception:
        pass
    return label, ratio


def ass_style(video: Path, h):
    """沒附 _字幕樣式.json 時，找同資料夾的 .ass（燒字幕用的原始檔；沒有就找 _ir 輸出暫存裡的），內容對得上這支片才用，
    讀出成品真正的字級、位置、字型。讀不到回 None。"""
    try:
        srt = find_srt(video)
        norm = lambda s: re.sub(r"\{[^}]*\}|\\[Nnh]|\s", "", s)
        want = {norm(c["text"]) for c in parse_srt(srt)} if srt else set()
        if not want:
            return None
        best = None
        new = lambda fs: sorted(fs, key=lambda x: -x.stat().st_mtime)[:12]
        ir = find_ir(video)
        for f in new(video.parent.glob("*.ass")) + new((ir / "work").glob("*/字幕.ass") if ir else []):
            txt = f.read_text(encoding="utf-8-sig", errors="replace")
            ry = re.search(r"PlayResY:\s*(\d+)", txt)
            styles, rows, fmt = {}, [], []
            for l in txt.splitlines():
                if l.startswith("Format:") and "Fontname" in l:
                    fmt = [x.strip() for x in l[7:].split(",")]
                elif l.startswith("Style:") and fmt:
                    st = dict(zip(fmt, [x.strip() for x in l[6:].split(",")]))
                    styles[st.get("Name")] = st
                elif l.startswith("Dialogue:"):
                    p = l[9:].split(",", 9)
                    if len(p) == 10 and norm(p[9]) in want:
                        rows.append((p[3].strip(), p[7], p[9]))
            hit = len({norm(r[2]) for r in rows}) / len(want)
            if not ry or hit < 0.6 or (best and hit <= best[0]):
                continue
            name = max({r[0] for r in rows}, key=[r[0] for r in rows].count)
            st, H = styles.get(name), int(ry.group(1))
            if not st:
                continue
            size, al = float(st["Fontsize"]), int(st["Alignment"])
            ys = [float(m.group(1)) for r in rows if r[0] == name
                  for m in [re.search(r"\\pos\([^,]+,\s*([\d.]+)", r[2])] if m]
            y = max(set(ys), key=ys.count) if ys else {0: H - float(st["MarginV"]), 1: H / 2, 2: float(st["MarginV"])}[(al - 1) // 3]
            y += {0: -size / 2, 1: 0, 2: size / 2}[(al - 1) // 3]   # 換成字的中心
            label, ratio = font_em(st["Fontname"])
            best = (hit, {"px": size * ratio * float(st.get("ScaleY") or 100) / 100 * h / H, "pos": round(y / H * 100, 1), "font": label})
        return best and best[1]
    except Exception:
        return None


def measure_sub(video: Path, cues, W, H):
    """樣式檔、.ass 都沒有時，抽幾格畫面讀字，量出字幕真正的字身高和位置（中文每個字一樣寬，字距＝字身高）。
    要對得上字幕檔的字、幾句量出來一致才用；量不到回 None。"""
    try:
        d = HERE
        if not (W and H):
            return None
        if str(d) not in sys.path:
            sys.path.append(str(d))
        import ocr
        han = re.compile(r"[\u4e00-\u9fff]+")
        good = [c for c in cues if han.fullmatch(c["text"]) and len(c["text"]) >= 4 and c["end"] - c["start"] >= 0.5]
        pick = sorted(good, key=lambda c: -len(c["text"]))[:6]   # 挑長句：外框留白分到每個字才少
        at = {round((c["start"] + c["end"]) / 2, 2): c["text"] for c in pick}
        rows = []
        for t, lines in (ocr.frames_text(str(video), list(at)) or {}).items():
            want, best = at[t], None
            for l in lines:
                got = re.sub(r"\s", "", l["text"])
                r = difflib.SequenceMatcher(None, want, got, autojunk=False).ratio()
                if len(got) == len(want) and r >= 0.6 and (not best or r > best[0]):   # 字數一樣才量得準
                    # 框比字寬一點點（實測約 0.07 個字）
                    best = (r, l["w"] * W / (len(want) + 0.07), (l["y"] + l["h"] / 2) * 100)
            if best:
                rows.append(best[1:])
        if len(rows) < 2:
            return None
        med = lambda x: sorted(x)[len(x) // 2]
        em = [w for w, _ in rows]
        px = med(em)
        if not px or sum(abs(e / px - 1) < 0.06 for e in em) < len(em) * 0.6:
            return None
        return {"px": round(px, 1), "pos": round(med([y for _, y in rows]), 1)}
    except Exception:
        return None


def sub_style(video: Path, px=None, pos=None, measured=None):
    """這支片字幕「現在」真正的樣子，讓網頁預覽的 100% 等於成品。
    來源（後面的蓋前面）：照畫面比例估 → 從畫面量（measure_sub）→ 同資料夾的 .ass → 影片旁 <片名>_字幕樣式.json {"字級":75,"位置":72,"字型":"圓體"} → 指令 --字級／--字幕位置。
    字級＝成品畫面上的字高（像素，以這支影片的解析度為準）；位置＝字幕中心離上緣 %；
    字型＝點點剪的字型名稱（黑體／粗黑／圓體／明體／手寫楷書／綜藝粗圓／像素／特粗黑／粗明體／粉圓／漫畫黑／手寫內海／手寫細字），或電腦裡字型的名稱。"""
    font = None
    side = video.with_name(video.stem + "_字幕樣式.json")
    if side.exists():
        try:
            j = json.loads(side.read_text(encoding="utf-8-sig"))
            px = px if px is not None else j.get("字級")
            pos = pos if pos is not None else j.get("位置")
            font = j.get("字型")
        except Exception:
            say(f"⚠️ {side.name} 讀不懂，字幕樣式先用預設。")
    w, h = probe_size(video)
    h = h or 1920
    if px is None or pos is None or not font:
        got = ass_style(video, h) or {}
        px = px if px is not None else got.get("px")
        pos = pos if pos is not None else got.get("pos")
        font = font or got.get("font")
    if measured:
        px = px if px is not None else measured["px"]
        pos = pos if pos is not None else measured["pos"]
    known = px is not None
    # 都沒有：用點點剪的建議值（page.html 的 SUBREC：字級佔畫面寬 %、中心離上緣 %）× 黑體字身高比例 0.691，直式 1080x1920 約 56px
    r = (w or h * 9 / 16) / h
    base, mid = (7.5, 70.0) if r < 0.9 else (5, 82.0) if r < 1.2 else (4.6, 88.0)
    px = float(px) if known else round(r * h * base / 100 * 0.691, 1)
    return {"known": known, "px": px, "h": h, "frac": px / h,
            "pos": float(pos) if pos is not None else mid, "posKnown": pos is not None, "font": font}


MARKS = "，。、！？；：,.!?;:…"
_DROP = re.compile(r"[\s〔〕*#_>`|" + re.escape(MARKS + "「」『』（）()《》〈〉【】[]\"'“”‘’—–～~-") + "]")


def _match_marks(texts, src):
    """每句字幕（去標點）在 src 裡找同樣的字，回傳 [帶標點的原句 或 None]。只認內容完全一樣的；同樣的字出現好幾次又分不出是哪一次，就不用。"""
    src = re.sub(r"(?m)^[ \t]*(?:[#>*-]+|\d+[.、)])[ \t]+", "", src)
    at = [i for i, ch in enumerate(src) if not _DROP.match(ch)]
    flat = "".join(src[i] for i in at).lower()
    keys = [_DROP.sub("", t).lower() for t in texts]
    hit = [None] * len(texts)
    for i, k in enumerate(keys):   # 先放只出現一次的，當定位點
        if len(k) >= 4 and flat.count(k) == 1:
            hit[i] = flat.find(k)

    def piece(p, k):
        e = at[p + len(k) - 1] + 1
        while e < len(src) and src[e] != "\n" and _DROP.match(src[e]) and src[e] not in "「『（(《〈【[#*〔":
            e += 1
        return src[at[p]:e].replace("〔", "").replace("〕", "").replace("\n", "").rstrip()
    out = [None] * len(texts)
    end = 0
    for i, k in enumerate(keys):
        if not k:
            continue
        p = hit[i]
        if p is None:
            nxt = next((hit[j] for j in range(i + 1, len(keys)) if hit[j] is not None), len(flat))
            q = flat.find(k, end)
            if q >= 0 and (q == end or (len(k) >= 2 and (q + len(k) <= nxt or q - end <= 40))):
                p = q
            else:   # 位置對不上：每次出現的標點都一樣才用
                ps, q = [], flat.find(k)
                while q >= 0 and len(ps) < 50:
                    ps.append(q)
                    q = flat.find(k, q + 1)
                same = {piece(x, k) for x in ps}
                if len(k) >= 2 and len(same) == 1:
                    out[i] = same.pop()
                continue
        out[i], end = piece(p, k), p + len(k)
    return out


def _script_texts(video: Path):
    """舊片沒有存原句：_ir 和成片旁邊的旁白稿、腳本、逐字稿（稿子優先，逐字稿最後）"""
    ir, files = find_ir(video), []
    if ir:
        for root, ds, fs in os.walk(ir):
            ds[:] = [x for x in ds if not x.startswith((".", "node_modules"))]
            files += [Path(root) / f for f in fs]
            if len(files) > 4000:
                break
    word = re.compile("旁白|腳本|口播|文案|逐字稿|稿|script", re.I)
    for d in dict.fromkeys([video.parent] + ([ir.parent] if ir else [])):
        files += [f for f in d.iterdir() if f.is_file() and word.search(f.name)]
    texts, trans = [], []
    for f in files:
        try:
            if f.stat().st_size > 8_000_000:
                continue
            if f.name.endswith(".transcript.json"):
                segs = json.loads(f.read_text(encoding="utf-8-sig")).get("segments", [])
                trans.append("\n".join(str(s.get("text", "")) for s in segs))
            elif f.suffix.lower() in (".txt", ".md") and f.stat().st_size < 400_000:
                texts.append((0 if word.search(f.name) else 1, -f.stat().st_mtime, f.read_text(encoding="utf-8-sig", errors="ignore")))
        except Exception:
            continue
    return [t for _, _, t in sorted(texts)][:60] + trans[:40]


def cue_marks(video: Path, cues):
    """每句字幕帶標點的樣子（跟 cues 同順序），找不到的是 None。"""
    texts = [c["text"] for c in cues]
    out = [None] * len(texts)
    if not texts:
        return out

    def use(src, least):
        got = _match_marks(texts, src)
        n = sum(x is not None for x in got)
        # 來源本身要有標點，不然對到了也沒用，還會擋住後面有標點的來源
        if not n or n < len(texts) * least or sum(bool(x) and any(m in x for m in MARKS) for x in got) < n * 0.3:
            return
        for i, x in enumerate(got):
            if out[i] is None and x is not None:
                out[i] = x
    try:
        side = video.with_name(video.stem + "_字幕樣式.json")
        if side.exists():
            use("\n".join(json.loads(side.read_text(encoding="utf-8-sig")).get("原句") or []), 0)
    except Exception:
        pass
    if None in out:
        try:
            for t in _script_texts(video):
                use(t, 0.4)   # 不是同一支片的稿子不能拿來湊
                if None not in out:
                    break
        except Exception:
            pass
    return out


def draw_marks(ffmpeg, video: Path, t, strokes):
    """手機版畫記：從原片截那一格（長邊 1280），把紅線畫上去，跟電腦版存的圖一樣。"""
    from PIL import Image, ImageDraw
    import io
    r = subprocess.run([ffmpeg, "-v", "error", "-ss", f"{max(0.0, float(t)):.3f}", "-i", str(video),
                        "-frames:v", "1", "-vf", "scale='if(gt(iw,ih),min(1280,iw),-2)':'if(gt(iw,ih),-2,min(1280,ih))'",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    im = Image.open(io.BytesIO(r.stdout)).convert("RGB")
    w, h = im.size
    lw = max(4, round(w / 160))
    d = ImageDraw.Draw(im)
    for s in strokes or []:
        pts = [(p[0] * w, p[1] * h) for p in s]
        if len(pts) == 1:
            pts = pts * 2
        d.line(pts, fill=(255, 45, 45), width=lw, joint="curve")
        for x, y in (pts[0], pts[-1]):  # 圓頭
            d.ellipse([x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2], fill=(255, 45, 45))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def write_outputs(out_dir: Path, md_text, images, srt_text, state, stamp=None):
    """把審片意見寫成檔案。電腦版（/save）和手機版匯入（--匯入）共用，產出一模一樣。
    images: [(檔名, jpg bytes)]"""
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("畫記_*.jpg"):
        old.unlink()
    files = []
    for name, data in images:
        name = os.path.basename(name or "")
        if not SAFE_NAME.match(name):
            continue
        (out_dir / name).write_bytes(data)
        files.append(name)
    srt_out = out_dir / "字幕_修改後.srt"
    if srt_text:
        srt_out.write_text(srt_text, encoding="utf-8")
    elif srt_out.exists():
        srt_out.unlink()
    stamp = stamp if (stamp and re.fullmatch(r"\d{4}_\d{4}", stamp)) else time.strftime('%m%d_%H%M')
    md = out_dir / f"審片意見_{stamp}.md"
    md.write_text(md_text or "", encoding="utf-8")
    if state is not None:
        (out_dir / "狀態.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return md, files


# ---------- 房間的審片頁多要的兩樣 ----------
def make_thumbs(ffmpeg, video, dur):
    """整支片每隔幾秒一張小圖，拼成一張大圖：修改清單的縮圖用（房間常常不能自己從影片截圖）。"""
    w, h = probe_size(video)
    if not (w and h and dur):
        return None
    dt = max(1.0, dur / 150)
    n, cols, k = int(dur / dt) + 1, 10, 160 / max(w, h)
    tw, th = round(w * k / 2) * 2, round(h * k / 2) * 2
    r = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-an", "-vf",
                        f"fps=1/{dt:.4f}:round=near,scale={tw}:{th},tile={cols}x{math.ceil(n / cols)}", "-frames:v", "1", "-q:v", "6",
                        "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True)
    if not r.stdout:
        return None
    return {"dt": round(dt, 4), "n": n, "cols": cols, "w": tw, "h": th, "src": "data:image/jpeg;base64," + base64.b64encode(r.stdout).decode()}


FONT_USED = ["SourceHanSansTC-Medium", "SourceHanSansTC-Heavy", "GenSenRounded2TW-B", "GenRyuMin2TW-B", "LXGWWenKaiTC-Medium", "ChironGoRoundTC-900H", "Cubic",
             "GenSekiGothic2TW-H", "SourceHanSerifTC-Heavy", "jf-openhuninn-2.1", "LXGWMarkerGothic-Regular", "NaikaiFont-Bold", "ChenYuluoyan-2.0-Thin"]


def rare_fonts(cues):
    """房間的字型只帶常用字；這支片字幕裡有比較少見的字，就把那幾個字補進來。沒有就回空的。"""
    try:
        have = set(CHARS.read_text(encoding="utf-8"))
        miss = "".join(sorted({c for q in cues for c in q["text"] if c not in have and not c.isspace()}))
        if not miss:
            return {}
        import io
        from fontTools import subset
        out = {}
        for stem in FONT_USED:
            f = font_file(stem)
            if not f:
                continue
            o = subset.Options()
            o.flavor, o.hinting, o.ignore_missing_unicodes = "woff", False, True
            t = subset.load_font(str(f), o, lazy=True)
            s = subset.Subsetter(o)
            s.populate(text=miss)
            s.subset(t)
            b = io.BytesIO()
            subset.save_font(t, b, o)
            out[stem] = "data:font/woff;base64," + base64.b64encode(b.getvalue()).decode()
        return out
    except Exception as e:
        say(f"△ 少見字的字型沒帶到（{e}），預覽會用一般字代替，成品不受影響")
        return {}


def review_data(video: Path, folder=None):
    """一支片的審片資料（dict）。"""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ERROR: 找不到 ffmpeg")
    box = {"done": threading.Event(), "cuts_done": threading.Event()}
    ts = [threading.Thread(target=f, args=(ffmpeg, video, box)) for f in (compute_peaks, compute_cuts)]
    for t in ts:
        t.start()
    srt = find_srt(video)
    cues = parse_srt(srt) if srt else []
    marks, style = cue_marks(video, cues), sub_style(video)
    if cues and not style["known"]:
        style = sub_style(video, measured=measure_sub(video, cues, *probe_size(video)))
    dur = probe_duration(video)
    thumbs, fonts = make_thumbs(ffmpeg, video, dur), rare_fonts(cues)
    for t in ts:
        t.join()
    ir = (Path(folder) / "_ir") if folder else find_ir(video)
    note = ir / "審片提醒.md" if ir else None
    note = note.read_text(encoding="utf-8", errors="replace")[:6000] if note and note.is_file() and note.stat().st_mtime >= video.stat().st_mtime - 5 else ""
    w, h = probe_size(video)
    k = re.fullmatch(r"(.+)_v(\d+)", video.stem)
    d = {"格式": 1, "title": k[1] if k else video.stem, "version": int(k[2]) if k else 1, "path": str(video), "duration": round(dur, 3), "width": w, "height": h,
         "srt": str(srt) if srt and cues else None, "cues": cues, "marks": marks, "subStyle": style,
         "peaks": base64.b64encode(bytes(box["peaks"])).decode(), "rate": box["rate"], "thumbs": thumbs, "note": note}
    if "cuts_error" not in box:
        d["cuts"] = box["cuts"]
    if fonts:
        d["fonts"] = fonts
    return d


def write_notes(sub: Path, video: Path):
    """用戶按「送出」的那包資料 → 跟電腦版點點審一樣的檔案。"""
    t = sub.read_text(encoding="utf-8-sig")
    d = json.JSONDecoder().raw_decode(t[t.index("{"):])[0]
    if isinstance(d.get("data_json"), str):   # inbox 整筆存下來的也可以
        d = json.loads(d["data_json"])
    if not d.get("修改清單"):
        raise SystemExit("ERROR: 這份資料沒有「修改清單」，不是審片頁送出的")
    ffmpeg = find_tool("ffmpeg")
    images = [(x["畫記圖"], draw_marks(ffmpeg, video, x["秒"], x["畫記"])) for x in d.get("意見") or [] if x.get("畫記") and x.get("畫記圖")]
    out = video.parent / "_審片意見" / video.stem
    md, files = write_outputs(out, d["修改清單"], images, (d.get("字幕") or {}).get("新字幕檔") or "", None, d.get("時間戳"))
    say(f"OK -> {md}")
    if files:
        say("畫記圖（紅線就是要改的位置，打開來看）：" + "、".join(files))
    if (out / "字幕_修改後.srt").is_file():
        say(f"改好的字幕：{out / '字幕_修改後.srt'}（以這份為準）")
    if d.get("剪接檔"):
        say(f"要另外做「{d['剪接檔']}」剪接檔")
    if d.get("過案"):
        say("他沒標修改＝過案")


def main():
    a = sys.argv[1:]
    out = None
    if "--出" in a:
        i = a.index("--出")
        out = Path(a[i + 1])
        del a[i:i + 2]
    if len(a) == 3 and a[0] == "--意見":
        return write_notes(Path(a[1]), Path(a[2]).resolve())
    if len(a) not in (1, 2) or a[0].startswith("-"):
        sys.exit(__doc__)
    video = Path(a[0]).resolve()
    if not video.is_file():
        sys.exit(f"ERROR: 找不到影片：{video}")
    d = review_data(video, a[1] if len(a) > 1 else None)
    if out is None:
        ir = Path(a[1]) / "_ir" if len(a) > 1 else (find_ir(video) or video.parent / "_ir")
        out = ir / f"審片資料_{video.stem}.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    s = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    out.write_text(s if out.suffix == ".json" else f"window.ddReviewData&&ddReviewData({s});\n", encoding="utf-8")
    say(f"OK -> {out}（{out.stat().st_size / 1e6:.1f} MB；字幕 {len(d['cues'])} 句、換鏡點 {len(d.get('cuts') or [])} 個、波形 {len(base64.b64decode(d['peaks'])) / 100:.0f} 秒）")


if __name__ == "__main__":
    main()

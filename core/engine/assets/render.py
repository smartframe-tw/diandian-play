#!/usr/bin/env python3
"""Beat Cut Editor — EDL 執行輸出工具.

讀一份 EDL JSON,切段 → 調速 → 統一版式 → 拼接 → 混音樂 → 輸出 MP4。
迭代修改只改 EDL 重跑本工具,IR 不用重建。

EDL 格式:
{
  "output": "vlog_v1.mp4",
  "orientation": "portrait",            # portrait=1080x1920 / landscape=1920x1080
  "fps": 30,                            # 3.4:可以不寫或寫 "auto",自動跟原片(口說片建議不寫)
  "music": {"file": "歌.mp3", "start": 24.0, "fade_out": 1.0, "volume": 0.12},
  "cuts": [
    {"clip": "素材.mp4", "in": 3.2, "out": 7.4},          # 時間單位秒
    {"clip": "素材2.mp4", "in": 0.0, "out": 2.1, "speed": 0.5},  # 0.5=慢動作
    {"clip": "口播.mp4", "in": 0.0, "out": 4.3, "keep_audio": true}  # 保留原聲(對話類)
  ],
  "texts": [                            # 選填:字卡(時間=成品時間軸)
    {"text": "休息一下", "en": "Take a Little Break",   # en 選填=雙語字卡
     "start": 3.6, "end": 7.4, "pos": "bottom"}         # pos: bottom/center/top
  ]
}

3.3.0 新增欄位(都選填):
  "style": "vlog"          Vlog 模式:字幕預設 vlog 樣式、保留現場聲墊底、音樂只在講話時壓低
  "ambient": 0.25          卡點/Vlog 時把素材原本的現場聲(笑聲、水聲)小聲墊在音樂下(0=不要)
  cut 可以是照片:{"clip": "IMG_01.jpg", "dur": 2.5, "move": "in"}(move: in/out/left/right/up/down/still)
  cut 可單獨指定 "ambient": 0.8(例如某段笑聲想聽清楚)
  "phone_preview": false   關掉手機版(預設會多出一份 _手機版.mp4,15MB 內,手機直接看)
iPhone HDR(HLG/PQ)素材會自動轉成一般影片色彩,不會灰白過曝。

有 texts 時交付:乾淨版 MP4 + 中文 .srt + 字卡版 MP4(_字卡版)。
texts 含 en 時,再多一份英文 .en.srt,字卡版直接燒成雙語(中上英下)。
SRT 都能直接匯入 CapCut 微調。

聲音規則:任何 cut 帶 keep_audio 時成品保留該段原聲;此時若還配了 music,
音樂自動閃避人聲(sidechain ducking,基準音量 music.volume 預設 0.12)。
口播從頭講到尾時音樂只是墊底,要更明顯再自己調高。
沒有 keep_audio 的 cut 在對話模式下補靜音軌,純卡點模式維持音樂主導。

用法: ~/diandian-muse/py render.py <edl.json> [--workdir <暫存資料夾>]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from media_tools import find_ffmpeg_pair

CANVAS = {"portrait": (1080, 1920), "landscape": (1920, 1080)}


BUNDLED_FONT = str(Path(__file__).resolve().parent / "overlay" / "fonts" / "NotoSansTC-Bold.otf")
FONT_CANDIDATES = [
    BUNDLED_FONT,
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),


    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]


def srt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(texts, path: Path, key: str = "text"):
    lines, n = [], 0
    for t in texts:
        if not t.get(key):
            continue
        n += 1
        lines.append(f"{n}\n{srt_ts(t['start'])} --> {srt_ts(t['end'])}\n{t[key]}\n")
    if lines:
        path.write_text("\n".join(lines), encoding="utf-8")
    return bool(lines)


def _text_units(text):
    """估算字串顯示寬度(以 em 為單位):CJK≈1em,拉丁/空白≈0.55em。"""
    return sum(1.0 if ord(c) > 0x2E7F else 0.55 for c in text)


_BREAK_WORDS = ["然後", "所以", "但是", "可是", "因為", "而且", "如果", "像是",
                "或者", "就是", "其實", "那麼", "不過", "也就是", "接下來",
                "第一", "第二", "第三", "還有", "甚至", "比如"]


_T2S = None


def _cjk_tokens(text):
    """中文斷詞(有 jieba 就用,沒有就退回逐字)——用來避免切在詞中間。

    jieba 內建詞庫是簡體,直接餵繁體會把詞切錯(例:「比較」被切成「比」「較」)。
    先轉簡體斷詞,再用各詞長度把切點映射回繁體原文;轉換前後長度不一致就退回
    直接切(寧可保守也不錯位)。"""
    try:
        import jieba
        import logging
        logging.getLogger("jieba").setLevel(logging.ERROR)
        try:
            global _T2S
            if _T2S is None:
                from opencc import OpenCC
                _T2S = OpenCC("t2s")
            simp = _T2S.convert(text)
            if len(simp) == len(text):
                out, i = [], 0
                for tk in jieba.cut(simp):
                    out.append(text[i:i + len(tk)])
                    i += len(tk)
                return out
        except Exception:
            pass
        return list(jieba.cut(text))
    except Exception:
        return list(text)


def _split_line(text, max_units):
    """一行放不下 → 拆成多句(絕不縮小字級,也絕不硬切在詞中間)。
    優先在標點斷,其次在連接詞前斷,最後才在最接近中點的位置斷。"""
    if _text_units(text) <= max_units:
        return [text]

    parts, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "，。？！、；,.!?;":
            parts.append(cur)
            cur = ""
    if cur:
        parts.append(cur)

    out = []
    for seg in parts:
        while _text_units(seg) > max_units:
            limit = len(seg)

            cut = None
            acc = 0
            for i, ch in enumerate(seg):
                acc += 1.0 if ord(ch) > 0x2E7F else 0.55
                if acc > max_units:
                    limit = i
                    break
            for bw in _BREAK_WORDS:
                idx = seg.rfind(bw, 1, limit)
                if idx > 0 and (cut is None or idx > cut):
                    cut = idx
            if cut is None or cut < 2:

                cut, acc2 = 0, 0.0
                for tok in _cjk_tokens(seg):
                    u = _text_units(tok)
                    if acc2 + u > max_units and cut >= 2:
                        break
                    acc2 += u
                    cut += len(tok)
                cut = max(2, cut)
            out.append(seg[:cut])
            seg = seg[cut:]
        if seg:
            out.append(seg)

    merged = []
    for seg in out:
        if merged and _text_units(merged[-1]) + _text_units(seg) <= max_units:
            merged[-1] += seg
        else:
            merged.append(seg)
    return [m.strip("，。？！、；,.!?; ") for m in merged if m.strip("，。？！、；,.!?; ")]


SUB_STYLES = {
    "classic":  dict(color="white",          border=4, bcolor="black@0.75", size=1.00),
    "yellow":   dict(color="0xFFE24D",       border=6, bcolor="black@0.9",  size=1.06),
    "bigwhite": dict(color="white",          border=0, bcolor="black@0",    size=1.22,
                     shadow=True),
    "mint":     dict(color="0xd0ffcc",       border=5, bcolor="black@0.85", size=1.02),

    "vlog":     dict(color="white",          border=1, bcolor="black@0.35", size=1.00,
                     shadow=True),
}


SUB_Y = {"bottom": 0.70, "top": 0.16}


def ff_path(p) -> str:
    """給 drawtext/filter 用的路徑:Windows 的 C: 冒號與反斜線要跳脫,不然 ffmpeg 解析失敗
    (3.2 以前 Windows 用戶的字卡版一定失敗,就是這個)。"""
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def burn_texts(src: Path, dst: Path, texts, w: int, h: int, style_key="classic"):
    font = next((f for f in FONT_CANDIDATES if Path(f).exists()), None)
    if font is None:
        print("⚠️ 找不到中文字型,略過字卡版(乾淨版與 .srt 已交付)")
        return False
    stl = SUB_STYLES.get(style_key, SUB_STYLES["classic"])
    ypos = {"bottom": int(h * SUB_Y["bottom"]), "center": f"(h-text_h)/2", "top": int(h * SUB_Y["top"])}

    ratio = 0.045 if h > w else 0.056
    zh_size = int(h * ratio * stl["size"])
    en_size = int(zh_size * 0.70)
    max_w = int(w * 0.88)
    max_units = max_w / zh_size


    txt_dir = Path(tempfile.mkdtemp(prefix="beatcut_txt_"))
    filters, ti = [], 0
    round_boxes = []

    def _pil_cjk(size):
        from PIL import ImageFont
        for f in [BUNDLED_FONT, "/System/Library/Fonts/STHeiti Medium.ttc",
                  "/System/Library/Fonts/Hiragino Sans GB.ttc",
                  "/Library/Fonts/Arial Unicode.ttf",
                  str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf")]:
            if Path(f).exists():
                try:
                    return ImageFont.truetype(f, size)
                except Exception:
                    continue
        return None

    def round_box_text_png(text, size, opacity, out):
        """畫「圓角黑底 + 置中白字」合成圖(字用 anchor 精準置中),回傳 (寬,高)。"""
        from PIL import Image, ImageDraw
        pf = _pil_cjk(size)
        if pf is None:
            return None
        stroke = max(2, int(size * 0.06))
        m = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        bb = m.textbbox((0, 0), text, font=pf, stroke_width=stroke)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        padx, pady = int(size * 0.55), int(size * 0.34)
        bw, bh = tw + 2 * padx, th + 2 * pady
        img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=int(bh * 0.26),
                            fill=(0, 0, 0, int(255 * opacity)))
        d.text((bw / 2, bh / 2), text, font=pf, fill=(255, 255, 255, 255),
               anchor="mm", stroke_width=stroke, stroke_fill=(0, 0, 0, 200))
        img.save(out)
        return bw, bh

    def add_line(content, size, y, t0, t1, alpha="white", box=None):
        nonlocal ti

        if box == "round" and isinstance(y, int):
            png = txt_dir / f"rb{ti}.png"
            ti += 1
            if round_box_text_png(content, size, 0.6, png):
                round_boxes.append((png, y, t0, t1))
                return
            box = 0.6
        tf = txt_dir / f"t{ti:02d}.txt"
        tf.write_text(content, encoding="utf-8")
        box_f = ""
        if box:
            op = 0.6 if box is True else float(box)
            box_f = f":box=1:boxcolor=black@{op}:boxborderw={int(size*0.35)}"
        ti += 1
        col = stl["color"] if alpha == "white" else alpha
        sh = ":shadowcolor=black@0.55:shadowx=2:shadowy=3" if stl.get("shadow") else ""
        filters.append(
            f"drawtext=fontfile='{ff_path(font)}':textfile='{ff_path(tf)}':fontsize={size}"
            f":fontcolor={col}:borderw={stl['border']}:bordercolor={stl['bcolor']}"
            f"{sh}{box_f}:x=(w-text_w)/2:y={y}"
            f":enable='gte(t,{t0:.3f})*lt(t,{t1:.3f})'")


    expanded = []
    for t in texts:
        segs = _split_line(t["text"], max_units * float(t.get("scale", 1.0)))
        if len(segs) == 1:
            expanded.append(t)
            continue
        total_u = sum(_text_units(x) for x in segs) or 1
        t0, dur = float(t["start"]), float(t["end"]) - float(t["start"])
        for x in segs:
            d_ = dur * _text_units(x) / total_u
            nt = dict(t)
            nt["text"] = x
            nt["start"], nt["end"] = round(t0, 2), round(t0 + d_ - 0.04, 2)
            nt.pop("en", None)
            expanded.append(nt)
            t0 += d_
    texts = expanded

    for t in texts:

        if "y" in t:
            y = int(h * float(t["y"]))
        else:
            y = ypos.get(t.get("pos", "bottom"), ypos["bottom"])
        scale = float(t.get("scale", 1.0))
        add_line(t["text"], int(zh_size * scale), y, t["start"], t["end"],
                 box=t.get("box"))
        if t.get("en"):
            y_en = f"({y})+{int(zh_size * scale * 1.35)}"
            en_lines = _split_line(t["en"], (max_w / max(en_size, 1)) * scale)
            if len(en_lines) > 2:
                print(f"⚠️ 英文字幕超過兩行，應先依語意拆成獨立字幕：{t['en']}")
            for li, en_line in enumerate(en_lines[:2]):
                en_y = y_en if li == 0 else f"({y})+{int(zh_size * scale * (1.35 + li * 0.78))}"
                add_line(en_line, int(en_size * scale), en_y, t["start"], t["end"], "white@0.92")

    if round_boxes:
        inputs, parts, cur = ["-i", str(src)], [], "0:v"
        for i, (png, ry, t0, t1) in enumerate(round_boxes, start=1):
            inputs += ["-i", str(png)]
            parts.append(f"[{cur}][{i}:v]overlay=x=(W-w)/2:y={ry}"
                         f":enable='gte(t,{t0:.3f})*lt(t,{t1:.3f})'[b{i}]")
            cur = f"b{i}"
        parts.append(f"[{cur}]{','.join(filters) if filters else 'null'}[vout]")
        run_ff([*inputs, "-filter_complex", ";".join(parts),
                "-map", "[vout]", "-map", "0:a?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", *BT709, "-c:a", "copy", "-movflags", "+faststart",
                str(dst)], "燒字卡(圓角)")
    else:
        run_ff(["-i", str(src), "-vf", ",".join(filters),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", *BT709, "-c:a", "copy", "-movflags", "+faststart",
                str(dst)], "燒字卡")
    shutil.rmtree(txt_dir, ignore_errors=True)
    return True


def _has_drawtext(ff):
    """字卡要靠 drawtext 濾鏡;部分系統的 ffmpeg(如新版 Homebrew)沒編進去。"""
    try:
        r = subprocess.run([ff, "-hide_banner", "-filters"],
                           capture_output=True, text=True, timeout=15)
        return "drawtext" in r.stdout
    except Exception:
        return False


def find_ffmpeg():
    ff, _ = find_ffmpeg_pair()
    if not ff:
        sys.exit("找不到 ffmpeg；請先安裝 ffmpeg")
    return ff


FFMPEG = find_ffmpeg()

BT709 = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def _has_filter(name):
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=15)
        return f" {name} " in r.stdout
    except Exception:
        return False


HAS_ZSCALE = _has_filter("zscale")


def clip_transfer(path: Path) -> str:
    r = subprocess.run([_ffprobe_bin(), "-v", "quiet", "-select_streams", "v:0",
                        "-show_entries", "stream=color_transfer", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)

    return r.stdout.strip().split(",")[0].strip()


def hdr_to_sdr(transfer: str) -> str:
    """iPhone HDR(HLG / PQ)→ 一般影片色彩。回傳要接在濾鏡最前面的字串(含結尾逗號)。

    ⚠️ 3.2 以前完全沒轉:HDR 被當一般影片壓成 8-bit,天空變粉紫、亮部發白(用戶說
    「亂調光線」「過曝」),成品還帶著 HDR 標籤讓手機誤判。只補飽和也不行。
    定案做法(2026-09-30 實測三支 iPhone 片,平均亮度約 110、過曝 0%):
    正確的色調映射(hable)→ 中間調稍微提亮。mobius/reinhard 膚色偏橘,純 hable 偏暗。
    """
    if transfer not in ("arib-std-b67", "smpte2084"):
        return ""
    if not HAS_ZSCALE:

        print("     ⚠️ 這支 ffmpeg 沒有 zscale,HDR 只能粗略修色", flush=True)
        return "eq=saturation=1.2:contrast=1.05,"
    return (f"zscale=tin={transfer}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=203,"
            "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=gamma=1.12:saturation=1.08,")


PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}


def photo_to_clip(src: Path, dst: Path, w: int, h: int, fps: int, dur: float, move: str, amount: float):
    """照片 → 有運鏡的影片(用 photo_motion 的次像素做法,不會抖)。"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import photo_motion
    photo_motion.render(src, dst, w, h, fps, dur, move, amount, FFMPEG)


def run_ff(args_list, desc):
    r = subprocess.run([FFMPEG, "-v", "error", "-y", *args_list],
                       capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg 失敗({desc}):\n{r.stderr[-2000:]}")


def measure_loudness(path: Path):
    """量整支片的整合響度／真峰值／LRA(loudnorm 只量不改)。沒聲音或量不到回 None。"""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn",
                        "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    err = r.stderr
    i = err.rfind("{")
    if i < 0:
        return None
    try:
        d = json.loads(err[i:err.rfind("}") + 1])
        m = {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra")}
    except (ValueError, KeyError):
        return None
    if m["input_i"] < -70:
        return None
    return m


def normalize_linear(path: Path, target: float, tp_limit: float = -1.5):
    """響度標準化(2026-12-04 依 AI 剪輯課 2-3 改):先量、再整支同一個音量增益(等比例)。
    舊做法是單次 loudnorm,會偷偷變成動態壓縮(壓扁起伏)且把取樣率升到 192k。
    規則:先試 target;真峰值會超過 tp_limit 就改 -16;-16 還是超過,才加限幅器只削掉突出的峰值
    (limited_db＝削掉幾 dB,> 6 要跟使用者說)。回傳 dict(前後數字)或 None(沒做)。"""
    m = measure_loudness(path)
    if not m:
        return None
    used = target
    gain = target - m["input_i"]
    if m["input_tp"] + gain > tp_limit and target > -16:
        used = -16.0
        gain = used - m["input_i"]
    over = m["input_tp"] + gain - tp_limit
    if abs(gain) < 0.3 and over <= 0:
        return {"before": m, "after": m, "gain": 0.0, "target": used, "limited_db": 0.0}
    af = f"volume={gain:.2f}dB"
    if over > 0:
        af += f",alimiter=limit={10 ** ((tp_limit - 1.5) / 20):.4f}:attack=5:release=50:level=disabled"
    tmp = path.with_name(path.stem + "__ln_tmp" + path.suffix)
    run_ff(["-i", str(path), "-map", "0", "-c:v", "copy", "-af", af,
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)], "響度標準化(等比例)")
    shutil.move(str(tmp), str(path))
    return {"before": m, "after": measure_loudness(path), "gain": gain, "target": used,
            "limited_db": max(over, 0.0)}


def _ffprobe_bin():
    p = Path(FFMPEG).parent / "ffprobe"
    return str(p) if p.exists() else (shutil.which("ffprobe") or "ffprobe")


def clip_wh(path: Path):
    """回傳顯示用寬高(已套用手機旋轉 metadata)。"""
    r = subprocess.run(
        [_ffprobe_bin(), "-v", "quiet", "-print_format", "json",
         "-show_streams", "-select_streams", "v:0", str(path)],
        capture_output=True, text=True)
    try:
        v = json.loads(r.stdout)["streams"][0]
    except Exception:
        return None
    rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    if abs(rot) % 180 == 90:
        w, h = h, w
    return (w, h) if w and h else None


def reframe_crop(clip: Path, cin: float, cout: float, tw: int, th: int):
    """智慧 reframe:換版式(橫轉直/直轉橫)時把人留在畫面裡,不要切到半張臉。

    做法:抽幀 → 用 **膚色偵測**(YCbCr 色彩空間)找人在哪 → 裁切框對準人。
    找不到人(風景/物品)→ **回傳 None 走安全的置中裁切**。

    ⚠️ 血淚教訓:別用「邊緣密度」猜主體——臉是平滑的低細節區,背景的木樑/招牌
    細節反而更多,會把畫面對到牆上、人整個被裁掉(實測踩過)。
    """
    wh = clip_wh(clip)
    if not wh:
        return None
    sw0, sh0 = wh
    s = max(tw / sw0, th / sh0)
    sw, sh = sw0 * s, sh0 * s
    over_x, over_y = sw - tw, sh - th
    if over_x < 2 and over_y < 2:
        return None

    from PIL import Image
    tmp = Path(tempfile.mkdtemp(prefix="reframe_"))
    prof_x, prof_y, total_skin, N = None, None, 0, 3
    gw = gh = 0
    for i in range(N):
        t = cin + (cout - cin) * (i + 0.5) / N
        f = tmp / f"r{i}.png"
        subprocess.run([FFMPEG, "-v", "quiet", "-ss", f"{t:.2f}", "-i", str(clip),
                        "-frames:v", "1", "-vf", "scale=160:-2", "-y", str(f)],
                       capture_output=True)
        if not f.exists():
            continue
        im = Image.open(f).convert("YCbCr")
        gw, gh = im.size
        px = im.load()
        cols = [0] * gw
        rows = [0] * gh
        for y in range(gh):
            for x in range(gw):
                Y, Cb, Cr = px[x, y]

                if 80 < Y < 245 and 77 <= Cb <= 130 and 133 <= Cr <= 175:
                    cols[x] += 1
                    rows[y] += 1
                    total_skin += 1
        prof_x = cols if prof_x is None else [a + b for a, b in zip(prof_x, cols)]
        prof_y = rows if prof_y is None else [a + b for a, b in zip(prof_y, rows)]

    shutil.rmtree(tmp, ignore_errors=True)

    if not prof_x or not gw or total_skin < gw * gh * N * 0.015:
        return None

    def best_offset(prof, scaled_len, target_len, headroom=0.0):
        over = scaled_len - target_len
        if over < 2:
            return 0.0
        n = len(prof)
        win = max(1, int(round(n * target_len / scaled_len)))
        acc = [0]
        for v in prof:
            acc.append(acc[-1] + v)
        best, bi = None, 0
        for i in range(0, n - win + 1):
            tot = acc[i + win] - acc[i]
            if best is None or tot > best:
                best, bi = tot, i
        off = bi / n * scaled_len

        off -= over * headroom
        return max(0.0, min(over, off))

    x = best_offset(prof_x, sw, tw)
    y = best_offset(prof_y, sh, th, headroom=0.15)
    return int(round(x)), int(round(y))


def clip_fps(path: Path) -> float:
    try:
        out = subprocess.run([_ffprobe_bin(), "-v", "quiet", "-select_streams", "v:0", "-show_entries",
                              "stream=avg_frame_rate", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True).stdout.strip()
        a, b = out.split("/")
        return float(a) / float(b) if float(b) else 0.0
    except Exception:
        return 0.0


def pick_fps(edl, base, cuts) -> int:
    """成品每秒格數。3.4:沒寫或寫 "auto" 時跟著原片走。
    原片 24 格卻輸出 30 格,每 5 格就重複 1 格,人講話、手在動的畫面會微微一頓(口說片最明顯)。"""
    want = edl.get("fps")
    rates = []
    for c in cuts:
        p = Path(c["clip"])
        p = p if p.is_absolute() else base / p
        if p.suffix.lower() in PHOTO_EXTS or not p.exists():
            continue
        f = clip_fps(p)
        if f > 1:

            std = min((24, 25, 30, 50, 60), key=lambda x: abs(x - f))
            rates.append({50: 25, 60: 30}.get(std, std))
    src = max(set(rates), key=rates.count) if rates else 30
    if want in (None, "auto", "source"):
        if src != 30:
            print(f"🎞  成品每秒格數跟原片走:{src} 格", flush=True)
        return src
    want = int(want)
    if rates and want != src and rates.count(src) >= len(rates) * 0.6:
        print(f"⚠️ 素材大多是每秒 {src} 格,清單卻寫 {want} 格 → 畫面會有重複格或掉格(動作微頓)。"
              f'建議把 "fps" 改成 {src},或直接拿掉這一行讓它自動跟原片', flush=True)
    return want


def clip_duration(path: Path) -> float:
    ffprobe = str(Path(FFMPEG).parent / "ffprobe")
    if not Path(ffprobe).exists():
        ffprobe = shutil.which("ffprobe") or ffprobe
    r = subprocess.run(
        [ffprobe, "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return float("inf")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edl", help="EDL JSON 路徑")
    ap.add_argument("--workdir", help="暫存資料夾(預設系統暫存)")
    args = ap.parse_args()

    edl_path = Path(args.edl).expanduser().resolve()
    edl = json.loads(edl_path.read_text(encoding="utf-8"))
    base = edl_path.parent

    w, h = CANVAS.get(edl.get("orientation", "portrait"), CANVAS["portrait"])
    cuts = edl["cuts"]
    if not cuts:
        sys.exit("EDL 裡沒有任何 cuts")
    fps = pick_fps(edl, base, cuts)

    work = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="beatcut_"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        _render(edl, base, w, h, fps, cuts, work)
    finally:

        if not args.workdir:
            shutil.rmtree(work, ignore_errors=True)


def _render(edl, base, w, h, fps, cuts, work):
    vlog = edl.get("style") == "vlog"
    ambient = float(edl.get("ambient", 0.25 if vlog else 0.0))
    if vlog and "subtitle_style" not in edl:
        edl["subtitle_style"] = "vlog"

    voice_mode = any(c.get("keep_audio") for c in cuts)

    audio_mode = voice_mode or ambient > 0 or any(c.get("ambient") for c in cuts)
    hdr_count = 0


    seg_files, aud_files, total = [], [], 0.0
    acc_target, frames_done = 0.0, 0
    for i, cut in enumerate(cuts):
        clip = Path(cut["clip"])
        if not clip.is_absolute():
            clip = base / clip
        if not clip.exists():
            sys.exit(f"cut {i}: 找不到素材 {clip}")
        is_photo = clip.suffix.lower() in PHOTO_EXTS
        if is_photo:

            pdur = float(cut.get("dur", float(cut.get("out", 2.5)) - float(cut.get("in", 0))))
            pclip = work / f"photo_{i:03d}.mp4"
            photo_to_clip(clip, pclip, w, h, fps, pdur, cut.get("move", "in"), float(cut.get("amount", 0.08)))
            clip, cut = pclip, {**cut, "in": 0.0, "out": pdur, "no_reframe": True}
        cin, cout = float(cut["in"]), float(cut["out"])
        speed = float(cut.get("speed", 1.0))
        cdur = clip_duration(clip)
        if is_photo:
            cout = min(cout, cdur)
        if cout > cdur:
            print(f"  ⚠️ cut {i}: out({cout}s) 超過素材長度({cdur:.2f}s),自動夾住"
                  f"——這刀會比預期短,拍點可能跑掉,建議改用別的分鏡", flush=True)
            cout = cdur
        if cout <= cin:
            sys.exit(f"cut {i}: out({cout}) 必須大於 in({cin})")
        acc_target += (cout - cin) / speed
        n_frames = max(1, round(acc_target * fps) - frames_done)
        frames_done += n_frames
        dur_out = n_frames / fps
        n_samples = round(n_frames * 48000 / fps)
        total = frames_done / fps

        tone = "" if is_photo else hdr_to_sdr(clip_transfer(clip))
        hdr_count += bool(tone)


        fit = edl.get("fit", "crop")
        if fit == "blur":
            vf_base = (f"split=2[bg][fg];"
                    f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
                    f"crop={w}:{h},gblur=sigma=26,eq=brightness=-0.06[bgb];"
                    f"[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fgs];"
                    f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,")
        elif fit == "pad":
            vf_base = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
                    f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,")
        else:

            crop_f = f"crop={w}:{h}"
            if edl.get("reframe", True) and not cut.get("no_reframe"):
                off = reframe_crop(clip, cin, cout, w, h)
                if off:
                    ox, oy = off
                    crop_f = f"crop={w}:{h}:{ox}:{oy}"
                    if ox or oy:
                        print(f"     ↳ reframe: 裁切對準主體 (x={ox}, y={oy})", flush=True)
            vf_base = f"scale={w}:{h}:force_original_aspect_ratio=increase,{crop_f},"


        vf = tone + vf_base + f"setpts=PTS/{speed},fps={fps},tpad=stop_mode=clone:stop_duration=1"
        seg = work / f"seg_{i:03d}.mp4"
        aseg = work / f"seg_{i:03d}.wav"
        src_in = ["-ss", f"{cin:.3f}", "-to", f"{cout:.3f}", "-i", str(clip)]
        a_end = f"apad,atrim=end_sample={n_samples}"
        args_au = None
        amb = float(cut.get("ambient", ambient))
        src_has_audio = (not is_photo) and subprocess.run(
            [_ffprobe_bin(), "-v", "quiet", "-select_streams", "a:0", "-show_entries", "stream=index",
             "-of", "csv=p=0", str(clip)], capture_output=True, text=True).stdout.strip() != ""
        if audio_mode:
            if cut.get("keep_audio") and src_has_audio:

                a = edl.get("audio", {})
                custom = a.get("chain")
                if custom:
                    chain = [c for c in custom.split(",") if c.strip()]
                else:
                    chain = []
                    if a.get("denoise", True):
                        chain += ["afftdn=nf=-25:nt=w:tn=1", "highpass=f=75"]
                    if a.get("compress", True):
                        chain.append(
                            "acompressor=threshold=-18dB:ratio=3:attack=8:release=180")
                chain += [f"atempo={speed}", "aresample=48000", a_end]

                args_au = [*src_in, "-map", "0:a:0", "-af", ",".join(chain), "-ac", "2"]
            elif amb > 0 and src_has_audio:

                args_au = [*src_in, "-map", "0:a:0", "-ac", "2",
                           "-af", f"volume={amb},atempo={speed},aresample=48000,afade=t=in:d=0.03,"
                                  f"afade=t=out:st={max(dur_out - 0.04, 0):.3f}:d=0.04,{a_end}"]
            else:
                args_au = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                           "-af", f"atrim=end_sample={n_samples}"]
            args_au += ["-ar", "48000", "-c:a", "pcm_s16le", str(aseg)]
        args_ff = [*src_in, "-map", "0:v:0", "-an", "-vf", vf, "-frames:v", str(n_frames),
                   "-c:v", "libx264", "-preset", "veryfast",
                   "-crf", "18", "-pix_fmt", "yuv420p", *BT709, str(seg)]
        run_ff(args_ff, f"切段 {i}: {clip.name}")
        seg_files.append(seg)
        if args_au:
            run_ff(args_au, f"切段聲音 {i}: {clip.name}")
            aud_files.append(aseg)
        speed_note = f" x{speed}" if speed != 1.0 else ""
        voice_note = (" 🎤原聲" if cut.get("keep_audio") else "") + (" 🎨HDR轉色" if tone else "") + (" 🖼照片運鏡" if is_photo else "")
        print(f"  段 {i+1}/{len(cuts)}: {clip.name} "
              f"{cin:.2f}-{cout:.2f}s{speed_note} → {dur_out:.2f}s{voice_note}",
              flush=True)


    lst = work / "list.txt"
    lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in seg_files), encoding="utf-8")
    joined = work / "joined.mp4"
    if aud_files:
        joined_v = work / "joined_v.mp4"
        run_ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined_v)], "拼接畫面")
        alst = work / "alist.txt"
        alst.write_text("".join(f"file '{s.as_posix()}'\n" for s in aud_files), encoding="utf-8")
        joined_a = work / "joined_a.wav"
        run_ff(["-f", "concat", "-safe", "0", "-i", str(alst), "-c", "copy", str(joined_a)], "拼接聲音")
        run_ff(["-i", str(joined_v), "-i", str(joined_a), "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", str(joined)], "合併畫面與聲音")
    else:
        run_ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                str(joined)], "拼接")


    output = base / edl.get("output", "output.mp4")
    music = edl.get("music")

    a_cfg = edl.get("audio", {})
    lufs = a_cfg.get("loudnorm", True)
    lufs_target = float(lufs) if (lufs and not isinstance(lufs, bool)) else -14.0
    ln = ""
    if music:
        mfile = Path(music["file"])
        if not mfile.is_absolute():
            mfile = base / mfile
        mstart = float(music.get("start", 0.0))
        fade = float(music.get("fade_out", 1.0))
        fade_f = f"afade=t=out:st={max(total - fade, 0):.3f}:d={fade:.3f}{ln}"
        if audio_mode and (vlog or not voice_mode):


            mvol = float(music.get("volume", 0.9))
            fc = (f"[1:a]volume={mvol},afade=t=in:d=0.3[m];"
                  f"[m][0:a]sidechaincompress=threshold=0.08:ratio=6"
                  f":attack=60:release=500[md];"
                  f"[0:a][md]amix=inputs=2:duration=first:normalize=0,"
                  f"{fade_f}[aout]")
            run_ff(["-i", str(joined),
                    "-ss", f"{mstart:.3f}", "-t", f"{total:.3f}", "-i", str(mfile),
                    "-filter_complex", fc,
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(output)], "混音樂(現場聲墊底)")
        elif voice_mode:


            mvol = float(music.get("volume", 0.12))
            fc = (f"[1:a]volume={mvol}[m];"
                  f"[m][0:a]sidechaincompress=threshold=0.03:ratio=12"
                  f":attack=100:release=400[md];"
                  f"[0:a][md]amix=inputs=2:duration=first:normalize=0,"
                  f"{fade_f}[aout]")
            run_ff(["-i", str(joined),
                    "-ss", f"{mstart:.3f}", "-t", f"{total:.3f}", "-i", str(mfile),
                    "-filter_complex", fc,
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(output)], "混音樂(人聲閃避)")
        else:
            run_ff(["-i", str(joined),
                    "-ss", f"{mstart:.3f}", "-i", str(mfile),
                    "-t", f"{total:.3f}", "-af", f"afade=t=in:d=0.3,{fade_f}",
                    "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(output)], "混音樂")
    else:
        run_ff(["-i", str(joined), "-c", "copy", "-movflags", "+faststart", str(output)], "輸出")


    sfx = edl.get("sfx") or []
    if sfx:
        tmp_sfx = output.with_name(output.stem + "__sfx_tmp" + output.suffix)
        inputs, parts, mixin = ["-i", str(output)], [], ["[0:a]"]
        for i, s_ in enumerate(sfx, start=1):
            f_ = Path(s_["file"])
            if not f_.is_absolute():
                f_ = base / f_
            if not f_.exists():
                print(f"⚠️ 找不到音效: {f_.name},跳過")
                continue
            at = float(s_.get("at", 0)) * 1000
            vol = float(s_.get("volume", 0.55))
            inputs += ["-i", str(f_)]
            parts.append(f"[{i}:a]volume={vol},adelay={at:.0f}|{at:.0f}[s{i}]")
            mixin.append(f"[s{i}]")
        if len(mixin) > 1:
            parts.append("".join(mixin) +
                         f"amix=inputs={len(mixin)}:duration=first:normalize=0[aout]")
            run_ff([*inputs, "-filter_complex", ";".join(parts),
                    "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                    str(tmp_sfx)], "混音效")
            shutil.move(str(tmp_sfx), str(output))
            print(f"🔔 疊了 {len(mixin)-1} 個音效")


    ln_info = None
    if lufs and (music or audio_mode):
        ln_info = normalize_linear(output, lufs_target)
        if ln_info and ln_info["after"]:
            b, a_ = ln_info["before"], ln_info["after"]
            print(f"🔊 響度:{b['input_i']:.1f} → {a_['input_i']:.1f} LUFS,真峰值 {a_['input_tp']:.1f} dBTP,"
                  f"LRA {a_['input_lra']:.1f}(整支等比例調 {ln_info['gain']:+.1f} dB,不壓縮)")
            if abs(ln_info["target"] - lufs_target) > 0.5:
                print(f"   ⚠️ 峰值太高,為了不爆音改交 {ln_info['target']:.1f} LUFS")
            if ln_info.get("limited_db", 0) > 0:
                print(f"   限幅器削掉突出峰值約 {ln_info['limited_db']:.1f} dB"
                      + ("(超過 6 dB,請聽聽看有沒有變扁,告訴使用者)" if ln_info["limited_db"] > 6 else ""))


    poster_t = edl.get("poster")
    if poster_t is not None:
        pj = output.with_suffix(".jpg")
        run_ff(["-ss", f"{float(poster_t):.2f}", "-i", str(output),
                "-frames:v", "1", "-q:v", "2", str(pj)], "封面幀")
        print(f"🖼  封面: {pj.name}（第 {float(poster_t):.1f} 秒）")

    print(f"\n✅ 輸出完成: {output}  (總長 {total:.1f} 秒, {w}x{h})")
    if hdr_count:
        print(f"   🎨 {hdr_count} 段 iPhone HDR 已自動轉成一般影片色彩(不會灰白過曝)")
    if voice_mode:
        bits = []
        if a_cfg.get("denoise", True):
            bits.append("降噪")
        if a_cfg.get("compress", True):
            bits.append("動態壓縮")
        if lufs:
            bits.append("響度標準化 -14 LUFS")
        if bits:
            print("   🔊 人聲已處理:" + "、".join(bits))


    texts = edl.get("texts") or []
    if texts:
        srt_path = output.with_suffix(".srt")
        write_srt(texts, srt_path)
        print(f"📝 中文字幕: {srt_path}  (CapCut 匯入字幕可直接微調)")
        en_path = output.with_suffix(".en.srt")
        if write_srt(texts, en_path, key="en"):
            print(f"📝 英文字幕: {en_path}")
        burned = output.with_name(output.stem + "_字卡版" + output.suffix)

        burn_list = [t for t in texts if not t.get("by_element")]
        if len(burn_list) < len(texts):
            print(f"   🔤 {len(texts) - len(burn_list)} 句由字型元素代替,不燒字幕(.srt 仍保留)")
        if not _has_drawtext(FFMPEG):
            print("⚠️ 這台電腦的影音引擎不能在畫面上畫字,這次先不出字卡版(乾淨版和 .srt 字幕檔都有)。"
                  "跑一次健檢(irene-doctor)照指示修好,再重新輸出就有字卡版")
        elif burn_texts(output, burned, burn_list, w, h,
                        edl.get("subtitle_style", "classic")):
            print(f"🎬 字卡版: {burned}" +
                  ("（雙語:中上英下）" if any(t.get("en") for t in texts) else ""))


    if edl.get("phone_preview", True):
        src_for_phone = burned if texts and burned.exists() else output
        phone = output.with_name(output.stem + "_手機版" + output.suffix)

        pdur = max(1.0, clip_duration(src_for_phone))
        kbps = max(300, min(4000, int(14.5e6 * 8 / pdur / 1000) - 128))
        run_ff(["-i", str(src_for_phone), "-vf", f"scale={'720:-2' if h > w else '-2:720'}",
                "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k",
                "-pix_fmt", "yuv420p", *BT709, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                str(phone)], "手機版")
        mb = phone.stat().st_size / 1e6
        print(f"📱 手機版: {phone.name}（{mb:.1f} MB,手機直接看、傳 LINE 都行）")


if __name__ == "__main__":
    main()

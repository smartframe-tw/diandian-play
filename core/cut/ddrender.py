#!/usr/bin/env python3

"""點點剪｜內建輸出。

AI 只寫一份 `_ir/work/成片清單.json`（哪一秒放什麼），這支負責全部：
  鏡頭剪切（影片、照片推拉）→ 轉場 → 接成一條 → 套色調（apply_look.py）→ 疊動畫／字卡／圖
  → 燒字幕（照 session 的字級、位置、字型）→ 混音（旁白＋原聲＋配樂底 music_bed.py 自動下壓＋音效）→ −14 LUFS
  → 審片版／高畫質（quality.py）→ 寫 srt、字幕樣式、剪接清單、特效紀錄、配樂紀錄、成片.json。
鏡頭會依這台電腦能力一起跑（speed.py）；沒改到的鏡頭沿用上次的暫存，不重做。

開始：~/diandian-muse/py ddrender.py --init "<素材資料夾>"
  → 建 `_ir/work/render.py`（三行，別改它）和一份清單範例。之後照常跑 `~/diandian-muse/py _ir/work/render.py [--final]`。

成片清單.json（秒都是成片時間；路徑可以相對素材資料夾）：
{
  "片名": "城市散步",                 # 輸出 <片名>_vN.mp4（自動往上加版號）；--final 輸出 <片名>.mp4（跟素材同名就改叫 <片名>_成片.mp4）
  "旁白": "_ir/work/旁白.wav",               # voice.py 配好的整篇旁白（可省）
  "字幕": {"稿": "_ir/work/旁白.txt"},       # 用旁白稿自動對時（每句照 max_chars、標點規則切）；或 "字幕": "現成.srt"；不要字幕寫 null
                                             # 稿裡用〔〕框起來的字會變重點色（session highlight_keywords），srt 裡不會有〔〕
                                             # 用自己講話的素材剪（沒有旁白）：字幕直接寫稿、不用自己做 srt，會聽素材原音自動對時（見下面）
                                             # 稿和現成 .srt 都要帶標點，成片照用戶選的自動去掉（點點審補標點要用）
  "配樂": {"file": "歌.mp3", "db": -16, "loop_from": 0},   # 自動做配樂底、旁白出聲時下壓
  "鏡頭": [                                  # 照順序一個接一個，鋪滿整支片（總長＝成片長度）
    {"src": "素材.mp4", "in": 3.2, "out": 7.4},
    {"src": "素材2.mp4", "in": 0, "out": 2, "speed": 0.75, "audio": 0.8},   # speed<1＝慢動作；audio＝保留原聲音量（0～1）
    {"src": "照片.jpg", "dur": 3, "move": "in"},              # 照片：in／out／left／right／still
    {"src": "直拍.mp4", "in": 0, "out": 4, "fit": "blur", "轉場": "柔和淡入淡出"}  # fit：cover（預設，裁滿）／contain（黑邊）／blur（模糊底）
  ],                                         # 轉場：session transition_spec 的名稱，或 {"xfade": "fade", "秒數": 0.5}；會自動加它的音效
  "疊圖": [                                  # 動畫、字卡、圖疊在畫面上（flat_render.py、特效目錄做好的 mp4／mov／webm／png）
    {"file": "_ir/work/字卡1.mp4", "at": 12.0, "id": "F05"},                 # 沒寫 w＝整個畫面；id＝特效目錄編號（自動寫進特效紀錄）
    {"file": "logo.png", "at": 0, "dur": 5, "x": 0.88, "y": 0.1, "w": 0.15, "audio": 0}  # x、y＝中心位置（畫面比例）；w＝寬度比例
  ],
  "音效": [{"file": "音效/<從音效目錄.json 挑>", "at": 12.0, "db": -14}]   # 看畫面挑，不要每個重點都放同一個
}
照句子定時間：先跑 ddrender.py --對時 "<素材資料夾>"，印出每一句字幕的編號和秒數；
  鏡頭寫 "到": "句5"（鋪到第 5 句開始）／"句5末"（第 5 句講完）／"句5+0.3"，in 以後自動算 out；疊圖的 "at"、"到" 也可以這樣寫。
用自己講話的素材剪：不寫「旁白」，講話的鏡頭加 "口說": true（聲音沒寫 audio 就當 1），"字幕": {"稿": "_ir/work/稿.txt"}。
  稿照他實際講的順序寫，剪掉的句子也拿掉；不寫稿（"字幕": {}）就用聽到的字自動切句，另存 _ir/work/字幕稿_自動.txt 給你改錯字。
  這時講話的鏡頭要寫 in／out，不能用「到」: 「句N」（句子時間是從鏡頭算出來的）；疊圖、音效、最後一個講話鏡頭之後的畫面可以。
聲音留著、畫面換成別的：那個鏡頭加
  "蓋畫面": [{"at": 2.7, "src": "素材2.mp4", "in": 3, "out": 6.2}]   # at＝從這個鏡頭開頭算起第幾秒；聲音、字幕、總長都不變
  蓋的畫面一樣會還原 Log、防手震、調色。不要自己先用 ffmpeg 做一段再放疊圖（那樣不會還原、不會防手震、也不會調色）。
  蓋講話的人要換成別的東西（聽眾、現場、手部特寫），不要蓋同一個人的另一個畫面，看起來像跳接。
講話時有喀喀聲（調相機、碰到機身）：程式自動找出來去掉，不用寫；用戶說還有就加 "去喀聲": true。你聽不到聲音，不要自己猜位置去壓音量。
同一個鏡位（講話的人）剪掉中間再接起來像跳接：程式會自動把後一段放大（推近換景），不用寫；要自己指定才寫 "放大": 1.25（1.15～1.35，1＝不要放大，最大 2；"放大x"、"放大y"＝人臉在原畫面的位置 0～1），一段原大小、一段放大輪流。
網頁錄影（url_shots.py 錄的）寫 "speed": "auto"：比畫面長最多加速 1.6 倍，比畫面短就停在最後一格。
旁白也可以是好幾段：{"旁白": ["voice/1.wav", "voice/2.wav"], "段間": 0.5}，自動接成一條。
疊圖 "file" 可以是特效庫 render.js 用 transparent 輸出的 PNG 畫格資料夾（自動做成透明疊層）；"圓": true＝圓形小框加白邊（角落數位角色）。
其他欄位：鏡頭可加 "刻意"、"口說"（給輸出前檢查看）；"fps"（預設 30）；"長度"（不寫＝鏡頭總長）。
防手震自動做：每個影片鏡頭自己量，有晃才修、只修用到的那幾秒，運鏡會留著；你不用先跑，素材一律寫原檔（先做過再放進來會多裁一次）。
  用戶在頁面文字（must_have、must_not、extra_note、talk_points）或審片時特別說要保留晃動、手持感：最外層寫 "防手震": "不要"；只有某一顆：那個鏡頭寫 "防手震": false。
  審片說某一顆還是晃：那個鏡頭寫 "防手震": true（很輕微也修；_ir 裡做好的檔也會量）；本來就修過的換更穩的一段。每顆晃多少、怎麼處理看 _ir/防手震紀錄.json。
內建做不到的效果：先用 flat_render.py／特效目錄做成 mp4 再放「疊圖」；真的要自己寫程式，照 diy_hook 的規定。
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import time
import sys
from pathlib import Path

try:
    import nowin
except ImportError:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass

PLAN = "成片清單.json"
IMG = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
PUNCT = "，。、！？；：,.!?;:「」『』（）()…—～~\"'“”‘’"
FONT_KEYS = {
    "黑體": ["SourceHanSansTC-Bold", "NotoSansTC-Bold", "NotoSansCJKtc-Bold"],
    "粗黑": ["SourceHanSansTC-Heavy", "NotoSansTC-Black", "SourceHanSansTC-Bold"],
    "圓體": ["GenSenRounded2TW-B", "GenSenRounded2TW-M"],
    "明體": ["GenRyuMin2TW-B", "GenRyuMin2TW-M"],
    "綜藝粗圓": ["ChironGoRoundTC-900H", "ChironGoRoundTC-Heavy", "ChironGoRoundTC-700B", "ChironGoRoundTC-Bold"],
    "手寫楷書": ["LXGWWenKaiTC-Medium", "LXGWWenKaiTC-Regular"],
    "像素": ["Cubic"],
    "特粗黑": ["GenSekiGothic2TW-H"],
    "粗明體": ["SourceHanSerifTC-Heavy", "SourceHanSerifTC-Bold"],
    "粉圓": ["jf-openhuninn"],
    "漫畫黑": ["LXGWMarkerGothic"],
    "手寫內海": ["NaikaiFont"],
    "手寫細字": ["ChenYuluoyan-2.0", "ChenYuluoyan"],
}
FONT_DIRS = [Path.home() / ".cut-helper" / "素材" / "字型", Path(os.environ.get("LOCALAPPDATA", ".")) / "Microsoft" / "Windows" / "Fonts", Path(r"C:\Windows\Fonts"),
             Path.home() / "Library" / "Fonts", Path("/Library/Fonts"), Path.home() / ".local" / "share" / "fonts",
             Path("/System/Library/Fonts"), Path.home() / ".cut-helper" / "素材" / "字型",
             HERE.parent / "engine" / "assets" / "overlay" / "fonts"]


class Stop(Exception):
    pass


def die(msg):
    raise Stop(msg)


def run(cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode != 0:
        die("ffmpeg 出錯：" + (r.stderr or r.stdout or "")[-800:])
    return r


def run_watch(cmd, cwd, idle=300):
    """跟 run 一樣，但 ffmpeg 一直沒有進度（idle 秒）就關掉它、講清楚，不讓用戶等一整晚。"""
    prog, err = Path(cwd) / "progress.txt", Path(cwd) / "ffmpeg_err.txt"
    prog.write_text("", encoding="utf-8")
    cmd = [str(c) for c in cmd]
    cmd = [cmd[0], "-nostdin", "-progress", prog.name, *cmd[1:]]
    with open(err, "wb") as e:
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=e, cwd=str(cwd))
        except OSError:
            return run(cmd, cwd=cwd)
        last, quiet = None, 0
        try:
            while p.poll() is None:
                try:
                    p.wait(2)
                    break
                except subprocess.TimeoutExpired:
                    pass
                now = re.findall(r"^(?:frame|out_time_us|total_size)=.*", prog.read_text(encoding="utf-8", errors="replace")[-2000:], re.M)[-3:]
                quiet, last = (quiet + 2 if now == last else 0), now
                if quiet >= idle:
                    die(f"合成成片停住了（{idle // 60} 分鐘沒有進度），已經關掉。通常是某個疊圖影片的格式怪怪的：把疊圖影片各自重新轉檔一次"
                        "（ffmpeg -i 原檔 -c:v libx264 -pix_fmt yuv420p 新檔.mp4；透明的改用 PNG 畫格）再輸出。")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    if p.returncode != 0:
        die(f"ffmpeg 出錯（代碼 {p.returncode}）：" + err.read_text(encoding="utf-8", errors="replace")[-800:])


def concat_line(p):
    """concat 清單的一行；路徑裡的單引號要跳脫（例：Tom's Wedding）。"""
    return "file '" + p.as_posix().replace("'", "'\\''") + "'\n"


def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,pix_fmt,codec_name,color_transfer,color_space,color_range:stream_tags=alpha_mode",
                        "-of", "json", str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
    except Exception:
        return {"dur": 0.0, "audio": False, "alpha": False}
    st = d.get("streams", [])
    v = next((s for s in st if s.get("codec_type") == "video"), {})
    tag = {k.lower(): str(x) for k, x in (v.get("tags") or {}).items()}

    dec = {"vp9": "libvpx-vp9", "vp8": "libvpx"}.get(v.get("codec_name")) if tag.get("alpha_mode") == "1" else None
    return {"dec": dec, "dur": float((d.get("format") or {}).get("duration") or 0), "audio": any(s.get("codec_type") == "audio" for s in st),
            "alpha": "a" in str(v.get("pix_fmt", "")).replace("gray", "") or v.get("codec_name") in ("qtrle", "png"),
            "w": v.get("width"), "h": v.get("height"), "pix": str(v.get("pix_fmt", "")),
            "trc": v.get("color_transfer"), "cs": v.get("color_space"), "range": v.get("color_range")}


BT709 = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
_ZSCALE = None


def to_709(info, img=False, size=None):
    """接在濾鏡最前面：把素材轉成一般影片色彩（bt709）。本來就是、或沒標示的只補標籤，不動顏色。
    info["log"]＝這支是 Log（log_restore.pick 判斷的），在這裡還原；size＝成片大小，先縮再還原比較快。"""
    global _ZSCALE
    if info.get("log"):
        import log_restore
        return log_restore.chain(info, info["log"], f"{size[0]}:{size[1]}:force_original_aspect_ratio=increase" if size else None) + BT709 + ","
    trc, cs = info.get("trc"), info.get("cs")
    if trc in ("arib-std-b67", "smpte2084"):
        if _ZSCALE is None:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, encoding="utf-8", errors="replace")
            _ZSCALE = " zscale " in r.stdout
            if not _ZSCALE:
                print("⚠ 這支 ffmpeg 沒有 zscale，iPhone HDR 素材只能粗略修色", flush=True)
        if not _ZSCALE:
            return "eq=saturation=1.2:contrast=1.05,"
        return (f"zscale=tin={trc}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=203,"
                "format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
                f"zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=gamma=1.12:saturation=1.08,{BT709},")
    if img:
        return f"scale=out_color_matrix=bt709:out_range=tv,format=yuv444p,{BT709},"
    known = cs not in (None, "", "unknown", "reserved")
    if (known and cs != "bt709") or info.get("range") == "pc" or "rgb" in info.get("pix", "") or "gbr" in info.get("pix", ""):
        pc = "in_range=pc:" if info.get("range") == "pc" else ""
        src_m = {"smpte170m": "bt601", "bt470bg": "bt601", "bt2020nc": "bt2020", "bt2020c": "bt2020"}.get(cs, "auto" if known else "bt709")
        return f"scale=in_color_matrix={src_m}:out_color_matrix=bt709:{pc}out_range=tv,{BT709},"
    return BT709 + ","


def load(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def P(folder, x):
    import proxy
    x = Path(str(x))
    if x.is_absolute():
        return proxy.original(x)
    for base in (folder, HERE):
        y = proxy.original(base / x)
        if y.exists():
            return y
    import footage
    return footage.find(folder, x) or folder / x


def shot_len(s):
    if Path(str(s["src"])).suffix.lower() in IMG:
        return float(s.get("dur", 3))
    return (float(s["out"]) - float(s["in"])) / float(s.get("speed", 1) or 1)


TSPEC = re.compile(r"^\s*句\s*(\d+)\s*(末)?\s*([+-]\s*[\d.]+)?\s*$")


def tval(x, subs, what=""):
    """秒數，或「句5」「句5末」「句5+0.3」→ 成片秒數。"""
    if isinstance(x, (int, float)):
        return float(x)
    m = TSPEC.match(str(x))
    if not m:
        try:
            return float(x)
        except Exception:
            die(f"{what}時間「{x}」看不懂：寫秒數，或「句5」「句5末」「句5+0.3」")
    n = int(m.group(1))
    if not subs:
        die(f"{what}用了「{x}」：要有字幕稿，和旁白或講話的鏡頭（口說），才能照句子定時間（先跑 ddrender.py --對時 看每一句的編號）")
    if not 1 <= n <= len(subs):
        die(f"{what}「{x}」超出範圍：字幕只有 {len(subs)} 句")
    a, b, _ = subs[n - 1]
    return (b if m.group(2) else a) + (float(m.group(3).replace(" ", "")) if m.group(3) else 0.0)


def resolve_shots(folder, shots, subs):
    """每個鏡頭算出 dur、in、out、speed（照順序接；有「到」就鋪到那個時間）。"""
    out, t = [], 0.0
    for i, s in enumerate(shots, 1):
        s = dict(s)
        src = P(folder, s.get("src", ""))
        img = src.suffix.lower() in IMG
        sp = s.get("speed", 1)
        if "到" in s:
            d = tval(s["到"], subs, f"鏡頭 {i} 的「到」") - t
            if d <= 0.05:
                die(f"鏡頭 {i} 的「到」{s['到']} 在前一個鏡頭結束（{t:.2f} 秒）之前：順序或句子編號錯了")
        elif img:
            d = float(s.get("dur", 3))
        elif "out" in s:
            d = (float(s["out"]) - float(s.get("in", 0))) / (1.0 if sp in ("auto", None) else float(sp))
        elif "dur" in s:
            d = float(s["dur"])
        else:
            die(f"鏡頭 {i} 要寫 out、dur 或「到」：{s}")
        if not img:
            s["in"] = float(s.get("in", 0))
            if sp == "auto":
                left = probe(src)["dur"] - s["in"] if src.is_file() else d
                sp = min(1.6, max(1.0, left / d)) if d > 0 else 1.0
                s["_auto"] = True
            s["speed"] = float(sp or 1)
            if "out" not in s or "到" in s or s.get("speed") != 1 and "dur" in s:
                s["out"] = round(s["in"] + d * s["speed"], 3)
        s["dur"] = d
        out.append(s)
        t += d
    return out


def pictures(folder, shots):
    """聲音照原本的鏡頭走，畫面換成「蓋畫面」寫的素材：把鏡頭拆成實際看得到的一段一段。沒有蓋畫面就原樣回傳。"""
    out = []
    for i, s in enumerate(shots, 1):
        cov = sorted(s.get("蓋畫面") or [], key=lambda c: float(c.get("at", 0)))
        base = {k: v for k, v in s.items() if k != "蓋畫面"}
        if not cov:
            out.append(base)
            continue
        sp, t, first = float(s.get("speed", 1) or 1), 0.0, True

        def add(x):
            nonlocal first
            if not first:
                x.pop("轉場", None)
            first = False
            out.append(x)

        def own(a, b):
            if b - a > 0.02:
                add({**base, "in": round(float(s["in"]) + a * sp, 3), "out": round(float(s["in"]) + b * sp, 3), "dur": b - a})
        for c in cov:
            src = P(folder, c.get("src", ""))
            if not src.is_file():
                die(f"鏡頭 {i} 的「蓋畫面」找不到素材：{src}")
            a, csp = float(c.get("at", 0)), float(c.get("speed", 1) or 1)
            d = float(c["dur"]) if "dur" in c else (float(c["out"]) - float(c.get("in", 0))) / csp
            if a < t - 0.02:
                die(f"鏡頭 {i} 的「蓋畫面」時間重疊了：{c}")
            if a + d > s["dur"] + 0.05:
                die(f"鏡頭 {i} 的「蓋畫面」超出這個鏡頭 {a + d - s['dur']:.2f} 秒：{c}")
            own(t, a)
            x = {k: v for k, v in c.items() if k != "at"}
            if src.suffix.lower() not in IMG:
                x.update({"in": float(c.get("in", 0)), "speed": csp})
                x["out"] = round(x["in"] + d * csp, 3)
            x["dur"] = d
            if first and "轉場" in s:
                x["轉場"] = s["轉場"]
            add(x)
            t = a + d
        own(t, s["dur"])
    return out


def make_voice(folder, plan):
    """旁白：一個檔直接用；好幾段就接成一條（段和段之間空「段間」秒）。"""
    v = plan.get("旁白")
    if not v:
        return None
    if not isinstance(v, list):
        p = P(folder, v)
        if not p.is_file():
            die(f"找不到旁白：{p}")
        return p
    files = [P(folder, x) for x in v]
    for f in files:
        if not f.is_file():
            die(f"找不到旁白：{f}")
    gap = float(plan.get("段間", 0.5))
    tmp = Path(folder) / "_ir" / "work" / "_輸出暫存"
    tmp.mkdir(parents=True, exist_ok=True)
    out = tmp / "旁白_接好.wav"
    sig = hashlib.md5(json.dumps([[str(f), f.stat().st_mtime] for f in files] + [gap]).encode()).hexdigest()
    sf = tmp / "旁白_接好.sig"
    if out.is_file() and sf.is_file() and sf.read_text() == sig:
        return out
    cmd, fl = ["ffmpeg", "-y", "-v", "error"], []
    for i, f in enumerate(files):
        cmd += ["-i", f]
        pad = f",apad=pad_dur={gap}" if i < len(files) - 1 else ""
        fl.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo{pad}[a{i}]")
    fl.append("".join(f"[a{i}]" for i in range(len(files))) + f"concat=n={len(files)}:v=0:a=1[o]")
    run(cmd + ["-filter_complex", ";".join(fl), "-map", "[o]", out])
    sf.write_text(sig)
    return out


def own_sound(plan, voice=None):
    """原聲口播：沒有旁白、字幕要自動對時、有標「口說」的鏡頭。"""
    return not voice and not plan.get("旁白") and isinstance(plan.get("字幕"), dict) and any(s.get("口說") for s in plan.get("鏡頭") or [])


def talk_timeline(folder, plan):
    """有講話的鏡頭在成片的位置：[(原檔, in, out, 聲音速度, 成片第幾秒開始, 長度)]。轉場只疊畫面、不縮短時間；照格數進位，跟 render() 一樣。"""
    shots, fps = plan.get("鏡頭") or [], round(float(plan.get("fps") or 30))
    last = max(i for i, s in enumerate(shots) if s.get("口說"))
    for i, s in enumerate(shots[:last + 1], 1):
        if TSPEC.match(str(s.get("到", ""))):
            die(f"鏡頭 {i} 的「到」寫了「{s['到']}」：沒有旁白時，句子的時間是聽鏡頭裡的原聲算出來的，要先知道鏡頭多長，不能反過來用句子決定長度。"
                "\n  改法：講話的鏡頭（和排在它前面的）寫 in、out 或 dur；疊圖、音效、最後一個講話鏡頭之後的畫面照樣可以寫「句N」。")
    out, edge = [], 0
    for s in resolve_shots(folder, shots[:last + 1], None):
        nxt = round((edge / fps + s["dur"]) * fps)
        src = P(folder, s["src"])
        if s.get("口說") and src.suffix.lower() not in IMG and float(s.get("audio", 1) or 0) > 0:
            if not src.is_file():
                die(f"找不到素材：{src}")
            sp = s["speed"] if 0.5 <= s["speed"] <= 2 else 1.0
            out.append((src, float(s["in"]), float(s["out"]), sp, edge / fps, (nxt - edge) / fps))
        edge = nxt
    if not out:
        die("標「口說」的鏡頭都沒有開聲音（audio 是 0），沒有原聲可以對字幕：把講話那幾顆的 audio 改成 1，或給現成 srt。")
    return out


def talk_script(folder, src):
    """素材的逐字稿放哪裡：已經有（比素材新）就用，沒有就回傳要存的位置。"""
    n = src.name + ".transcript.json"
    ir = Path(folder) / "_ir"
    same = src.parent.resolve() == Path(folder).resolve()
    want = ir / n if same else ir / "work" / "逐字稿" / f"{hashlib.md5(str(src).encode()).hexdigest()[:6]}_{n}"
    for f in dict.fromkeys([want, src.parent / "_ir" / n, src.parent / n, ir / n]):
        if f.is_file() and f.stat().st_mtime >= src.stat().st_mtime:
            d = load(f, {}) or {}
            if d.get("segments") and (f == want or abs(float(d.get("duration") or 0) - probe(src)["dur"]) < 1):
                return f, True
    return want, False


def talk_words(folder, tl):
    """每個講話鏡頭的字換成成片時間。回傳 ([(字, 起, 訖)], 聽到的句子)。"""
    segs = {}
    for src in dict.fromkeys(x[0] for x in tl):
        f, ok = talk_script(folder, src)
        if not ok:
            f.parent.mkdir(parents=True, exist_ok=True)
            print(f"正在聽「{src.name}」的聲音對字幕（第一次會先下載辨識模型，要等幾分鐘）…", flush=True)
            r = subprocess.run([sys.executable, "-X", "utf8", str(HERE.parent / "engine" / "assets" / "transcribe.py"), str(src), "--out", str(f), "--no-check", "--force"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0 or not f.is_file():
                err = (r.stderr or r.stdout).strip()
                pip = "~/diandian-muse/py -m pip install" if os.name == "nt" else "python3 -m pip install --break-system-packages"
                die("用原聲自動對字幕要先裝免費的語音辨識（faster-whisper），" + ("這台還沒裝。" if "No module named" in err else "這台跑不起來：" + err[-300:]) +
                    f'\n  裝法：在終端機跑 {pip} faster-whisper "av<19" opencc-python-reimplemented，裝好再出片一次。'
                    '\n  不想裝：自己給現成字幕檔（"字幕": "xxx.srt"）。')
        segs[src] = (load(f, {}) or {}).get("segments", [])
    words, said = [], []
    for src, a, b, sp, t0, d in tl:
        for seg in segs[src]:
            txt = ""
            for w in seg.get("words") or [{"start": seg["start"], "end": seg["end"], "word": seg["text"]}]:
                if not a <= (w["start"] + w["end"]) / 2 <= b:
                    continue
                at = lambda t: t0 + min(max((min(max(t, a), b) - a) / sp, 0), d)
                words += spread(w["word"], at(w["start"]), at(w["end"]))
                txt += w["word"]
            said.append(txt.strip())
    return words, [x for x in said if x]


_TOLD = set()


def punct_tip(subs):
    """字幕整篇沒標點就提醒一次，不擋。"""
    if subs and len(subs) > 5 and "標點" not in _TOLD and not re.search(r"[，。、！？；：,!?;:…]", "".join(t for _, _, t in subs)):
        _TOLD.add("標點")
        print("⚠ 字幕稿整篇沒有標點：請把標點補回稿（或 .srt）裡，成片會照用戶選的自動去掉；不補的話，點點審的「整段點刪」會黏成一團。", flush=True)
    return subs


def draft_file(folder, x):
    """字幕稿：照清單寫的找，找不到就看 _ir/work/（AI 常只寫檔名）"""
    p = P(folder, x)
    if not p.is_file():
        w = Path(folder) / "_ir" / "work" / Path(str(x)).name
        if w.is_file():
            return w
        die(f"找不到字幕稿：{x}（路徑從片子的資料夾算起，例：_ir/work/稿.txt）")
    return p


def load_subs(folder, plan, voice, compute=True):
    """字幕：現成 srt，或稿自動對時（結果存 _ir/work/字幕對時.json／.txt，句子編號給「句N」用）。"""
    return punct_tip(_load_subs(Path(folder), plan, voice, compute))


def _load_subs(folder, plan, voice, compute):
    sub = plan.get("字幕")
    st = session(folder).get("subtitles") or {}
    if isinstance(sub, str):
        return read_srt(P(folder, sub))
    own = own_sound(plan, voice)
    if not (isinstance(sub, dict) and (sub.get("稿") or own)):
        return []
    if not voice and not own:
        die("「字幕.稿」要有聲音才能自動對時：AI 配音就寫「旁白」；用素材裡自己講話的原聲，就在講話的鏡頭加 \"口說\": true。")
    text = draft_file(folder, sub["稿"]).read_text(encoding="utf-8-sig") if sub.get("稿") else ""
    mc = int(sub.get("max_chars") or st.get("max_chars") or 16)
    cache = folder / "_ir" / "work" / "字幕對時.json"
    if own:
        tl = talk_timeline(folder, plan)
        mt = lambda f: f.stat().st_mtime if f.is_file() else 0
        sound = lambda: json.dumps([[str(x[0]), mt(x[0]), mt(talk_script(folder, x[0])[0]), *x[1:]] for x in tl])
    else:
        sound = lambda: str(voice.stat().st_mtime)
    script = text
    mark = lambda: hashlib.md5((script + sound() + str(mc)).encode()).hexdigest()
    sig = mark()
    c = load(cache, {}) or {}
    if c.get("sig") == sig:
        return [tuple(x) for x in c["subs"]]
    if not compute:
        return None
    if own:
        words, said = talk_words(folder, tl)
        if not words:
            die("講話的鏡頭裡聽不到有人講話：確認 in／out 有沒有選對；聲音很小就先把素材音量調大，或給現成 srt。")
        if not text.strip():
            text = re.sub(r"(?<=[\u4e00-\u9fff])[,!?;:](?!\d)", lambda m: "，！？；："[",!?;:".index(m.group())], "\n".join(said))
            auto = folder / "_ir" / "work" / "字幕稿_自動.txt"
            auto.write_text(text + "\n", encoding="utf-8")
            print(f"沒有給稿，字幕先用聽到的字（可能有錯字）。要改就改 {auto}，再把清單寫成 \"字幕\": {{\"稿\": \"_ir/work/{auto.name}\"}}", flush=True)
        subs = match_lines(words, split_lines(text, mc), own=True)
        sig = mark()
    else:
        subs = align(folder, voice, split_lines(text, mc))
    cache.write_text(json.dumps({"sig": sig, "subs": subs}, ensure_ascii=False), encoding="utf-8")
    cache.with_suffix(".txt").write_text("".join(f"句{n}\t{a:7.2f}～{b:7.2f}\t{t}\n" for n, (a, b, t) in enumerate(subs, 1)), encoding="utf-8")
    return subs


def overlay_dur(folder, o, subs, at):
    """疊圖在畫面上停幾秒：有「到」照句子算，有 dur 照寫的，否則看檔案長度（圖片預設 3 秒、畫格資料夾照 30fps 算）。"""
    try:
        if "到" in o:
            return tval(o["到"], subs, "疊圖的「到」") - at
        if o.get("dur"):
            return float(o["dur"])
        f = P(folder, o["file"])
        if f.is_dir():
            return len(list(f.glob("*.png"))) / 30
        if f.suffix.lower() in IMG:
            return 3.0
        return probe(f)["dur"] if f.is_file() else None
    except SystemExit:
        return None


def _rms_db(src, t0, dur):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t0):.3f}", "-t", f"{dur:.3f}", "-i", str(src), "-vn", "-ac", "1",
                        "-ar", "16000", "-f", "s16le", "-"], capture_output=True)
    import array, math
    a = array.array("h", r.stdout)
    if not a:
        return None
    return 20 * math.log10(math.sqrt(sum(x * x for x in a) / len(a)) / 32768 + 1e-9)


def _frames_db(src, t0, dur):
    """每 0.05 秒的音量（先濾掉 200 Hz 以下的冷氣、馬達低頻，才比得出人聲）。"""
    import array, math
    t0 = max(0, t0)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                        "-af", "highpass=f=200", "-f", "s16le", "-"], capture_output=True)
    a = array.array("h", r.stdout[:len(r.stdout) // 2 * 2])
    n = 800
    return [20 * math.log10(math.sqrt(sum(x * x for x in a[i:i + n]) / n) / 32768 + 1e-9) for i in range(0, len(a) - n + 1, n)]


def _avg_db(v):
    import math
    return 10 * math.log10(sum(10 ** (x / 10) for x in v) / len(v))


def room_noise(src, a, b):
    """這支素材的底噪：鏡頭前後 10 秒內最安靜的 0.5 秒（找不到就聽整支）。回 (平均, 最大, 秒數)；找不到停頓回 None。
    底噪是平的，音量忽大忽小的那 0.5 秒是有人在講話，不能拿來當底噪。"""
    for t0, d in ((max(0, a - 10), b - max(0, a - 10) + 10), (0, probe(src)["dur"])):
        f = _frames_db(src, t0, d)
        q = [(_avg_db(f[i:i + 10]), max(f[i:i + 10]), round(t0 + i * 0.05, 2)) for i in range(len(f) - 9) if max(f[i:i + 10]) - min(f[i:i + 10]) < 6]
        if q:
            return min(q)
    return None


def talk_edge_check(folder, shots):
    """訪問（口說）鏡頭的頭尾不能還在講話。
    辨識出來的字尾常比實際講完早 0.2~0.5 秒，照字尾下剪點就會切到尾音；後面有轉場的，轉場那幾秒也會把尾音淡掉。
    檢查：結尾（有轉場就是轉場那段＋0.1 秒）、開頭 0.15 秒的音量，比這顆鏡頭講話時的音量低不到 15 dB → 擋下來。
    房間吵、底噪本來就離講話不到 18 dB 的（活動、冷氣聲），永遠低不了 15 dB：改成跟這支素材量到的底噪比。
    聲音放在旁白軌、鏡頭本身沒聲音的不查。真的要切在講話中（刻意）就在鏡頭加 "尾音": "刻意"。"""
    bad = []
    for i, s in enumerate(shots):
        if not s.get("口說") or s.get("尾音") == "刻意":
            continue
        src = P(folder, s.get("src", ""))
        if Path(str(src)).suffix.lower() in IMG or not probe(src).get("audio", True):
            continue
        a, b = float(s.get("in", 0)), float(s.get("out", 0))
        body = _rms_db(src, a, b - a)
        if body is None or body < -50:
            continue
        q = []

        def talking(t0, dur, db):
            if db is None or db <= body - 15:
                return False
            if not q:
                n = room_noise(src, a, b)
                raw = _rms_db(src, n[2], 0.5) if n else None
                loud = _frames_db(src, a, b - a)
                gap = _avg_db(loud) - n[0] if n and loud else 0

                q.append(n[1] + min(4, gap / 4) if n and raw is not None and raw > body - 18 and gap >= 4 else None)
            f = _frames_db(src, t0, dur) if q[0] is not None else []
            return not f or max(f) > q[0]
        nxt = shots[i + 1] if i + 1 < len(shots) else {}
        tr = nxt.get("轉場")
        xf = float(tr.get("秒數", 0.5)) if isinstance(tr, dict) else (0.5 if tr else 0.0)
        te = (b - xf - 0.1, xf + 0.1) if xf else (b - 0.15, 0.15)
        tail = _rms_db(src, *te)
        head = _rms_db(src, a, 0.15)
        if talking(*te, tail):
            bad.append(f"鏡頭 {i + 1}（{Path(str(src)).name}）結尾還在講話（{tail:.0f} dB，講話 {body:.0f} dB）"
                       + (f"，後面 {xf} 秒轉場會吃掉尾音" if xf else ""))
        if i > 0 and talking(a, 0.15, head):
            bad.append(f"鏡頭 {i + 1}（{Path(str(src)).name}）開頭就在講話，前一句的尾巴或這句的第一個字可能被切")
    if bad:
        die("訪問剪點切到講話：\n  " + "\n  ".join(bad) +
            "\n  改法：用音量找真正講完的時間（不要照辨識的字尾），剪點放在講完後 0.3 秒以上；後面有轉場就再多留轉場秒數，"
            "下一句已經開口就把那段聲音靜音、畫面留著給轉場用。確定要切在講話中，鏡頭加 \"尾音\": \"刻意\"。")


_PTS_RE = re.compile(r"n:\s*(\d+)\s+pts:\s*\S+\s+pts_time:(-?[\d.]+).*?fmt:(\S+).*?\bs:(\d+x\d+)")


def _pts_reset(src, ss, need):
    """用做鏡頭段的同一套讀法（-ss 在 -i 前、setpts=PTS-STARTPTS）解碼，找時間碼倒退的地方。
    回 (第幾格, 倒退前秒數, 原因) 或 None。"""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-ss", f"{ss:.3f}", "-t", f"{need:.3f}", "-i", str(src),
                        "-an", "-map", "0:v:0", "-vf", "setpts=PTS-STARTPTS,showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    prev = pf = None
    for m in _PTS_RE.finditer(r.stderr or ""):
        t, f = float(m.group(2)), (m.group(3), m.group(4))
        if prev is not None and t < prev - 0.5:
            why = f"（畫面格式從 {pf[0]} {pf[1]} 變成 {f[0]} {f[1]}）" if f != pf else ""
            return int(m.group(1)), prev, why
        prev, pf = t, f
    return None


def ts_reset_check(items, jobs=4):
    """影片中間時間碼歸零就擋下。
    ffprobe 看起來正常也會中，所以用做鏡頭段的同一套讀法檢查。items＝[(鏡頭編號, 檔案, in, 要讀幾秒)]，只查這次要重做的。"""
    if not items:
        return
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(1, jobs)) as ex:
        res = list(ex.map(lambda it: (it, _pts_reset(it[1], it[2], it[3])), items))
    bad = [f"{i if isinstance(i, str) else f'鏡頭 {i}'}（{Path(str(src)).name}）：讀到原檔第 {ss + at:.1f} 秒附近時間碼歸零{why}，後面的畫面會被丟掉"
           for (i, src, ss, _), hit in res if hit for n, at, why in [hit]]
    if bad:
        die("素材時間碼中途歸零，做出來會畫面停住、嘴型對不上：\n  " + "\n  ".join(bad) +
            "\n  通常是自己把兩段（例如雙機訪問 A、B 機）不重新編碼直接串起來（concat demuxer、-c copy），"
            "兩段畫面格式不同（如 yuvj420p／yuv420p），讀到接點時濾鏡重開、時間碼從 0 重來。"
            "\n  改法：用 concat 濾鏡重新編碼串一次，讓時間碼從頭連到尾，例如："
            "\n    ffmpeg -i A段.mp4 -i B段.mp4 -filter_complex \"[0:v][1:v]concat=n=2:v=1:a=0,format=yuv420p[v]\" -map \"[v]\" -c:v libx264 -crf 14 輸出.mp4"
            "\n  （聲音另外 -map 進來）串好後重跑 ddrender，這個檢查會再驗一次。")


NAMESTRIP = re.compile(r"人名|名條|lower.?third|(^|[_\-])lt[_\-]", re.I)


def name_strip_check(folder, plan, base, subs, W, H):
    """人名條的底要跟背景分得出來。
    疊圖寫 "人名條": true，或檔名有 人名／名條／lt_ 的 PNG 才查：量人名條底色（扣掉字）疊上去後的亮度，
    跟底下背景的亮度差不到 40（0–255）就擋。真的要這樣，疊圖寫 "對比": "刻意"。"""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return
    bad = []
    for o in plan.get("疊圖", []):
        f = P(folder, o.get("file", ""))
        if o.get("對比") == "刻意" or f.suffix.lower() != ".png" or not f.is_file():
            continue
        if not (o.get("人名條") or NAMESTRIP.search(f.stem)):
            continue
        try:
            at = tval(o.get("at", 0), subs, "疊圖")
            dur = float(o.get("dur") or 3)
            im = Image.open(f).convert("RGBA")
            w = float(o.get("w", 1))
            if w >= 0.999:
                r = max(W / im.width, H / im.height)
                im = im.resize((round(im.width * r), round(im.height * r)))
                x0, y0 = (im.width - W) // 2, (im.height - H) // 2
                im = im.crop((x0, y0, x0 + W, y0 + H)); ox = oy = 0
            else:
                nw = round(W * w / 2) * 2
                im = im.resize((nw, max(2, round(im.height * nw / im.width))))
                ox, oy = round(W * float(o.get("x", 0.5)) - im.width / 2), round(H * float(o.get("y", 0.5)) - im.height / 2)
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at + min(1.0, dur / 2):.3f}", "-i", str(base), "-frames:v", "1",
                                "-vf", f"scale={W}:{H}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True)
            bg = np.frombuffer(r.stdout, np.uint8).reshape(H, W, 3).astype(float)
            ov = np.asarray(im).astype(float)
            full = np.zeros((H, W, 4)); y1, x1 = max(0, oy), max(0, ox)
            y2, x2 = min(H, oy + ov.shape[0]), min(W, ox + ov.shape[1])
            full[y1:y2, x1:x2] = ov[y1 - oy:y2 - oy, x1 - ox:x2 - ox]
            a = full[..., 3] / 255
            lum = lambda c: c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114
            m = a > 0.05
            if m.sum() < 200:
                continue
            ol = lum(full[..., :3])
            box = m & (np.abs(ol - np.median(ol[m])) < 40)
            if box.sum() < 200:
                continue
            comp = lum(full[..., :3] * a[..., None] + bg * (1 - a[..., None]))
            d = abs(float(comp[box].mean()) - float(lum(bg)[box].mean()))
            if d < 40:
                bad.append(f"{f.name}（第 {at:.1f} 秒，底色跟背景亮度只差 {d:.0f}）")
        except Exception:
            continue
    if bad:
        die("人名條的底跟背景分不出來：" + "、".join(bad) +
            "\n  改法：背景暗就用亮一點或不透明的底（或加白字細框），背景亮就用深色底；同一支片的人名條樣式要一致。"
            "確定要這樣，疊圖寫 \"對比\": \"刻意\"")


def sync_records(folder):
    """從成片清單寫 剪接清單.json、特效紀錄.json，並把配樂、音效補進配樂紀錄.json。沒有清單就不動。"""
    folder = Path(folder)
    plan = load(folder / "_ir" / "work" / PLAN)
    if not isinstance(plan, dict):
        return False
    ir = folder / "_ir"
    cuts, t = [], 0.0
    subs = load_subs(folder, plan, make_voice(folder, plan)) or []
    for s in pictures(folder, resolve_shots(folder, plan.get("鏡頭", []), subs)):
        d = s["dur"]
        if Path(str(s.get("src", ""))).suffix.lower() not in IMG:
            row = {"src": str(s["src"]), "in": float(s["in"]), "out": float(s["out"])}
            sp = float(s.get("speed", 1) or 1)
            if sp != 1:
                row["播放秒數"] = round(d, 3)
            for k in ("刻意", "口說"):
                if k in s:
                    row[k] = s[k]
            cuts.append(row)
        else:
            cuts.append({"src": str(s["src"]), "in": 0, "out": round(d, 3), "照片": True})
        t += d
    (ir / "work").mkdir(parents=True, exist_ok=True)
    (ir / "work" / "剪接清單.json").write_text(json.dumps(cuts, ensure_ascii=False, indent=1), encoding="utf-8")
    fx = []
    for o in plan.get("疊圖", []):
        if o.get("id"):
            at = tval(o.get("at", 0), subs)
            r = {"id": o["id"], "at": at}
            d = overlay_dur(folder, o, subs, at)
            if d is not None:
                r["長"] = round(d, 2)
            for k in ("刻意", "片名"):
                if o.get(k):
                    r[k] = o[k]
            fx.append(r)
    for s in plan.get("鏡頭", []):
        tr = trans_of(folder, s.get("轉場"))
        for i in (tr or {}).get("特效id", []) or []:
            fx.append({"id": i, "at": 0, "轉場": True})
    if fx:
        (ir / "特效紀錄.json").write_text(json.dumps(fx, ensure_ascii=False), encoding="utf-8")
    used = load(ir / "配樂紀錄.json", [])
    used = used if isinstance(used, list) else []
    adds = []
    if isinstance(plan.get("配樂"), dict) and plan["配樂"].get("file"):
        adds.append(plan["配樂"]["file"])
    adds += [x["file"] for x in plan.get("音效", []) if x.get("file")]
    for s in plan.get("鏡頭", []):
        tr = trans_of(folder, s.get("轉場"))
        if tr and tr.get("音效") and "不要" not in str(session(folder).get("sfx") or ""):
            adds.append(tr["音效"])
    for a in adds:
        a = str(P(folder, a))
        if a not in used:
            used.append(a)
    if used:
        (ir / "配樂紀錄.json").write_text(json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")
    return True


def session(folder):
    return (load(Path(folder) / "_ir" / "session.json", {}) or {}).get("cut_helper") or {}


def trans_of(folder, t):
    """轉場名稱或 {"xfade","秒數"} → {"xfade","秒數","音效","特效id"}；硬切回 None。"""
    if not t:
        return None
    if isinstance(t, dict):
        return t if t.get("xfade") else None
    spec = session(folder).get("transition_spec") or {}
    pool = dict(spec.get("choose_from") or {})
    if spec.get("類型") and spec.get("xfade"):
        pool.setdefault(str(t), spec)
    x = pool.get(str(t))
    if not x:
        die(f"轉場「{t}」不在 session 的 transition_spec 裡，可用：{'、'.join(pool) or '（沒有）'}；或寫 {{\"xfade\": \"fade\", \"秒數\": 0.5}}")
    return x if x.get("類型") == "xfade" else None


def font_all():
    return [f for d in FONT_DIRS if d.is_dir() for f in sorted(d.rglob("*")) if f.suffix.lower() in (".otf", ".ttf", ".ttc")]


def font_faces(f):
    """直接讀字型檔的 name 表。回傳每個字面 {"family": 燒字幕要寫的名稱, "ps": 正式代號, "names": 所有名稱, "ratio": 字身高÷燒字級}。
    燒字幕的程式（libass）只認 name ID 1；PIL 給的是 ID 16（例：圓體 ID 1 是「GenSenRounded2 TW B」、ID 16 是「GenSenRounded2 TW」），
    用錯會默默換成微軟正黑。"""
    out = []
    with open(f, "rb") as fh:
        def at(o, n):
            fh.seek(o)
            return fh.read(n)
        head = at(0, 12)
        offs = struct.unpack(f">{struct.unpack('>I', head[8:12])[0]}I", at(12, 4 * struct.unpack(">I", head[8:12])[0])) if head[:4] == b"ttcf" else (0,)
        for o in offs:
            n = struct.unpack(">H", at(o + 4, 2))[0]
            rec = at(o + 12, 16 * n)
            t = {rec[i:i + 4]: struct.unpack(">II", rec[i + 8:i + 16]) for i in range(0, 16 * n, 16)}
            b = at(*t[b"name"])
            cnt, so = struct.unpack(">HH", b[2:6])
            got, names = {}, set()
            for i in range(cnt):
                pl, _, la, ni, ln, of = struct.unpack(">6H", b[6 + 12 * i:18 + 12 * i])
                if ni not in (1, 4, 6, 16):
                    continue
                s = b[so + of:so + of + ln].decode("utf-16-be" if pl in (0, 3) else "latin-1", "replace").strip("\0 ")
                if not s:
                    continue
                if pl in (0, 3):
                    names.add(s)
                rank = 3 if pl == 3 and la == 0x409 else 2 if pl in (0, 3) else 1
                if rank > got.get(ni, (0,))[0]:
                    got[ni] = (rank, s)
            ratio = 1.0
            if b"OS/2" in t and b"head" in t:
                asc, desc = struct.unpack(">HH", at(t[b"OS/2"][0] + 74, 4))
                if asc + desc:
                    ratio = struct.unpack(">H", at(t[b"head"][0] + 18, 2))[0] / (asc + desc)
            if 1 in got:
                out.append({"family": got[1][1], "ps": got.get(6, (0, ""))[1], "names": names | {v[1] for v in got.values()}, "ratio": ratio})
    return out


def font_file(name):
    """字型名稱 → 字型檔。內建名稱照 FONT_KEYS；{"type": "電腦裡的字型", "name"} 或其他名稱就到電腦字型裡找。找不到回 None。"""
    pc = isinstance(name, dict)
    name = str((name.get("name") or name.get("file") or "") if pc else (name or "黑體")).strip()
    if name in ("AI 看著辦", "") and not pc:
        name = "黑體"
    files = font_all()
    if name in FONT_KEYS:
        for stem in FONT_KEYS[name]:
            for f in files:
                if f.name.replace(" ", "").lower().startswith(stem.lower()):
                    return f
        return None
    want = re.sub(r"\s", "", name).lower()
    for f in files if want else []:
        if want in (f.name.lower(), f.stem.lower()):
            return f
        try:
            if any(re.sub(r"\s", "", x).lower() == want for face in font_faces(f) for x in face["names"]):
                return f
        except Exception:
            continue
    return None


def font_label(name):
    if isinstance(name, dict):
        return name.get("name") or name.get("file") or "電腦裡的字型"
    return "黑體" if name in (None, "", "AI 看著辦") else name


def font_face(f, name=None):
    """字型檔 → 要用的字面（.ttc 一個檔有好幾種，照名稱挑）。"""
    try:
        faces = font_faces(f)
    except Exception as e:
        die(f"字型檔讀不懂：{f}（{e}）。請換一種字型，或重新安裝這個字型")
    if not faces:
        die(f"字型檔裡沒有名稱：{f}。請換一種字型")
    want = re.sub(r"\s", "", str(font_label(name))).lower()
    return next((x for x in faces if any(re.sub(r"\s", "", n).lower() == want for n in x["names"])), faces[0])


def font_family(f):
    return font_face(f)["family"]


def font_check(tmp, style, face, label, texts, W, H):
    """正式燒之前先試燒一格，看程式真的用了哪個字型；被換掉就停下來，不出錯字型的片。"""
    chars = "".join(sorted(set(re.sub(r"\{[^}]*\}|\\N|\s", "", "".join(texts))))) or "字"
    (tmp / "字型試燒.ass").write_text(
        f"[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nPlayResX: {W}\nPlayResY: {H}\n\n{style}\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        f"Dialogue: 0,0:00:00.00,0:00:05.00,S,,0,0,0,,{chars}\n", encoding="utf-8")
    log = subprocess.run(["ffmpeg", "-hide_banner", "-v", "verbose", "-f", "lavfi", "-i", f"color=black:s={W}x{H}:d=0.1", "-vf",
                          "subtitles=字型試燒.ass:fontsdir=fonts", "-frames:v", "1", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp)).stderr
    used = re.findall(r"fontselect: .*?->\s*(.+)", log)
    if not used:
        print("⚠ 沒辦法確認字幕用了哪個字型（ffmpeg 沒有回報），審片時請多看一眼字型。")
        return
    got = used[0].split(",")[-1].strip()
    if got.lower() != face["ps"].lower():
        die(f"字幕字型不對：選的是「{label}」（{face['ps']}），燒出來會變成 {got}，先停下來。請重跑 bash ~/diandian-muse/安裝.sh，或換一種字型再出片")
    miss = "".join(dict.fromkeys(chr(int(x, 16)) for x in re.findall(r"[Gg]lyph 0x([0-9A-Fa-f]+) not found", log)))
    print(f"字幕字型：{label}（{got}）" + (f"\n⚠ 這個字型沒有這幾個字，會用別的字型代替：{miss}" if miss else ""))


def split_lines(text, max_chars):
    """旁白稿 → 一句一行（照標點斷，太長照字數對半切，不在〔〕中間切）。"""
    out = []
    for para in re.split(r"[\n]+", text):
        for sen in re.split(r"(?<=[。！？!?；;，,、：:])", para):
            sen = sen.strip()
            if not sen:
                continue
            bare = lambda s: len(re.sub(r"[〔〕\s" + re.escape(PUNCT) + "]", "", s))
            while bare(sen) > max_chars:
                n = max(1, -(-bare(sen) // max_chars))
                cut, cnt, depth = None, 0, 0
                target = -(-bare(sen) // n)
                for i, ch in enumerate(sen):
                    depth += ch == "〔"
                    depth -= ch == "〕"
                    if not re.match(r"[〔〕\s" + re.escape(PUNCT) + "]", ch):
                        cnt += 1
                    if cnt >= target and depth == 0 and not re.match(r"[A-Za-z0-9]{2}", sen[i:i + 2]):
                        cut = i + 1
                        break
                if not cut or cut >= len(sen):
                    break
                out.append(sen[:cut].strip())
                sen = sen[cut:].strip()
            if sen:
                out.append(sen)
    return [x for x in out if re.sub(r"[〔〕\s" + re.escape(PUNCT) + "]", "", x)]


def align_pause(voice, lines):
    """備援：沒有語音辨識時，用旁白的停頓把每一行對到時間。字已經知道，只缺時間。
    先照字數把每行分到「有聲音的時間」上，再讓行尾對到附近的停頓（動態規劃，停頓越長越優先）。對不出來回傳 None。"""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(voice), "-af", "silencedetect=n=-35dB:d=0.12",
                            "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if r.returncode != 0 or not m or not lines:
        return None
    dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    st = [max(0.0, float(x)) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    sil = list(zip(st, en + [dur] * (len(st) - len(en))))
    a0 = sil[0][1] if sil and sil[0][0] < 0.05 else 0.0
    a1 = sil[-1][0] if sil and sil[-1][1] > dur - 0.05 else dur
    gaps = [(s, e) for s, e in sil if s > a0 + 0.01 and e < a1 - 0.01]
    talk = (a1 - a0) - sum(e - s for s, e in gaps)
    if talk < 0.2:
        return None

    def real(v):
        t = a0 + v
        for s, e in gaps:
            if t <= s:
                break
            t += e - s
        return min(t, a1)

    bare = [re.sub(r"[〔〕\s" + re.escape(PUNCT) + "]", "", x) for x in lines]
    wt = [max(0.5, sum(0.35 if c.isascii() and c.isalpha() else 1.0 for c in x)) for x in bare]
    per, cum, want = talk / sum(wt), 0.0, []
    for w in wt[:-1]:
        cum += w
        want.append(cum * per)
    pos, off = [], 0.0
    for s, e in gaps:
        pos.append(s - a0 - off)
        off += e - s

    cands = [[(p, k) for k, p in enumerate(pos) if abs(p - w) < 3.0] + [(w, None)] for w in want]
    best = [(0.0, 0.0, [])]
    for i, cs in enumerate(cands):
        new = []
        for p, k in cs:
            opt = None
            for sc, last, path in best:
                if p <= last + 0.1:
                    continue
                exp = wt[i] * per
                c = sc + abs((p - last) - exp) / max(exp, 0.4) + (1.2 if k is None else -min(gaps[k][1] - gaps[k][0], 0.6))
                if opt is None or c < opt[0]:
                    opt = (c, p, path + [(p, k)])
            if opt:
                new.append(opt)
        if not new:
            return None
        best = new
    last_w = wt[-1] * per
    path = min(best, key=lambda x: x[0] + abs((talk - x[1]) - last_w) / max(last_w, 0.4))[2]
    out, t = [], a0
    for ln, (p, k) in zip(lines, path):
        e, nxt = gaps[k] if k is not None else (real(p), real(p))
        out.append([t, e, ln])
        t = nxt
    out.append([t, a1, lines[-1]])
    return tidy(out)


def align(folder, voice, lines):
    """用旁白的語音辨識（engine/transcribe.py，有快取）把每一行對到時間。回傳 [(起, 訖, 行)]。"""
    tj = voice.parent / (voice.name + ".transcript.json")
    if not tj.is_file() or tj.stat().st_mtime < voice.stat().st_mtime:
        r = subprocess.run([sys.executable, "-X", "utf8", str(HERE.parent / "engine" / "assets" / "transcribe.py"), str(voice),
                            "--out", str(tj), "--no-check", "--force"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not tj.is_file():
            got = align_pause(voice, lines)
            py = "py -3" if os.name == "nt" else "python3"
            tip = f'{py} -m pip install faster-whisper "av<19"'
            if got:
                print("⚠ 語音辨識（faster-whisper）這台跑不起來，字幕時間改用旁白的停頓估，可能差零點幾秒，審片時多看一眼。"
                      f"要準一點：{tip}", flush=True)
                return got
            die("旁白對字幕要用語音辨識（faster-whisper），這台跑不起來：" + (r.stderr or r.stdout)[-300:] +
                f'\n改法：{tip}；或自己給現成 srt（"字幕": "xxx.srt"）。')
    words = []
    for seg in load(tj, {}).get("segments", []):
        for w in seg.get("words") or [{"start": seg["start"], "end": seg["end"], "word": seg["text"]}]:
            words += spread(w["word"], w["start"], w["end"])
    return match_lines(words, lines)


def spread(word, a, b):
    """一個詞的時間平均分給每個字；標點、空白不算。"""
    ch = [c for c in re.sub(r"\s", "", word) if c not in PUNCT]
    return [(c, a + (b - a) * i / len(ch), a + (b - a) * (i + 1) / len(ch)) for i, c in enumerate(ch)]


def same_char(s):
    """比對用：英文不分大小寫，國字數字和阿拉伯數字當成一樣（稿寫「3 個」、聽成「三個」）。"""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in s).translate(str.maketrans("零〇一二三四五六七八九", "00123456789"))


def match_lines(words, lines, own=False):
    """聽到的字（[(字, 起, 訖)]）和稿逐字比對，每一行對到時間；沒對上的字照前後內插。own＝原聲口播，差太多要講是哪一句。"""
    heard = same_char("".join(c for c, _, _ in words))
    chars, owner = [], []
    for li, ln in enumerate(lines):
        for c in ln:
            if c not in PUNCT and c not in "〔〕" and not c.isspace():
                chars.append(c)
                owner.append(li)
    script = same_char("".join(chars))
    t0 = [None] * len(script)
    t1 = [None] * len(script)
    blocks = difflib.SequenceMatcher(None, script, heard, autojunk=False).get_matching_blocks()
    for a, b, n in blocks:
        for k in range(n):
            t0[a + k], t1[a + k] = words[b + k][1], words[b + k][2]
    known = [i for i in range(len(script)) if t0[i] is not None]
    if own:
        own_check(words, lines, owner, blocks, t0, t1)
    if len(known) < len(script) * 0.5:
        die(f"旁白稿和配出來的聲音只對得上 {len(known)}/{len(script)} 個字，稿是不是拿錯了？確認「字幕.稿」就是配音用的那份。")
    for i in range(len(script)):
        if t0[i] is None:
            p = max((k for k in known if k < i), default=None)
            n_ = min((k for k in known if k > i), default=None)
            if p is None:
                t0[i] = t1[i] = t0[n_]
            elif n_ is None:
                t0[i] = t1[i] = t1[p]
            else:
                f = (i - p) / (n_ - p)
                t0[i] = t1[i] = t1[p] + (t0[n_] - t1[p]) * f
    out = []
    for li, ln in enumerate(lines):
        idx = [i for i, o in enumerate(owner) if o == li]
        out.append([t0[idx[0]], t1[idx[-1]], ln])
    return tidy(out)


def own_check(words, lines, owner, blocks, t0, t1):
    """原聲口播：稿和實際講的差太多就停下來，講清楚是哪一句；有講但稿沒寫的只提醒。"""
    bad = []
    for li, ln in enumerate(lines):
        idx = [i for i, o in enumerate(owner) if o == li]
        hit = sum(t0[i] is not None for i in idx)
        if len(idx) >= 4 and hit < len(idx) * 0.4:
            a = max((t1[i] for i in range(idx[0]) if t0[i] is not None), default=0)
            b = min((t0[i] for i in range(idx[-1] + 1, len(owner)) if t0[i] is not None), default=words[-1][2])
            got = "".join(c for c, x, y in words if a - 0.01 <= x and y <= b + 0.01)
            bad.append(f"稿第 {li + 1} 句「{ln}」：成片 {a:.1f}～{b:.1f} 秒聽到的是「{got[:30] or '（沒有人講話）'}」")
    if bad:
        die(f"字幕稿和鏡頭裡實際講的對不上（{len(bad)} 句）：\n  " + "\n  ".join(bad[:8]) +
            "\n  改法：稿要照他實際講的寫、順序跟成片一樣，剪掉的句子稿也要拿掉；稿沒錯就看那個鏡頭的 in／out 是不是切掉了。"
            "\n  確定有講、是聽錯了：transcribe.py <素材> --model medium --out <_ir 裡那份 .transcript.json> 重聽一次，再出片。")
    pa = pb = 0
    for a, b, n in blocks:
        if (b - pb) - (a - pa) >= 6:
            print(f"⚠ 成片 {words[pb][1]:.1f} 秒有講「{''.join(c for c, _, _ in words[pb:b])[:30]}」，字幕稿裡沒有：漏寫就補進稿，不要的就把那段剪掉。", flush=True)
        pa, pb = a + n, b + n


def tidy(out):

    if any(b[0] - a[0] < 0.14 for a, b in zip(out, out[1:])):
        end = max(out[-1][1], out[-1][0] + 0.3)
        gap = min(0.34, (end - out[0][0]) / len(out))
        for i in range(len(out) - 1):
            short = gap - (out[i + 1][0] - out[i][0])
            if short > gap - 0.14:
                front = out[i][0] - (out[i - 1][0] + gap if i else 0.0)
                out[i][0] -= max(0.0, min(short / 2, front))
                out[i + 1][0] = out[i][0] + gap
        lim = end - 0.3
        for x in reversed(out):
            x[0] = min(x[0], lim)
            lim = x[0] - min(gap, 0.14)
    for i, x in enumerate(out):
        nxt = out[i + 1][0] if i + 1 < len(out) else x[1] + 1.0
        x[1] = max(x[1], x[0] + 0.6)
        if nxt - x[1] < 0.35:
            x[1] = nxt - 0.04
        x[1] = min(x[1], nxt - 0.04)
    return [tuple(x) for x in out]


def ts(t, ass=False):
    t = max(0.0, t)
    if ass:
        h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
        return f"{h}:{m:02d}:{s:05.2f}"
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def read_srt(p):
    out = []
    for blk in re.split(r"\n\s*\n", Path(p).read_text(encoding="utf-8-sig").strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n(.*)", blk, re.S)
        if m:
            g = [int(x) for x in m.groups()[:8]]
            out.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, m.group(9).strip()))
    return out


def clean(text, punct):
    text = text.replace("〔", "").replace("〕", "")
    if not punct:

        text = re.sub(r"(?<=\d)\.(?=\d)", "\x04", text)
        text = re.sub(r"(?<=\d),(?=\d{3})", "\x05", text)
        text = re.sub(r"[，。、！？；：,.!?;:]+(?=\S)", " ", text)
        text = re.sub(r"[，。、！？；：,.!?;:]+", "", text).strip().replace("\x04", ".").replace("\x05", ",")
    return text


def safe_name(name):
    """片名要當檔名用：\\ / : * ? " < > | 換成底線（跟頁面存檔一樣）。"""
    new = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name)).strip().rstrip(".") or "成片"
    if new != str(name):
        print(f"⚠ 片名「{name}」有不能當檔名的符號，檔名改用「{new}」", flush=True)
    return new


SEEN = "看過的版本.json"


def next_version(folder, name):
    """第幾版＝用戶看過幾版＋1。AI 自己檢查重做、還沒給用戶看的，用同一個號碼蓋掉。"""
    num = lambda s: int(m.group(1)) if (m := re.fullmatch(re.escape(name) + r"_v(\d+)", str(s))) else 0
    have = max((num(f.stem) for f in folder.iterdir() if f.suffix.lower() == ".mp4"), default=0)
    p = folder / "_ir" / SEEN
    if not p.is_file():
        if have:
            return have + 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("[]", encoding="utf-8")
    seen = load(p, None)
    if not isinstance(seen, list):
        return have + 1
    d = folder / "_審片意見"
    return max([num(s) for s in seen] + [num(x.name) for x in (d.iterdir() if d.is_dir() else [])] + [0]) + 1


FINALS = "高畫質輸出紀錄.json"


def _stamp(p):
    st = p.stat()
    return [st.st_size, st.st_mtime_ns]


def _sent_at(folder):
    return str(session(folder).get("sent_at") or "")


def final_name(folder, name):
    """高畫質檔名：預設就是片名。同名的影片、字幕已經在、又不是這支片上次輸出的（素材原檔、上一支片的成片）→ 改名，絕不蓋掉。"""
    rec = load(folder / "_ir" / "work" / FINALS, {}) or {}
    mine = rec.get("files", {}) if rec.get("sent_at") == _sent_at(folder) else {}
    ext = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".srt"}
    have = [f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in ext and mine.get(f.name) != _stamp(f)]
    taken = {f.stem.lower() for f in have}
    n, new = 1, name
    while new.lower() in taken:
        new = f"{name}_成片" + (str(n) if n > 1 else "")
        n += 1
    if new != name:
        print(f"⚠ 資料夾裡已經有「{name}」的影片或字幕（素材或之前的成片），不蓋掉它，高畫質存成「{new}.mp4」", flush=True)
    return new


def final_record(folder, files):
    p = folder / "_ir" / "work" / FINALS
    rec = load(p, {}) or {}
    old = rec.get("files", {}) if rec.get("sent_at") == _sent_at(folder) else {}
    p.write_text(json.dumps({"sent_at": _sent_at(folder), "files": {**old, **{f.name: _stamp(f) for f in files}}}, ensure_ascii=False), encoding="utf-8")


def face_at(src, a, b):
    """這段畫面裡最大的那張臉在哪（0～1 的 x、y）；看 3 格取中間值，沒臉回 None。"""
    try:
        import numpy as np
        import qc_focus_shake as qf
        import stab
        W0, H0 = qf.FW, qf.FH
        w, h = stab.size_of(src)
        z = min(W0 / w, H0 / h)
        w, h = w * z, h * z
        got = []
        for k in (0.2, 0.5, 0.8):
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{a + (b - a) * k:.2f}", "-i", str(src), "-frames:v", "1", "-an",
                                "-vf", f"scale={W0}:{H0}:force_original_aspect_ratio=decrease,pad={W0}:{H0}:(ow-iw)/2:(oh-ih)/2", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
            if len(r.stdout) != W0 * H0:
                continue
            fs = qf._faces(np.frombuffer(r.stdout, np.uint8).reshape(H0, W0))
            if fs is not None and len(fs):
                x, y, fw, fh = [float(v) for v in max(fs, key=lambda q: q[2] * q[3])[:4]]
                got.append(((x + fw / 2 - (W0 - w) / 2) / w, (y + fh / 2 - (H0 - h) / 2) / h))
        return (sorted(g[0] for g in got)[len(got) // 2], sorted(g[1] for g in got)[len(got) // 2]) if got else None
    except Exception:
        return None


TIGHT = 5.0


def jump_ok(ch):
    """用戶自己選了跳切／直接切才准跳接。不看片型：活動紀錄、訪談、口播都一樣。"""
    return ch.get("transition") in ("跳切", "直接切") or (ch.get("transition_spec") or {}).get("類型") in ("jump_cut", "cut")


def talk_joins(folder, shots):
    """同一支素材的人講話，剪掉一段再接起來的地方：[(後一鏡序號, 接點有沒有蓋住, 有一邊不到 TIGHT 秒)]"""
    same = lambda p, s: p.get("口說") and s.get("口說") and P(folder, p["src"]) == P(folder, s["src"]) and Path(str(s["src"])).suffix.lower() not in IMG
    group, n = [], 0
    for i, s in enumerate(shots):
        if i and not (same(shots[i - 1], s) and abs(float(s["in"]) - float(shots[i - 1]["out"])) < 0.3):
            n += 1
        group.append(n)
    long = {g: sum(s["dur"] for s, k in zip(shots, group) if k == g) for g in set(group)}
    out = []
    for i in range(1, len(shots)):
        p, s = shots[i - 1], shots[i]
        if group[i] == group[i - 1] or not same(p, s):
            continue
        end = lambda c: float(c.get("at", 0)) + (float(c["dur"]) if "dur" in c else (float(c.get("out", 0)) - float(c.get("in", 0))) / float(c.get("speed", 1) or 1))
        hid = any(float(c.get("at", 0)) < 0.1 for c in s.get("蓋畫面") or []) or any(end(c) > p["dur"] - 0.1 for c in p.get("蓋畫面") or [])
        out.append((i, hid, min(long[group[i]], long[group[i - 1]]) < TIGHT))
    return out


def jump_check(folder, plan, ch, shots=None):
    """接得太緊又沒蓋 B-roll 的跳接 → 擋。完全沒有別的畫面可蓋的片不擋，改推近。"""
    if jump_ok(ch) or (ch.get("footage_fill") or {}).get("broll") is False:
        return []
    shots = shots or resolve_shots(folder, plan.get("鏡頭") or [], None)
    talk = {str(P(folder, s["src"])) for s in shots if s.get("口說")}
    if not any(str(P(folder, s["src"])) not in talk for s in shots):
        return []
    t0 = [0.0]
    for s in shots:
        t0.append(t0[-1] + s["dur"])
    bad = [i for i, hid, tight in talk_joins(folder, shots) if tight and not hid]
    return [f"第 {i} 和第 {i + 1} 個鏡頭是同一個人剪掉一段再接（成片 {t0[i]:.1f} 秒），前後有一邊講不到 {TIGHT:.0f} 秒，會像跳接：接點要蓋 B-roll。"
            "用「蓋畫面」從接點開始（後一鏡 at 0）或蓋到接點為止（前一鏡），2～4 秒，挑跟這句話有關、還沒用過的現場畫面" for i in bad]


def mark_talk(folder, shots):
    """開著原聲、那幾秒逐字稿真的有人講話，AI 卻沒標「口說」的鏡頭：程式補標（沒標就不會自動推近）。"""
    out, n = [], 0
    for s in shots:
        src = P(folder, s["src"])
        if not s.get("口說") and "口說" not in s and float(s.get("audio", 0) or 0) >= 0.5 and src.suffix.lower() not in IMG:
            try:
                f = talk_script(folder, src)[0]
                d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
                seg = d.get("segments", []) if isinstance(d, dict) else d
                a, b = float(s["in"]), float(s["out"])
                got = sum(max(0, min(b, float(x.get("end", 0))) - max(a, float(x.get("start", 0)))) for x in seg if str(x.get("text", "")).strip())
                if got >= 0.6 * (b - a) and got >= 1.5:
                    s, n = {**s, "口說": True, "_補標": True}, n + 1
            except Exception:
                pass
        out.append(s)
    if n:
        print(f"有 {n} 個開原聲的鏡頭有人在講話，剪掉一段再接的地方照樣自動推近", flush=True)
    return out


def auto_punch(folder, shots, ch):
    """推近換景自動做：同一個人講話剪掉一段再接，下一段放大一點，一段原大小、一段放大輪流。
    用戶選了別種轉場就不做；AI 自己寫了「放大」、接點有蓋畫面的照它的。"""
    if jump_ok(ch):
        return shots
    hid = {i for i, h, _ in talk_joins(folder, shots) if h}
    out, big = [dict(s) for s in shots], False
    done = []
    for i in range(1, len(out)):
        p, s = out[i - 1], out[i]
        if not (p.get("口說") and s.get("口說")) or P(folder, p["src"]) != P(folder, s["src"]) or Path(str(s["src"])).suffix.lower() in IMG:
            big = False
            continue
        if abs(float(s["in"]) - float(p["out"])) < 0.3:
            for k in ("放大", "放大x", "放大y"):
                if k in p:
                    s.setdefault(k, p[k])
            continue
        if "放大" in s:
            big = float(s["放大"] or 1) > 1.05
            continue
        if i in hid:
            continue
        big = not big
        if big:
            src = P(folder, s["src"])
            z = 1.35 if (probe(src).get("w") or 0) >= 3000 else 1.2
            f = face_at(src, float(s["in"]), float(s["out"]))
            x, y = f if f else (0.5, 0.35)
            s.update({"放大": z, "放大x": round(x, 3), "放大y": round(y + 0.14 / z, 3)})
            done.append(i + 1)
        else:
            s["放大"] = 1
    if done:
        print(f"推近換景：第 {'、'.join(map(str, done))} 個鏡頭自動放大一點，接點不會像跳接", flush=True)
    return out


def declicked(src, a, d, s, tmp, no):
    """講話的鏡頭有喀喀聲（調相機、碰到機身）就自動去掉，回處理好的 wav；沒有就 None。鏡頭寫 "去喀聲": false 不做、true 放寬了做。出錯照原聲。"""
    want = s.get("去喀聲")
    if want is False or not (want or s.get("口說")):
        return None
    try:
        import declick
        out = tmp / f"去喀聲3_{hashlib.md5(f'{src}|{Path(src).stat().st_mtime}|{a:.3f}|{d:.3f}|{bool(want)}'.encode()).hexdigest()[:12]}.wav"
        if out.is_file():
            return out
        pre = min(a, 0.4)
        x = declick.read(src, a - pre, d + pre + 0.4)
        sure = not want
        k = declick.find(x, sure=sure)
        if not k and not want:
            return None
        y = declick.clean(x, sure=sure)[round(pre * declick.R):][:round(d * declick.R)]
        part = out.with_name(out.stem + ".做到一半.wav")
        declick.save(y, part)
        os.replace(part, out)
        print(f"去喀聲：第 {no} 個鏡頭有 {len(k)} 下，去掉後剩 {len(declick.find(y, sure=sure))} 下", flush=True)
        return out
    except Exception as e:
        print(f"⚠ 去喀聲沒做成（{str(e)[:120]}），用原聲", flush=True)
        return None


def frames_in(p):
    """影片有幾格（讀檔頭，很快）；壞檔、半個檔回 0。"""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    m = re.search(r"\d+", r.stdout or "") if r.returncode == 0 else None
    return int(m.group()) if m else 0


frames = frames_in


def run_to(cmd, out, cwd=None):
    """先寫到「做到一半」的檔，做完才換成正式檔名：中途被關掉，不會留下半個檔被當成好的（體檢 55）。"""
    part = Path(out).with_name(Path(out).stem + ".做到一半" + Path(out).suffix)
    run([part if str(c) == str(out) else c for c in cmd], cwd=cwd)
    os.replace(part, out)


def overlay_check(folder, plan, subs, tmp, jobs):
    """疊圖先看過一遍，有問題在開始做之前就講。影片類的也查中途換格式：換的時候 ffmpeg 可能永遠停在「合成成片」。"""
    done = load(tmp / "疊圖檢查.json", {}) or {}
    todo, keys = [], []
    for i, o in enumerate(plan.get("疊圖", []), 1):
        f = P(folder, o.get("file", ""))
        if not o.get("file") or not f.exists():
            die(f"找不到疊圖：{f}")
        at = tval(o.get("at", 0), subs, "疊圖")
        end = tval(o["到"], subs, "疊圖的「到」") if "到" in o else None
        if end is not None and end <= at:
            die(f"疊圖 {i}（{f.name}）的「到」{end:.2f} 秒在開始 {at:.2f} 秒之前：句子編號或順序錯了")
        if f.is_dir() or f.suffix.lower() in IMG:
            continue
        info = probe(f)
        if not info.get("w"):
            die(f"疊圖 {i}（{f.name}）沒有畫面：只有聲音的檔請放到「音效」；是影片的話可能壞了，重新轉檔一次")
        if info.get("dec") and "Decoder " + info["dec"] not in subprocess.run(["ffmpeg", "-hide_banner", "-h", "decoder=" + info["dec"]],
                                                                             capture_output=True, text=True, encoding="utf-8", errors="replace").stdout:
            die(f"疊圖 {i}（{f.name}）是透明的 webm，這支 ffmpeg 讀不到它的透明度，會變成一片黑：請改用透明 mov 或 PNG 畫格資料夾")
        need = (end - at) if end is not None else float(o.get("dur") or info["dur"])
        key = f"{f}|{f.stat().st_mtime}|{need:.2f}"
        if key not in done and key not in keys:
            keys.append(key)
            todo.append((f"疊圖 {i}", f, 0.0, need))
    ts_reset_check(todo, jobs)
    if keys:
        (tmp / "疊圖檢查.json").write_text(json.dumps({**done, **{k: 1 for k in keys}}, ensure_ascii=False), encoding="utf-8")


def length_check(folder, plan_shots, shots):
    """鏡頭要的畫面超過素材長度就擋（不然會默默停在最後一格）。speed: "auto" 的網頁錄影本來就會停格，不查。"""
    bad, seen = [], {}
    for i, (o, s) in enumerate(zip(plan_shots, shots), 1):
        src = P(folder, s["src"])
        if src.suffix.lower() in IMG:
            continue
        if src not in seen:
            info = probe(src)
            seen[src] = info["vdur"] if info.get("vdur") else info["dur"]
        have, end = seen[src], s["in"] + s["dur"] * s["speed"]
        if have <= 0:
            continue
        if s["in"] >= have:
            bad.append(f"鏡頭 {i}（{src.name}）從 {s['in']:.2f} 秒開始，但素材只有 {have:.2f} 秒")
        elif o.get("speed") != "auto" and end > have + 0.1:
            bad.append(f"鏡頭 {i}（{src.name}）要用到 {end:.2f} 秒，素材只有 {have:.2f} 秒，差 {end - have:.2f} 秒")
    if bad:
        die("鏡頭超過素材長度，畫面會停在最後一格：\n  " + "\n  ".join(bad) +
            "\n  改法：把 in／out（或「到」）改到素材長度以內，不夠的補一個鏡頭。網頁錄影要停在最後一格就寫 \"speed\": \"auto\"")


def auto_layout(folder, shots, ch, W, H):
    """素材方向跟成品不一樣（橫拍剪直式、直拍剪橫式）時照用戶選的排法（頁面「畫面怎麼排」；以前只從正中間裁，人站旁邊就被切掉）。
    跟著講話的人＝找臉決定裁哪裡；整個畫面放中間＝不裁，補模糊底或用戶選的顏色；AI 看著辦＝有臉就跟著臉，沒有臉就整個放中間。鏡頭自己寫了 fit 的照它的。"""
    lay = ch.get("vertical_layout") if W < H else ch.get("reframe_layout")
    if not isinstance(lay, dict):
        return shots
    kind, bg = str(lay.get("type") or ""), lay.get("background") or {}
    fill = str(bg.get("color") or "") if bg.get("type") == "純色" else ""
    fill = fill if re.fullmatch(r"#[0-9a-fA-F]{6}", fill) else "blur"
    import stab
    out, faces, moved, fitted = [], {}, 0, 0
    for s in shots:
        s = dict(s)
        out.append(s)
        src = P(folder, s["src"])
        if "fit" in s:
            if s["fit"] == "blur" and fill != "blur":
                s["fit"] = fill
            continue
        try:
            if src.suffix.lower() in IMG:
                x = probe(src)
                w, h = x.get("w"), x.get("h")
            else:
                w, h = stab.size_of(src)
            k = (w / h) / (W / H)
        except Exception:
            continue
        if 0.87 <= k <= 1.15:
            continue
        if kind == "整個畫面放中間":
            s["fit"], fitted = fill, fitted + 1
            continue
        if kind not in ("AI 看著辦", "跟著講話的人"):
            continue
        f = None
        if src.suffix.lower() not in IMG:
            key = (str(src), round(float(s["in"]), 1), round(float(s["out"]), 1))
            f = faces[key] = faces.get(key) or face_at(src, float(s["in"]), float(s["out"]))
        if f:
            s.setdefault("放大x", round(f[0], 3))
            s.setdefault("放大y", round(f[1] + 0.14 / float(s.get("放大", 1) or 1), 3))
            moved += 1
        elif kind == "AI 看著辦" and not s.get("口說"):
            s["fit"], fitted = fill, fitted + 1
    if moved or fitted:
        print(f"畫面方向不同，照「{kind}」自動排：{moved} 個鏡頭對準人臉，{fitted} 個整個放中間", flush=True)
    return out


def auto_stab(folder, plan, shots, trans, edges, fps, W, H, tmp):
    """每個影片鏡頭要不要防手震（stab.py）。這一步出任何錯都照原樣出片，不擋。"""
    import speed
    items = []
    for i, s in enumerate(shots):
        src = P(folder, s["src"])
        if src.suffix.lower() in IMG:
            continue
        n = edges[i + 1] - edges[i] + (round(float(trans[i + 1].get("秒數", 0.5)) * fps) if i + 1 < len(shots) and trans[i + 1] else 0)
        sp, a = float(s.get("speed", 1) or 1), items[-1] if items and items[-1]["i"] == i - 1 else None
        items.append({"i": i, "shot": s, "src": src, "in": float(s["in"]), "need": n / fps * sp + 0.5, "sp": sp, "fps": fps, "n": n,
                      "auto": bool(s.get("_auto")),
                      "joined": bool(a and not trans[i] and a["src"] == src and a["sp"] == sp and abs(a["in"] + a["n"] / fps * sp - float(s["in"])) < sp / fps)})
    try:
        import stab
        return stab.plan(folder, plan, items, W, H, tmp / "防手震", speed.pmap)
    except Exception as e:
        print(f"⚠ 自動防手震這次沒做成（{str(e)[:200]}），鏡頭照原樣出", flush=True)
        return {}, {}


def render(folder, final=False):
    import quality
    import speed
    folder = Path(folder).resolve()
    import auto_run
    left = auto_run.not_reviewed(folder)
    if left:
        die("用戶還沒在對話裡按通過：" + "、".join(left) + "，還不能輸出影片。先跑 "
            f'ask_user.py "{folder}" 要審什麼，照它寫的做好、傳給他看。')
    ir, work = folder / "_ir", folder / "_ir" / "work"
    plan = load(work / PLAN)
    if not isinstance(plan, dict):
        die(f"找不到 {work / PLAN}：先跑 ddrender.py --init，照範例寫清單。")
    ch = session(folder)
    ratio = ch.get("ratio") if ch.get("ratio") in quality.FULL else "橫式 16:9"
    W, H = (quality.FULL if final else quality.DRAFT)[ratio]
    fullW = quality.FULL[ratio][0]
    k = W / fullW
    fps = round(float(plan.get("fps") or 30))
    name = safe_name(plan.get("片名") or folder.name)
    shots = plan.get("鏡頭") or []
    if not shots:
        die("清單沒有「鏡頭」。")
    tmp = work / "_輸出暫存"
    (tmp / "seg").mkdir(parents=True, exist_ok=True)
    voice = make_voice(folder, plan)
    subs = load_subs(folder, plan, voice) or []
    sync_records(folder)


    for i, s in enumerate(shots, 1):
        src = P(folder, s.get("src", ""))
        if not src.is_file():
            die(f"鏡頭 {i} 找不到素材：{src}")
    if not voice and not plan.get("旁白"):
        shots = [{**s, "audio": 1} if s.get("口說") and "audio" not in s else s for s in shots]
    live = str(ch.get("live_sound") or "")
    if live in ("全部保留", "全部關掉"):
        shots = [s if s.get("口說") or P(folder, s["src"]).suffix.lower() in IMG else {**s, "audio": 0} if live == "全部關掉" else {"audio": 0.5, **s} for s in shots]
    shots = resolve_shots(folder, shots, subs)
    if "才藝" not in str(ch.get("form") or ""):
        shots = mark_talk(folder, shots)
    shots = [{k_: v_ for k_, v_ in s.items() if not (s.get("_補標") and k_ in ("口說", "_補標"))} for s in auto_punch(folder, shots, ch)]
    length_check(folder, plan.get("鏡頭") or [], shots)
    lens = [s["dur"] for s in shots]
    for i, d in enumerate(lens, 1):
        if d <= 0:
            die(f"鏡頭 {i} 長度是 0 或負的：{shots[i - 1]}")
    talk_edge_check(folder, shots)

    def cuts_at(ds):
        e, x = [0], 0.0
        for d in ds:
            x += d
            e.append(round(x * fps))
        return e
    heard, heard_at = shots, cuts_at(lens)
    shots = pictures(folder, shots)
    shots = auto_layout(folder, shots, ch, W, H)
    edges = cuts_at([s["dur"] for s in shots])
    total = edges[-1] / fps
    L = float(plan.get("長度") or total)
    vlen = probe(voice)["dur"] if voice else 0
    if voice and vlen > total + 0.05:
        die(f"鏡頭總長 {total:.2f} 秒比旁白 {vlen:.2f} 秒短 {vlen - total:.2f} 秒，畫面會先結束：補鏡頭或拉長最後一個。")
    trans = [trans_of(folder, s.get("轉場")) if i else None for i, s in enumerate(shots)]
    for i, tr in enumerate(trans):
        if tr and round(float(tr.get("秒數", 0.5)) * fps) < 1:
            print(f"第 {i + 1} 個鏡頭的轉場不到一格，當成直接切", flush=True)
            trans[i] = None
    talk_x = [i for i, t in enumerate(trans) if t and (shots[i].get("口說") or shots[i - 1].get("口說"))
              and not (isinstance(shots[i].get("轉場"), dict) and shots[i]["轉場"].get("刻意"))]
    if talk_x:
        die("訪問、口說鏡頭的前後不能用溶接／轉場：" + "、".join(f"鏡頭 {i}→{i + 1}" for i in talk_x) +
            "\n  改法：那一鏡的 \"轉場\" 改成 null（硬切）。真的要（例如整段音樂蒙太奇），在轉場寫 {\"xfade\": \"fade\", \"秒數\": 0.5, \"刻意\": \"原因\"}")
    flashes = {f"{edges[i] / fps:.2f}": "用戶選的閃白轉場" for i, t in enumerate(trans) if t and "white" in str(t.get("xfade", ""))}
    if flashes:
        dec = load(ir / "拍板.json", {}) or {}
        dk = {k_: v for k_, v in (dec.get("白閃") or {}).items() if v != "用戶選的閃白轉場"}
        dec["白閃"] = {**dk, **flashes}
        (ir / "拍板.json").write_text(json.dumps(dec, ensure_ascii=False, indent=1), encoding="utf-8")


    jobs = speed.workers(folder)
    venc_mid = speed.venc("mid", jobs=jobs)
    segs, cmds, tscheck = [], [], []
    infos = {f: probe(f) for f in {P(folder, s["src"]) for s in shots}
             if f.is_file() and f.suffix.lower() not in IMG}
    import log_restore
    for f, x in infos.items():
        x["log"] = log_restore.pick(ch, f)
    logs = [f for f, x in infos.items() if x["log"]]
    if logs:
        print(f"Log 素材 {len(logs)} 支，自動還原成正常顏色：" + "、".join(sorted({log_restore.label(infos[f]['log']) for f in logs})), flush=True)
    log_restore.save()
    overlay_check(folder, plan, subs, tmp, jobs)
    shake, shake_log = auto_stab(folder, plan, shots, trans, edges, fps, W, H, tmp)
    for i, s in enumerate(shots):
        src = P(folder, s["src"])
        n = edges[i + 1] - edges[i]
        tail = round(float(trans[i + 1].get("秒數", 0.5)) * fps) if i + 1 < len(shots) and trans[i + 1] else 0
        nf = n + tail
        fit = s.get("fit", "cover")
        big = min(2.0, max(1.0, float(s.get("放大", 1) or 1))) if src.suffix.lower() not in IMG else 1.0
        if fit == "contain":
            fitf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"
        elif fit == "blur":
            fitf = (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.08[bg];"
                    f"[b]scale={round(W * big / 2) * 2}:{round(H * big / 2) * 2}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
        elif str(fit).startswith("#"):
            wb, hb = round(W * big / 2) * 2, round(H * big / 2) * 2
            fitf = (f"scale={wb}:{hb}:force_original_aspect_ratio=decrease,pad='max(iw,{W})':'max(ih,{H})':(ow-iw)/2:(oh-ih)/2:0x{fit[1:]},crop={W}:{H}")
        else:
            fitf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        big = big if fit == "cover" else 1.0
        Wb, Hb = round(W * big / 2) * 2, round(H * big / 2) * 2
        if big > 1 or fit == "cover" and "放大x" in s:
            fx, fy = (min(1.0, max(0.0, float(s.get(k_, d_)))) for k_, d_ in (("放大x", 0.5), ("放大y", 0.4)))
            fitf = f"scale={Wb}:{Hb}:force_original_aspect_ratio=increase,crop={W}:{H}:'max(0,min(iw-{W},iw*{fx}-{W}/2))':'max(0,min(ih-{H},ih*{fy}-{H}/2))'"
        if src.suffix.lower() in IMG:
            mv = s.get("move", "in")
            W2, H2 = W * 2, H * 2
            z = {"in": f"1+0.12*on/{nf}", "out": f"1.12-0.12*on/{nf}"}.get(mv, "1.12")
            x = {"left": f"(iw-iw/zoom)*(1-on/{nf})", "right": f"(iw-iw/zoom)*on/{nf}"}.get(mv, "(iw-iw/zoom)/2")
            y = "(ih-ih/zoom)/2"
            if mv == "still":
                vf = f"{fitf.replace('split[a][b];', '').split(';')[0] if fit != 'blur' else fitf},fps={fps}"
                inp = ["-loop", "1", "-framerate", str(fps), "-t", f"{nf / fps + 0.5:.3f}", "-i", src]
            else:
                whole = None
                if fit == "blur":
                    whole = (f"split[a][b];[a]scale={W2}:{H2}:force_original_aspect_ratio=increase,crop={W2}:{H2},boxblur=60:2,eq=brightness=-0.08[bg];"
                             f"[b]scale={W2}:{H2}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,")
                elif fit == "contain":
                    whole = f"scale={W2}:{H2}:force_original_aspect_ratio=decrease,pad={W2}:{H2}:(ow-iw)/2:(oh-ih)/2:black,"
                elif str(fit).startswith("#"):
                    whole = f"scale={W2}:{H2}:force_original_aspect_ratio=decrease,pad={W2}:{H2}:(ow-iw)/2:(oh-ih)/2:0x{fit[1:]},"
                vf = ((whole or f"scale={W2}:{H2}:force_original_aspect_ratio=increase,crop={W2}:{H2},") +
                      f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}")
                inp = ["-loop", "1", "-framerate", str(fps), "-t", f"{nf / fps + 0.5:.3f}", "-i", src]
        else:
            sp = float(s.get("speed", 1) or 1)
            need = nf / fps * sp + 0.5
            inp = ["-ss", f"{float(s['in']):.3f}", "-t", f"{need:.3f}", "-i", src]
            vf = f"setpts=(PTS-STARTPTS)/{sp},fps={fps},{fitf}"
        vf += f",setsar=1,tpad=stop_mode=clone:stop_duration={max(30, nf // fps + 2)},trim=end_frame={nf},format=yuv420p"

        img = src.suffix.lower() in IMG
        tone = to_709({} if img else infos[src], img, (Wb, Hb))
        vf = (tone + vf if img else vf.replace(f"fps={fps},", f"fps={fps},{tone}", 1)) + "," + BT709
        sig = [str(src), src.stat().st_mtime, inp[:-1], vf, venc_mid] + ([shake[i]] if i in shake else [])
        key = hashlib.md5(json.dumps(sig, default=str).encode()).hexdigest()[:12]
        old = next((tmp / "seg").glob(f"*{key}.mp4"), None)
        if old and frames_in(old) != nf:
            print(f"第 {i + 1} 個鏡頭上次沒做完，重做", flush=True)
            old.unlink(missing_ok=True)
            old = None
        out = old or tmp / "seg" / f"{key}.mp4"
        again = any(out == x[0] for x in segs)
        segs.append((out, n, tail))
        if not out.is_file() and not again:
            cmds.append(["ffmpeg", "-y", "-v", "error", *inp, "-an", "-filter_complex", vf, *venc_mid, "-r", str(fps), out])
            if i in shake and tone and tone in vf:
                import stab
                head, tail = vf.split(tone, 1)
                cmds[-1] = stab.wrap(shake[i], out, cmds[-1], inp, head + tone, f"{BT709},{tail}", venc_mid)
            if src.suffix.lower() not in IMG:
                tscheck.append((i + 1, src, float(s["in"]), need))
    keep = {o.name for o, _, _ in segs}
    for f in (tmp / "seg").glob("*.*"):
        if f.with_suffix(".mp4").name not in keep:
            f.unlink(missing_ok=True)
    ts_reset_check(tscheck, jobs)
    print(f"鏡頭 {len(segs)} 個，要重做 {len(cmds)} 個（同時 {jobs} 個）…", flush=True)
    bad = speed.run_all([[str(c) for c in x] for x in cmds], jobs)
    if bad:
        die("有鏡頭做不出來：" + bad[0][1])
    short = [i + 1 for i, (o, n, tl) in enumerate(segs) if frames_in(o) != n + tl]
    if short:
        for i in short:
            segs[i - 1][0].unlink(missing_ok=True)
        die(f"第 {'、'.join(map(str, short))} 個鏡頭沒有做完整，已清掉，再輸出一次就會重做。")
    if shake_log:
        import stab
        stab.report(folder, shake, shake_log, [o for o, _, _ in segs])


    chains, cur = [], [0]
    for i in range(1, len(segs)):
        if trans[i]:
            cur.append(i)
        else:
            chains.append(cur)
            cur = [i]
    chains.append(cur)
    parts = []
    for c in chains:
        if len(c) == 1:
            parts.append(segs[c[0]][0])
            continue
        key = hashlib.md5("|".join(["420", *(segs[i][0].name + str(trans[i]) for i in c)]).encode()).hexdigest()[:12]
        out = tmp / f"chain_{c[0]:04d}_{key}.mp4"
        if not out.is_file() or frames_in(out) != sum(segs[i][1] for i in c):
            fl, last, off = [], "0:v", 0.0
            for j, i in enumerate(c[1:], 1):
                off += segs[c[j - 1]][1] / fps
                t = trans[i]
                fl.append(f"[{last}][{j}:v]xfade=transition={t.get('xfade', 'fade')}:duration={float(t.get('秒數', 0.5)):.3f}:offset={off:.6f}[x{j}]")
                last = f"x{j}"

            fl.append(f"[{last}]format=yuv420p,{BT709}[xo]")
            last = "xo"
            cmd = ["ffmpeg", "-y", "-v", "error"]
            for i in c:
                cmd += ["-i", segs[i][0]]
            run_to(cmd + ["-filter_complex", ";".join(fl), "-map", f"[{last}]", *venc_mid, "-r", str(fps), out], out)
        parts.append(out)
    lst = tmp / "接.txt"
    lst.write_text("".join(concat_line(p) for p in parts), encoding="utf-8")
    base = tmp / "base.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", base])
    if abs(frames_in(base) - edges[-1]) > 1:
        shutil.rmtree(tmp / "seg", ignore_errors=True)
        for f in tmp.glob("chain_*.mp4"):
            f.unlink(missing_ok=True)
        die(f"接起來的畫面只有 {frames_in(base) / fps:.1f} 秒，應該要 {edges[-1] / fps:.1f} 秒：暫存檔壞了，已清掉，再輸出一次。")


    if ch.get("tone_filter"):
        looked, lk = tmp / "base_色調.mp4", tmp / "base_色調.sig"
        same = hashlib.md5((lst.read_text(encoding="utf-8") + json.dumps([ch.get("tone_filter"), ch.get("tone_ref")], ensure_ascii=False)).encode()).hexdigest()
        if looked.is_file() and lk.is_file() and lk.read_text() == same:
            r = subprocess.CompletedProcess([], 0, "", "")
        else:
            lk.unlink(missing_ok=True)
            r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "apply_look.py"), str(base), str(ir / "session.json"), "--out", str(looked)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 and looked.is_file():
            lk.write_text(same)
            base = looked
        elif r.returncode != 2:
            die("套色調失敗：" + (r.stderr or r.stdout)[-400:])


    srt_out = None
    st = ch.get("subtitles") or {}
    punct = bool(st.get("punctuation"))
    out_name = final_name(folder, name) if final else f"{name}_v{next_version(folder, name)}"
    if subs:
        srt_out = folder / f"{out_name}.srt"
        srt_out.write_text("".join(f"{n}\n{ts(a)} --> {ts(b)}\n{clean(t, punct)}\n\n" for n, (a, b, t) in enumerate(subs, 1)), encoding="utf-8")
    px = (st.get("px") or {})
    size = float(px.get("字級") or round(fullW * {"直式 9:16": 0.075, "正方形 1:1": 0.05}.get(ratio, 0.046) * float(st.get("size_pct") or 100) / 100)) * k
    center = float(px.get("字幕中心離上緣") or (fullW and quality.FULL[ratio][1] * float(st.get("pos_from_top", 88)) / 100)) * k
    fname = st.get("font")
    ff = font_file(fname)
    fontdir = tmp / "fonts"
    fontdir.mkdir(exist_ok=True)
    fam, face = "Noto Sans TC", None
    if not ff and subs and st.get("on", True):
        if fname and fname not in ("黑體", "AI 看著辦"):
            die(f"這台電腦找不到字幕字型「{font_label(fname)}」，先停下來，不用別的字型代替。內建字型請重跑 bash ~/diandian-muse/安裝.sh；自己的字型請先裝進電腦，或換一種字型")
        print("⚠ 這台電腦沒有安裝思源黑體，字幕先用系統字型，樣子會跟預覽不同。")
    if ff:
        if not (fontdir / ff.name).exists():
            shutil.copy2(ff, fontdir / ff.name)
        face = font_face(ff, fname)
        fam = face["ps"] or face["family"]
    if subs and st.get("on", True):
        hl = "&H003FD2FF&"
        ev = []
        for a, b, t in subs:
            t = t.replace("{", "｛").replace("}", "｝")
            body = clean(t, punct) if not st.get("highlight_keywords") else re.sub(
                r"〔(.+?)〕", lambda m: "{\\c" + hl + "}" + m.group(1) + "{\\c&H00FFFFFF&}", clean(t.replace("〔", "\x01").replace("〕", "\x02"), punct).replace("\x01", "〔").replace("\x02", "〕"))
            body = body.replace("\r", "").replace("\n", "\\N")
            ev.append(f"Dialogue: 0,{ts(a, True)},{ts(b, True)},S,,0,0,0,,{body}")
        mv = max(0, round(H - center - size / 2))
        style = (
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: S,{fam},{size:.0f},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,{(float(px['描邊']) * k if px.get('描邊') else max(2, size * 0.07)):.1f},1,2,20,20,{mv},1")
        if face:
            font_check(tmp, style, face, font_label(fname), [e.split(",", 9)[-1] for e in ev], W, H)
        (tmp / "字幕.ass").write_text(
            "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
            f"PlayResX: {W}\nPlayResY: {H}\nScaledBorderAndShadow: yes\n\n" + style + "\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(ev) + "\n", encoding="utf-8")


    import mixlevel
    mix = tmp / "mix.wav"
    ain, af, dlg, other = [], [], [], []
    spans = []

    n_in = 0

    def inp(path, extra=()):
        nonlocal n_in
        ain.extend([*extra, "-i", str(path)])
        n_in += 1
        return n_in - 1
    def long_sound(f, at, vol):
        d = probe(f)["dur"]
        if d >= 4 and vol >= 0.12:
            spans.append([at, at + d])
    if voice:
        j = inp(voice)
        af.append(f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,volume={mixlevel.talk_gain(['-i', voice]):.2f}dB[v{j}]")
        spans += mixlevel.voice_spans(voice)
        dlg.append(f"[v{j}]")
    for i, s in enumerate(heard):
        vol = float(s.get("audio", 0) or 0)
        src = P(folder, s["src"])
        if vol <= 0 or src.suffix.lower() in IMG or not probe(src)["audio"]:
            continue
        sp = float(s.get("speed", 1) or 1)
        d = (heard_at[i + 1] - heard_at[i]) / fps
        fixed = declicked(src, float(s["in"]), d * sp + 0.2, s, tmp, i + 1)
        cut_in = [] if fixed else ["-ss", f"{float(s['in']):.3f}", "-t", f"{d * sp + 0.2:.3f}"]
        j = inp(fixed or src, cut_in)
        main, up = bool(s.get("口說") or (vol >= 0.5 and not voice)), 0.0
        if main:
            up = mixlevel.talk_gain([*cut_in, "-i", fixed or src], vol)
            spans.append([heard_at[i] / fps, heard_at[i + 1] / fps])
        tempo = f"atempo={sp},".replace("atempo=1.0,", "") if 0.5 <= sp <= 2 and sp != 1 else ""
        af.append(f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,{tempo}atrim=0:{d:.3f},asetpts=PTS-STARTPTS,"
                  f"volume={vol},volume={up:.2f}dB,adelay={int(heard_at[i] / fps * 1000)}:all=1[s{j}]")
        (dlg if main else other).append(f"[s{j}]")
    for o in plan.get("疊圖", []):
        f = P(folder, o["file"])
        vol = float(o.get("audio", 1))
        if vol <= 0 or f.suffix.lower() in IMG or not f.is_file() or not probe(f)["audio"]:
            continue
        j = inp(f)
        long_sound(f, tval(o.get("at", 0), subs), vol)
        af.append(f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol},adelay={int(tval(o.get('at', 0), subs) * 1000)}:all=1[o{j}]")
        other.append(f"[o{j}]")
    sfx = list(plan.get("音效", []))
    for i, t in enumerate(trans):
        if t and t.get("音效") and "不要" not in str(ch.get("sfx") or ""):
            sfx.append({"file": t["音效"], "at": edges[i] / fps - 0.1, "db": -8})
    for x in sfx:
        f = P(folder, x["file"])
        if not f.is_file():
            die(f"找不到音效：{f}")
        j = inp(f)
        long_sound(f, max(0, tval(x["at"], subs)), 10 ** (float(x.get("db", -6)) / 20))
        af.append(f"[{j}:a]aresample=48000,aformat=channel_layouts=stereo,volume={float(x.get('db', -6))}dB,"
                  f"adelay={max(0, int(tval(x['at'], subs) * 1000))}:all=1[x{j}]")
        other.append(f"[x{j}]")
    mus = plan.get("配樂")
    if isinstance(mus, dict) and mus.get("file"):
        bed = tmp / "配樂底.wav"
        r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "music_bed.py"), str(folder), "--song", str(P(folder, mus["file"])),
                            "--length", f"{L:.2f}", "--out", str(bed), "--loop-from", str(float(mus.get("loop_from", 0)))],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            die("配樂底做不出來：" + (r.stdout + r.stderr)[-400:])
        m_ = re.search(r"-?\d+(?:\.\d+)?", str(mus.get("db")))
        db = float(m_.group()) if m_ else (-16 if spans else -6)
        ready = False
        if spans:
            try:
                mixlevel.level_bed(bed, tmp / "配樂底_調好.wav", spans, L, db)
                bed, ready = tmp / "配樂底_調好.wav", True
            except Exception as e:
                print(f"⚠ 配樂音量自動調整沒做成（{str(e)[:120]}），改用固定音量", flush=True)
                db = min(db, -16)
        j = inp(bed)
        if ready:
            af.append(f"[{j}:a]anull[bed]")
            mixin = ["[bed]"]
        else:
            af.append(f"[{j}:a]volume={db}dB[bed]")
            mixin = ["[bed]"]
    else:
        mixin = []
    allin = dlg + mixin + other
    if allin:
        af.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{L:.3f}[z1]")
        af.append(f"[z1]{''.join(allin)}amix=inputs={len(allin) + 1}:normalize=0:duration=longest,apad,atrim=0:{L:.3f}[mix]")
        run(["ffmpeg", "-y", "-v", "error", *ain, "-filter_complex", ";".join(af), "-map", "[mix]", "-ac", "2", "-c:a", "pcm_f32le", tmp / "mix_未調.wav"])
        try:
            mixlevel.master(tmp / "mix_未調.wav", mix)
        except Exception as e:
            print(f"⚠ 整支音量調整改用舊的做法（{str(e)[:120]}）", flush=True)
            run(["ffmpeg", "-y", "-v", "error", "-i", tmp / "mix_未調.wav", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-ac", "2", mix])
        (tmp / "mix_未調.wav").unlink(missing_ok=True)
    else:
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{L:.3f}", mix])

    name_strip_check(folder, plan, base, subs, W, H)

    cmd, vf, last, n = ["ffmpeg", "-y", "-v", "error", "-i", base], [], "0:v", 1
    for o in plan.get("疊圖", []):
        f = P(folder, o["file"])
        if f.is_dir():
            f = frames_to_mov(f, fps, tmp)
        if not f.is_file():
            die(f"找不到疊圖：{f}")
        at = tval(o.get("at", 0), subs, "疊圖")
        info = probe(f)
        if "到" in o:
            dur = tval(o["到"], subs, "疊圖的「到」") - at
        else:
            dur = float(o.get("dur") or (info["dur"] if f.suffix.lower() not in IMG else 3))
        cmd += (["-loop", "1", "-t", f"{dur:.3f}", "-i", f] if f.suffix.lower() in IMG else [*(["-c:v", info["dec"]] if info.get("dec") else []), "-i", f])
        w = float(o.get("w", 1))
        if w >= 0.999:
            sc = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
            pos = "0:0"
        else:
            sc = f"scale={round(W * w / 2) * 2}:-2"
            pos = f"{W * float(o.get('x', 0.5)):.0f}-w/2:{H * float(o.get('y', 0.5)):.0f}-h/2"
        if o.get("圓"):
            sc += (",crop='min(iw,ih)':'min(iw,ih)',format=yuva420p,geq=lum='p(X,Y)':cb='p(X,Y)':cr='p(X,Y)':"
                   "a='if(lt(hypot(X-W/2,Y-H/2),W/2-1),255,0)'")
            border = max(2, round(W * 0.003))
            sc = f"{sc},pad=iw+{border * 2}:ih+{border * 2}:{border}:{border}:color=white@0,geq=lum='if(lt(hypot(X-W/2,Y-H/2),W/2),if(lt(hypot(X-W/2,Y-H/2),W/2-{border}),p(X,Y),235),0)':cb='if(lt(hypot(X-W/2,Y-H/2),W/2-{border}),p(X,Y),128)':cr='if(lt(hypot(X-W/2,Y-H/2),W/2-{border}),p(X,Y),128)':a='if(lt(hypot(X-W/2,Y-H/2),W/2),255,0)'"
        if f.suffix.lower() not in IMG and not re.search("rgb|gbr|bgr|argb|pal8", info.get("pix", "")):
            info["log"] = log_restore.pick(ch, f)
            sc = to_709(info, size=(W, H)) + sc
        vf.append(f"[{n}:v]{sc},format=yuva420p,setpts=PTS-STARTPTS+{at}/TB[ov{n}]")
        vf.append(f"[{last}][ov{n}]overlay={pos}:enable='between(t,{at:.3f},{at + dur:.3f})':eof_action=pass[b{n}]")
        last, n = f"b{n}", n + 1
    if subs and st.get("on", True):
        vf.append(f"[{last}]subtitles=字幕.ass:fontsdir=fonts[sb]")
        last = "sb"
    vf.append(f"[{last}]format=yuv420p,{BT709}[vo]")
    out = folder / f"{out_name}.mp4"
    cmd += ["-i", mix, "-filter_complex", ";".join(vf), "-map", "[vo]", "-map", f"{n}:a",
            *speed.venc("final" if final else "review"), "-r", str(fps), "-c:a", "aac", "-b:a", "192k",
            "-t", f"{L:.3f}", "-movflags", "+faststart", (tmp / "成片_做到一半.mp4").resolve()]
    print(f"合成成片（{W}x{H}，{L:.1f} 秒）…", flush=True)
    run_watch(cmd, tmp)
    for k_ in range(20):
        try:
            os.replace(tmp / "成片_做到一半.mp4", out)
            break
        except PermissionError:
            if k_ == 19:
                die(f"「{out.name}」被別的程式打開著，換不上去。關掉播放器再輸出一次。")
            time.sleep(0.5)
    if final:
        final_record(folder, [f for f in (out, srt_out) if f])
    (folder / f"{out_name}_字幕樣式.json").write_text(json.dumps(


        {"字級": round(size * (face["ratio"] if face else 1)), "燒字級": round(size), "位置": round(center / H * 100, 1), "字型": font_label(fname), "畫面": f"{W}x{H}",
         "原句": [clean(t, True) for _, _, t in subs or []]}, ensure_ascii=False), encoding="utf-8")
    try:
        import precheck
        import timeline
        tl = timeline.make(folder, plan, shots=heard, subs=subs, edges=heard_at)
        tl["輸出前查過"] = (precheck.last(folder) or {}).get("查過", [])
        timeline.save(folder, out_name, tl)
    except (Exception, Stop) as e:
        print(f"（時間軸沒存成，出片關卡會照舊的方式查：{e}）")
    (ir / "成片.json").write_text(json.dumps({"video": str(out), "srt": str(srt_out) if srt_out else None}, ensure_ascii=False), encoding="utf-8")
    print(f"OK -> {out}")
    return out


def frames_to_mov(d, fps, tmp):
    """特效庫 render.js transparent 輸出的 PNG 畫格資料夾 → 透明疊層 .mov（有快取）。"""
    pngs = sorted(Path(d).glob("*.png"))
    if not pngs:
        die(f"疊圖資料夾裡沒有 PNG 畫格：{d}")
    sig = hashlib.md5(json.dumps([str(d), len(pngs), pngs[-1].stat().st_mtime, fps] + ([30] if fps != 30 else [])).encode()).hexdigest()[:12]
    out = tmp / f"疊層_{Path(d).name}_{sig}.mov"
    if not out.is_file() or not frames_in(out):
        lst = tmp / f"疊層_{sig}.txt"
        lst.write_text("".join(f"{concat_line(p)}duration {1 / 30:.6f}\n" for p in pngs), encoding="utf-8")
        run_to(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-r", str(fps), "-c:v", "png", "-pix_fmt", "rgba", out], out)
    return out


STUB = '''# -*- coding: utf-8 -*-
# 點點剪內建輸出：照 _ir/work/成片清單.json 出片。這支不要改，要改就改清單（說明在 ddrender.py 開頭）。
import sys
sys.path.insert(0, r"{here}")
import ddrender
sys.exit(ddrender.main([r"{folder}"] + sys.argv[1:]))
'''


def init(folder):
    folder = Path(folder).resolve()
    work = folder / "_ir" / "work"
    work.mkdir(parents=True, exist_ok=True)
    (work / "render.py").write_text(STUB.format(here=HERE, folder=folder), encoding="utf-8")
    ex = work / PLAN
    if not ex.exists():
        ex.write_text(json.dumps({"片名": folder.name, "旁白": None, "字幕": None, "配樂": None,
                                  "鏡頭": [], "疊圖": [], "音效": []}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK -> {work / 'render.py'}（不用改）；清單寫在 {ex}，格式看 {HERE / 'ddrender.py'} 開頭。")


def main(argv=None):
    ap = argparse.ArgumentParser(description="點點剪內建輸出")
    ap.add_argument("folder")
    ap.add_argument("--final", action="store_true", help="高畫質（過案後）")
    ap.add_argument("--init", action="store_true", help="建 _ir/work/render.py 和清單範例")
    ap.add_argument("--records", action="store_true", help="只寫剪接清單、特效紀錄、配樂紀錄")
    ap.add_argument("--對時", dest="align", action="store_true", help="只對字幕時間，印出每一句的編號（鏡頭寫「到」: 「句N」用）")
    a = ap.parse_args(argv)
    try:
        if a.init:
            init(a.folder)
        elif a.records:
            sync_records(a.folder)
        elif a.align:
            f = Path(a.folder).resolve()
            plan = load(f / "_ir" / "work" / PLAN) or {}
            subs = load_subs(f, plan, make_voice(f, plan)) or []
            for n, (x, y, t) in enumerate(subs, 1):
                print(f"句{n}\t{x:7.2f}～{y:7.2f}\t{t}")
            print(f"OK -> {f / '_ir' / 'work' / '字幕對時.txt'}（共 {len(subs)} 句）")
        else:
            if not a.final:
                import precheck
                if not precheck.last(a.folder):
                    import plan_check
                    bad = plan_check.check(a.folder)
                    if bad:
                        print(plan_check.report(bad) + "\n（這次照樣輸出。改好成片清單再跑一次，只有改到的鏡頭會重做。）", flush=True)
            render(a.folder, a.final)
    except Stop as e:
        print("ERROR: " + str(e))
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--init":
        sys.exit(main(sys.argv[2:] + ["--init"]))
    sys.exit(main())

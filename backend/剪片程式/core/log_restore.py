# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
import hashlib
import json
import math
import os
import re
import struct
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

USER = Path.home() / "diandian-muse/設定"
LUTS, CACHE = USER / "還原", USER / "Log判斷快取.json"
VER = 1
SIZE = 65
_guard = threading.Lock()

CURVES = {"clog3": "Canon C-Log3", "clog2": "Canon C-Log2", "clog": "Canon C-Log", "applelog": "iPhone Apple Log",
          "slog3": "Sony S-Log3", "vlog": "Panasonic V-Log"}
XY = {"bt709": ((.64, .33), (.30, .60), (.15, .06)), "bt2020": ((.708, .292), (.170, .797), (.131, .046)),
      "cinema": ((.740, .270), (.170, 1.140), (.080, -.100)), "sgamut3cine": ((.766, .275), (.225, .800), (.089, -.087)),
      "vgamut": ((.730, .280), (.165, .840), (.100, -.030))}
ALL = {f"{c}-{g}" for c in ("clog3", "clog2", "clog") for g in ("bt709", "bt2020", "cinema")} | {"applelog-bt2020", "slog3-sgamut3cine", "vlog-vgamut"}
GAMUT_NAME = {"bt2020": "（BT.2020）", "cinema": "（Cinema Gamut）"}


def label(kind):
    c, _, g = str(kind).partition("-")
    return CURVES.get(c, str(kind)) + (GAMUT_NAME.get(g, "") if c != "applelog" else "")


def decode(c, x):
    if c == "clog3":
        if x < 0.097465473:
            v = -(10 ** ((0.12783901 - x) / 0.36726845) - 1) / 14.98325
        elif x <= 0.15277891:
            v = (x - 0.12512219) / 1.9754798
        else:
            v = (10 ** ((x - 0.12240537) / 0.36726845) - 1) / 14.98325
        return v * 0.9
    if c == "clog2":
        d = (x - 0.092864125) / 0.24136077
        return math.copysign(10 ** abs(d) - 1, d) / 87.099375 * 0.9
    if c == "clog":
        d = (x - 0.12512248) / 0.45310179
        return math.copysign(10 ** abs(d) - 1, d) / 10.1596 * 0.9
    if c == "applelog":
        if x >= 47.28711236 * (0.01 + 0.05641088) ** 2:
            return 2 ** ((x - 0.69336945) / 0.08550479) - 0.00964052
        return math.sqrt(max(x, 0) / 47.28711236) - 0.05641088
    if c == "slog3":
        v = x * 1023
        return 10 ** ((v - 420) / 261.5) * 0.19 - 0.01 if v >= 171.2102946929 else (v - 95) * 0.01125 / (171.2102946929 - 95)
    if c == "vlog":
        return (x - 0.125) / 5.6 if x < 0.181 else 10 ** ((x - 0.598206) / 0.241514) - 0.00873
    raise ValueError(c)


def _inv(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    D = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / D, (c * h - b * i) / D, (b * f - c * e) / D], [(f * g - d * i) / D, (a * i - c * g) / D, (c * d - a * f) / D],
            [(d * h - e * g) / D, (b * g - a * h) / D, (a * e - b * d) / D]]


def _xyz(p):
    m = [[x / y for x, y in p], [1.0] * 3, [(1 - x - y) / y for x, y in p]]
    w = (0.3127 / 0.3290, 1.0, (1 - 0.3127 - 0.3290) / 0.3290)
    s = [sum(r[k] * w[k] for k in range(3)) for r in _inv(m)]
    return [[m[r][k] * s[k] for k in range(3)] for r in range(3)]


def to709(g):
    a, b = _inv(_xyz(XY["bt709"])), _xyz(XY[g])
    return [[sum(a[r][k] * b[k][c] for k in range(3)) for c in range(3)] for r in range(3)]


TOE, POW, MID, WHITE = 0.005, 0.78, 0.44, {"clog3": 8.0, "clog2": 8.0, "clog": 8.0}


def show(v, white=12.0):
    if v <= 0:
        return 0.0
    f = lambda x: (x * x / (x + TOE)) ** POW
    a, w = f(v), f(white)
    return min(1.0, a / (a + MID) * (w + MID) / w)


def _soft(rgb):
    m = max(rgb)
    if m <= 0:
        return rgb
    out = []
    for c in rgb:
        d = (m - c) / m
        if d > 0.8:
            t = min(1.0, (d - 0.8) / 0.6)
            d = 0.8 + 0.2 * t * (4 / 3) / (1 + t / 3)
        out.append(m * (1 - d))
    return out


def lut(kind, full):
    c, _, g = kind.partition("-")
    raw = not full and c != "applelog"
    white = WHITE.get(c, 12.0)
    h = hashlib.md5(json.dumps([VER, SIZE, kind, raw, TOE, POW, MID, white]).encode()).hexdigest()[:8]
    p = LUTS / f"{kind}_{'tv' if raw else 'pc'}_{h}.cube"
    if p.is_file():
        return p
    ax = [decode(c, (64 + 876 * i / (SIZE - 1)) / 1023 if raw else i / (SIZE - 1)) for i in range(SIZE)]
    rows = [f'TITLE "{label(kind)} to Rec.709 (diandian)"', f"# Gamut : {g} to BT.709", f"LUT_3D_SIZE {SIZE}"]
    if g == "bt709":
        s = [f"{show(v, white):.6f}" for v in ax]
        rows += [f"{r} {gg} {b}" for b in s for gg in s for r in s]
    else:
        m = to709(g)
        for b in ax:
            for gg in ax:
                q = [m[k][1] * gg + m[k][2] * b for k in range(3)]
                for r in ax:
                    rows.append("%.6f %.6f %.6f" % tuple(show(v, white) for v in _soft([m[k][0] * r + q[k] for k in range(3)])))
    LUTS.mkdir(parents=True, exist_ok=True)
    t = p.with_name(f"{p.stem}.{os.getpid()}_{threading.get_ident()}.tmp")
    t.write_text("\n".join(rows) + "\n", encoding="utf-8")
    try:
        os.replace(t, p)
    except OSError:
        t.unlink(missing_ok=True)
        if not p.is_file():
            raise
    return p


def chain(info, kind, size=None, jpg=False):
    full = info.get("range") == "pc"
    cs = info.get("cs")
    if cs in (None, "", "unknown", "reserved"):
        cs = "bt2020nc" if kind.startswith("applelog") else "bt709"
    m = {"smpte170m": "bt601", "bt470bg": "bt601", "bt2020nc": "bt2020", "bt2020c": "bt2020"}.get(cs, "bt709")
    f = str(lut(kind, full)).replace("\\", "/").replace(":", "\\:").replace("'", "'\\''")
    q = "flags=bicubic+accurate_rnd+full_chroma_int"
    return (f"scale={size + ':' if size else ''}in_color_matrix={m}:in_range={'pc' if full else 'tv'}:out_range=pc:{q},format=gbrp16le,"
            f"lut3d=file='{f}':interp=tetrahedral,"
            + (f"scale=out_color_matrix=bt601:out_range=pc:{q},format=yuvj420p," if jpg else f"scale=out_color_matrix=bt709:out_range=tv:{q},format=yuv420p,"))


def _head(p):
    out, end = b"", p.stat().st_size
    with open(p, "rb") as f:
        a = 0
        while a + 8 <= end and len(out) < 64 << 20:
            f.seek(a)
            h = f.read(16)
            n, t, k = struct.unpack(">I", h[:4])[0], h[4:8], 8
            if n == 1 and len(h) == 16:
                n, k = struct.unpack(">Q", h[8:16])[0], 16
            elif n == 0:
                n = end - a
            if n < k or not re.fullmatch(rb"[ -~]{4}", t):
                if a == 0:
                    f.seek(0)
                    out = f.read(1 << 20)
                    f.seek(max(0, end - (1 << 20)))
                    out += f.read()
                break
            if t in (b"moov", b"meta", b"uuid"):
                f.seek(a)
                out += f.read(min(n, 24 << 20))
            a += n
    return out


def _canon(d):
    i = d.find(b"CNDA")
    e = d.find(b"Exif\0\0II*\0", i, i + 4096) if i >= 0 else -1
    if e < 0:
        return None
    e += 6

    def ifd(o):
        n = struct.unpack_from("<H", d, e + o)[0]
        return {t: (ty, ct, v) for t, ty, ct, v in (struct.unpack_from("<HHII", d, e + o + 2 + 12 * j) for j in range(min(n, 400)))}
    try:
        top = ifd(struct.unpack_from("<I", d, e + 4)[0])
        _, ct, v = top[0x0110]
        model = d[e + v:e + v + ct].split(b"\0")[0].decode("ascii", "ignore").strip()
        mk = ifd(ifd(top[0x8769][2])[0x927C][2])
        _, ct, v = mk[0x4026]
        x = struct.unpack_from(f"<{min(ct, 12)}I", d, e + v)
        return model, x[11], {0: "bt709", 1: "bt2020", 2: "cinema"}.get(x[9])
    except (KeyError, IndexError, struct.error):
        return None


_mem, _told = None, False


def _load():
    try:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _cached(p, what, fn):
    global _mem
    s = Path(p).stat()
    k = f"{VER}|{what}|{p}|{s.st_size}|{int(s.st_mtime)}"
    with _guard:
        if _mem is None:
            _mem = _load()
        if k in _mem:
            return _mem[k]
    v = fn()
    with _guard:
        _mem[k] = v
    return v


def save():
    with _guard:
        if not _mem:
            return
        d = dict(list({**_load(), **_mem}.items())[-4000:])
        try:
            USER.mkdir(parents=True, exist_ok=True)
            t = CACHE.with_name(f"{CACHE.name}.{os.getpid()}.tmp")
            t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            os.replace(t, CACHE)
        except OSError:
            pass


def _gamut(t, default):
    return "bt2020" if t.get("pri") == "bt2020" else default


def _tags(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,pix_fmt,color_transfer,color_primaries,color_space,color_range:format=duration:format_tags", "-of", "json", str(p)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    d = json.loads(r.stdout or "{}")
    s = (d.get("streams") or [{}])[0]
    ft = {k.lower(): v for k, v in ((d.get("format") or {}).get("tags") or {}).items()}
    un = lambda v: None if v in (None, "", "unknown", "reserved", "unspecified") else v
    t = {"pix": str(s.get("pix_fmt") or ""), "codec": s.get("codec_name"), "trc": un(s.get("color_transfer")), "pri": un(s.get("color_primaries")),
         "cs": un(s.get("color_space")), "range": s.get("color_range"), "dur": float((d.get("format") or {}).get("duration") or 0),
         "cam": " ".join(x for x in (ft.get("com.apple.quicktime.make"), ft.get("com.apple.quicktime.model")) if x),
         "log": None, "real": False, "off": False}
    if not s:
        return t
    try:
        h = _head(Path(p))
    except OSError:
        return t
    c = _canon(h)
    if c:
        t["cam"] = c[0]
        if c[1] == 0:
            t["off"] = True
        elif c[1] in (1, 2, 3):
            t["log"] = {1: "clog", 2: "clog2", 3: "clog3"}[c[1]] + "-" + (c[2] or _gamut(t, "bt709"))
            t["real"] = c[1] == 3
    a = re.search(rb"com\.apple\.[\w.\-]*apple-log[\w.\-]*", h)
    if a:
        t["log"], t["real"] = "applelog-bt2020", False
    x = re.search(rb'<Device[^>]*manufacturer="([^"]+)"[^>]*modelName="([^"]+)"', h)
    if x and not t["cam"]:
        t["cam"] = b" ".join(x.groups()).decode("utf-8", "ignore")
    if not t["log"]:
        g = re.search(rb'CaptureGammaEquation"\s+value="([^"]+)"', h)
        if g and g.group(1).lower().startswith(b"s-log3"):
            t["log"] = "slog3-sgamut3cine"
        elif g:
            t["off"] = True
        elif re.search(rb"[>\"]V-Log[<\"]", h):
            t["log"] = "vlog-vgamut"
    return t


def tags(p):
    return _cached(p, "標籤", lambda: _tags(p))


def _look(p, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t['dur'] * 0.4:.2f}", "-i", str(p), "-frames:v", "1", "-an", "-vf",
                        "scale=160:90:flags=area,format=rgb48le", "-f", "rawvideo", "-"], capture_output=True, timeout=60)
    n = len(r.stdout) // 6
    if not n:
        return None
    v = struct.unpack(f"<{n * 3}H", r.stdout[:n * 6])
    raw = (lambda x: x / 65535) if t["range"] == "pc" else (lambda x: (64 + 876 * x / 65535) / 1023)
    y = sorted(0.2126 * v[i] + 0.7152 * v[i + 1] + 0.0722 * v[i + 2] for i in range(0, n * 3, 3))
    sat = sum(max(v[i:i + 3]) - min(v[i:i + 3]) for i in range(0, n * 3, 3)) / n / 65535
    return [round(raw(y[n // 100]), 4), round(raw(y[-1 - n // 100]), 4), round(sat, 4)]


def look(p):
    return _cached(p, "畫面", lambda: _look(p, tags(p)))


def candidate(t):
    if t["off"] or t["trc"] in ("arib-std-b67", "smpte2084") or "DJI" in t["cam"].upper():
        return False
    return bool(t["log"]) or bool(re.search(r"1[026](le|be)", t["pix"])) and t["trc"] in (None, "bt709") and not t["pix"].startswith(("yuva", "gbrap", "rgba", "bgra"))


def guess(t):
    c = t["cam"].lower()
    if "apple" in c or "iphone" in c or not c and t["pri"] == "bt2020":
        return "applelog-bt2020"
    if "canon" in c:
        return "clog3-" + _gamut(t, "bt709")
    return "vlog-vgamut" if "panasonic" in c else "slog3-sgamut3cine"


def judge(t, looks):
    looks = [x for x in looks if x]
    if not candidate(t) or not looks:
        return "no", None
    if t["log"]:
        if sum(x[0] >= 0.085 for x in looks) * 2 <= len(looks):
            return "no", None
        return ("sure" if t["real"] and t["trc"] is None else "maybe"), t["log"]
    flat = sum(x[0] >= 0.11 and x[1] <= 0.94 and x[2] <= 0.20 for x in looks) * 3 >= len(looks) * 2
    return ("maybe", guess(t)) if flat and min(x[0] for x in looks) >= 0.085 else ("no", None)


def key(t):
    return hashlib.md5("|".join(str(t.get(k)) for k in ("cam", "codec", "pix", "range", "trc", "pri", "cs", "log", "off")).encode()).hexdigest()[:10]


def options(kind, t):
    g = kind.split("-")[1] if kind.startswith("clog") else _gamut(t, "bt709")
    out = [kind] + [x for x in (f"clog3-{g}", "applelog-bt2020", "slog3-sgamut3cine", "vlog-vgamut", f"clog-{g}", f"clog2-{g}") if x != kind]
    return [{"v": x, "名稱": label(x)} for x in out]


def survey(files, state):
    def read(x):
        if state.get("stop"):
            return None
        try:
            return tags(x[1])
        except Exception:
            return None

    def shot(x):
        try:
            return None if state.get("stop") else look(x[1])
        except Exception:
            return None
    try:
        with ThreadPoolExecutor(3) as ex:
            ts = list(ex.map(read, files))
        gs, out = {}, []
        for (name, p), t in zip(files, ts):
            if t and candidate(t):
                gs.setdefault(key(t), []).append((name, p, t))
        for k, xs in gs.items():
            some = [xs[i] for i in sorted({len(xs) // 6, len(xs) // 2, len(xs) * 5 // 6})]
            t = xs[0][2]
            s, kind = judge(t, [shot(x) for x in some])
            if s != "no":
                out.append({"key": k, "state": s, "kind": kind, "名稱": label(kind), "相機": t["cam"], "files": [x[0] for x in xs],
                            "sample": some[len(some) // 2][0], "options": options(kind, t)})
        if state.get("stop"):
            return
        out.sort(key=lambda g: (g["state"] != "sure", -len(g["files"])))
        for g in out:
            lut(g["kind"], next(x[2] for x in gs[g["key"]])["range"] == "pc")
        state.update(state="done", groups=out)
        save()
    except Exception as e:
        state.update(state="done", groups=[], error=str(e)[:200])


def fields(state, sel):
    sel, out = sel if isinstance(sel, dict) else {}, []
    for g in (state or {}).get("groups") or []:
        k = sel.get(g["key"], g["kind"] if g["state"] == "sure" else "")
        k = k if k in [o["v"] for o in g["options"]] else ""
        out.append({"key": g["key"], "相機": g["相機"], "檔案數": len(g["files"]), "確定": g["state"] == "sure", "還原": bool(k),
                    "種類": k or g["kind"], "名稱": label(k or g["kind"])})
    return {"groups": out, "說明": "ddrender.py 出片時逐支還原，不要另外套 LUT；沒列在這裡的素材，出片時自己判斷（確定是 Log 才還原）"}


def pick(ch, p):
    try:
        t = tags(p)
        lr = (ch or {}).get("log_restore")
        if not isinstance(lr, dict):
            if t["real"] and judge(t, [look(p)])[0] == "sure":
                global _told
                if not _told:
                    print(f"提醒：{Path(p).name} 等素材是 {label(t['log'])}，這支片送出時還沒有自動還原，這次照舊不還原。"
                          "要還原：session.json 的 cut_helper 加 \"log_restore\": {}（已經自己套過 LUT 的不要加）", flush=True)
                _told = True
            return None
        for g in lr.get("groups") or []:
            if g.get("key") == key(t):
                return g.get("種類") if g.get("還原") else None
        if not candidate(t):
            return None
        s, k = judge(t, [look(p)])
        return k if s == "sure" else None
    except Exception as e:
        print(f"⚠ {Path(p).name} 看不出是不是 Log（{e}），照原色", flush=True)
        return None


def main(a):
    if a[0] == "--圖":
        t = tags(a[1])
        k = a[3] if len(a) > 3 else t["log"] or guess(t)
        sec = float(a[4]) if len(a) > 4 else t["dur"] * 0.4
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{sec:.2f}", "-i", a[1], "-frames:v", "1", "-filter_complex",
                            f"[0:v]split[a][b];[a]scale=960:-2:out_color_matrix=bt601:out_range=pc,format=yuvj420p[a];[b]{chain(t, k, '960:-2', True)}null[b];[a][b]hstack",
                            "-q:v", "2", a[2]], capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"OK {label(k)} -> {a[2]}" if r.returncode == 0 else r.stderr)
        return r.returncode
    for f in a:
        t = tags(f)
        lk = look(f) if candidate(t) else None
        s, k = judge(t, [lk])
        print(f"{Path(f).name}：{dict(sure='確定是 Log', maybe='可能是 Log（要問用戶）', no='不是 Log')[s]} {label(k) if k else ''} {t['cam']} {lk or ''}")
    save()
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

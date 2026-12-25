
"""點點剪｜用素材原聲的片，字幕跟實際講的對不對。

不拿成片重聽一次當標準，改拿原始素材的逐字稿（_ir 裡的都看，通常有兩三份不同次的聽寫）一句一句對：
  只要其中一次聽寫支持字幕，就算對。
  真的錯的才擋：有講、字幕整句漏掉（兩次聽寫都聽到多一句）；字幕有、每一次聽寫都沒聽到；時間錯開 0.8 秒以上（每一次都這樣）。
  只有一份逐字稿時，可疑的那幾秒另外再聽一次當第二意見；聽不成就只提醒。
輸出前就查得出來（plan_check.py）；出片關卡只確認成片裡的原聲真的在、沒有錯開（audio_match，比聲音起伏，幾秒鐘）。
"""
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import timeline as T

MISS = 4
OK_RATIO = 0.6
GONE = 0.35
SYNC = 0.8
HOP = 0.01
SAME = str.maketrans("祂她它牠妳零〇一二三四五六七八九", "他他他他你00123456789")


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").casefold().translate(SAME)
    return "".join(c for c in s if unicodedata.category(c)[0] in "LN")


def chars(words):
    out = []
    for a, b, w in words:
        t = norm(w)
        out += [(c, a + (b - a) * i / len(t), a + (b - a) * (i + 1) / len(t)) for i, c in enumerate(t)]
    return out


def read_script(p):
    """逐字稿 → [(起, 訖, 字詞)]；transcribe.py 的格式，或 AI 自己存的 [{"s","e","t"}]。"""
    d = T.load_json(p)
    segs = d.get("segments") if isinstance(d, dict) else d
    out = []
    for s in segs if isinstance(segs, list) else []:
        try:
            if s.get("words"):
                out += [(float(w["start"]), float(w["end"]), w.get("word") or "") for w in s["words"]]
            else:
                out.append((float(s.get("start", s.get("s"))), float(s.get("end", s.get("e"))), s.get("text") or s.get("t") or ""))
        except Exception:
            continue
    return out


def hearings(folder, src):
    """這支素材的每一次聽寫：[[(字, 起, 訖)]]。內容一樣的只算一次。"""
    src, ir = Path(src), Path(folder) / "_ir"
    fs = []
    for d in (ir / "work" / "逐字稿", ir, src.parent / "_ir", src.parent):
        if d.is_dir():
            fs += [f for f in d.glob("*.json") if re.search(r"(?:^|_)" + re.escape(src.name) + r"(?:\.[\w-]+)*\.json$", f.name)]
    out, seen = [], set()
    for f in dict.fromkeys(fs):
        c = chars(read_script(f))
        k = "".join(x[0] for x in c)
        if c and k not in seen:
            seen.add(k)
            out.append(c)
    return out


def on_film(heard, s):
    """素材時間的字 → 這個鏡頭在成片上的時間。"""
    f = lambda t: s["t0"] + (t - s["in"]) / (s["速度"] or 1)
    return [(c, f(a), f(b)) for c, a, b in heard if s["in"] - 0.05 <= (a + b) / 2 <= s["out"] + 0.05]


def ratio(need, hay):
    if not need:
        return 1.0
    return sum(b.size for b in SequenceMatcher(None, need, hay, autojunk=False).get_matching_blocks()) / len(need)


def near(heard, a, b, pad):
    return [x for x in heard if x[1] < b + pad and x[2] > a - pad]


def listen_again(src, a, b):
    """第二意見：只聽可疑的那幾秒。用這台電腦已經有的模型，不下載；聽不成回 None。"""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
        import speed
        a0 = max(0, a - 1.0)
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a0:.2f}", "-t", f"{b - a0 + 1.0:.2f}", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                            "-f", "s16le", "-"], capture_output=True)
        pcm = np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], np.int16).astype(np.float32) / 32768
        m = getattr(listen_again, "_m", None)
        for name in ("medium", "small", "base"):
            if m:
                break
            try:
                m = WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True, cpu_threads=speed.cores())
            except Exception:
                continue
        if not m:
            return None
        listen_again._m = m
        segs, _ = m.transcribe(pcm, language="zh", word_timestamps=True, vad_filter=False, condition_on_previous_text=False,
                               initial_prompt="以下是台灣的繁體中文。")
        return chars([(a0 + x.start, a0 + x.end, x.word) for s in segs for x in (s.words or [])])
    except Exception:
        return None


def size(s):
    """幾個字：英文三個字母算一個（Communion 不能當成九個字）。"""
    n = sum(c.isascii() and c.isalpha() for c in s)
    return len(s) - n + n / 3


def missed(subs, heard):
    """字幕沒有、聽到多出來的字：[(起, 訖, 字)]"""
    S, H = "".join(c for c, _, _ in subs), "".join(c for c, _, _ in heard)
    return [(heard[j1][1], heard[j2 - 1][2], H[j1:j2])
            for tag, i1, i2, j1, j2 in SequenceMatcher(None, S, H, autojunk=False).get_opcodes()
            if tag in ("insert", "replace") and size(H[j1:j2]) - size(S[i1:i2]) >= MISS]


def look(mine, films):
    """每一次聽寫跟字幕比：(每次多聽到的句子, {第幾句: (哪裡不對, 差幾秒)})"""
    sub_ch = chars([(a, b, t) for a, b, t in mine])
    bad = {}
    for k, (a, b, t) in enumerate(mine):
        need = norm(t)
        if len(need) < 3:
            continue
        rs = [ratio(need, "".join(c for c, _, _ in near(f, a, b, 1.0))) for f in films]
        if max(rs) >= OK_RATIO:
            continue
        off = []
        for f in films:
            x = near(f, a, b, 4.0)
            m = max(SequenceMatcher(None, need, "".join(c for c, _, _ in x), autojunk=False).get_matching_blocks(), key=lambda z: z.size)
            if m.size >= max(3, len(need) * 0.5):
                off.append(x[m.b][1] - (a + (b - a) * m.a / len(need)))
        if off and len(off) == len(films) and min(abs(o) for o in off) > SYNC:
            bad[k] = ("錯開", min(off, key=abs))
        elif max(rs) < GONE:
            bad[k] = ("沒聽到", 0)
    return [missed(sub_ch, f) if mine else [] for f in films], bad


def fmt(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def check(tl, folder, again=True):
    """回傳 (一定錯的, 沒把握請人聽的, 對過幾句)。沒有逐字稿可以對，回 None。"""
    sure, ask, n = [], [], 0
    for s in tl["鏡頭"]:
        if not (s["口說"] and s["聲音"] > 0):
            continue
        films = [on_film(h, s) for h in hearings(folder, s["src"])]
        mine = [c for c in tl["字幕"] if s["t0"] - 0.4 <= (c[0] + c[1]) / 2 < s["t1"] + 0.1]
        if not films or not mine:
            continue
        miss, bad = look(mine, films)
        if again and len(films) == 1 and (miss[0] or bad):
            ts = [(m[0], m[1]) for m in miss[0]] + [(mine[k][0], mine[k][1]) for k in bad]
            lo, hi = min(t[0] for t in ts) - 2, max(t[1] for t in ts) + 2
            at = lambda t: min(max(s["in"] + (t - s["t0"]) * (s["速度"] or 1), s["in"]), s["out"])
            extra = listen_again(s["src"], at(lo), at(hi))
            if extra:
                extra = [x for x in on_film(extra, s) if x[2] >= lo and x[1] <= hi]
                films.append(sorted([x for x in films[0] if x[2] < lo or x[1] > hi] + extra, key=lambda x: x[1]))
                miss, bad = look(mine, films)
        n += len(mine)
        two = len(films) >= 2
        for k, (why, off) in bad.items():
            a, _, t = mine[k]
            (sure if two else ask).append(f"{fmt(a)}「{t}」" + ("素材裡沒有人講這句" if why == "沒聽到" else f"字幕跟聲音錯開 {abs(off):.1f} 秒（聲音比較{'晚' if off > 0 else '早'}）"))
        done = []
        for i, ms in enumerate(miss):
            for a, b, txt in ms:
                if any(min(b, y) > max(a, x) for x, y in done):
                    continue
                agree = any(min(b, y) - max(a, x) > 0.3 * min(b - a, y - x) and ratio(txt, z) >= 0.5
                            for j, o in enumerate(miss) if j != i for x, y, z in o)
                if agree or not two:
                    done.append((a, b))
                    (sure if agree else ask).append(f"{fmt(a)}～{fmt(b)} 有講「{txt[:24]}」（聽寫的字不一定準），字幕漏了")
    return (sure, ask, n) if n else None


def supported(tl, folder, t, text):
    """成片重聽說這句不對時，拿素材逐字稿再對一次：有一次聽寫支持就算對。那一秒不是原聲、沒有逐字稿回 None。"""
    s = T.talking(tl, t)
    hs = hearings(folder, s["src"]) if s else []
    if not hs:
        return None
    return any(ratio(norm(text), "".join(c for c, _, _ in near(on_film(h, s), t, t, 4.0))) >= OK_RATIO for h in hs)


def _env(src, a, d):
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, a):.3f}", "-t", f"{d:.3f}", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000",
                        "-af", "highpass=f=200", "-f", "s16le", "-"], capture_output=True)
    x = np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], np.int16).astype(float) / 32768
    w = int(8000 * HOP)
    if x.size < w * 100:
        return None
    return 10 * np.log10((x[:x.size // w * w].reshape(-1, w) ** 2).mean(1) + 1e-7)


def audio_match(video, tl, limit=12):
    """成片裡的原聲有沒有錯開：跟素材同一段的音量起伏比，前後挪 1 秒內找最像的位置。
    回傳 [(鏡頭起, 差幾秒, 像不像 0～1)]；正＝成片的聲音晚了。變速的鏡頭不比。"""
    out = []
    todo = sorted((s for s in tl["鏡頭"] if s["口說"] and s["聲音"] > 0 and abs(s["速度"] - 1) < 0.01 and s["t1"] - s["t0"] >= 2.0),
                  key=lambda s: s["t0"] - s["t1"])[:limit]
    m = int(1.0 / HOP)
    z = lambda v: (v - v.mean()) / (v.std() + 1e-6)
    for s in sorted(todo, key=lambda s: s["t0"]):
        d = min(s["t1"] - s["t0"], 15.0)
        a, b = _env(s["src"], s["in"], d), _env(video, s["t0"], d)
        if a is None or b is None:
            continue
        n = min(len(a), len(b))
        best = max((float((z(a[max(0, -k):n - max(0, k)]) * z(b[max(0, k):n - max(0, -k)])).mean()), k)
                   for k in range(-m, m + 1) if n - abs(k) > n * 0.4)
        out.append((s["t0"], round(best[1] * HOP, 2), round(best[0], 2)))
    return out

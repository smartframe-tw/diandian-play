#!/usr/bin/env python3
"""Beat Cut Editor — 長片/訪談 → 精華短片（自動切段＋字幕時間軸換算）.

給一支長片的逐字稿 + 你挑好的精華段落,自動產生每支短片的 EDL:
段落內的長停頓自動剪掉、字幕從逐字稿抓出來並**換算成該短片的新時間軸**
(這步最容易手算錯,交給工具做)。之後每個 EDL 丟給 render.py 就出片。

**挑哪幾段是 Claude 的工作**(讀逐字稿判斷哪裡能獨立成篇、哪裡是金句),
這支工具只負責把決定變成正確的 EDL。

highlights.json 格式:
{
  "video": "訪談.mp4",
  "outdir": "精華",
  "trim_pause": 0.8,        // 段落內超過這秒數的停頓就剪掉(0=不剪)
  "pad": 0.25,              // 每段前後各留的呼吸(秒)
  "highlights": [
    {"title": "為什麼創業", "start": 132.5, "end": 178.0},
    {"title": "最大的失敗",  "start": 402.0, "end": 455.5}
  ]
}

用法:
  ~/diandian-muse/py highlight_cut.py highlights.json <transcript.json>
  # 產出 精華/01_為什麼創業.json ... 再逐支 render
  # 加 --list 只印逐字稿(給 Claude 讀著挑段落用)
"""
import argparse
import json
import re
import sys
from pathlib import Path


def load_words(tr):
    """攤平成 [(start, end, word)];沒有字級時間就退回句級。"""
    out = []
    for seg in tr["segments"]:
        ws = seg.get("words") or []
        if ws:
            out += [(w["start"], w["end"], w["word"]) for w in ws]
        else:
            out.append((seg["start"], seg["end"], seg["text"]))
    return out


_BREAK_WORDS = ("然後", "所以", "但是", "可是", "因為", "而且", "如果", "像是",
                "或者", "其實", "不過", "也就是", "接下來", "還有", "甚至",
                "第一", "第二", "第三", "比如", "舉例")


def sentences(words, lo, hi, max_len=14):
    """把 [lo,hi] 內的字組成字幕句。

    一句字幕 = 一個完整語意單位。斷句優先序:
      ① 標點(，。？！、) ② 連接詞之前 ③ 真的太長才在詞邊界斷
    **絕不在詞的中間硬切**(字級由 render 決定,這裡只負責語意分行)。
    """
    lines, cur, cs, ce = [], "", None, None

    def flush():
        nonlocal cur, cs
        clean = cur.strip("，。？！、；,.!?; ")
        if clean:
            lines.append([cs, ce, clean])
        cur, cs = "", None

    for s, e, w in words:
        if e < lo or s > hi:
            continue
        if cs is None:
            cs = max(s, lo)

        if (cur and len(cur.strip("，。？！、；,.!?; ")) >= max_len * 0.55
                and w.strip("，。？！、；,.!?;").startswith(_BREAK_WORDS)):
            flush()
            cs = max(s, lo)
        cur += w
        ce = min(e, hi)
        clean = cur.strip("，。？！、；,.!?; ")

        if re.search(r"[，。？！、；,\.!?;]$", w) or len(clean) >= max_len * 2.5:
            flush()
    if cur.strip("，。？！、；,.!?; "):
        flush()
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", help="highlights.json（--list 時可傳任意字串）")
    ap.add_argument("transcript")
    ap.add_argument("--list", action="store_true",
                    help="只印逐字稿(帶時間碼),給 Claude 讀著挑精華")
    ap.add_argument("--chapters", action="store_true",
                    help="用 highlights 產出 YouTube 章節時間碼(貼進影片說明欄)")
    args = ap.parse_args()

    tr = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    words = load_words(tr)

    if args.list:
        for seg in tr["segments"]:
            m, s = divmod(seg["start"], 60)
            m2, s2 = divmod(seg["end"], 60)
            print(f"[{int(m):02d}:{s:05.2f} → {int(m2):02d}:{s2:05.2f}] {seg['text']}")
        print(f"\n共 {len(tr['segments'])} 段, 全長 {tr.get('duration', 0):.0f} 秒")
        return

    spec_path = Path(args.spec).expanduser().resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    base = spec_path.parent

    if args.chapters:

        hls = sorted(spec["highlights"], key=lambda x: float(x["start"]))
        print("把下面這段貼進 YouTube 影片說明欄的最前面:\n")
        rows = []
        if float(hls[0]["start"]) > 1:
            rows.append(("00:00", "開場"))
        for hl in hls:
            sec = float(hl["start"])
            h, rem = divmod(int(sec), 3600)
            m, s2 = divmod(rem, 60)
            ts = f"{h}:{m:02d}:{s2:02d}" if h else f"{m:02d}:{s2:02d}"
            rows.append((ts, hl.get("title", "章節")))
        for ts, title in rows:
            print(f"{ts} {title}")
        print(f"\n（共 {len(rows)} 章;YouTube 需要至少 3 章、第一章為 00:00 才會生效）")
        return
    video = Path(spec["video"])
    if not video.is_absolute():
        video = (base / video).resolve()
    outdir = (base / spec.get("outdir", "精華")).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    trim = float(spec.get("trim_pause", 0.8))
    pad = float(spec.get("pad", 0.25))

    made = []
    for i, hl in enumerate(spec["highlights"], 1):
        lo, hi = float(hl["start"]), float(hl["end"])
        title = hl.get("title", f"精華{i}")
        inner = [w for w in words if w[1] > lo and w[0] < hi]
        if not inner:
            print(f"⚠️ {title}: 這個區間沒有講話內容,跳過")
            continue


        cuts, seg_start = [], max(0, inner[0][0] - pad)
        prev_end = inner[0][1]
        for s, e, _ in inner[1:]:
            if trim > 0 and (s - prev_end) > trim:
                cuts.append((seg_start, prev_end + pad))
                seg_start = s - pad
            prev_end = e
        cuts.append((seg_start, prev_end + pad))


        edl_cuts, offsets, t = [], [], 0.0
        for a, b in cuts:
            edl_cuts.append({"clip": str(video), "in": round(a, 3),
                             "out": round(b, 3), "keep_audio": True})
            offsets.append((a, b, t))
            t += b - a

        texts = []
        for a, b, off in offsets:
            for cs, ce, txt in sentences(words, a, b):
                texts.append({"text": txt,
                              "start": round(cs - a + off, 2),
                              "end": round(min(ce, b) - a + off, 2)})

        safe = re.sub(r'[/\\:*?"<>|]', "_", title)
        edl = {"output": str(outdir / f"{i:02d}_{safe}.mp4"),
               "orientation": spec.get("orientation", "portrait"),
               "fps": spec.get("fps", 30),
               "cuts": edl_cuts, "texts": texts}
        if spec.get("music"):
            edl["music"] = spec["music"]
        p = outdir / f"{i:02d}_{safe}.json"
        p.write_text(json.dumps(edl, ensure_ascii=False, indent=1), encoding="utf-8")
        made.append((p, t, len(texts), len(edl_cuts)))
        print(f"✅ {i:02d} {title}: {t:.1f}s, {len(edl_cuts)} 刀, {len(texts)} 句字幕 → {p.name}")

    if made:
        print(f"\n共 {len(made)} 支精華短片的 EDL 已產生。逐支輸出:")
        for p, *_ in made:
            print(f"   ~/diandian-muse/py render.py \"{p}\"")


if __name__ == "__main__":
    main()

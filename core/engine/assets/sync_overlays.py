#!/usr/bin/env python3
"""Beat Cut Editor — 內容同步貼圖.

讀逐字稿(transcribe.py 的 .transcript.json)+ 關鍵字→貼圖對照表,
找出每個關鍵字被講到的精確秒數,自動把對應貼圖的出現時間對上那一刻。
產出可直接給 overlay_icons.py 用的 overlay.json。

rules.json 格式:
{
  "video": "口播.mp4",
  "hold": 3.0,                     // 每個貼圖預設停留秒數
  "rules": [
    {"keyword": "Claude", "text": "Claude", "x":0.72,"y":0.30,"size":0.32},
    {"keyword": "CapCut", "icon": "capcut.png", "x":0.78,"y":0.35,"size":0.14},
    {"keyword": "粉絲",   "stat": {"number":"99,942","label":"粉絲"}, "x":0.75,"y":0.6,"size":0.26},
    {"keyword": "Irene",  "emoji": "✨", "x":0.15,"y":0.25,"size":0.12, "once": true}
  ]
}
- keyword: 在逐字稿裡要比對的字(不分大小寫);講到就觸發
- once: true = 只在第一次講到時出現;預設每次講到都出現
- 其餘欄位(text/icon/stat/emoji/x/y/size/float)原樣帶進 overlay

用法: ~/diandian-muse/py sync_overlays.py rules.json <transcript.json> [--out overlay.json]
"""
import argparse
import json
from pathlib import Path


def word_times(transcript):
    out = []
    for seg in transcript["segments"]:
        for w in seg.get("words", []):
            out.append((w["start"], w["end"], w["word"]))
        if not seg.get("words"):
            out.append((seg["start"], seg["end"], seg["text"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules")
    ap.add_argument("transcript")
    ap.add_argument("--out")
    args = ap.parse_args()

    spec = json.loads(Path(args.rules).read_text(encoding="utf-8"))
    tr = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    words = word_times(tr)
    hold = float(spec.get("hold", 3.0))

    icons, log = [], []
    for rule in spec["rules"]:
        kw = rule["keyword"].lower()
        hits = [(s, e) for s, e, w in words if kw in w.lower()]
        if not hits:
            log.append(f"⚠️ 找不到關鍵字「{rule['keyword']}」——逐字稿裡沒講到,跳過")
            continue
        if rule.get("once"):
            hits = hits[:1]
        overlay_fields = {k: v for k, v in rule.items()
                          if k not in ("keyword", "once")}
        for s, e in hits:
            ic = dict(overlay_fields)
            ic["start"] = round(s, 2)
            ic["end"] = round(s + hold, 2)
            ic.setdefault("float", "gentle")
            icons.append(ic)
        label = rule.get("text") or rule.get("emoji") or (
            rule.get("stat", {}).get("number")) or rule.get("icon", "?")
        log.append(f"✓ 「{rule['keyword']}」講到 {len(hits)} 次 → {label} "
                   f"(首次 {hits[0][0]:.1f}s)")

    out = {"video": spec.get("video", ""),
           "output": spec.get("output", ""),
           "icons": sorted(icons, key=lambda x: x["start"])}
    dst = Path(args.out) if args.out else Path(args.rules).with_name("overlay_synced.json")
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(log))
    print(f"\n{len(icons)} 個貼圖已對上講話時間 → {dst}")
    print("下一步:~/diandian-muse/py overlay_icons.py " + str(dst))


if __name__ == "__main__":
    main()

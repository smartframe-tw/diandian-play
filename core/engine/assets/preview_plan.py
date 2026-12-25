#!/usr/bin/env python3
"""Beat Cut Editor — 剪輯計畫預覽（燒進去之前先給用戶看）.

字幕和音效一旦壓進影片就改不了,所以**正式 render 之前先把計畫攤開**:
哪一秒出什麼字、哪一秒放什麼音效、貼圖放哪——用戶看過點頭才動手。

同時做「起飛前檢查」,抓出常見問題:
  · 音效放太多 / 太密集 / 壓在講話的字上
  · 字幕太長、重疊、空白太久
  · 貼圖位置可能蓋到人臉(提醒去跑 smart_place)

用法: ~/diandian-muse/py preview_plan.py <edl.json> [--json]
"""
import argparse
import json
from pathlib import Path


def ts(sec):
    m, s = divmod(float(sec), 60)
    return f"{int(m):02d}:{s:05.2f}"


def units(text):
    return sum(1.0 if ord(c) > 0x2E7F else 0.55 for c in text)


def _default_music_volume(edl):
    """跟 render.py 實際用的預設值一致(以前這裡固定印 0.35,跟實際不符)。"""
    cuts = edl.get("cuts", [])
    voice = any(c.get("keep_audio") for c in cuts)
    vlog = edl.get("style") == "vlog"
    ambient = float(edl.get("ambient", 0.25 if vlog else 0.0)) > 0 or any(c.get("ambient") for c in cuts)
    if (voice or ambient) and (vlog or not voice):
        return 0.9
    if voice:
        return 0.12
    return 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edl")
    ap.add_argument("--json", action="store_true", help="輸出 JSON(給程式用)")
    args = ap.parse_args()

    p = Path(args.edl).expanduser().resolve()
    edl = json.loads(p.read_text(encoding="utf-8"))
    cuts = edl.get("cuts", [])
    texts = sorted(edl.get("texts") or [], key=lambda x: x["start"])
    sfx = sorted(edl.get("sfx") or [], key=lambda x: float(x.get("at", 0)))
    icons = edl.get("icons") or []

    total = sum((float(c["out"]) - float(c["in"])) / float(c.get("speed", 1.0))
                for c in cuts)
    portrait = edl.get("orientation", "portrait") == "portrait"
    has_voice = any(c.get("keep_audio") for c in cuts)


    events = []
    for t in texts:
        events.append((float(t["start"]), "字幕", t["text"],
                       f"到 {ts(t['end'])}"))
    for s in sfx:
        name = Path(s["file"]).stem
        cat = Path(s["file"]).parent.name
        events.append((float(s.get("at", 0)), "音效", f"{cat}/{name}",
                       f"音量 {s.get('volume', 0.55)}"))
    for i in icons:
        label = (i.get("text") or i.get("emoji")
                 or (i.get("stat") or {}).get("number") or "貼圖")
        events.append((float(i.get("start", 0)), "貼圖", label,
                       f"到 {ts(i.get('end', 0))}"))
    events.sort(key=lambda x: x[0])


    warns = []
    if sfx:
        per_min = len(sfx) / max(total / 60, 0.1)
        if total <= 90 and len(sfx) > 5:
            warns.append(f"音效 {len(sfx)} 個對 {total:.0f} 秒的片子偏多"
                         f"(建議 3–5 個),會顯得吵")
        elif len(sfx) >= 2 and total >= 15 and per_min > 8:
            warns.append(f"音效密度 {per_min:.0f} 個/分鐘偏高,建議拉開")
        for a, b in zip(sfx, sfx[1:]):
            gap = float(b.get("at", 0)) - float(a.get("at", 0))
            if gap < 3:
                warns.append(f"{ts(a.get('at',0))} 和 {ts(b.get('at',0))} 的音效"
                             f"只隔 {gap:.1f} 秒,會打架")

        for s in sfx:
            at = float(s.get("at", 0))
            for t in texts:
                if float(t["start"]) + 0.25 < at < float(t["end"]) - 0.25:
                    warns.append(f"{ts(at)} 的音效落在講話中間"
                                 f"(字幕「{t['text'][:10]}…」),建議挪到句尾或空隙")
                    break

    max_units = (1080 * 0.88) / (1920 * 0.045) if portrait else \
                (1920 * 0.88) / (1080 * 0.056)
    long_lines = [t for t in texts if units(t["text"]) > max_units]
    if long_lines:
        warns.append(f"{len(long_lines)} 句字幕超過一行寬度,"
                     f"render 會自動拆成連續兩句(不會縮字)")
    for a, b in zip(texts, texts[1:]):
        if float(b["start"]) < float(a["end"]) - 0.05:
            warns.append(f"字幕重疊:{ts(a['start'])}「{a['text'][:8]}…」"
                         f"與 {ts(b['start'])}「{b['text'][:8]}…」")
            break
    if icons and not edl.get("_placed_by_smart_place"):
        warns.append("貼圖位置建議先跑 smart_place.py 自動算,避免蓋到人臉")

    if args.json:
        print(json.dumps({"total": total, "events": events, "warnings": warns},
                         ensure_ascii=False, indent=1))
        return


    mode = "口說剪輯" if has_voice else "卡點剪輯"
    print(f"【剪輯計畫】{mode} · {total:.1f} 秒 · "
          f"{'直式 9:16' if portrait else '橫式 16:9'}")
    print(f"素材 {len(cuts)} 刀｜字幕 {len(texts)} 句｜音效 {len(sfx)} 個｜貼圖 {len(icons)} 個")
    if edl.get("music"):
        mf = Path(edl["music"]["file"]).stem
        print(f"配樂：{mf}（音量 {edl['music'].get('volume', _default_music_volume(edl))}"
              f"{'，講話時自動壓低' if has_voice else ''}）")
    print("\n" + "─" * 60)
    for at, kind, what, extra in events:
        icon = {"字幕": "💬", "音效": "🔔", "貼圖": "🎴"}.get(kind, "·")
        print(f"{ts(at)}  {icon} {kind}  {what}   ({extra})")
    print("─" * 60)

    if warns:
        print("\n⚠️ 送出前建議調整：")
        for w in warns:
            print(f"   · {w}")
    else:
        print("\n✅ 檢查沒發現問題")
    print("\n👉 這個計畫 OK 的話就正式壓上去；想改哪一句、哪個音效直接說。")


if __name__ == "__main__":
    main()

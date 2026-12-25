#!/usr/bin/env python3
"""Beat Cut Editor — 接手檢查:這個素材資料夾上次做到哪?

用戶說「接著剪」「繼續昨天那支」,或丟來一個已經有 _ir/、edl_v*.json 的資料夾時先跑這支。
**只讀不寫**。把資料夾裡留下的中間成果盤點一次,最後一行給建議從哪一步接著做。

用法:
    ~/diandian-muse/py resume_check.py <素材資料夾>
    ~/diandian-muse/py resume_check.py <素材資料夾> --json     # 給程式讀的版本

會看的東西:
- _ir/ir.json            分鏡總數、已標記/待標(待標的前幾張)
- _ir/*.transcript.json  哪幾支已經有逐字稿
- edl_v*.json            最新第幾版、成品 MP4 出了沒
- cards_v*.json、highlights.json(長片拆精華的段落清單與各支成品)
- _ir/session.json       上次記下的決定:軌道、長度、感覺、歌、用戶選了哪些
- 資料夾裡有沒有 ir.json 還沒收進去的新素材(用戶後來又丟新檔)
- 3.4 三個品質關卡留下的東西:_ir/dense/(縮圖帶)、_預覽/(分鏡預覽)、_審片/(剪完自審)
"""
import argparse
import json
import re
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}

GENERATED_PREFIXES = (".", "_title", "_overlay")
TRACK_NAMES = {"A": "卡點剪輯", "B": "口說剪輯", "C": "長片拆精華", "D": "整頁動態片"}
STAGE_TEXT = {
    "fresh": "全新開始",
    "build": "建分鏡",
    "tag": "標記分鏡",
    "pick": "選片",
    "plan": "出剪輯計畫",
    "preview": "出分鏡預覽給用戶看",
    "confirm": "請用戶看分鏡預覽(上次出過,還沒點頭)",
    "render": "渲染",
    "review": "剪完自審(cut_review)",
    "done": "已完成",
}


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def is_tagged(scene: dict) -> bool:
    return bool(scene.get("tags")) and bool(scene.get("shot_size"))


def edl_files(folder: Path):
    out = []
    for p in folder.glob("edl_v*.json"):
        m = re.fullmatch(r"edl_v(\d+)\.json", p.name)
        if m:
            out.append((int(m.group(1)), p))
    return sorted(out)


def rendered(edl_path: Path):
    """這份 EDL 的成品在不在、是不是比 EDL 新。回傳 (成品路徑或 None, 是否最新)。"""
    edl = read_json(edl_path) or {}
    out = edl_path.parent / edl.get("output", "output.mp4")
    if not out.exists():
        return None, False
    return out, out.stat().st_mtime >= edl_path.stat().st_mtime


def newest_mtime(folder: Path, names) -> float:
    """資料夾裡這幾個檔最新的修改時間;一個都沒有回 0。"""
    times = [(folder / n).stat().st_mtime for n in names if (folder / n).is_file()]
    return max(times) if times else 0.0


def gate_files(folder: Path, edl_path, out_path) -> dict:
    """3.4 三個品質關卡留下的東西。只看檔案在不在、新不新,不判斷內容。"""
    dense_dir = folder / "_ir" / "dense"
    dense = len([p for p in dense_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")]) \
        if dense_dir.is_dir() else 0
    pv = newest_mtime(folder / "_預覽", ("分鏡預覽.html", "分鏡總覽.jpg"))
    rv = newest_mtime(folder / "_審片", ("審片_接點.jpg", "審片_全片.jpg"))
    return {
        "dense_strips": dense,
        "preview": bool(pv),

        "preview_current": bool(pv) and (edl_path is None or pv >= edl_path.stat().st_mtime - 2.0),
        "review": bool(rv),
        "review_current": bool(rv) and (out_path is None or rv >= out_path.stat().st_mtime - 2.0),
    }


def output_stems(folder: Path) -> set:
    """render 產出的檔(成品、_字卡版、_手機版)不是素材,盤點新素材時要排除。"""
    stems = set()
    for _, p in edl_files(folder):
        edl = read_json(p) or {}
        if edl.get("output"):
            stems.add(Path(edl["output"]).stem)
    return stems


def media_files(folder: Path):
    stems = output_stems(folder)
    files = []
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.name.startswith(GENERATED_PREFIXES):
            continue
        if p.suffix.lower() not in VIDEO_EXTS | PHOTO_EXTS:
            continue
        if any(p.stem == s or p.stem.startswith(s + "_") for s in stems):
            continue
        files.append(p)
    return files


def collect(folder: Path) -> dict:
    ir_dir = folder / "_ir"
    info = {"folder": str(folder), "has_anything": False}


    ir_path = ir_dir / "ir.json"
    ir = read_json(ir_path) if ir_path.exists() else None
    info["ir"] = None
    if ir_path.exists() and ir is None:
        info["ir"] = {"broken": True}
    elif ir:
        scenes = [(c, s) for c in sorted(ir.get("clips", []), key=lambda c: c.get("order", 0))
                  for s in c.get("scenes", [])]
        pending = [(c, s) for c, s in scenes if not is_tagged(s)]
        info["ir"] = {
            "clips": len(ir.get("clips", [])),
            "scenes": len(scenes),
            "tagged": len(scenes) - len(pending),
            "pending": len(pending),
            "pending_first": [s.get("frame") for _, s in pending[:5]],
        }


    known = {c.get("file"): c for c in (ir or {}).get("clips", [])}
    new_files, changed = [], []
    for p in media_files(folder):
        old = known.get(p.name)
        if ir is None:
            continue
        if old is None:
            new_files.append(p.name)
        elif "size" in old and "mtime" in old:
            st = p.stat()
            if st.st_size != old["size"] or abs(st.st_mtime - float(old["mtime"])) >= 2.0:
                changed.append(p.name)
    info["new_media"] = new_files
    info["changed_media"] = changed
    info["media_count"] = len(media_files(folder))


    tr = sorted({p.name[: -len(".transcript.json")] for d in (ir_dir, folder) if d.is_dir()
                 for p in d.glob("*.transcript.json")})
    info["transcripts"] = tr


    edls = edl_files(folder)
    info["edl"] = None
    if edls:
        ver, path = edls[-1]
        out, fresh = rendered(path)
        info["edl"] = {"version": ver, "file": path.name,
                       "output": out.name if out else None, "output_current": fresh}
        info["gates"] = gate_files(folder, path, out)
    else:
        info["gates"] = gate_files(folder, None, None)

    cards = sorted(folder.glob("cards_v*.json"))
    info["cards"] = cards[-1].name if cards else None

    hl_path = folder / "highlights.json"
    info["highlights"] = None
    if hl_path.exists():
        hl = read_json(hl_path) or {}
        outdir = folder / hl.get("outdir", "精華")
        clips = sorted(p for p in outdir.glob("[0-9][0-9]_*.json")) if outdir.is_dir() else []
        done = [p for p in clips if rendered(p)[0] is not None]
        info["highlights"] = {"planned": len(hl.get("highlights", [])),
                              "edls": len(clips), "rendered": len(done)}


    info["session"] = read_json(ir_dir / "session.json") if (ir_dir / "session.json").exists() else None

    info["has_anything"] = any([ir_path.exists(), tr, edls, cards, hl_path.exists(), info["session"]])
    return info


def recommend(info: dict):
    """回傳 (步驟代號, 中文建議)。"""
    if not info["has_anything"]:
        return "fresh", STAGE_TEXT["fresh"]
    sess = info.get("session") or {}
    track = str(sess.get("track") or "").upper()[:1]

    hl = info.get("highlights")
    if hl:
        if hl["edls"] and hl["rendered"] >= hl["edls"]:
            return "done", STAGE_TEXT["done"]
        if hl["edls"]:
            return "render", f"{STAGE_TEXT['render']}(還有 {hl['edls'] - hl['rendered']} 支沒出)"
        return "plan", STAGE_TEXT["plan"]

    edl = info.get("edl")
    if edl:
        gates = info.get("gates") or {}
        if edl["output"] and edl["output_current"]:
            if not gates.get("review_current"):
                return "review", STAGE_TEXT["review"]
            return "done", STAGE_TEXT["done"]

        if not sess.get("storyboard"):
            if gates.get("preview_current"):
                return "confirm", STAGE_TEXT["confirm"]
            return "preview", STAGE_TEXT["preview"]
        return "render", STAGE_TEXT["render"]

    if sess.get("picked"):
        return "plan", STAGE_TEXT["plan"]

    ir = info.get("ir")
    if ir is None or ir.get("broken") or info["new_media"] or info["changed_media"]:
        if ir is None and info["transcripts"] and track in ("B", "C"):
            return "pick", STAGE_TEXT["pick"]
        return "build", STAGE_TEXT["build"]
    if ir["pending"] and track not in ("B", "C"):
        return "tag", f"{STAGE_TEXT['tag']}(剩 {ir['pending']} 個)"
    return "pick", STAGE_TEXT["pick"]


def report(info: dict, stage: str, text: str) -> None:
    folder = Path(info["folder"])
    if stage == "fresh":
        print(f"📂 {folder.name}:沒有上次留下的成果")
        print("全新開始")
        return
    print(f"📂 {folder.name}:上次留下的進度")
    sess = info.get("session") or {}
    if sess:
        bits = []
        if sess.get("track"):
            t = str(sess["track"]).upper()[:1]
            bits.append(f"軌道 {t}({TRACK_NAMES.get(t, sess['track'])})")
        if sess.get("mode"):
            bits.append(f"模式:{sess['mode']}")
        for key, label in (("length", "長度"), ("mood", "感覺"), ("style", "風格"),
                           ("cards", "圖卡"), ("music", "配樂"), ("speakers", "講話的人")):
            if sess.get(key):
                bits.append(f"{label}:{sess[key]}")
        shown = {"track", "mode", "length", "mood", "style", "cards", "music", "speakers",
                 "picked", "excluded", "stage", "updated", "storyboard"}
        for key, val in sess.items():
            if key not in shown and val not in (None, "", [], {}):
                bits.append(f"{key}:{val}")
        if bits:
            print("  • 上次的決定:" + "、".join(str(b) for b in bits))
        if sess.get("picked"):
            print(f"  • 用戶選了:{sess['picked']}")
        if sess.get("excluded"):
            print(f"  • 不想出現:{sess['excluded']}")
        if sess.get("stage") or sess.get("updated"):
            print(f"  • 記錄停在:{sess.get('stage', '?')}(更新於 {sess.get('updated', '?')})")
    ir = info.get("ir")
    if ir and ir.get("broken"):
        print("  • ⚠️ _ir/ir.json 讀不懂(可能寫到一半被中斷)——重跑 ir_builder.py 會先備份再重建")
    elif ir:
        print(f"  • 分鏡:{ir['clips']} 支素材、{ir['scenes']} 個分鏡,已標 {ir['tagged']} 個、待標 {ir['pending']} 個")
        if ir["pending_first"]:
            print(f"    待標的前幾張:{', '.join(Path(f).name for f in ir['pending_first'] if f)}")
    else:
        print("  • 分鏡:還沒建")
    if info["new_media"]:
        print(f"  • 🆕 資料夾裡有 {len(info['new_media'])} 個新檔還沒建分鏡:{', '.join(info['new_media'][:8])}")
    if info["changed_media"]:
        print(f"  • 🔁 這些檔換過了(大小或時間不一樣):{', '.join(info['changed_media'][:8])}")
    if info["transcripts"]:
        print(f"  • 逐字稿:{len(info['transcripts'])} 支已經有了({', '.join(info['transcripts'][:6])})")
    edl = info.get("edl")
    if edl:
        state = ("成品已出" if edl["output"] and edl["output_current"]
                 else "成品比計畫舊,要重出" if edl["output"] else "還沒出成品")
        print(f"  • 剪輯計畫:最新是第 {edl['version']} 版({edl['file']}),{state}")
    gates = info.get("gates") or {}
    if gates.get("dense_strips"):
        print(f"  • 縮圖帶:已經有 {gates['dense_strips']} 張(_ir/dense/),不用重產")
    if edl:
        if sess.get("storyboard"):
            print(f"  • 分鏡預覽:用戶{sess['storyboard']}")
        elif gates.get("preview_current"):
            print("  • 分鏡預覽:出過了(_預覽/),用戶還沒點頭——先請他看,不要直接輸出")
        elif gates.get("preview"):
            print("  • 分鏡預覽:有舊的,但剪輯計畫後來改過,要重出")
        else:
            print("  • 分鏡預覽:還沒出")
        if edl["output"]:
            print("  • 剪完自審:" + ("做過了(_審片/)" if gates.get("review_current")
                                  else "審片圖比成品舊,要重審" if gates.get("review") else "還沒做"))
    if info.get("cards"):
        print(f"  • 圖卡計畫:{info['cards']}")
    hl = info.get("highlights")
    if hl:
        print(f"  • 精華段落:挑了 {hl['planned']} 段,已產 {hl['edls']} 支剪輯計畫、出好 {hl['rendered']} 支")
    print(f"建議從「{text}」接著做")


def main():
    ap = argparse.ArgumentParser(description="接手檢查:這個素材資料夾上次做到哪(只讀不寫)")
    ap.add_argument("folder", help="素材資料夾")
    ap.add_argument("--json", action="store_true", help="輸出 JSON")
    args = ap.parse_args()
    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"找不到資料夾: {folder}")
    info = collect(folder)
    stage, text = recommend(info)
    if args.json:
        print(json.dumps({**info, "next": stage, "next_text": text}, ensure_ascii=False, indent=1))
    else:
        report(info, stage, text)


if __name__ == "__main__":
    main()

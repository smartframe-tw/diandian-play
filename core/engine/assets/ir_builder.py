#!/usr/bin/env python3
"""Beat Cut Editor — IR 建層工具.

掃描素材資料夾，對每支影片做:分鏡切段 + 每段抽代表幀 + 基本品質資訊,
產出 _ir/ir.json 骨架與 _ir/frames/*.jpg。
畫面內容標籤 (tags)、景別 (shot_size)、可用性 (usable) 由 Claude 讀幀圖後填入。

用法:
    ~/diandian-muse/py ir_builder.py <素材資料夾> [--out <輸出資料夾>]
    ~/diandian-muse/py ir_builder.py <素材資料夾> --fresh     # 整個重建(舊的先另存備份)

**重跑不會洗掉已標記的成果**:已經有 _ir/ir.json 時,每支素材用「檔名＋大小＋修改時間」
比對——沒變的整支沿用(分鏡、tags、shot_size、usable、notes 都留著,不重跑分鏡偵測),
新檔或換過的檔才重建,已經不在資料夾的檔從 ir.json 拿掉。要整個重來才加 --fresh。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from media_tools import find_ffmpeg_pair

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
HDR_TRANSFERS = {"arib-std-b67": "HLG", "smpte2084": "PQ"}


def find_ffmpeg():
    """優先使用 PATH 或已下載的 static-ffmpeg。"""
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        sys.exit("找不到 ffmpeg/ffprobe；請先安裝 ffmpeg")
    return ff, fp


FFMPEG, FFPROBE = find_ffmpeg()


def probe(path: Path) -> dict:
    out = subprocess.run(
        [FFPROBE, "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True).stdout
    meta = json.loads(out)
    v = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in meta["streams"] if s["codec_type"] == "audio"), None)
    if v is None:
        return {}
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    fps = round(float(num) / float(den), 2) if float(den) else 0

    rotation = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rotation = int(sd["rotation"])
    w, h = v.get("width", 0) or 0, v.get("height", 0) or 0
    if abs(rotation) % 180 == 90:
        w, h = h, w
    tags = {k.lower(): v for k, v in (meta["format"].get("tags") or {}).items()}
    trc = v.get("color_transfer", "")
    return {
        "duration": round(float(meta["format"].get("duration", 0)), 2),
        "width": w, "height": h, "fps": fps,
        "orientation": "portrait" if h > w else "landscape",
        "has_audio": a is not None,

        "hdr": HDR_TRANSFERS.get(trc),


        **parse_created(tags),
        "gps": parse_iso6709(tags.get("com.apple.quicktime.location.iso6709")
                             or tags.get("location") or ""),
    }


def parse_created(tags: dict) -> dict:
    """回傳 created(當地時間字串)、_tz(時區偏移分鐘或 None)、_utc(True=只有世界標準時間,待換算)。"""
    import re
    apple = tags.get("com.apple.quicktime.creationdate") or ""
    if apple:
        m = re.search(r"([+-])(\d{2}):?(\d{2})$", apple.strip())
        tz = (1 if m.group(1) == "+" else -1) * (int(m.group(2)) * 60 + int(m.group(3))) if m else None
        return {"created": apple[:19], "_tz": tz, "_utc": False}
    raw = tags.get("creation_time") or ""
    return {"created": raw[:19], "_tz": None, "_utc": bool(raw)}


def fix_utc_times(clips: list) -> int:
    """把只有世界標準時間的素材換算成當地時間。時區優先用同一批 iPhone 原檔的,沒有才用這台電腦的。"""
    import time
    from collections import Counter
    from datetime import datetime, timedelta
    tzs = Counter(c["_tz"] for c in clips if c.get("_tz") is not None)
    if tzs:
        offset, src = tzs.most_common(1)[0][0], "同批 iPhone 原檔"
    else:
        offset, src = int(time.localtime().tm_gmtoff // 60), "這台電腦的時區"
    n = 0
    for c in clips:
        if c.get("_utc") and c.get("created"):
            try:
                t = datetime.strptime(c["created"], "%Y-%m-%dT%H:%M:%S") + timedelta(minutes=offset)
                c["created"] = t.strftime("%Y-%m-%dT%H:%M:%S")
                c["created_note"] = f"檔案只記世界標準時間,已用{src}換算({offset / 60:+g} 小時)"
                n += 1
            except ValueError:
                pass
        c.pop("_tz", None); c.pop("_utc", None)
    return n


def dhash(jpg: Path):
    """畫面指紋(64 位元)＋平均顏色,用來找「內容幾乎一樣」的素材。"""
    try:
        from PIL import Image
        im = Image.open(jpg)
        g = im.convert("L").resize((9, 8))
        px = list(g.getdata())
        bits = [px[r * 9 + c] > px[r * 9 + c + 1] for r in range(8) for c in range(8)]
        rgb = im.convert("RGB").resize((1, 1)).getpixel((0, 0))
        return bits, rgb
    except Exception:
        return None


def mark_similar(clips: list, frames_dir: Path) -> list:
    """不同檔案但畫面幾乎一樣(同一個景連拍兩支)→ 互相標 similar_to,剪的時候只留一支。
    內容雜湊(dedupe_check)只抓得到完全相同的檔,這裡補「看起來一樣」的。"""
    for c in clips:
        c.pop("similar_to", None)
    prints = {}
    for c in clips:
        fs = []
        for sc in c.get("scenes", []):
            for fr in [sc.get("frame")] + [x.get("frame") for x in sc.get("samples", [])]:
                if fr:
                    h = dhash(frames_dir.parent / fr)
                    if h:
                        fs.append(h)
        prints[c["file"]] = fs
    pairs = []
    names = [c["file"] for c in clips]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            best = 99
            for ba, ca in prints[names[i]]:
                for bb, cb in prints[names[j]]:
                    if sum(abs(x - y) for x, y in zip(ca, cb)) > 90:
                        continue
                    best = min(best, sum(x != y for x, y in zip(ba, bb)))
            if best <= 12:
                pairs.append((names[i], names[j], best))
    by = {c["file"]: c for c in clips}
    for a, b, _ in pairs:
        by[a].setdefault("similar_to", []).append(b)
        by[b].setdefault("similar_to", []).append(a)
    return pairs


def parse_iso6709(s: str):
    """'+24.5912+121.8112+090.342/' → [24.5912, 121.8112];解析不了回 None。"""
    import re
    m = re.match(r"([+-]\d+\.?\d*)([+-]\d+\.?\d*)", s or "")
    return [float(m.group(1)), float(m.group(2))] if m else None


def open_photo(path: Path):
    """讀照片並套用 EXIF 方向(iPhone 直拍照片不套會橫躺)。HEIC 靠 pillow-heif。"""
    from PIL import Image, ImageOps
    if path.suffix.lower() in (".heic", ".heif"):
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            return None
    try:
        return ImageOps.exif_transpose(Image.open(path))
    except Exception:
        return None


def photo_info(path: Path):
    im = open_photo(path)
    if im is None:
        return None
    w, h = im.size
    created = ""
    try:
        exif = im.getexif()
        created = (exif.get_ifd(0x8769).get(36867) or exif.get(306) or "").replace(":", "-", 2).replace(" ", "T")[:19]
    except Exception:
        pass
    return im, {"type": "photo", "width": w, "height": h,
                "orientation": "portrait" if h > w else "landscape",
                "created": created, "gps": None, "hdr": None}


def sharpness(jpg: Path) -> float:
    """清晰度分數(邊緣強度)。手晃、失焦的畫面分數低。"""
    try:
        from PIL import Image, ImageFilter, ImageStat
        im = Image.open(jpg).convert("L").resize((160, 284))
        return round(ImageStat.Stat(im.filter(ImageFilter.FIND_EDGES)).stddev[0], 1)
    except Exception:
        return 0.0


def detect_scenes(path: Path, duration: float) -> list:
    """PySceneDetect 切分鏡;失敗或只有一鏡就整支當一段。"""
    try:
        from scenedetect import detect, ContentDetector
        scenes = detect(str(path), ContentDetector(threshold=27.0))
        if scenes:
            return [(round(s.get_seconds(), 2), round(e.get_seconds(), 2))
                    for s, e in scenes]
    except Exception as e:
        print(f"    (分鏡偵測失敗,整支當一段: {e})", file=sys.stderr)
    return [(0.0, duration)]


def extract_frame(path: Path, t: float, out_jpg: Path) -> bool:
    """抽一張代表幀。靠近結尾抽不到時自動往前挪;都失敗就回 False,不讓整支崩掉。"""
    for cand in (t, t - 0.5, t - 1.0, max(t - 2.0, 0.0)):
        cand = max(cand, 0.0)
        subprocess.run(
            [FFMPEG, "-v", "quiet", "-ss", f"{cand:.2f}", "-i", str(path),
             "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4",
             "-y", str(out_jpg)], check=False)
        if out_jpg.exists() and out_jpg.stat().st_size > 0:
            return True
    return False


def file_sig(path: Path) -> dict:
    """素材的「指紋」:大小＋修改時間。下次重跑用來判斷這支有沒有換過。"""
    st = path.stat()
    return {"size": st.st_size, "mtime": round(st.st_mtime, 3)}


def same_file(old: dict, sig: dict) -> bool:
    """舊版 ir.json 沒有 size/mtime → 視為沒變(向下相容,之後會補上這兩欄)。
    修改時間容許 2 秒誤差:隨身碟/記憶卡(FAT、exFAT)只記到 2 秒。"""
    if "size" not in old or "mtime" not in old:
        return True
    return old["size"] == sig["size"] and abs(float(old["mtime"]) - sig["mtime"]) < 2.0


def is_tagged(scene: dict) -> bool:
    return bool(scene.get("tags")) and bool(scene.get("shot_size"))


def save_json_atomic(path: Path, data) -> None:
    """先寫暫存檔再改名:寫到一半被中斷,原本的檔還是完整的。"""
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_previous(out_json: Path, fresh: bool):
    """讀上一次的 ir.json。--fresh 或讀不懂時先另存備份,回傳 None(＝全部重建)。"""
    if not out_json.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if fresh:
        backup = out_json.with_name(f"ir.backup-{stamp}.json")
        shutil.copy2(out_json, backup)
        print(f"🔄 整個重建(--fresh)。舊的先存一份備份: {backup.name}")
        return None
    try:
        old = json.loads(out_json.read_text(encoding="utf-8"))
        if not isinstance(old.get("clips"), list):
            raise ValueError("沒有 clips")
        return old
    except Exception as exc:
        backup = out_json.with_name(f"ir.backup-{stamp}.json")
        shutil.copy2(out_json, backup)
        print(f"⚠️ 舊的 ir.json 讀不懂({exc}),先存成 {backup.name},這次全部重建")
        return None


def generated_files(src: Path) -> set:
    """Irene 自己做出來放在素材資料夾的檔(成品、_字卡版、_手機版、縮圖、開場卡、貼圖層)不是素材。
    以前重跑會把成品也當素材建分鏡,續剪時一直多出「新素材」要標。"""
    stems = set()
    for edl_path in src.glob("edl_v*.json"):
        try:
            out = json.loads(edl_path.read_text(encoding="utf-8")).get("output")
        except Exception:
            out = None
        if out:
            stems.add(Path(out).stem)
    skip = set()
    for p in src.iterdir():
        if p.name.startswith(("_title", "_overlay")):
            skip.add(p.name)
        elif any(p.stem == s or p.stem.startswith(s + "_") for s in stems):
            skip.add(p.name)
    return skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="素材資料夾")
    ap.add_argument("--out", help="輸出資料夾(預設 <素材資料夾>/_ir)")
    ap.add_argument("--fresh", action="store_true",
                    help="不沿用上次的標記,整個重建(舊的 ir.json 會先另存備份)")
    args = ap.parse_args()

    src = Path(args.folder).expanduser().resolve()
    if not src.is_dir():
        sys.exit(f"找不到資料夾: {src}")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    import footage
    src, only, ir_dir = footage.material(src)
    out_dir = Path(args.out).resolve() if args.out else ir_dir
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "ir.json"
    for stale in out_dir.glob("ir.json.tmp-*"):
        stale.unlink(missing_ok=True)
    prev = load_previous(out_json, args.fresh)
    old_clips = {c.get("file"): c for c in (prev or {}).get("clips", []) if c.get("file")}
    reused_files = []

    skip = generated_files(src)
    if only is not None:
        skip |= {p.name for p in src.iterdir() if p.name not in only}
    mine = footage.outputs(src)
    skip |= {p.name for p in src.iterdir() if p.name.lower() in mine}
    clips = sorted(p for p in src.iterdir()
                   if p.suffix.lower() in VIDEO_EXTS and not p.name.startswith(".") and p.name not in skip)
    photos = sorted(p for p in src.iterdir()
                    if p.suffix.lower() in PHOTO_EXTS and not p.name.startswith(".") and p.name not in skip)
    if not clips and not photos:
        sys.exit(f"資料夾裡沒有影片或照片: {src}")


    ir = {k: v for k, v in (prev or {}).items() if k not in ("clips", "summary", "source_folder")}
    ir.update({"source_folder": str(src), "clips": []})
    unreadable = []

    def reuse(path: Path) -> bool:
        """這支上次建過、而且沒換過 → 整支沿用(含標記),回傳 True。"""
        old = old_clips.get(path.name)
        sig = file_sig(path)
        if old is None or not same_file(old, sig):
            return False
        clip = {**old, **sig}
        if path.suffix.lower() in VIDEO_EXTS:


            try:
                fresh = probe(path)
            except Exception:
                fresh = {}
            if fresh:
                for key in ("created", "_tz", "_utc"):
                    clip[key] = fresh.get(key)
                clip.pop("created_note", None)
        ir["clips"].append(clip)
        reused_files.append(path.name)
        return True

    for ph in photos:
        if reuse(ph):
            print(f"[照片] {ph.name}  (沒變,沿用上次的結果)")
            continue
        got = photo_info(ph)
        if got is None:
            unreadable.append(ph.name)
            continue
        im, info = got
        frame_name = f"{ph.stem}_photo.jpg".replace(" ", "_")
        im.convert("RGB").resize((640, max(1, int(640 * im.size[1] / im.size[0])))).save(frames_dir / frame_name, quality=85)
        ir["clips"].append({"file": ph.name, **info, **file_sig(ph), "duration": None, "scenes": [
            {"start": 0, "end": None, "frame": f"frames/{frame_name}",
             "tags": [], "shot_size": None, "usable": None, "notes": ""}]})
        print(f"[照片] {ph.name}  {info['width']}x{info['height']}")
    for ci, clip in enumerate(clips):
        if reuse(clip):
            print(f"[{ci+1}/{len(clips)}] {clip.name}  (沒變,沿用上次的分鏡與標記)", flush=True)
            continue
        print(f"[{ci+1}/{len(clips)}] {clip.name}", flush=True)
        info = probe(clip)
        if not info:
            print("    (沒有影像軌,跳過)")
            continue
        scenes = detect_scenes(clip, info["duration"])
        scene_entries = []
        for si, (s, e) in enumerate(scenes):
            frame_name = f"{clip.stem}_s{si:02d}.jpg".replace(" ", "_")
            if not extract_frame(clip, (s + e) / 2, frames_dir / frame_name):
                print(f"    (分鏡 {si} 抽幀失敗,跳過: {s:.2f}-{e:.2f}s)", file=sys.stderr)
                continue
            entry = {
                "start": s, "end": e, "frame": f"frames/{frame_name}",

                "tags": [], "shot_size": None, "usable": None, "notes": "",
            }


            if e - s > 5:
                samples, t = [], s + 1.0
                while t < e - 0.5:
                    sj = frames_dir / f"{clip.stem}_s{si:02d}_{t:05.1f}.jpg".replace(" ", "_")
                    if extract_frame(clip, t, sj):
                        samples.append({"t": round(t, 1), "frame": f"frames/{sj.name}", "sharp": sharpness(sj)})
                    t += 2.0
                entry["samples"] = samples
            scene_entries.append(entry)
        ir["clips"].append({"file": clip.name, **info, **file_sig(clip), "scenes": scene_entries})
        print(f"    {info['duration']}s | {info['width']}x{info['height']} "
              f"@{info['fps']}fps | {len(scene_entries)} 個分鏡")

    n_utc = fix_utc_times(ir["clips"])
    similar = mark_similar(ir["clips"], frames_dir)

    ir["clips"].sort(key=lambda c: (c.get("created") or "9999", c["file"]))
    for i, c in enumerate(ir["clips"]):
        c["order"] = i + 1
    dates = [c["created"][:10] for c in ir["clips"] if c.get("created")]
    gps = next((c["gps"] for c in ir["clips"] if c.get("gps")), None)
    ir["summary"] = {
        "videos": len([c for c in ir["clips"] if c.get("type") != "photo"]),
        "photos": len([c for c in ir["clips"] if c.get("type") == "photo"]),
        "hdr_clips": [c["file"] for c in ir["clips"] if c.get("hdr")],
        "date_range": [min(dates), max(dates)] if dates else None,
        "gps": gps,
        "total_video_seconds": round(sum(c.get("duration") or 0 for c in ir["clips"]), 1),
    }

    save_json_atomic(out_json, ir)
    n_scenes = sum(len(c["scenes"]) for c in ir["clips"])
    sm = ir["summary"]
    print(f"\n完成: {sm['videos']} 支影片、{sm['photos']} 張照片 / {n_scenes} 個分鏡"
          f"（影片共 {sm['total_video_seconds']} 秒）")
    if sm["hdr_clips"]:
        print(f"🎨 {len(sm['hdr_clips'])} 支是 iPhone HDR 影片 → render 會自動轉色,不會灰白過曝")
    if sm["date_range"]:
        print(f"📅 拍攝日期: {sm['date_range'][0]}" + (f" ~ {sm['date_range'][1]}" if sm['date_range'][1] != sm['date_range'][0] else ""))
    if sm["gps"]:
        print(f"📍 拍攝位置(GPS): {sm['gps'][0]:.4f}, {sm['gps'][1]:.4f} → 開場卡可用 vlog_title.py 自動帶入")
    if n_utc:
        print(f"🕒 {n_utc} 支素材只記了世界標準時間(多半是 LINE/雲端傳過的檔),已換算成當地時間再排序")
    if similar:
        print("👯 這幾組畫面很像。先看縮圖帶:真的一樣就各留一支;同一個景但內容有變化(下雨前後、日落前後)可以當前後對照:")
        for a, b, d in similar:
            print(f"   · {a} ↔ {b}")
    if unreadable:
        print(f"⚠️ 這些照片打不開(多半是 HEIC 且沒裝 pillow-heif): {', '.join(unreadable)}"
              "\n   → 裝 pillow-heif(pip install pillow-heif),或請用戶從手機分享成 JPG")
    print(f"IR 骨架: {out_json}")
    print(f"代表幀:  {frames_dir}/ (請 Claude 分批讀圖,用 ir_tag.py 一批一批寫入 tags/shot_size/usable)")

    gone = sorted(set(old_clips) - {c["file"] for c in ir["clips"]})
    if gone:
        print(f"🗑 這些檔案已經不在資料夾裡,從 ir.json 拿掉了: {', '.join(gone)}")
    all_scenes = [s for c in ir["clips"] for s in c["scenes"]]
    done = sum(1 for s in all_scenes if is_tagged(s))
    if prev is not None:
        print(f"♻️ 沿用 {done} 個已標記分鏡,還有 {len(all_scenes) - done} 個待標"
              f"(沿用 {len(reused_files)} 支沒變的素材)")
    else:
        print(f"🆕 全新建立:{len(all_scenes)} 個分鏡待標")
    if len(all_scenes) - done > 40:
        print("💡 分鏡比較多:標記會分幾批做。開工先跟用戶講一句「這支比較長,可能要分幾次做,"
              "中途斷掉沒關係,回來說『接著剪』就好」")


    videos = [c for c in ir["clips"] if c.get("type") != "photo"]
    oneshot = [c for c in videos if len(c["scenes"]) == 1 and (c["duration"] or 0) > 60]
    if oneshot and len(videos) == len(oneshot):
        print("\n⚠️  一鏡到底素材(單一分鏡 / 長度 > 60 秒):")
        for c in oneshot:
            print(f"    {c['file']}  {c['duration']}s  只有 1 個分鏡")
        print("    → 沒有畫面可以卡點。建議直接走【B 軌口說剪輯】:")
        print("      跑 transcribe.py 取逐字稿,靠停頓與句子邊界做 jump cut。")
        print("      tags/shot_size 對這種素材幫助有限,可以只標 usable 就好。")


if __name__ == "__main__":
    main()

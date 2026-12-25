#!/usr/bin/env python3
"""Beat Cut Editor — 分批寫入分鏡標記.

以前是「全部幀圖讀完 → 把整份 ir.json 重寫一次」:長片的 ir.json 很大,
而且做到一半斷掉(額度用完、對話被關掉)就整批白做。
現在改成**一批一批存**:每讀完 15 張左右,寫一個小小的 batch.json 交給這支工具,
它把這一批合併進 ir.json 並立刻存檔。斷掉最多丟一批。

用法:
    ~/diandian-muse/py ir_tag.py <素材資料夾> --todo [N]        # 印出下一批待標的幀圖(預設 15 張),
                                                     # 並把這一批拼成一張編號總覽圖 _ir/todo_sheet.jpg
    ~/diandian-muse/py ir_tag.py <素材資料夾> <batch.json>      # 把這一批寫進 ir.json

batch.json 只放這一批:
    [{"frame": "frames/IMG_2606_s00.jpg", "tags": ["溪邊遠景", "兩人走路"],
      "shot_size": "wide", "usable": true, "notes": "光線很好"}]
- 看圖有兩種看法:逐張讀幀圖,或只讀 --todo 拼好的那張總覽圖(省很多力氣,格子左上角的編號
  對應清單裡的編號)。**哪一種看法都一樣:看完這一批就要把 batch.json 送進來存檔**,
  只看不存,斷線後這批等於沒看
- frame 照抄 --todo 印出來的 "frames/xxx.jpg"(只寫檔名或寫完整路徑也收);
  **不要自己推算檔名**——中間有標過的會跳號,推錯就寫到別的分鏡上
- tags 至少一個;shot_size 只能是 wide / medium / close,不合格的那一筆會被退回、其他照寫
- tags 和 shot_size 都填了才算「標好」;一鏡到底的口說素材可以只送 usable
- 也可以多帶其他欄位(例如 element),會一起寫進那個分鏡;start/end/frame/samples 不會被改

寫檔是「先寫暫存檔再改名」:寫到一半被中斷,ir.json 還是上一版完整的檔。
"""
import argparse
import json
import os
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SHOT_SIZES = {"wide", "medium", "close"}
PROTECTED = {"start", "end", "frame", "samples"}


def find_ir(folder: Path) -> Path:
    for cand in (folder / "_ir" / "ir.json", folder / "ir.json"):
        if cand.is_file():
            return cand
    sys.exit(f"找不到 ir.json(先跑 ir_builder.py 建分鏡): {folder}")


def is_tagged(scene: dict) -> bool:
    return bool(scene.get("tags")) and bool(scene.get("shot_size"))


def save_json_atomic(path: Path, data) -> None:
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def scene_index(ir: dict) -> dict:
    """幀圖檔名 → (素材, 分鏡)。"""
    idx = {}
    for clip in ir.get("clips", []):
        for scene in clip.get("scenes", []):
            fr = scene.get("frame")
            if fr:
                idx[Path(fr).name] = (clip, scene)
    return idx


SHEET_NAME = "todo_sheet.jpg"


def make_sheet(ir_path: Path, batch: list):
    """把這一批幀圖拼成一張編號總覽圖。做不出來(沒裝 pillow、圖壞了)就回 None,不影響標記。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None
    cols = 5 if len(batch) > 4 else max(1, len(batch))
    rows = (len(batch) + cols - 1) // cols
    W, H = 384, 216
    try:
        font = ImageFont.load_default(size=30)
    except Exception:
        font = ImageFont.load_default()
    sheet = Image.new("RGB", (W * cols, H * rows), "black")
    draw = ImageDraw.Draw(sheet)
    for i, (_, scene) in enumerate(batch):
        x, y = (i % cols) * W, (i // cols) * H
        try:
            with Image.open(ir_path.parent / scene["frame"]) as im:
                im = im.convert("RGB")
                im.thumbnail((W, H))
                sheet.paste(im, (x + (W - im.width) // 2, y + (H - im.height) // 2))
        except Exception:
            pass
        draw.rectangle([x, y, x + 58, y + 40], fill="black")
        draw.text((x + 8, y + 3), str(i + 1), fill="white", font=font)
    out = ir_path.parent / SHEET_NAME
    tmp = out.with_name(f"{out.name}.tmp-{os.getpid()}.jpg")
    try:
        sheet.save(tmp, "JPEG", quality=85)
        os.replace(tmp, out)
    except Exception:
        tmp.unlink(missing_ok=True)
        return None
    return out


def show_todo(ir_path: Path, ir: dict, n: int) -> None:
    pending = []
    total = 0
    for clip in sorted(ir.get("clips", []), key=lambda c: c.get("order", 0)):
        for scene in clip.get("scenes", []):
            total += 1
            if not is_tagged(scene):
                pending.append((clip, scene))
    done = total - len(pending)
    print(f"分鏡共 {total} 個:已標 {done} 個、待標 {len(pending)} 個")
    if not pending:
        (ir_path.parent / SHEET_NAME).unlink(missing_ok=True)
        print("全部標完了 ✅ 下一步:給用戶看整理結果、讓他選片")
        return
    batch = pending[:n]
    sheet = make_sheet(ir_path, batch)
    print(f"下一批 {len(batch)} 張(幀圖都在 {ir_path.parent.resolve()} 底下;batch.json 的 frame 照抄這裡的寫法):")
    for i, (clip, scene) in enumerate(batch, 1):
        end = scene.get("end")
        span = f"{scene.get('start', 0):.1f}–{end:.1f}s" if isinstance(end, (int, float)) else "照片"
        print(f"  {i:>2}. {scene['frame']}    ← {clip.get('file')} {span}")
    if sheet:
        print(f"🖼 這一批的總覽圖(格子左上角的編號對應上面的編號,讀這一張就能看完整批;"
              f"看不清楚的再單張讀):{sheet.resolve()}")
    print("看完這一批 → 寫成 batch.json → 跑 ir_tag.py <素材資料夾> <batch.json> 存檔,再看下一批。"
          "⚠️ 沒存檔的不算看過:斷線後回來,這一批要重看")
    left = len(pending) - len(batch)
    if left:
        print(f"這批之後還剩 {left} 張")


def load_batch(path_arg: str):
    raw = sys.stdin.read() if path_arg == "-" else Path(path_arg).expanduser().read_text(encoding="utf-8-sig")
    data = json.loads(raw)
    if isinstance(data, dict):
        data = data.get("scenes") or data.get("items") or [data]
    if not isinstance(data, list):
        sys.exit("batch.json 要是一個清單 [ {...}, {...} ]")
    return data


def check_item(item) -> str:
    """合格回傳空字串,不合格回傳原因。"""
    if not isinstance(item, dict):
        return "不是 {…} 格式"
    if not item.get("frame"):
        return "沒寫 frame"
    if not any(k in item for k in ("tags", "shot_size", "usable", "notes")):
        return "沒有任何要寫的欄位(tags / shot_size / usable / notes)"
    if "tags" in item:
        tags = item["tags"]
        if not isinstance(tags, list) or not tags or not all(isinstance(t, str) and t.strip() for t in tags):
            return "tags 要是至少一個文字標籤的清單"
    if "shot_size" in item and item["shot_size"] not in SHOT_SIZES:
        return f"shot_size 是「{item.get('shot_size')}」,只能是 wide / medium / close"
    if "usable" in item and not isinstance(item["usable"], bool):
        return "usable 只能是 true 或 false"
    if "notes" in item and not isinstance(item["notes"], str):
        return "notes 要是文字"
    return ""


def apply_batch(ir_path: Path, ir: dict, items: list) -> int:
    idx = scene_index(ir)
    written, rejected, missing, partial = 0, [], [], []
    for item in items:
        why = check_item(item)
        if why:
            rejected.append((item.get("frame") if isinstance(item, dict) else item, why))
            continue
        key = Path(str(item["frame"]).replace("\\", "/")).name
        hit = idx.get(key)
        if hit is None:
            missing.append(item["frame"])
            continue
        _, scene = hit
        for k, v in item.items():
            if k not in PROTECTED:
                scene[k] = v
        if scene.get("usable") is None and is_tagged(scene):
            scene["usable"] = True
        if not is_tagged(scene):
            partial.append(item["frame"])
        written += 1
    if written:
        save_json_atomic(ir_path, ir)

    all_scenes = [s for c in ir.get("clips", []) for s in c.get("scenes", [])]
    done = sum(1 for s in all_scenes if is_tagged(s))
    print(f"✅ 這批寫入 {written} 個分鏡,已存檔。目前已標 {done}/{len(all_scenes)},還剩 {len(all_scenes) - done} 個")
    if partial:
        print(f"ℹ️ 這 {len(partial)} 筆寫進去了,但 tags 或 shot_size 還沒填,仍算待標"
              f"(一鏡到底的口說素材只標 usable 沒關係):{', '.join(Path(str(p)).name for p in partial[:5])}")
    if missing:
        print(f"⚠️ 這 {len(missing)} 筆在 ir.json 找不到對應的幀圖(檔名打錯?素材換過?),沒有寫入:")
        for m in missing:
            print(f"   - {m}")
    if rejected:
        print(f"⚠️ 這 {len(rejected)} 筆格式不合格,退回沒寫(改好再送一次就好):")
        for fr, why in rejected:
            print(f"   - {fr}:{why}")
    return 1 if (missing or rejected) else 0


def main():
    ap = argparse.ArgumentParser(description="把一批分鏡標記寫進 ir.json(寫完立刻存檔)")
    ap.add_argument("folder", help="素材資料夾(裡面有 _ir/ir.json)")
    ap.add_argument("batch", nargs="?", help="這一批的 batch.json(用 - 代表從標準輸入讀)")
    ap.add_argument("--todo", nargs="?", const=15, type=int, metavar="N",
                    help="印出下一批待標的幀圖路徑,並拼成一張編號總覽圖(預設 15 張)")
    args = ap.parse_args()

    ir_path = find_ir(Path(args.folder).expanduser().resolve())
    for pat in ("ir.json.tmp-*", f"{SHEET_NAME}.tmp-*"):
        for stale in ir_path.parent.glob(pat):
            stale.unlink(missing_ok=True)
    try:
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception as exc:
        sys.exit(f"ir.json 讀不懂({exc})。可以重跑 ir_builder.py(讀不懂的檔會先另存備份)")

    if args.todo is not None:
        show_todo(ir_path, ir, max(1, args.todo))
        return
    if not args.batch:
        ap.error("要給 batch.json,或用 --todo 看下一批要標哪些")
    sys.exit(apply_batch(ir_path, ir, load_batch(args.batch)))


if __name__ == "__main__":
    main()

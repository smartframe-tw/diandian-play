#!/usr/bin/env python3
"""Beat Cut Editor — 重複檔偵測（整理素材第一步）.

找出資料夾裡「內容完全相同」的重複影片(常見:IMG_1234.MOV 與 IMG_1234 2.MOV、
複製到一半的副本、同一支從不同裝置匯入兩次)。
**只回報,不刪不搬**——要不要處理由用戶決定(照 Footage Sifter 的鐵律:絕不刪檔)。

判斷方式:先比檔案大小(快),大小相同的才比雜湊值(頭中尾各取樣 1MB,大檔也很快)。

用法: ~/diandian-muse/py dedupe_check.py <素材資料夾> [--json out.json]
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".webm", ".mts", ".insv"}
CHUNK = 1024 * 1024


def sample_hash(p: Path) -> str:
    """頭/中/尾各取 1MB 做雜湊——大影片檔不必整支讀完。"""
    size = p.stat().st_size
    h = hashlib.sha256()
    h.update(str(size).encode())
    with p.open("rb") as f:
        for pos in (0, max(0, size // 2 - CHUNK // 2), max(0, size - CHUNK)):
            f.seek(pos)
            h.update(f.read(CHUNK))
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--json")
    args = ap.parse_args()

    src = Path(args.folder).expanduser().resolve()
    if not src.is_dir():
        sys.exit(f"找不到資料夾: {src}")

    files = [p for p in src.rglob("*")
             if p.is_file() and p.suffix.lower() in VIDEO_EXTS
             and not p.name.startswith(".")]
    if not files:
        sys.exit("資料夾裡沒有影片檔")

    by_size = defaultdict(list)
    for p in files:
        by_size[p.stat().st_size].append(p)

    groups = []
    for size, plist in by_size.items():
        if len(plist) < 2:
            continue
        by_hash = defaultdict(list)
        for p in plist:
            by_hash[sample_hash(p)].append(p)
        for _, dups in by_hash.items():
            if len(dups) > 1:


                def copy_score(p: Path):
                    n, parts = p.stem.lower(), [s.lower() for s in p.parts]
                    looks_copy = (
                        n.endswith((" 2", " 3", " copy", "-copy", "_copy", " 副本"))
                        or "(1)" in n or "(2)" in n or "副本" in n)
                    in_dup_dir = any(k in s for s in parts
                                     for k in ("_dup", "備份", "duplicate", "copy"))
                    return (looks_copy or in_dup_dir, len(p.name), p.stat().st_mtime)
                dups.sort(key=copy_score)
                groups.append({
                    "size_mb": round(size / 1024 / 1024, 1),
                    "keep": str(dups[0].relative_to(src)),
                    "duplicates": [str(d.relative_to(src)) for d in dups[1:]],
                })

    total_dup = sum(len(g["duplicates"]) for g in groups)
    saved = sum(g["size_mb"] * len(g["duplicates"]) for g in groups)

    if not groups:
        print(f"✅ 掃描 {len(files)} 支影片,沒有發現完全重複的檔案")
    else:
        print(f"⚠️ 掃描 {len(files)} 支影片,找到 {len(groups)} 組重複"
              f"(共 {total_dup} 個多餘檔,約 {saved:.0f} MB)\n")
        for i, g in enumerate(groups, 1):
            print(f"[{i}] {g['size_mb']} MB")
            print(f"    建議保留: {g['keep']}")
            for d in g["duplicates"]:
                print(f"    重複的  : {d}")
        print("\n(只回報不刪檔——要不要處理由用戶決定)")

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"scanned": len(files), "groups": groups}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

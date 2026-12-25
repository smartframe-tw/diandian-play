#!/usr/bin/env python3

"""點點剪｜清以前過案的舊片留下的暫存。用戶說「幫我清點點剪的暫存」時用。

只認真的過案的：進度是「完成」、成片還在、是高畫質版、長度對得上。還在剪的、過案後又在改的一律不碰。
能不能刪、刪哪些跟過案收尾（finish.py）同一套規則（tidy.py）。素材、成片、配音、清單都會留。

用法：
  ~/diandian-muse/py clean_old.py --列 [資料夾…]      只列清單，不刪任何東西。沒給資料夾就找點點剪記得的片
  ~/diandian-muse/py clean_old.py --清 <資料夾…>      用戶看過清單、點頭後才跑；只清寫出來的這幾支
去哪裡找：~/.cut-helper 的影片紀錄（選過的素材資料夾）、進度頁紀錄、沒素材時的成片資料夾，加上用戶指定的資料夾。不掃整顆硬碟。
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import finish
import tidy

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass
HOME = Path.home() / ".cut-helper"


def film_dirs(d, deep=2):
    """這個資料夾、和往下兩層裡，有點點剪紀錄（_ir/進度.json）的"""
    try:
        if tidy.exists(d / "_ir" / "進度.json"):
            yield d
        if deep:
            for x in sorted(d.iterdir()):
                if not x.name.startswith((".", "_", "$")) and x.is_dir() and not tidy.is_link(x):
                    yield from film_dirs(x, deep - 1)
    except OSError:
        return


def known():
    """點點剪記得的片在哪"""
    out = set()
    cache = tidy.load(HOME / "影片資訊快取.json", {})
    for d in {Path(str(k).split("|")[0]).parent for k in cache} if isinstance(cache, dict) else ():
        for x in [d, *d.parents][:4]:
            if x != x.parent and tidy.exists(x / "_ir" / "進度.json"):
                out.add(x)
                break
    pages = tidy.load(HOME / "進度頁.json", [])
    out |= {Path(str(w["folder"])) for w in pages if isinstance(w, dict) and w.get("folder")} if isinstance(pages, list) else set()
    cfg = tidy.load(HOME / "設定.json", {})
    homes = [cfg.get("no_footage_home")] if isinstance(cfg, dict) else []
    homes += [Path.home() / "Videos" / "點點剪", *(f"{x}:/點點剪" for x in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.name == "nt")]
    for h in (Path(str(x)) for x in homes if x):
        if h != h.parent and h.is_dir():
            out |= set(film_dirs(h))
    return out


def look(folder):
    """回傳 (Film 或 None, 名稱, 不能清的原因或 None)"""
    folder = Path(folder).resolve()
    ir = folder / "_ir"
    prog, sess = finish.as_dict(finish.read_json(ir / "進度.json")), finish.as_dict(finish.read_json(ir / "session.json"))
    name = str(sess.get("title") or folder.name)
    if tidy.is_link(ir) or not ir.is_dir():
        return None, name, "這裡沒有點點剪的紀錄"
    if prog.get("stage") != "完成" or not prog.get("final"):
        return None, name, "還沒過案（還在剪）"
    final = Path(str(prog["final"]))
    if not final.is_file():
        final = folder / final.name
    if not final.is_file():
        return None, name, "找不到成片"
    final = final.resolve()
    t = final.stat().st_mtime
    vs = finish.own_versions(final.parent, finish.film_title(final, sess.get("title")))
    if any(v.stat().st_mtime > t + 2 for v in vs):
        return None, name, "過案後又出了新版本（還在改）"
    tmp = ir / "work" / "_輸出暫存"
    if any(time.time() - st.st_mtime < 600 for _, st in tidy.walk(tmp)):
        return None, name, "10 分鐘內還有在輸出"
    film, _, why = tidy.examine(final, ir, vs)
    return film, name, why


def main(a):
    mode = a[0] if a and a[0] in ("--列", "--清") else None
    given = [Path(x) for x in a[1:] if not x.startswith("--")]
    if not mode or mode == "--清" and not given:
        print(__doc__)
        return 2
    if mode == "--清":
        folders = list(dict.fromkeys(x.resolve() for x in given))
    else:
        folders = sorted({x.resolve() for g in given for x in film_dirs(g)} | ({x.resolve() for x in known() if x.is_dir()} if not given else set()))
    if not folders:
        print("沒有找到點點剪剪過的片。片子放在別的地方就把資料夾告訴我。")
        return 0
    total, skip = 0, []
    for f in folders:
        film, name, why = look(f)
        if why:
            skip.append(f"- {name}（{f}）：{why}")
            continue
        if mode == "--列":
            items, _ = tidy.deletable(film, guess=True)
            n = sum(x for _, x in items)
            if n < 1 << 20:
                skip.append(f"- {name}（{f}）：已經很乾淨")
                continue
            total += n
            more = "，字卡動畫會先壓成小檔再留著，所以實際會少清一點" if tidy.frame_dirs(film) else ""
            print(f"■ {name}\n  位置：{f}\n  大約能清 {tidy.mb(n)}（{len(items)} 個檔{more}）\n  會留：原素材、成片 {film.final.name}、字幕、配音配樂、網路素材、清單和設定")
        else:
            print(f"■ {name}")
            n, freed = tidy.clean(film)
            total += freed
            print("  " + tidy.summary(film, freed))
    if skip:
        print("不動的：\n" + "\n".join(skip))
    print(f"全部大約能清 {tidy.mb(total)}。還沒有刪任何東西；要清就說哪幾支。" if mode == "--列" else f"全部清掉 {tidy.mb(total)}。")
    return 0


if __name__ == "__main__":
    if os.name == "nt":
        os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main(sys.argv[1:]))

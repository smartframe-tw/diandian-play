# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
import pathlib
import footage

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".heic"}


def find_entry(table, src, folder):
    if not table:
        return None
    p = pathlib.Path(src)
    f = p if p.is_absolute() else folder / p
    keys = [str(p), p.as_posix(), footage.key(f if f.exists() else footage.find(folder, src) or f, folder) or str(p)]
    try:
        keys.append(str((folder / p).resolve().relative_to(folder)) if not p.is_absolute() else str(p.resolve().relative_to(folder)))
    except Exception:
        pass
    keys.append(p.name)
    for k in keys:
        if k in table:
            return table[k]
    low = {pathlib.Path(k).name.lower(): v for k, v in table.items()}
    return low.get(p.name.lower())

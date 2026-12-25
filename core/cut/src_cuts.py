
"""點點剪｜素材原本的剪點。

背景總管在前置作業時就自動跑（跟 qc_focus_shake.py 一起），AI 開剪前結果已經在 _ir/素材剪點.json：
  {"files": {"<相對路徑>": {"dur": 秒, "sig": "...", "cuts": [秒, ...], "fades": [[起, 迄], ...]}}}
fades＝素材自己的疊化轉場，挑鏡頭也要避開。
flashes＝素材自己的白閃轉場、閃白，整顆鏡頭避開。
跑過的檔（大小、修改時間沒變）不重跑。成片（檔名有 _v1、_v2…）和 _ir 裡的檔不算素材。

用法：~/diandian-muse/py src_cuts.py "<素材資料夾>" [其他資料夾…]
"""
import json
import os
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import footage
import proxy

VIDEO = {".mp4", ".mov", ".m4v", ".mts", ".avi", ".mkv"}
SCENE = 0.3


def source_files(folder, *extra):
    return footage.videos(folder, extra, VIDEO)


def sig(p):
    s = p.stat()
    return f"{s.st_size}|{int(s.st_mtime)}"


def scan_one(p, folder=None):
    try:
        return _scan_one(p, proxy.small(p, folder))
    except Exception as e:
        print(f"  {p.name}：讀不到（{e}），跳過", flush=True)
        return {"dur": 0, "sig": "", "cuts": [], "error": str(e)[:200]}


def _scan_one(p, v):

    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(v), "-an", "-vf",
                        f"scale=320:-2,select='gt(scene\\,{SCENE})',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    cuts = [round(float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True).stdout.strip()
    try:
        fades = dissolves(v)
    except Exception:
        fades = []
    try:
        import check_shots as S
        flashes = [[a, b] for a, b in S.white_flashes(v)]
    except Exception:
        flashes = []
    return {"dur": round(float(d or 0), 2), "sig": sig(p), "cuts": cuts, "fades": fades, "flashes": flashes}


def dissolves(p, fps=10, w=64, h=36):
    """找疊化：前後兩格差很多，中間那格幾乎就是前後兩格的平均（鏡頭平移、人走動不會這樣）。回傳 [[起, 迄]]。"""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-an", "-vf", f"fps={fps},scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    f = np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)
    hits = []
    for L in (4, 6, 8, 12):
        for i in range(0, len(f) - L):
            A, B, M = f[i], f[i + L], f[i + L // 2]
            ab = np.abs(A - B).mean()
            if ab < 18:
                continue
            if np.abs(M - (A + B) / 2).mean() < 0.3 * ab and min(np.abs(M - A).mean(), np.abs(M - B).mean()) > 0.3 * ab:
                hits.append((i / fps, (i + L) / fps))
    hits.sort()
    out = []
    for a, b in hits:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([round(a, 2), round(b, 2)])
    return out


def scan(folder, *extra):
    folder = pathlib.Path(folder)
    outp = folder / "_ir" / "素材剪點.json"
    old = {}
    try:
        old = json.loads(outp.read_text(encoding="utf-8")).get("files", {})
    except Exception:
        pass
    files = source_files(folder, *extra)
    key = lambda p: str(p.relative_to(folder)) if folder in p.parents else footage.key(p, folder) or str(p)
    res, todo = {}, []

    def save():
        outp.parent.mkdir(parents=True, exist_ok=True)
        tmp = outp.with_suffix(".tmp")
        tmp.write_text(json.dumps({"note": "素材原本的換鏡點（秒）、疊化轉場（fades）、白閃（flashes）。挑鏡頭不要跨過換鏡點、起訖離換鏡點至少 0.08 秒、不要用到疊化和白閃那幾秒。",
                                   "files": res}, ensure_ascii=False, indent=1), encoding="utf-8")
        for _ in range(30):
            try:
                os.replace(tmp, outp)
                return
            except PermissionError:
                time.sleep(0.1)

    for p in files:
        k = key(p)
        if k in old and old[k].get("sig") == sig(p) and "flashes" in old[k]:
            res[k] = old[k]
        else:
            todo.append(p)
    print(f"共 {len(files)} 支（沿用 {len(files) - len(todo)} 支），找原本的換鏡點中…", flush=True)
    with ThreadPoolExecutor(proxy.jobs(3)) as ex:
        for p, r in zip(todo, ex.map(lambda p: scan_one(p, folder), todo)):
            res[key(p)] = r
            save()
            print(f"  {p.name}：{r['dur']:.0f} 秒，{len(r['cuts'])} 個換鏡點、{len(r.get('fades', []))} 段疊化、{len(r.get('flashes', []))} 段白閃", flush=True)
    save()
    print(f"寫好了 → {outp}")
    return res


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    proxy.low()
    scan(*sys.argv[1:])

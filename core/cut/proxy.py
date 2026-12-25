
"""點點剪｜代理小檔。

跟剪接軟體的代理一樣：重的素材（比 1080p 大、10-bit、ProRes…）先轉一份 960 寬的小檔放 _ir/小檔/，
看畫面、找失焦、找換鏡點都讀小檔，4K 只解這一次；真的剪進去的那幾段，出片時才從原檔拿。
- 小檔的秒數、張數跟原檔一樣，挑到的秒數直接寫進成片清單；成片清單一律寫原檔，寫到小檔會自動換回原檔。
- 轉失敗、硬碟快滿、長度對不上：直接用原檔，不會因為小檔讓檢查做不下去。
- 收尾清暫存時整個刪掉，要用再轉。

  ~/diandian-muse/py proxy.py "<這支片的資料夾>" [其他素材資料夾…]     # 全部先轉好（已經轉過的跳過），印出每支的小檔
  import：small(素材, 這支片的資料夾) → 要讀的檔；original(檔) → 原檔；low() → 這支程式讓路給別人
"""
import hashlib
import json
import os
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import footage

DIR, WIDTH = "小檔", 960
_locks, _guard = {}, threading.Lock()


def low():
    """背景工作讓路，而且不把電腦用滿（speed.py：留三成核心給用戶）。它叫起來的 ffmpeg 也一起讓。"""
    try:
        import speed
    except Exception:
        pass


def jobs(top):
    """同時開幾個：最多 top 個，電腦弱、記憶體剩不多就更少（以前寫死 3～4 個，4K 素材會把弱的筆電塞爆）"""
    try:
        import speed
        return max(1, min(top, speed.workers()))
    except Exception:
        return 1


def info(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,width,height,pix_fmt,nb_frames:format=duration", "-of", "json", str(p)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
        s = (d.get("streams") or [{}])[0]
        return {**s, "dur": float((d.get("format") or {}).get("duration") or 0)}
    except Exception:
        return {}


def heavy(i):
    """值不值得轉：一般 1080p 手機片本來就很快，不轉"""
    if not i.get("width") or not i.get("dur"):
        return False
    return i["width"] * i["height"] > 1920 * 1088 or i.get("codec_name") in ("prores", "dnxhd", "av1") \
        or any(x in str(i.get("pix_fmt")) for x in ("10", "12", "422", "444"))


def path_for(p, folder):
    p = Path(p).resolve()
    s = p.stat()
    h = hashlib.md5(f"{p}|{s.st_size}|{int(s.st_mtime)}".encode()).hexdigest()[:10]
    return Path(folder) / "_ir" / DIR / f"{p.stem}_{h}.mp4"


def _alive(lock):
    """別支程式正在轉這一支：ffmpeg 一直在寫，檔案就一直是新的"""
    try:
        return time.time() - max(f.stat().st_mtime for f in (lock, lock.with_suffix(".tmp.mp4")) if f.exists()) < 60
    except (OSError, ValueError):
        return False


def small(p, folder=None):
    """要看這支素材時該讀哪個檔：小檔（沒有就現在轉），不用轉或轉不了就是原檔"""
    p = Path(p)
    if not folder or not (Path(folder) / "_ir").is_dir() or f"/_ir/{DIR}/" in p.as_posix():
        return p
    try:
        out = path_for(p, folder)
        with _guard:
            lk = _locks.setdefault(str(out), threading.Lock())
        with lk:
            return _small(p, out)
    except Exception as e:
        print(f"  {p.name}：小檔轉不了（{e}），直接看原檔", flush=True)
        return p


def _small(p, out):
    no = out.with_suffix(".原檔")
    lock = out.with_suffix(".lock")
    while True:
        if out.is_file():
            return out
        if no.is_file():
            return p
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            if not _alive(lock):
                lock.unlink(missing_ok=True)
            time.sleep(0.5)
    tmp = lock.with_suffix(".tmp.mp4")
    try:
        if out.is_file():
            return out
        i = info(p)
        if not heavy(i):
            no.write_text("", encoding="utf-8")
            return p
        if shutil.disk_usage(out.parent).free < i["dur"] * 1.5e6 + 2e9:
            print(f"  {p.name}：硬碟快滿了，不轉小檔", flush=True)
            return p
        r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(p), "-map", "0:v:0", "-map", "0:a:0?",
                            "-vf", f"scale={WIDTH}:-2,format=yuv420p", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast",
                            "-crf", "16", "-g", "30", "-c:a", "aac", "-b:a", "128k", str(tmp)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        n = info(tmp) if r.returncode == 0 and tmp.is_file() else {}
        if not n or abs(n.get("dur", 0) - i["dur"]) > 0.5:
            no.write_text((r.stderr or "長度對不上")[-400:], encoding="utf-8")
            return p
        out.with_suffix(".json").write_text(json.dumps({"原檔": str(p.resolve())}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, out)
        return out
    finally:
        tmp.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def ready(p, folder):
    """已經有小檔就給小檔，沒有就原檔（不等、不轉）"""
    try:
        o = path_for(p, folder)
        return o if o.is_file() else Path(p)
    except OSError:
        return Path(p)


def original(p):
    """小檔 → 原檔；不是小檔就原樣回"""
    p = Path(p)
    if p.parent.name != DIR or p.parent.parent.name != "_ir":
        return p
    try:
        return Path(json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))["原檔"])
    except Exception:
        return p


def main(a):
    folder = Path(a[0])
    fs = footage.videos(folder, a[1:])
    t = time.time()
    with ThreadPoolExecutor(jobs(3)) as ex:
        for f, s in zip(fs, ex.map(lambda f: small(f, folder), fs)):
            print(f"  {f.name} → {s if s != f else '直接看原檔'}", flush=True)
    print(f"小檔好了：{len(fs)} 支，{time.time() - t:.0f} 秒")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    low()
    main(sys.argv[1:])

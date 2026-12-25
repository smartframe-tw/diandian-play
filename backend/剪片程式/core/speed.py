# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
import json
import os
import re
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

_FOLDER = None
CACHE = Path.home() / "diandian-muse/設定" / "speed.json"
GPU_MAX = 6

GPU_ENC = [("h264_nvenc", "NVIDIA"), ("h264_amf", "AMD"), ("h264_qsv", "Intel"), ("h264_videotoolbox", "Mac")]


def cpus():
    return int(os.environ.get("DIANDIAN_CPU") or os.cpu_count() or 4)


def _ram_gb():
    if os.environ.get("DIANDIAN_RAM"):
        return float(os.environ["DIANDIAN_RAM"])
    try:
        if sys.platform == "win32":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("u", ctypes.c_ulong), ("t", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("x", ctypes.c_ulonglong * 5)]
            m = M(); m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.t / 2**30, 1)
        if sys.platform == "darwin":
            return round(int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**30, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except Exception:
        return 8.0


def free_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("u", ctypes.c_ulong), ("t", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("x", ctypes.c_ulonglong * 5)]
            m = M(); m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.a / 2**30
        if sys.platform == "darwin":
            return _mac_free(subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout)
    except Exception:
        pass
    return None


def _mac_free(out):
    size = int(re.search(r"page size of (\d+)", out).group(1))
    n = sum(int(m.group(1)) for k in ("free", "inactive", "speculative", "purgeable") if (m := re.search(rf"Pages {k}:\s+(\d+)", out)))
    return n * size / 2**30 if n else None


def _gpu_name():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=15)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return ""


def _try_enc(enc):
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30",
                            "-t", "0.5", "-c:v", enc, "-f", "null", "-"], capture_output=True, timeout=60)
        return r.returncode == 0
    except Exception:
        return False


def detect(force=False):
    cpu, ram = cpus(), _ram_gb()
    if os.environ.get("DIANDIAN_NO_GPU"):
        return {"cpu": cpu, "ram": ram, "gpu": "", "gpu_enc": None}
    if not force:
        try:
            d = json.loads(CACHE.read_text(encoding="utf-8"))
            if d.get("cpu") == cpu and abs(d.get("ram", 0) - ram) < 1:
                return d
        except Exception:
            pass
    enc = next(((e, who) for e, who in GPU_ENC if _try_enc(e)), (None, None))
    d = {"cpu": cpu, "ram": ram, "gpu": _gpu_name() or enc[1] or "", "gpu_enc": enc[0]}
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return d


def mode(folder=None):
    global _FOLDER
    m = os.environ.get("DIANDIAN_SPEED")
    if m in ("一般", "加速"):
        return m
    if folder:
        _FOLDER = folder
    here = Path(folder or _FOLDER or Path.cwd())
    for x in [here, *here.parents][:4]:
        f = x / "_ir" / "session.json"
        if f.is_file():
            try:
                return "加速" if (json.loads(f.read_text(encoding="utf-8")).get("cut_helper") or {}).get("speed") == "加速" else "一般"
            except Exception:
                break
    return "一般"


def workers(folder=None):
    d, fast = detect(), mode(folder) == "加速"
    left = None if os.environ.get("DIANDIAN_RAM") else free_gb()
    mem = d["ram"] * (0.8 if fast else 0.5) if left is None else min(d["ram"] * (0.8 if fast else 0.5), left - 1)
    return max(1, min(cores(fast) // 2, int(mem / 1.5)))


def cores(fast=False):
    n = cpus()
    return n if fast else max(1, min(n - 1, round(n * 0.7)))


for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_k, "2")
BELOW, NORMAL = 0x4000, 0x20


def _set_prio(pid, fast):
    try:
        if sys.platform == "win32":
            import ctypes
            k = ctypes.windll.kernel32
            k.OpenProcess.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            h = k.GetCurrentProcess() if pid is None else k.OpenProcess(0x0200, False, pid)
            if h:
                k.SetPriorityClass(h, NORMAL if fast else BELOW)
                n, use = cpus(), cores(fast)
                if n <= 64:
                    k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
                    k.SetProcessAffinityMask(h, ((1 << use) - 1) << (n - use))
                if pid is not None:
                    k.CloseHandle(h)
        else:
            want = 0 if fast else 10
            p = os.getpid() if pid is None else pid
            if os.getpriority(os.PRIO_PROCESS, p) < want:
                os.setpriority(os.PRIO_PROCESS, p, want)
    except Exception:
        pass


def _children():
    me = os.getpid()
    pairs = []
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes as w

            class PE(ctypes.Structure):
                _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                            ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                            ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                            ("szExeFile", ctypes.c_char * 260)]
            k = ctypes.windll.kernel32
            k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
            k.Process32First.argtypes = k.Process32Next.argtypes = [ctypes.c_void_p, ctypes.POINTER(PE)]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            snap = k.CreateToolhelp32Snapshot(0x2, 0)
            e = PE(); e.dwSize = ctypes.sizeof(PE)
            ok = k.Process32First(snap, ctypes.byref(e))
            while ok:
                pairs.append((e.th32ProcessID, e.th32ParentProcessID))
                ok = k.Process32Next(snap, ctypes.byref(e))
            k.CloseHandle(snap)
        else:
            out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout
            pairs = [tuple(map(int, l.split())) for l in out.splitlines() if len(l.split()) == 2]
    except Exception:
        return []
    kids, todo = [], [me]
    while todo:
        x = todo.pop()
        for pid, ppid in pairs:
            if ppid == x and pid != me and pid not in kids:
                kids.append(pid)
                todo.append(pid)
    return kids


_NOW = {"mode": None}


def _watch():
    while True:
        time.sleep(3)
        try:
            m = mode()
            if m != _NOW["mode"]:
                _NOW["mode"] = m
                _set_prio(None, m == "加速")
                for pid in _children():
                    _set_prio(pid, m == "加速")
        except Exception:
            pass


def low_priority(folder=None):
    _NOW["mode"] = mode(folder)
    _set_prio(None, _NOW["mode"] == "加速")
    if not getattr(low_priority, "_t", None):
        low_priority._t = threading.Thread(target=_watch, daemon=True)
        low_priority._t.start()


def has_gpu_enc():
    return bool(detect().get("gpu_enc"))


def venc(quality="review", jobs=1):
    cq = {"final": 19, "review": 24, "mid": 16}.get(quality, 24)
    enc = detect().get("gpu_enc")
    if enc and jobs <= GPU_MAX:
        if enc == "h264_nvenc":
            return ["-c:v", enc, "-preset", "p5" if quality == "final" else "p3", "-rc", "vbr", "-cq", str(cq), "-b:v", "0"]
        if enc == "h264_qsv":
            return ["-c:v", enc, "-global_quality", str(cq)]
        if enc == "h264_amf":
            return ["-c:v", enc, "-rc", "cqp", "-qp_i", str(cq), "-qp_p", str(cq)]
        return ["-c:v", enc, "-q:v", str(max(40, 100 - cq * 2))]
    preset = {"final": "medium", "review": "veryfast", "mid": "ultrafast"}.get(quality, "veryfast")
    thr = [] if jobs <= 1 else ["-threads", str(max(1, (cpus()) // jobs))]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(cq - 1 if quality != "mid" else cq)] + thr


def pmap(fn, items, n=None):
    items = list(items)
    top = n or min(workers(), max(1, len(items)))
    cv, busy = threading.Condition(), [0]

    def gated(x):
        with cv:
            while busy[0] >= max(1, min(top, workers())):
                cv.wait(2)
            busy[0] += 1
        try:
            return fn(x)
        finally:
            with cv:
                busy[0] -= 1
                cv.notify_all()
    with ThreadPoolExecutor(top) as ex:
        return list(ex.map(gated, items))


def run_all(cmds, n=None):
    def one(c):
        r = subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return None if r.returncode == 0 else (c, (r.stderr or "")[-400:])
    return [x for x in pmap(one, cmds, n) if x]


ENCODES = re.compile(r"rawvideo|libx264|libx265|-c:v|\.mp4", re.I)
PARALLEL = re.compile(r"ThreadPoolExecutor|ProcessPoolExecutor|multiprocessing|\bPool\(|speed\.(?:pmap|run_all)|asyncio\.gather")
GPU = re.compile(r"nvenc|_amf|_qsv|videotoolbox|speed\.venc|-hwaccel", re.I)
LOOP = re.compile(r"^\s*for\s+.+\s+in\s+.+:", re.M)


def check_script(path):
    try:
        src = Path(path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    if not ENCODES.search(src) or "subprocess" not in src:
        return []
    out = []
    n_ff = len(re.findall(r"[\"']ffmpeg[\"']", src))
    if not PARALLEL.search(src) and LOOP.search(src) and n_ff >= 1:
        out.append(f"鏡頭／場次在迴圈裡一個一個輸出，沒有一起跑。這台有 {os.cpu_count()} 核心，"
                   f"用 speed.pmap(做一個鏡頭的函式, 鏡頭清單) 或 speed.run_all(ffmpeg 指令清單) 同時跑 {workers()} 個。")
    if not GPU.search(src) and re.search(r"libx26[45]", src) and has_gpu_enc():
        out.append(f"這台的顯卡（{detect().get('gpu')}）可以編碼，程式卻寫死 libx264。編碼參數改用 speed.venc(\"review\"／\"final\"／\"mid\", jobs=同時幾路)，"
                   "沒顯卡的電腦會自動退回處理器編碼。")
    return out


def main(argv):
    if len(argv) >= 2 and argv[1] == "info":
        d = detect(force="--again" in argv)
        print(f"核心數：{d['cpu']}，記憶體：{d['ram']} GB；{mode()}模式同時跑 {workers()} 個，最多用 {cores(mode() == '加速')} 個核心，其他留給你")
        print(f"顯卡：{d['gpu'] or '沒有獨立顯卡'}；影片用顯卡編碼：{d['gpu_enc'] or '不行，用處理器'}")
        return 0
    if len(argv) >= 3 and argv[1] == "check":
        bad = check_script(argv[2])
        print("\n".join("✗ " + b for b in bad) if bad else "✓ 輸出程式有用到多核心和顯卡（或不用輸出影片）")
        return 1 if bad else 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
else:
    low_priority()

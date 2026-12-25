#!/usr/bin/env python3

"""素材內容索引。

素材常是「別人剪好的成片」，有硬切、溶接（兩段交疊）、縮時快轉。所以不固定每幾秒抽一張，而是：
  1. 每秒 8 張小縮圖算前後差異，找出硬切和溶接（差異明顯高過附近的平常值），切成一段一段的「乾淨鏡頭」，
     頭尾各去 0.4 秒；太短（< 1.2 秒）或一直在快速變化（縮時、快轉）的段落標「不能用」。
  2. 每段乾淨鏡頭取中間那張（段長 > 6 秒就每 4 秒多取一張），用本機看圖模型（Ollama qwen3.5:9b，不上雲）
     寫一句「畫面在演什麼」。
存成 <素材資料夾>/_ir/素材內容索引.json：
  {"<檔名>": {"段": [{"in":秒,"out":秒,"可用":true/false,"原因":"","描述":[[秒,"…"],…]}, …]}}
挑鏡頭：先找描述跟旁白講的事對得上的段，鏡頭的 in/out 要整個落在那一段的 in～out 裡。
找不到對得上的畫面就做動畫或生成，不拿不相干的畫面湊。可中斷續跑。

用法：~/diandian-muse/py content_index.py "<素材資料夾>" <影片1> [<影片2> ...]
"""
import base64
import json
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import urllib.request
from pathlib import Path

import numpy as np

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass

MODEL = "qwen3.5:9b"
FPS = 8
EDGE = 0.4
MIN_SEG = 1.2
PROMPT = ("用繁體中文一句話（40 字內）客觀描述這張影片畫面：場景、主體、人在做什麼、看得到的設備或物品。"
          "畫面上有大字幕或圖卡文字，就在句尾加「；字卡：<主要文字>」。不要猜測。")


def ask_img(png_bytes, prompt=PROMPT, model=MODEL, timeout=300):
    b = base64.b64encode(png_bytes).decode()
    body = {"model": model, "stream": False, "think": False,
            "messages": [{"role": "user", "content": prompt, "images": [b]}],
            "options": {"temperature": 0.1}}
    r = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(),
                               {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=timeout))["message"]["content"].strip()


def grab(video, t, w=640):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={w}:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    return r.stdout


def segments(video):
    """回傳 [(in, out, 可用, 原因)]，in/out 已去掉剪點前後 EDGE 秒。"""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={FPS},scale=48:27,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 27, 48).astype(np.float32)
    n = len(a)
    d = np.zeros(n)
    d[1:] = np.abs(a[1:] - a[:-1]).mean((1, 2))
    w = 3 * FPS
    base = np.array([np.median(d[max(0, i - w):i + w + 1]) for i in range(n)])
    trans = (d > np.maximum(base * 2.2, base + 3.0)) | (d > 20)

    bad = np.zeros(n, bool)
    e = int(round(EDGE * FPS))
    for i in np.where(trans)[0]:
        bad[max(0, i - e):i + e + 1] = True
    out = []
    i = 0
    while i < n:
        j = i
        while j < n and bad[j] == bad[i]:
            j += 1
        t0, t1 = i / FPS, j / FPS
        if not bad[i]:
            seg_d = d[i:j]
            if t1 - t0 < MIN_SEG:
                out.append((t0, t1, False, "太短（一閃而過）"))
            elif np.median(seg_d) > 9:
                out.append((t0, t1, False, "畫面一直快速變化（縮時／快轉）"))
            else:
                out.append((t0, t1, True, ""))
        i = j
    return out


def main():
    novlm = "--no-vlm" in sys.argv
    folder, vids = Path(sys.argv[1]), [Path(x) for x in sys.argv[2:] if not x.startswith("--")]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import footage
    vids = [v if v.is_absolute() else folder / v if (folder / v).exists() else footage.find(folder, v) or folder / v for v in vids]
    outp = folder / "_ir" / "素材內容索引.json"
    idx = json.loads(outp.read_text(encoding="utf-8")) if outp.exists() else {}
    for v in vids:
        ent = idx.get(v.name)
        if not ent or not isinstance(ent, dict) or "段" not in ent:
            old = ent if isinstance(ent, list) else []
            ent = {"段": [{"in": round(a, 2), "out": round(b, 2), "可用": ok, "原因": why,
                           "描述": [x for x in old if ok and a <= x[0] <= b]}
                          for a, b, ok, why in segments(v)]}
            idx[v.name] = ent
            outp.write_text(json.dumps(idx, ensure_ascii=False, indent=0), encoding="utf-8")
            print(f"{v.name}：切成 {len(ent['段'])} 段，可用 {sum(s['可用'] for s in ent['段'])} 段", flush=True)
        for s in ent["段"]:
            if not s["可用"] or s["描述"] or novlm:
                continue
            L = s["out"] - s["in"]
            ts = [s["in"] + L / 2] if L <= 6 else [s["in"] + 2 + 4 * k for k in range(int((L - 2) // 4) + 1)]
            for t in ts:
                png = grab(v, t)
                try:
                    s["描述"].append([round(t, 2), ask_img(png) if png else "(抓不到畫面)"])
                except Exception as ex:
                    s["描述"].append([round(t, 2), f"(看不出來：{ex})"])
            outp.write_text(json.dumps(idx, ensure_ascii=False, indent=0), encoding="utf-8")
            print(f"{v.name} {s['in']:.1f}-{s['out']:.1f} {s['描述'][0][1][:30]}", flush=True)
    print("完成", outp)


if __name__ == "__main__":
    main()

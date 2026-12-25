"""點點剪｜套色調：照 session.json 的 tone_filter 把成片（或片段）調成用戶選的顏色。

剪片 AI 一律用這支調色，不自己手調。每次跑完在 <素材資料夾>/_ir/色調紀錄.json 留一筆，出片關卡 gate.py 會查。

用法：
  ~/diandian-muse/py apply_look.py <成片或片段> <session.json> --out <輸出>
  ~/diandian-muse/py apply_look.py --list          # 印出所有色調和它的濾鏡字串
結束代碼：0 成功（或原色不用調）、1 失敗、2 session 沒有 tone_filter（免費課、沒選色調）。
"""
import datetime
import json
import pathlib
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import look_map

REF_GAIN = (0.6, 1.6)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def avg_rgb(src, ss=None):
    """整張圖（或影片 ss 秒那格）縮成 1 個像素，回傳平均 (R,G,B) 0~255。"""
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(ss)] if ss is not None else []) + ["-i", str(src), "-frames:v", "1",
           "-vf", "scale=1:1:flags=area,format=rgb24", "-f", "rawvideo", "-"]
    r = run(cmd)
    if r.returncode != 0 or len(r.stdout) < 3:
        raise RuntimeError("讀不到平均色：" + str(src))
    return tuple(r.stdout[:3])


def duration(src):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)], text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def ref_filter(video, ref):
    """照我的圖：每個色版增益＝參考圖平均 ÷ 影片平均（取影片 1/4、1/2、3/4 三格的平均），限制 0.6～1.6 倍。"""
    d = duration(video)
    pts = [d * f for f in (0.25, 0.5, 0.75)] if d > 1 else [0]
    cols = [avg_rgb(video, t) for t in pts]
    vm = [sum(c[i] for c in cols) / len(cols) for i in range(3)]
    rm = avg_rgb(ref)
    g = [min(REF_GAIN[1], max(REF_GAIN[0], rm[i] / max(vm[i], 1))) for i in range(3)]
    return f"colorchannelmixer=rr={g[0]:.3f}:gg={g[1]:.3f}:bb={g[2]:.3f}"


def find_ref(sess_path, ch):
    name = ch.get("tone_ref")
    if not name:
        return None
    for p in (sess_path.parent / "色調參考" / name, sess_path.parent / name):
        if p.is_file():
            return p
    return None


def main(a):
    if a and a[0] == "--list":
        m = look_map.load() or {}
        for k, v in (m.get("色調") or {}).items():
            print(f"{k}：{v['filter']}")
        return 0
    if len(a) < 2 or "--out" not in a:
        print(__doc__)
        return 1
    src, sess_path, out = pathlib.Path(a[0]), pathlib.Path(a[1]), pathlib.Path(a[a.index("--out") + 1])
    if not src.is_file():
        print("找不到輸入影片：", src)
        return 1
    try:
        ch = json.loads(sess_path.read_text(encoding="utf-8")).get("cut_helper") or {}
    except Exception as e:
        print("讀不到 session.json：", e)
        return 1
    flt = ch.get("tone_filter")
    if not flt:

        flt = look_map.resolve(ch).get("tone_filter")
    if not flt:
        print("session 沒有色調（tone_filter 空的），不用調色")
        return 2
    used = flt
    if flt == "@ref":
        ref = find_ref(sess_path, ch)
        if not ref:
            print("選了「照我的圖」但 _ir/色調參考/ 裡找不到參考圖（tone_ref）：", ch.get("tone_ref"))
            return 1
        used = ref_filter(src, ref)
    out.parent.mkdir(parents=True, exist_ok=True)
    if used == "null":
        shutil.copyfile(src, out)
        ok, err = True, ""
    else:
        has_audio = bool(run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(src)], text=True).stdout.strip())
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", used + ",format=yuv420p", "-c:v", "libx264", "-crf", "16",
               "-preset", "medium", "-pix_fmt", "yuv420p"] + (["-c:a", "copy"] if has_audio else ["-an"]) + ["-movflags", "+faststart", str(out)]
        r = run(cmd, text=True, encoding="utf-8", errors="replace")
        ok, err = r.returncode == 0 and out.is_file(), (r.stderr or "")[-400:]
    rec_path = sess_path.parent / "色調紀錄.json"
    try:
        recs = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.is_file() else []
        if not isinstance(recs, list):
            recs = []
    except Exception:
        recs = []
    recs.append({"時間": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "色調": ch.get("tone"), "session_tone_filter": flt,
                 "實際濾鏡": used, "輸入": str(src), "輸出": str(out), "成功": bool(ok)})
    rec_path.write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    if not ok:
        print("調色失敗：", err)
        return 1
    print(f"OK 色調「{ch.get('tone')}」已套用 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

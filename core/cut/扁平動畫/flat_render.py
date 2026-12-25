
"""扁平說明動畫輸出工具。精緻化和音量都由程式做，不靠 AI 記：
- 先畫兩倍大再縮回（線條乾淨）、多個瀏覽器分頁一起畫（speed.py 依電腦能力決定幾頁）
- 照網頁的 window.SFX 混音效，墊配樂，響度對齊 -15 LUFS（跟其他示範片一致），顯卡輸出
- 畫面圖檔用完就刪

用法：~/diandian-muse/py flat_render.py <動畫.html 或 Blender 範本.py> <輸出.mp4> [--sec 10] [--fps 24] [--music 配樂檔] [--music-db -4] [--lufs -15]
輸出前檢查（沒過不輸出）：要有 window.SFX 音效、要用 flat_lib.js、不准從 0 放大、不准 linear／ease-in 進場。
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CUT = HERE.parent
SFX_DIR = CUT / "音效"
sys.path.insert(0, str(CUT))
import speed


def find_blender():
    return None


def lint(html):
    """回傳 [問題]。量得出來的動畫規則。"""
    s = Path(html).read_text(encoding="utf-8", errors="ignore")
    bad = []
    if str(html).endswith(".py"):
        if "b3d_lib" not in s:
            bad.append("沒用 b3d_lib.py（打光、圓角、鏡頭、疊字都在裡面）")
        if not re.search(r"SFX\s*=\s*\[", s):
            bad.append("沒有 SFX 音效時間表（示範片和成片都要有音效）")
        return bad
    if "flat_lib.js" not in s:
        bad.append("沒載入 flat_lib.js（鏡頭、顆粒、文字浮現、擠壓回彈都在裡面）")
    if not re.search(r"window\.SFX\s*=\s*\[", s):
        bad.append("沒有 window.SFX 音效時間表（示範片和成片都要有音效）")
    if re.search(r"scale\(\s*0\s*\)|scale\(\$\{0\}\)", s):
        bad.append("有東西從 scale(0) 放大起跳，看起來很假；從 0.9 左右開始並配淡入")
    if re.search(r"\b(?:linear|easeIn|ease-in(?!-out)|iQuad\(p\(t)", s):
        bad.append("進場用了 linear／ease-in（慢半拍）；進場一律用 oCub／oBack（ease-out），iCub／iQuad 只能用在離場、飛走")
    for m in re.finditer(r"oBack\([^,()]+,\s*([\d.]+)\)", s):
        if float(m.group(1)) > 2.2:
            bad.append(f"回彈係數 {m.group(1)} 太大（上限 2.2，一般 1.2～1.6）")
            break
    if re.search(r"stroke-width=\"\d", s) and "SW" not in s:
        bad.append("線寬寫死數字；描邊一律用 SW（全片統一）")
    return bad


def main(a):
    if len(a) < 3:
        print(__doc__)
        return 1
    html, out = Path(a[1]).resolve(), Path(a[2]).resolve()
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d
    sec, fps = float(opt("--sec", 10)), int(opt("--fps", 24))
    music, mdb, lufs = opt("--music", None), float(opt("--music-db", -4)), float(opt("--lufs", -15))
    bad = lint(html)
    if bad:
        print("✗ 輸出前檢查沒過：\n- " + "\n- ".join(bad))
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="flat_", dir=out.parent))
    try:
        jobs = max(1, min(8, speed.workers(out.parent)))
        if html.suffix == ".py":
            bl = find_blender()
            if not bl:
                print("✗ 這台電腦沒有 Blender，請改用「輕 3D」（輕3D/範例_存錢.html）")
                return 1
            r = subprocess.run([bl, "-b", "--factory-startup", "-P", str(html), "--", str(tmp), str(sec), str(fps)],
                               stdout=subprocess.DEVNULL)
        else:
            r = subprocess.run(["node", str(HERE / "shoot.js"), str(html), str(tmp), str(sec), str(fps), "2", str(jobs)])
        if r.returncode:
            return r.returncode
        size = json.loads((tmp / "size.json").read_text())
        cues = json.loads((tmp / "sfx.json").read_text(encoding="utf-8"))
        cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(tmp / "%04d.png")]
        vin = "[0:v]"
        if size.get("bg"):
            vin = f"color=c={size['bg'].replace('#', '0x')}:s={size['w']}x{size['h']}:r={fps}[bgc];[bgc][0:v]overlay=shortest=1[vv];[vv]"
        parts = []
        for i, (t, f, db) in enumerate(cues):
            cmd += ["-i", str(SFX_DIR / f)]
            ms = int(float(t) * 1000)
            parts.append(f"[{i + 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:1.6,afade=t=out:st=1.3:d=0.3,"
                         f"volume={db}dB,adelay={ms}|{ms}[a{i}]")
        ins = [f"[a{i}]" for i in range(len(cues))]
        if music:
            cmd += ["-i", music]
            parts.append(f"[{len(cues) + 1}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{sec},afade=t=in:d=0.3,"
                         f"afade=t=out:st={sec - 0.8}:d=0.8,volume={mdb}dB[mus]")
            ins.append("[mus]")

        def encode(target):
            fc = (";".join(parts) + f";{''.join(ins)}amix=inputs={len(ins)}:normalize=0,apad,atrim=0:{sec},"
                  f"loudnorm=I={target}:TP=-1.5:LRA=11[aout];{vin}scale={size['w']}:{size['h']}:flags=lanczos,format=yuv420p[v]")
            subprocess.run(cmd + ["-filter_complex", fc, "-map", "[v]", "-map", "[aout]", "-t", str(sec)] + speed.venc("final")
                           + ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)], check=True)

        def measure():
            r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-af", "ebur128", "-f", "null", "-"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
            return float(m[-1]) if m else lufs

        encode(lufs)
        got = measure()
        if abs(got - lufs) > 0.7:
            encode(lufs + (lufs - got))
            got = measure()
        print(f"OK {out}（{size['w']}×{size['h']}、{sec:g} 秒、響度 {got:.1f} LUFS）")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

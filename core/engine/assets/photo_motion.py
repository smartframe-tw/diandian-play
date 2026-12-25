#!/usr/bin/env python3
"""照片 → 有運鏡的影片片段(推近／拉遠／平移),不會抖。

⚠️ 血淚教訓一:**絕對不要用 ffmpeg 的 zoompan 做慢速運鏡**。
   zoompan 的位移只吃整數,慢速平移時會變成「走一格、停一格、走一格」。
   實測逐幀位移是 -1.00 / 0.00 / -1.00 / 0.00 —— 肉眼就是明顯的一格一格卡。
   如果 z 同時在變,連垂直方向都會跟著上下彈 ±0.7px。
   而且**先把照片放大再餵給 zoompan 也救不了**(實測放大 2.2 倍,螢幕上
   還是整整 1px 的跳動)。用戶回報的照片抖動就是這個原因。

⚠️ 血淚教訓二:**ffmpeg 的 crop 濾鏡,寬高只在開場算一次**,吃不到時間變數 t,
   所以「推近／拉遠」用 crop 也做不出來(會直接報 Invalid argument)。

   正解:逐幀自己用 PIL 做**次像素取樣**,再把畫面直接餵給 ffmpeg 編碼。
   慢到每幀只走 0.3px 也是平順的,因為我們真的畫得出 0.3px。

用法:
  photo_motion.py plan.json 輸出資料夾/

plan.json:
{
  "size": [1080, 1920],
  "fps": 30,
  "clips": [
    {"src": "IMG_001.jpg", "dur": 2.5, "move": "in"},
    {"src": "IMG_002.jpg", "dur": 2.5, "move": "left", "amount": 0.10}
  ]
}

move   : in(推近) / out(拉遠) / left / right / up / down / still(不動)
amount : 整段總共移動或縮放多少(佔畫面比例),預設 0.08。
         超過 0.15 會很像廉價幻燈片,別調太大。
"""
import json, math, shutil, subprocess, sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    raise SystemExit("缺少 pillow,請先執行:pip3 install --user pillow")

MOVES = ("in", "out", "left", "right", "up", "down", "still")


def ffmpeg():
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    from static_ffmpeg import run
    return run.get_or_fetch_platform_executables_else_raise()[0]


def ease(p):
    """頭尾放慢的緩動。等速運鏡看起來像機器,這個讓它像人在推鏡頭。"""
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, p)))


def prepare(src, out_w, out_h, amount):
    """讀圖 → 切成輸出長寬比 → 縮到剛好夠用的工作尺寸(太大只是白燒 CPU)。"""
    if str(src).lower().endswith((".heic", ".heif")):

        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            raise RuntimeError("這張是 HEIC 照片,需要先安裝 pillow-heif(或從手機分享成 JPG)")
    from PIL import ImageOps

    im = ImageOps.exif_transpose(Image.open(src))
    im = im.convert("RGB") if im.mode != "RGB" else im
    W, H = im.size
    ar = out_w / out_h


    if W / H > ar:
        cw, ch = int(round(H * ar)), H
    else:
        cw, ch = W, int(round(W / ar))
    im = im.crop(((W - cw) // 2, (H - ch) // 2, (W - cw) // 2 + cw, (H - ch) // 2 + ch))


    need = out_w * 1.15 / (1.0 - amount)
    scale = need / im.size[0]
    tw, th = max(out_w, int(round(im.size[0] * scale))), max(out_h, int(round(im.size[1] * scale)))
    if (tw, th) != im.size:
        im = im.resize((tw, th), Image.LANCZOS)
    return im


def window(base_w, base_h, move, amount, p):
    """算出第 p(0~1)個時間點的取景框 (x, y, w, h) —— 全部是浮點數,不取整。"""
    if move == "still":
        return 0.0, 0.0, float(base_w), float(base_h)

    if move in ("in", "out"):
        a, b = (1.0, 1.0 - amount) if move == "in" else (1.0 - amount, 1.0)
        z = a + (b - a) * p
        w, h = base_w * z, base_h * z
        return (base_w - w) / 2, (base_h - h) / 2, w, h

    w, h = base_w * (1 - amount), base_h * (1 - amount)
    sx, sy = base_w - w, base_h - h
    x, y = sx / 2, sy / 2
    if move == "left":   x = sx * (1 - p)
    elif move == "right": x = sx * p
    elif move == "up":    y = sy * (1 - p)
    elif move == "down":  y = sy * p
    return x, y, w, h


def render(src, dst, out_w, out_h, fps, dur, move, amount, FF):
    base = prepare(src, out_w, out_h, amount)
    bw, bh = base.size
    n = max(1, int(round(dur * fps)))

    proc = subprocess.Popen(
        [FF, "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{out_w}x{out_h}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-y", str(dst)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    for i in range(n):
        x, y, w, h = window(bw, bh, move, amount, ease(i / max(1, n - 1)))


        frame = base.transform((out_w, out_h), Image.AFFINE,
                               (w / out_w, 0, x, 0, h / out_h, y), resample=Image.BICUBIC)
        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait():
        raise RuntimeError(err[-600:])
    return bw, bh


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    outdir = Path(sys.argv[2]); outdir.mkdir(parents=True, exist_ok=True)
    out_w, out_h = plan.get("size", [1080, 1920])
    fps = plan.get("fps", 30)
    FF = ffmpeg()

    made = []
    for i, c in enumerate(plan["clips"], 1):
        src = Path(c["src"])
        if not src.exists():
            print(f"  ⚠️ 跳過(找不到檔案):{src}"); continue
        move = c.get("move", "in")
        if move not in MOVES:
            print(f"  ⚠️ {src.name}:不認得的運鏡「{move}」,改用 in"); move = "in"
        dur = float(c.get("dur", 2.5))
        amount = float(c.get("amount", 0.08))
        dst = outdir / f"{i:03d}_{move}.mp4"
        try:
            bw, bh = render(src, dst, out_w, out_h, fps, dur, move, amount, FF)
        except Exception as e:
            print(f"  ❌ {src.name}:{e}"); continue
        made.append(dst)
        print(f"  ✅ {dst.name}  ({bw}x{bh}"
              f" → 工作尺寸 {bw}x{bh} → {out_w}x{out_h}, {move}, {dur}s)")

    if made:
        lst = outdir / "concat.txt"
        lst.write_text("".join(f"file '{p.name}'\n" for p in made), encoding="utf-8")
        print(f"\n  接起來:\n  ffmpeg -f concat -safe 0 -i {lst} -c copy 成品.mp4")


if __name__ == "__main__":
    main()

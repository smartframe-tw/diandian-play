#!/usr/bin/env python3
"""Beat Cut Editor — 連續縮圖帶(3.4 新增):下刀之前先把每支素材「從頭看到尾」。

IR 的代表圖一個分鏡只有一張,看不出「哪一秒表情最好、哪一秒在晃、動作的最高點在哪」。
這支工具把每支素材攤成一條帶時間的縮圖帶:
  · 畫面有動作的地方抽得密(最密每 0.5 秒一格)
  · 幾乎不動的地方抽得疏(最疏每 3 秒一格)
所以固定鏡頭不會浪費讀圖量,投籃、夾麵這種一瞬間的動作也看得到。

用法: ~/diandian-muse/py dense_frames.py <素材資料夾> [--only 檔名 ...] [--fine 檔名 起秒 訖秒]
產出: <素材資料夾>/_ir/dense/<檔名>.jpg 與 index.txt
  --fine 用來「細看」某一小段:那一段每 0.2 秒一格(確認進球、落下、眨眼的準確時間)
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from media_tools import find_ffmpeg_pair

VIDEO_EXTS = (".mov", ".mp4", ".m4v", ".avi", ".mkv")
FF, FP = find_ffmpeg_pair()
FONTS = [str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), "/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
         "/System/Library/Fonts/PingFang.ttc", str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/Library/Fonts/Arial Unicode.ttf"]


def font(size):
    from PIL import ImageFont
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    return ImageFont.load_default()


def duration(p):
    r = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def view(clip, ir):
    """4K 看小檔，秒數一樣"""
    import proxy
    return proxy.small(clip, ir.parent)


def sample(clip, rate, start=None, end=None, h=340):
    """一次解碼抽出等間隔的畫面,回傳 [(秒, 圖)]"""
    from PIL import Image
    tmp = Path(tempfile.mkdtemp(prefix="dense_"))
    cmd = [FF, "-v", "error", "-y"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}", "-to", f"{end:.3f}"]
    cmd += ["-i", str(clip), "-vf", f"fps={rate},scale=-2:{h}", "-q:v", "5", str(tmp / "f_%05d.jpg")]
    subprocess.run(cmd, capture_output=True)
    out, t0 = [], (start or 0.0)
    for i, f in enumerate(sorted(tmp.glob("f_*.jpg"))):
        try:
            out.append((round(t0 + (i + 0.5) / rate, 2), Image.open(f).convert("RGB")))
        except Exception:
            pass
    return out


def motion(a, b):
    """兩格之間的變化量(0=完全一樣)"""
    from PIL import ImageChops, ImageStat
    x, y = a.convert("L").resize((48, 48)), b.convert("L").resize((48, 48))
    return ImageStat.Stat(ImageChops.difference(x, y)).mean[0]


def pick(frames, cap=40):
    """有動作多留、不動少留:累積變化量到門檻就留一格;最久 3 秒一定留一格;最密 0.5 秒。"""
    if len(frames) <= 2:
        return frames, 0.0
    diffs = [motion(frames[i - 1][1], frames[i][1]) for i in range(1, len(frames))]
    avg = sum(diffs) / len(diffs)
    th = 14.0
    while True:
        keep, acc, last_t = [frames[0]], 0.0, frames[0][0]
        for i in range(1, len(frames)):
            acc += diffs[i - 1]
            t = frames[i][0]
            if (acc >= th and t - last_t >= 0.45) or t - last_t >= 3.0:
                keep.append(frames[i]); acc, last_t = 0.0, t
        if keep[-1][0] != frames[-1][0] and frames[-1][0] - keep[-1][0] >= 0.45:
            keep.append(frames[-1])
        if len(keep) <= cap:
            return keep, avg
        th *= 1.4


def sheet(name, d, note, frames, dst):
    from PIL import Image, ImageDraw
    w, h = frames[0][1].size
    per = 10 if w < h else 6
    rows = (len(frames) + per - 1) // per
    S = Image.new("RGB", (per * (w + 6), rows * (h + 6) + 36), (245, 245, 245))
    dr = ImageDraw.Draw(S)
    F = font(20)
    dr.text((6, 6), f"{name}  總長 {d:.1f} 秒  {note}", font=F, fill=(20, 20, 20))
    for i, (t, im) in enumerate(frames):
        x, y = (i % per) * (w + 6), 36 + (i // per) * (h + 6)
        S.paste(im, (x, y))
        dr.rectangle([x, y, x + 78, y + 26], fill=(0, 0, 0))
        dr.text((x + 4, y + 2), f"{t:.1f}s", font=F, fill=(255, 230, 0))
    S.save(dst, quality=82)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--only", nargs="*", help="只做這幾支")
    ap.add_argument("--fine", nargs=3, metavar=("檔名", "起秒", "訖秒"), help="細看某一小段(每 0.2 秒一格)")
    args = ap.parse_args()
    if not FF:
        sys.exit("找不到 ffmpeg,請重跑 bash ~/diandian-muse/安裝.sh")
    src = Path(args.folder).expanduser().resolve()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    import footage
    src, only, ir_dir = footage.material(src)
    out, mine = ir_dir / "dense", footage.outputs(src)
    out.mkdir(parents=True, exist_ok=True)

    if args.fine:
        clip, a, z = src / args.fine[0], float(args.fine[1]), float(args.fine[2])
        fr = sample(view(clip, ir_dir), 5, a, z)
        if not fr:
            sys.exit("這一段抽不到畫面,檢查檔名與秒數")
        dst = out / f"{clip.stem}_細看_{a:g}-{z:g}.jpg"
        sheet(clip.name, duration(clip), f"細看 {a:g}–{z:g} 秒(每 0.2 秒一格)", fr[:50], dst)
        print(f"細看圖: {dst}（{len(fr[:50])} 格）")
        return

    clips = sorted(p for p in src.iterdir() if p.suffix.lower() in VIDEO_EXTS and not p.name.startswith(("_", "."))
                   and (only is None or p.name in only) and p.name.lower() not in mine)
    if args.only:
        clips = [c for c in clips if c.name in args.only]
    lines, total = [], 0
    for c in clips:
        d = duration(c)
        fr = sample(view(c, ir_dir), 4 if d <= 60 else 2)
        if not fr:
            print(f"  (讀不到畫面,跳過: {c.name})"); continue
        keep, avg = pick(fr)
        level = "幾乎不動" if avg < 1.2 else ("有一點動" if avg < 3.5 else "動作多")
        sheet(c.name, d, f"{level}・留 {len(keep)} 格(動作多的地方抽得密)", keep, out / f"{c.stem}.jpg")
        total += len(keep)
        lines.append(f"{c.name}\t{d:.1f}秒\t{level}\t{len(keep)}格\t_ir/dense/{c.stem}.jpg")
    (out / "index.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\n共 {len(lines)} 支、{total} 格。每一條縮圖帶都要讀過再下刀: {out}")
    print("要確認某個動作的準確秒數: ~/diandian-muse/py dense_frames.py <素材資料夾> --fine <檔名> <起秒> <訖秒>")


if __name__ == "__main__":
    main()

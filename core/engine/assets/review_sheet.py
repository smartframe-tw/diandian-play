#!/usr/bin/env python3
"""Beat Cut Editor — 靜態審核圖.

算最終影片前,把「關鍵畫面 + 字幕 + 貼圖位置」畫成一張拼貼審核圖,
給用戶逐格確認位置對不對,確認後才算圖。這是算圖前的核准關卡(視覺化)。

plan.json 格式:
{
  "video": "口播.mp4",
  "title": "關卡2 靜態審核圖",
  "moments": [
    {"t": 8.0, "caption": "從頭到尾都是 Claude 幫我剪的",
     "overlays": [{"text":"Claude","x":0.72,"y":0.30,"size":0.32}]},
    {"t": 16.0, "caption": "我不用打開 CapCut",
     "overlays": [{"icon":"capcut.png","x":0.78,"y":0.35,"size":0.14}]}
  ]
}
(可由 sync_overlays 的 overlay.json + 字幕自動生 moments,或手寫。)

用法: ~/diandian-muse/py review_sheet.py plan.json [--out 審核圖.jpg] [--cols 2]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from overlay_icons import emoji_png, text_png, stat_png, CJK_FONT
from media_tools import find_ffmpeg_pair

from PIL import Image, ImageDraw, ImageFont


def find_ff():
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        sys.exit("找不到 ffmpeg/ffprobe；請先安裝 ffmpeg")
    return ff, fp


FFMPEG, FFPROBE = find_ff()


def grab(video, t, out):
    subprocess.run([FFMPEG, "-v", "quiet", "-ss", f"{t:.2f}", "-i", str(video),
                    "-frames:v", "1", "-y", str(out)], check=True)


def overlay_png(ic, tmp, idx):
    if ic.get("emoji"):
        p = tmp / f"o{idx}.png"; emoji_png(ic["emoji"], p); return p
    if ic.get("text"):
        p = tmp / f"o{idx}.png"; text_png(ic["text"], p); return p
    if ic.get("stat"):
        p = tmp / f"o{idx}.png"; stat_png(ic["stat"].get("number", ""),
                                           ic["stat"].get("label", ""), p); return p
    ip = Path(ic["icon"])
    return ip


def draw_panel(frame_path, moment, tmp, panel_w):
    """一格:縮圖 + 貼圖(照 x/y/size) + 字幕(底部中英)。"""
    img = Image.open(frame_path).convert("RGBA")
    W, H = img.size
    scale = panel_w / W
    img = img.resize((panel_w, int(H * scale)))
    W, H = img.size
    d = ImageDraw.Draw(img)

    for j, ic in enumerate(moment.get("overlays", [])):
        png = overlay_png(ic, tmp, f"{id(moment)}_{j}")
        if not Path(png).exists():
            continue
        ov = Image.open(png).convert("RGBA")
        w = int(W * ic.get("size", 0.14)); h = int(ov.height * w / ov.width)
        ov = ov.resize((w, h))
        cx, cy = ic.get("x", 0.8) * W, ic.get("y", 0.3) * H
        img.alpha_composite(ov, (int(cx - w / 2), int(cy - h / 2)))

    cap, en = moment.get("caption", ""), moment.get("en", "")
    if cap:
        fz = max(16, int(W * 0.045))
        f1 = ImageFont.truetype(CJK_FONT, fz)
        f2 = ImageFont.truetype(CJK_FONT, int(fz * 0.72))
        y = int(H * 0.70)
        for txt, fnt in ([(cap, f1)] + ([(en, f2)] if en else [])):
            tb = d.textbbox((0, 0), txt, font=fnt); tw = tb[2] - tb[0]
            x = (W - tw) / 2
            for dx in (-2, 2):
                for dy in (-2, 2):
                    d.text((x + dx, y + dy), txt, font=fnt, fill=(0, 0, 0, 220))
            d.text((x, y), txt, font=fnt, fill=(255, 255, 255, 255))
            y += int(fz * 1.15)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--out")
    ap.add_argument("--cols", type=int, default=2)
    args = ap.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    base = Path(args.plan).parent
    video = Path(plan["video"])
    if not video.is_absolute():
        video = base / video
    moments = plan["moments"]
    tmp = Path(tempfile.mkdtemp(prefix="review_"))

    panel_w = 520
    panels = []
    for i, m in enumerate(moments):
        fr = tmp / f"f{i}.jpg"; grab(video, m["t"], fr)
        p = draw_panel(fr, m, tmp, panel_w)

        d = ImageDraw.Draw(p)
        badge = ImageFont.truetype(CJK_FONT, 30)
        d.rounded_rectangle([12, 12, 92, 58], radius=12, fill=(224, 65, 122, 235))
        d.text((30, 18), f"{i+1:02d}", font=badge, fill=(255, 255, 255, 255))
        panels.append(p)

    cols = args.cols
    rows = (len(panels) + cols - 1) // cols
    pw, ph = panels[0].size
    gap, top = 24, 90
    sheet = Image.new("RGBA", (cols * pw + (cols + 1) * gap,
                               top + rows * ph + (rows + 1) * gap), (245, 243, 238, 255))
    d = ImageDraw.Draw(sheet)
    title = plan.get("title", "靜態審核圖")
    tf = ImageFont.truetype(CJK_FONT, 44)
    d.text((gap, 26), f"{title}（{len(panels)} 張關鍵畫面）— 請逐張確認位置",
           font=tf, fill=(26, 24, 21, 255))
    for i, p in enumerate(panels):
        r, c = divmod(i, cols)
        x = gap + c * (pw + gap); y = top + gap + r * (ph + gap)
        sheet.alpha_composite(p, (x, y))

    out = Path(args.out) if args.out else base / "審核圖.jpg"
    sheet.convert("RGB").save(out, quality=90)
    print(f"✅ 審核圖: {out}  ({len(panels)} 格, {cols} 欄)")


if __name__ == "__main__":
    main()

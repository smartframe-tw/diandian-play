#!/usr/bin/env python3
"""Beat Cut Editor — 浮動貼圖模組.

在成品影片上疊「會輕輕飄動的小圖示」(emoji 或去背 PNG),ffmpeg overlay + 正弦浮動。
不重剪、不動原聲,只在既有影片上加一層。

overlay.json 格式:
{
  "video": "成品.mp4",
  "output": "成品_貼圖版.mp4",
  "icons": [
    {"emoji": "✨", "x": 0.82, "y": 0.20, "size": 0.12,
     "start": 6.0, "end": 12.0, "float": "gentle"},
    {"icon": "/path/logo.png", "x": 0.12, "y": 0.85, "size": 0.10, "start": 0, "end": 999}
  ]
}
- x/y: 圖示中心位置,畫面寬高的比例 0–1(0.82,0.20 = 右上)
- size: 圖示寬度佔畫面寬的比例
- start/end: 出現時間(秒);float: gentle(小幅) / lively(大幅) / none
- emoji 自動轉去背圖;或用 icon 指定自己的去背 PNG

用法: ~/diandian-muse/py overlay_icons.py overlay.json
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from media_tools import find_ffmpeg_pair

EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"
FLOAT = {
    "gentle": (14, 3.2), "lively": (28, 2.0), "none": (0, 1),
}


def find_ff():
    ff, fp = find_ffmpeg_pair()
    if not ff or not fp:
        sys.exit("找不到 ffmpeg/ffprobe；請先安裝 ffmpeg")
    return ff, fp


FFMPEG, FFPROBE = find_ff()


def probe_wh(v):
    r = subprocess.run([FFPROBE, "-v", "quiet", "-select_streams", "v",
                        "-show_entries", "stream=width,height", "-of", "csv=p=0", str(v)],
                       capture_output=True, text=True).stdout.strip().split(",")
    return int(r[0]), int(r[1])


_CJK_CANDS = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),

    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
CJK_FONT = next((f for f in _CJK_CANDS if Path(f).exists()), _CJK_CANDS[0])


_EMOJI_CANDS = [
    EMOJI_FONT,
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
]


def emoji_png(emoji, out):
    from PIL import Image, ImageFont, ImageDraw
    path = next((f for f in _EMOJI_CANDS if Path(f).exists()), None)
    if not path:

        raise SystemExit(
            "這台電腦找不到彩色 emoji 字型,做不出 emoji 貼圖。\n"
            "改用這兩種都可以:① 文字標籤(text) ② 自己準備一張去背 PNG(icon)"
        )
    font = ImageFont.truetype(path, 160)
    img = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((90, 90), emoji, font=font, anchor="mm", embedded_color=True)
    img.save(out)


def text_png(text, out, accent="#e07a3c"):
    """文字標籤:白底圓角膠囊 + 深字(像 CapCut/Claude 那種標籤)。"""
    from PIL import Image, ImageFont, ImageDraw
    fs = 72
    font = ImageFont.truetype(CJK_FONT, fs)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = tmp.textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    padx, pady = 44, 28
    W, H = tw + padx * 2, th + pady * 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=H // 2, fill=(255, 255, 255, 235))
    d.text((padx - l, pady - t), text, font=font, fill=(26, 24, 21, 255))
    img.save(out)


def stat_png(number, label, out, accent="#e0417a"):
    """數字卡:大數字 + 小說明(像「99,942 粉」)。半透明深底、accent 數字。"""
    from PIL import Image, ImageFont, ImageDraw
    nf = ImageFont.truetype(CJK_FONT, 96)
    lf = ImageFont.truetype(CJK_FONT, 44)
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    nb = tmp.textbbox((0, 0), number, font=nf)
    lb = tmp.textbbox((0, 0), label, font=lf)
    nw, nh = nb[2] - nb[0], nb[3] - nb[1]
    lw, lh = lb[2] - lb[0], lb[3] - lb[1]
    padx, pady, gap = 48, 36, 14
    W = max(nw, lw) + padx * 2
    H = nh + gap + lh + pady * 2
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=36, fill=(20, 18, 22, 225))
    ac = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
    d.text(((W - nw) / 2 - nb[0], pady - nb[1]), number, font=nf, fill=ac)
    d.text(((W - lw) / 2 - lb[0], pady + nh + gap - lb[1]), label, font=lf,
           fill=(235, 235, 235, 255))
    img.save(out)


def main():
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print("用法: ~/diandian-muse/py overlay_icons.py <overlay.json>")
        return
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    base = Path(sys.argv[1]).parent
    video = Path(spec["video"])
    if not video.is_absolute():
        video = base / video
    W, H = probe_wh(video)
    out = Path(spec.get("output") or video.with_name(video.stem + "_貼圖版" + video.suffix))
    if not out.is_absolute():
        out = base / out

    tmp = Path(tempfile.mkdtemp(prefix="overlay_"))
    inputs, filters, last = ["-i", str(video)], [], "0:v"
    for i, ic in enumerate(spec["icons"], start=1):

        if ic.get("emoji"):
            png = tmp / f"icon_{i}.png"
            emoji_png(ic["emoji"], png)
        elif ic.get("text"):
            png = tmp / f"icon_{i}.png"
            text_png(ic["text"], png)
        elif ic.get("stat"):
            png = tmp / f"icon_{i}.png"
            stat_png(ic["stat"].get("number", ""), ic["stat"].get("label", ""), png)
        else:
            png = Path(ic["icon"])
            if not png.is_absolute():
                png = base / png
        inputs += ["-i", str(png)]
        w = int(W * ic.get("size", 0.12))
        amp, per = FLOAT.get(ic.get("float", "gentle"), FLOAT["gentle"])
        cx, cy = ic.get("x", 0.8) * W, ic.get("y", 0.2) * H
        s, e = float(ic.get("start", 0)), float(ic.get("end", 10 ** 6))

        filters.append(f"[{i}:v]scale={w}:-1[ic{i}]")

        x = f"{cx - w/2:.1f}"
        y = f"({cy:.1f})-h/2+{amp}*sin(2*PI*t/{per})"
        filters.append(
            f"[{last}][ic{i}]overlay=x={x}:y='{y}':"
            f"enable='between(t,{s},{e})'[v{i}]")
        last = f"v{i}"

    fc = ";".join(filters)
    run = [FFMPEG, "-v", "error", "-y", *inputs, "-filter_complex", fc,
           "-map", f"[{last}]", "-map", "0:a?", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "copy", str(out)]
    r = subprocess.run(run, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg 失敗:\n{r.stderr[-1500:]}")
    print(f"✅ 貼圖版輸出: {out}")
    print(f"   疊了 {len(spec['icons'])} 個浮動圖示,原聲保留")


if __name__ == "__main__":
    main()

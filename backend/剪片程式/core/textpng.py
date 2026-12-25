# -*- coding: utf-8 -*-
"""片頭標題、字幕樣式做成透明圖，樣子跟點點剪房間裡的預覽一樣。"""
import re
from PIL import Image, ImageDraw, ImageFont

HEI, ROUND = "SourceHanSansTC-Bold.otf", "jf-openhuninn-2.1.ttf"


def _font(d, name, size):
    return ImageFont.truetype(str(d / name), max(12, round(size)))


def _fit(d, name, tx, size, maxw):
    f = _font(d, name, size)
    while f.getlength(tx) > maxw and size > 24:
        size *= 0.94
        f = _font(d, name, size)
    return f, size


def two_lines(tx, W, H, size_pct=100):
    """太長就換行：先找標點，沒有就對半。"""
    n = {True: 13, False: 22}[W < H] if W != H else 16
    n = int(n * 100 / size_pct)
    if len(tx) <= n:
        return tx
    k = [i for i, c in enumerate(tx) if c in "，。！？、； " and 1 < i < len(tx) - 2]
    if k:
        i = min(k, key=lambda i: abs(i - len(tx) / 2))
        a, b = tx[:i].rstrip(), tx[i + 1:].lstrip()
    else:
        i = (len(tx) + 1) // 2
        a, b = tx[:i], tx[i:]
    return a + "\n" + b


def title(tx, style, W, H, fonts, out):
    im = Image.new("RGBA", (W, H))
    c = ImageDraw.Draw(im)
    B, cy, tx = min(W, H * 0.8), H * 0.42, re.sub(r"\s+", " ", tx.strip())
    if style == "活潑拼貼":
        bx = min(B * 0.16, W * 0.86 / max(1, len(tx)))
        f = _font(fonts, HEI, bx * 0.72)
        for i, ch in enumerate(tx):
            if ch == " ":
                continue
            s = round(bx * 0.96)
            t = Image.new("RGBA", (s, s), ("#ffd84d", "#ff8f6b", "#7fd1c0", "#ffffff")[i % 4])
            ImageDraw.Draw(t).text((s / 2, s / 2), ch, font=f, fill="#17264a", anchor="mm")
            t = t.rotate(-3.5 if i % 2 else 3.5, expand=True, resample=Image.BICUBIC)
            im.alpha_composite(t, (max(0, round(W / 2 + (i - (len(tx) - 1) / 2) * bx - t.width / 2)), round(cy + (bx * 0.12 if i % 2 else -bx * 0.08) - t.height / 2)))
    elif style == "新聞爆點":
        f, fs = _fit(fonts, HEI, tx, B * 0.135, W * 0.84)
        c.rectangle([0, cy - fs * 0.85, W, cy + fs * 0.85], fill="#d6241c")
        c.rectangle([0, cy + fs * 0.85, W, cy + fs * 0.95], fill="#fff")
        c.text((W / 2, cy), tx, font=f, fill="#fff", anchor="mm")
    elif style == "文青質感":
        f, fs = _fit(fonts, HEI, tx, B * 0.115, W * 0.72)
        c.rectangle([0, cy - fs * 1.7, W, cy + fs * 1.7], fill=(0, 0, 0, 72))
        c.text((W / 2, cy), tx, font=f, fill="#fff", anchor="mm")
        for y in (cy - fs * 1.05, cy + fs * 1.05):
            c.line([W * 0.14, y, W * 0.86, y], fill="#fff", width=max(2, round(B * 0.004)))
    else:
        f, fs = _fit(fonts, ROUND, tx, B * 0.15, W * 0.8)
        c.text((W / 2, cy), tx, font=f, fill="#fff3d6", anchor="mm", stroke_width=round(fs * 0.08), stroke_fill=(60, 35, 15, 215))
        w = f.getlength(tx) / 2
        c.arc([W / 2 - w, cy + fs * 0.62, W / 2 + w, cy + fs * 0.98], 15, 165, fill="#ffd27a", width=max(3, round(fs * 0.07)))
        im = im.rotate(2.3, resample=Image.BICUBIC, center=(W / 2, cy))
    im.save(out)
    return out


def caption(tx, style, W, H, size_pct, pos, fonts, out):
    im = Image.new("RGBA", (W, H))
    c = ImageDraw.Draw(im)
    B = min(W, H * 0.8)
    fs = B * (0.08 if style == "綜藝風" else 0.062) * size_pct / 100
    ls = two_lines(tx, W, H, size_pct * (1.2 if style == "綜藝風" else 1)).split("\n")
    f = _font(fonts, ROUND if style == "可愛手帳" else HEI, fs)
    while max(f.getlength(x) for x in ls) > W * 0.88 and fs > 24:
        fs *= 0.94
        f = _font(fonts, ROUND if style == "可愛手帳" else HEI, fs)
    y = H * pos / 100 - (len(ls) - 1) * fs * 1.35
    for i, x in enumerate(ls):
        yy = y + i * fs * 1.42
        if style == "可愛手帳":
            w = f.getlength(x) + fs * 0.9
            c.rounded_rectangle([W / 2 - w / 2, yy - fs * 0.68, W / 2 + w / 2, yy + fs * 0.68], fs * 0.68, fill=(255, 225, 234, 245))
            c.text((W / 2, yy), x, font=f, fill="#a83c62", anchor="mm")
        elif style == "綜藝風":
            c.text((W / 2, yy), x, font=f, fill="#ffd400", anchor="mm", stroke_width=round(fs * 0.15), stroke_fill="#8c1510")
        else:
            c.text((W / 2, yy), x, font=f, fill="#fff", anchor="mm", stroke_width=max(1, round(fs * 0.04)), stroke_fill=(0, 0, 0, 110))
    im.save(out)
    return out

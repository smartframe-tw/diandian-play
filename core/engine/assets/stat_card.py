#!/usr/bin/env python3
"""Beat Cut Editor — 數據動態卡（多種樣式,可選）.

產生「數字往上跳 + 箭頭 + 上升折線」的動態卡 PNG 序列,再用 overlay 疊到影片上。
支援四種樣式,用戶可以先看預覽表再挑。

樣式:
  glass     液態玻璃 — 半透明毛玻璃、白框高光（百搭,疊在實拍上最自然）
  minimal   極簡白   — 白底細線、深字（乾淨、企業感、資訊清楚）
  neon      霓虹     — 深色卡、螢光數字發光（夜景/科技感/吸睛）
  editorial 雜誌     — 象牙紙、襯線字、橄欖綠（質感、生活風）

用法:
  # 先看四種樣式長怎樣(產出一張比較圖)
  ~/diandian-muse/py stat_card.py --preview 預覽.jpg --label 累積用戶人數 --from 1240 --to 1863

  # 產出動畫序列
  ~/diandian-muse/py stat_card.py --style glass --label 累積用戶人數 --from 1240 --to 1863 \
      --suffix 人 --out <資料夾> [--w 640 --h 340 --dur 3.2 --fps 25]
"""
import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

def _first(paths):
    return next((p for p in paths if Path(p).exists()), None)


F_BOLD = _first([
    str(Path.home() / "Library/Fonts/NotoSansCJKtc-Bold_0.otf"),
    str(Path.home() / "Library/Fonts/NotoSansCJKtc-Bold.otf"),
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]) or "/System/Library/Fonts/STHeiti Medium.ttc"
F_MED = _first([
    str(Path.home() / "Library/Fonts/NotoSansCJKtc-Medium.otf"),
    "/System/Library/Fonts/STHeiti Medium.ttc",
    str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]) or "/System/Library/Fonts/STHeiti Medium.ttc"

F_SERIF_CANDS = [("/System/Library/Fonts/Supplemental/Songti.ttc", 2),
                 ("/System/Library/Fonts/STHeiti Medium.ttc", 0)]
FALLBACK = ["/System/Library/Fonts/STHeiti Medium.ttc",
            "/Library/Fonts/Arial Unicode.ttf"]


def font(path, size, index=0):
    for p, i in ([(path, index)] + [(f, 0) for f in FALLBACK]):
        if p and Path(p).exists():
            try:
                return ImageFont.truetype(p, size, index=i)
            except Exception:
                continue
    return ImageFont.load_default()


STYLES = {
    "glass": dict(
        name="液態玻璃", fill=(255, 255, 255, 46), gloss=(255, 255, 255, 28),
        border=(255, 255, 255, 130), radius=0.13,
        label=(255, 255, 255, 235), num=(255, 255, 255, 255),
        accent=(90, 230, 150), sub=(255, 255, 255, 220),
        stroke=(0, 0, 0, 115), stroke_w=4, serif=False, glow=False),
    "minimal": dict(
        name="極簡白", fill=(255, 255, 255, 238), gloss=None,
        border=(20, 20, 20, 28), radius=0.09,
        label=(110, 110, 115, 255), num=(24, 24, 28, 255),
        accent=(28, 170, 110), sub=(120, 120, 125, 255),
        stroke=None, stroke_w=0, serif=False, glow=False),
    "neon": dict(
        name="霓虹", fill=(14, 12, 26, 225), gloss=(120, 90, 255, 18),
        border=(140, 110, 255, 150), radius=0.12,
        label=(190, 175, 255, 235), num=(140, 250, 255, 255),
        accent=(255, 90, 190), sub=(190, 175, 255, 230),
        stroke=(0, 0, 0, 130), stroke_w=3, serif=False, glow=True),
    "editorial": dict(
        name="雜誌", fill=(247, 243, 236, 240), gloss=None,
        border=(26, 24, 21, 60), radius=0.05,
        label=(120, 112, 100, 255), num=(26, 24, 21, 255),
        accent=(95, 106, 58), sub=(120, 112, 100, 255),
        stroke=None, stroke_w=0, serif=True, glow=False),
}


def ease(k):
    return 1 - (1 - k) ** 3


def _arrow(d, cx, cy, s, color):
    d.polygon([(cx, cy - s), (cx - s * 0.80, cy + s * 0.18),
               (cx - s * 0.30, cy + s * 0.18), (cx - s * 0.30, cy + s),
               (cx + s * 0.30, cy + s), (cx + s * 0.30, cy + s * 0.18),
               (cx + s * 0.80, cy + s * 0.18)], fill=color)


def draw_card(st, W, H, label, val, suffix, pct, k, t, pop=1.0):
    """畫一張(單幀)。版面:標題(上) / 大數字(左)＋成長徽章(右) / 折線(下)。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    sc = 0.90 + 0.10 * ease(min(1.0, pop))
    cw, ch = int(W * sc), int(H * sc)
    ox, oy = (W - cw) // 2, (H - ch) // 2
    r = int(min(cw, ch) * st["radius"])

    d.rounded_rectangle([ox, oy, ox + cw, oy + ch], radius=r, fill=st["fill"])
    if st["gloss"]:
        d.rounded_rectangle([ox + 5, oy + 5, ox + cw - 5, oy + int(ch * 0.52)],
                            radius=max(2, r - 5), fill=st["gloss"])
    d.rounded_rectangle([ox, oy, ox + cw, oy + ch], radius=r,
                        outline=st["border"], width=3)

    serif = next(((p, i) for p, i in F_SERIF_CANDS if Path(p).exists()), (None, 0))
    fp, fi = serif if st["serif"] else (None, 0)
    f_lab = font(fp or F_MED, int(H * 0.095), fi)
    f_sub = font(fp or F_MED, int(H * 0.085), fi)

    kw = (dict(stroke_width=st["stroke_w"], stroke_fill=st["stroke"])
          if st["stroke"] else {})
    pad = cw * 0.085
    L, R = ox + pad, ox + cw - pad


    d.text((L, oy + ch * 0.175), label, font=f_lab, fill=st["label"],
           anchor="lm", **kw)


    row_y = oy + ch * 0.47
    bob = math.sin(t * 4.2) * (H * 0.012)
    asz = H * 0.072
    badge_w = asz * 1.7
    pct_txt = f"+{pct}%"
    pct_w = d.textlength(pct_txt, font=f_sub)
    _arrow(d, R - badge_w / 2 - pct_w * 0.05, row_y - H * 0.045 + bob, asz,
           st["accent"] + (255,))
    d.text((R, row_y + H * 0.075), pct_txt, font=f_sub,
           fill=st["accent"] + (255,), anchor="rm", **kw)


    num_txt = f"{val:,}" + (suffix or "")
    avail = (R - badge_w - pct_w * 0.35) - L
    nsize = int(H * 0.30)
    f_num = font(fp or F_BOLD, nsize, fi)
    while d.textlength(num_txt, font=f_num) > avail and nsize > int(H * 0.14):
        nsize -= 4
        f_num = font(fp or F_BOLD, nsize, fi)
    d.text((L, row_y), num_txt, font=f_num, fill=st["num"], anchor="lm", **kw)


    py0 = oy + ch * 0.86
    pw, ph = (R - L), ch * 0.20
    pts = [(L + pw * x / 8, py0 - ph * (0.10 + 0.90 * (x / 8) ** 1.5))
           for x in range(9)]
    show = max(2, int(len(pts) * min(1.0, max(0.0, (t - 0.5) / 1.6))))
    if show >= 2:
        d.line(pts[:show], fill=st["accent"] + (235,),
               width=max(3, int(H * 0.017)), joint="curve")
        hx, hy = pts[show - 1]
        rr = H * 0.024
        dot = (255, 255, 255, 255) if not st["serif"] else st["accent"] + (255,)
        d.ellipse([hx - rr, hy - rr, hx + rr, hy + rr], fill=dot)


    for j in range(3):
        ft = (t * 0.8 + j * 0.34) % 1.0
        fy = oy + ch * 0.97 - ft * (ch * 0.36)
        fa = int(190 * (1 - ft) * min(1, max(0, t / 0.6)))
        if fa > 6:
            _arrow(d, R - cw * 0.02, fy, H * 0.032, st["accent"] + (fa,))

    if st["glow"]:
        img = Image.alpha_composite(img.filter(ImageFilter.GaussianBlur(9)), img)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--style", default="glass", choices=list(STYLES))
    ap.add_argument("--label", default="累積用戶人數")
    ap.add_argument("--from", dest="v0", type=int, default=0)
    ap.add_argument("--to", dest="v1", type=int, default=1000)
    ap.add_argument("--suffix", default="")
    ap.add_argument("--pct", type=int, default=None, help="不給就依成長幅度自動算")
    ap.add_argument("--w", type=int, default=640)
    ap.add_argument("--h", type=int, default=340)
    ap.add_argument("--dur", type=float, default=3.2)
    ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--out", help="輸出資料夾(存 PNG 序列)")
    ap.add_argument("--preview", help="產出四種樣式比較圖(給用戶挑)")
    args = ap.parse_args()

    pct = args.pct if args.pct is not None else (
        int((args.v1 - args.v0) / max(1, args.v0) * 100) if args.v0 else 100)

    if args.preview:
        W, H = args.w, args.h
        pad, cols = 34, 2
        rows = 2
        sheet = Image.new("RGB", (cols * W + (cols + 1) * pad,
                                  rows * (H + 54) + (rows + 1) * pad), (44, 46, 52))
        ds = ImageDraw.Draw(sheet)
        f_t = font(F_BOLD, 30)
        for i, (key, st) in enumerate(STYLES.items()):
            card = draw_card(st, W, H, args.label, args.v1, args.suffix, pct,
                             1.0, 2.2, pop=1.0)
            bg = Image.new("RGB", (W, H), (86, 92, 104))
            bg.paste(card, (0, 0), card)
            r, c = divmod(i, cols)
            x = pad + c * (W + pad)
            y = pad + r * (H + 54 + pad)
            sheet.paste(bg, (x, y))
            ds.text((x + 4, y + H + 12), f"{i+1}. {st['name']}（{key}）",
                    font=f_t, fill=(235, 235, 240))
        sheet.save(args.preview, quality=92)
        print(f"✅ 樣式預覽圖: {args.preview}（4 種樣式,請用戶報編號）")
        return

    if not args.out:
        raise SystemExit("要 --out <資料夾> 才能輸出動畫序列(或用 --preview 看樣式)")
    st = STYLES[args.style]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    N = int(args.fps * args.dur)
    for i in range(N):
        t = i / args.fps
        k = max(0.0, min(1.0, (t - 0.35) / 1.8))
        val = int(args.v0 + (args.v1 - args.v0) * ease(k))
        img = draw_card(st, args.w, args.h, args.label, val, args.suffix,
                        int(pct * ease(k)), k, t, pop=min(1.0, t / 0.4))
        img.save(out / f"c{i:03d}.png")
    print(f"✅ {st['name']} 樣式動畫 {N} 幀 → {out}")


if __name__ == "__main__":
    main()

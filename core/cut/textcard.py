
"""字卡、動畫特效的多行排字。
用量出來的「字真正佔的範圍」排，不用自己猜 y 座標；行跟行之間至少留「較小字級的 0.5 倍」，也不少於「較大字級的 0.3 倍」。

用法（Pillow）：
    import sys; sys.path.insert(0, r"<點點剪>/core/cut"); import textcard as tc
    rows = [tc.Row("近 180 公頃土地・承載 70 年產業歷史", fl),
            tc.Row([("169", fn), ("公頃", fu)]),          # 同一行不同字級：一段一段給
            tc.Row("高雄煉油廠 · 污染土地活化再利用", fs)]
    boxes = tc.stack(draw, rows, cx=960, cy=540)            # 置中排好、畫上去，回傳每行實際範圍
    tc.check(boxes)                                         # 擠到或疊到就丟錯，寫出哪兩行
畫陰影、描邊、顏色：Row(..., fill=, stroke_width=, stroke_fill=, shadow=(dx, dy, rgba))。
動畫逐格畫時，位置用第一次 stack 的結果（layout=True 只算不畫），之後每格照這個位置畫、只改透明度或位移，字不會跳動。
自己排的版面也可以用 tc.check_draw(draw, [(xy, text, font, anchor), ...]) 檢查。
"""
from dataclasses import dataclass, field

MIN_GAP = 0.5
BIG_GAP = 0.3


@dataclass
class Row:
    parts: object
    font: object = None
    fill: tuple = (255, 255, 255, 255)
    stroke_width: int = 0
    stroke_fill: tuple = None
    shadow: tuple = None
    gap_after: float = None
    seg_gap: int = 16
    fills: list = field(default_factory=list)

    def segs(self):
        return [(self.parts, self.font)] if isinstance(self.parts, str) else list(self.parts)


def _size(font):
    return getattr(font, "size", 40)


def _measure(draw, row):
    """回傳 (寬, 上緣, 下緣, 各段 (x偏移, 字, 字型))；上下緣以共同基線為 0。"""
    x, top, bot, out = 0, 0, 0, []
    for i, (t, f) in enumerate(row.segs()):
        l, tp, r, b = draw.textbbox((0, 0), t, font=f, anchor="ls", stroke_width=row.stroke_width)
        out.append((x - l, t, f))
        x += (r - l) + (row.seg_gap if i < len(row.segs()) - 1 else 0)
        top, bot = min(top, tp), max(bot, b)
    return x, top, bot, out


def stack(draw, rows, cx, cy, align="center", left=None, layout=False, alpha=None):
    """把 rows 由上到下排好（整組以 cy 垂直置中），回傳每行的 (x0, y0, x1, y1, 文字, 最小字級)。"""
    ms = [_measure(draw, r) for r in rows]
    gaps = []
    for i in range(len(rows) - 1):
        a = min(_size(f) for _, f in rows[i].segs())
        b = min(_size(f) for _, f in rows[i + 1].segs())
        want = max(MIN_GAP * min(a, b), BIG_GAP * max(a, b))
        g = rows[i].gap_after
        gaps.append(max(want, g) if g is not None else want)
    total = sum(m[2] - m[1] for m in ms) + sum(gaps)
    y = cy - total / 2
    boxes = []
    for i, (r, (w, top, bot, segs)) in enumerate(zip(rows, ms)):
        base = y - top
        x0 = (cx - w / 2) if align == "center" else (left if left is not None else cx)
        if not layout:
            for j, (dx, t, f) in enumerate(segs):
                col = r.fills[j] if j < len(r.fills) else r.fill
                if alpha is not None:
                    col = col[:3] + (int(alpha),)
                if r.shadow:
                    sdx, sdy, sc = r.shadow
                    draw.text((x0 + dx + sdx, base + sdy), t, font=f, anchor="ls", fill=sc)
                draw.text((x0 + dx, base), t, font=f, anchor="ls", fill=col,
                          stroke_width=r.stroke_width, stroke_fill=r.stroke_fill)
        txt = "".join(t for _, t, _ in segs)
        boxes.append((x0, base + top, x0 + w, base + bot, txt, min(_size(f) for _, f in r.segs()), base))
        y = base + bot + (gaps[i] if i < len(gaps) else 0)
    return boxes


def check(boxes, min_gap=MIN_GAP):
    """上下相鄰、左右有重疊的兩行，間距不到較小字級 × min_gap 就丟錯。"""
    bad = []
    bs = sorted(boxes, key=lambda b: b[1])
    for a, b in zip(bs, bs[1:]):
        if a[2] <= b[0] or b[2] <= a[0]:
            continue
        gap = b[1] - a[3]
        need = max(min_gap * min(a[5], b[5]), BIG_GAP * max(a[5], b[5]))
        if gap < need - 1:
            bad.append(f"「{a[4]}」和「{b[4]}」太擠：間距 {gap:.0f}px，至少要 {need:.0f}px")
    if bad:
        raise ValueError("字卡排版太擠：\n" + "\n".join(bad))
    return True


PAD_IN = 0.45


def check_in(boxes, rect, pad=PAD_IN, name=""):
    """每行字（stack 回傳的 boxes）都要在框 rect=(x0,y0,x1,y1) 裡，四邊至少留「字級 × pad」。不夠就丟錯。"""
    bad = []
    for b in boxes:
        need = pad * b[5]
        d = min(b[0] - rect[0], rect[2] - b[2], b[1] - rect[1], rect[3] - b[3])
        if d < need - 1:
            bad.append(f"「{b[4]}」離框線只有 {d:.0f}px，至少要 {need:.0f}px")
    if bad:
        raise ValueError(f"字卡{name}字太貼框線：\n" + "\n".join(bad))
    return True


def check_apart(rect_a, rect_b, gap, name=""):
    """兩個東西（例：框外的大標題和框）至少要隔 gap px，不能疊到。"""
    ax0, ay0, ax1, ay1 = rect_a
    bx0, by0, bx1, by1 = rect_b
    dx = max(bx0 - ax1, ax0 - bx1)
    dy = max(by0 - ay1, ay0 - by1)
    if max(dx, dy) < gap - 1:
        raise ValueError(f"字卡{name}兩個元素太近或疊到：距離 {max(dx, dy):.0f}px，至少要 {gap:.0f}px")
    return True


def check_draw(draw, items, min_gap=MIN_GAP):
    """自己排的字也能檢查：items＝[(xy, 文字, 字型, anchor), ...]"""
    boxes = []
    for xy, t, f, anchor in items:
        l, tp, r, b = draw.textbbox(xy, t, font=f, anchor=anchor or "la")
        boxes.append((l, tp, r, b, t, _size(f), None))
    return check(boxes, min_gap)

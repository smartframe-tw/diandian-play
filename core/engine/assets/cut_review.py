#!/usr/bin/env python3
"""Beat Cut Editor — 剪完自己審片(3.4 新增):把成品攤成兩張圖,交片前自己挑毛病。
  審片_接點.jpg  每個接點「前一刀最後一格 | 後一刀第一格」並排(看跳不跳、像不像重複)
  審片_全片.jpg  整支每 0.5 秒一格(看節奏、字幕有沒有壓到臉、有沒有黑畫面)
另外印出數字檢查:每刀長度、太短的刀、同一支素材用了幾次、時間重疊的重複畫面。
用法: ~/diandian-muse/py cut_review.py <成品.mp4> <edl.json>
"""
import json, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from media_tools import find_ffmpeg_pair

FF, FP = find_ffmpeg_pair()
if not FF:
    sys.exit("找不到 ffmpeg,請重跑 bash ~/diandian-muse/安裝.sh")
_FONTS = [str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), "/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
          "/System/Library/Fonts/PingFang.ttc", str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
          "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/Library/Fonts/Arial Unicode.ttf"]


def font(size):
    from PIL import ImageFont
    for f in _FONTS:
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    return ImageFont.load_default()


def dur(p):
    r = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def grab(src, t, out, h=360):
    """抽一格(自動轉正),高度 h"""
    subprocess.run([FF, "-v", "error", "-y", "-ss", f"{max(0, t):.3f}", "-i", str(src), "-frames:v", "1",
                    "-vf", f"scale=-2:{h}", "-q:v", "4", str(out)], capture_output=True)
    return out


def wrap(draw, text, fnt, maxw, max_lines=2):
    """照實際寬度斷行,超過就用…收尾(中文沒有空白,不能靠字數猜)"""
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=fnt) > maxw:
            lines.append(cur); cur = ch
            if len(lines) == max_lines:
                break
        else:
            cur += ch
    if len(lines) < max_lines and cur:
        lines.append(cur)
    elif len(lines) == max_lines and cur:
        lines[-1] = lines[-1][:-1] + "…"
    return lines

video = Path(sys.argv[1]).expanduser().resolve()
edl = json.loads(Path(sys.argv[2]).expanduser().read_text(encoding="utf-8"))
cuts = edl.get("cuts", [])
out = video.parent / "_審片"; out.mkdir(exist_ok=True)
tmp = Path(tempfile.mkdtemp())
F = font(22)


def cut_len(c):
    if "dur" in c:
        return float(c["dur"])
    return (float(c["out"]) - float(c["in"])) / float(c.get("speed", 1) or 1)


bounds, t = [], 0.0
for c in cuts:
    t += cut_len(c); bounds.append(t)
total = dur(video)


pairs = []
for i, b in enumerate(bounds[:-1], 1):
    a = grab(video, max(0, b - 0.10), tmp / f"a{i}.jpg", 420)
    z = grab(video, min(total - 0.05, b + 0.10), tmp / f"z{i}.jpg", 420)
    if a.exists() and z.exists():
        pairs.append((i, b, Image.open(a), Image.open(z)))
if pairs:
    w, h = pairs[0][2].size
    per = 4 if w < h else 2
    cw, ch = w * 2 + 26, h + 40
    rows = (len(pairs) + per - 1) // per
    S = Image.new("RGB", (per * cw, rows * ch), (245, 245, 245)); d = ImageDraw.Draw(S)
    for k, (i, b, a, z) in enumerate(pairs):
        x, y = (k % per) * cw, (k // per) * ch
        d.text((x + 4, y + 6), f"接點 {i}→{i + 1}（成品 {b:.1f} 秒）", font=F, fill=(20, 20, 20))
        S.paste(a, (x + 4, y + 36)); S.paste(z, (x + w + 12, y + 36))
    S.save(out / "審片_接點.jpg", quality=84)


ts = [round(0.25 + 0.5 * i, 2) for i in range(int(max(total - 0.3, 0.1) / 0.5) + 1)][:160]
ims = []
for tt in ts:
    f = grab(video, tt, tmp / f"s{tt}.jpg", 300)
    if f.exists():
        ims.append((tt, Image.open(f)))
if ims:
    w, h = ims[0][1].size
    per = 12 if w < h else 6
    rows = (len(ims) + per - 1) // per
    S = Image.new("RGB", (per * (w + 4), rows * (h + 4)), (245, 245, 245)); d = ImageDraw.Draw(S)
    for k, (tt, im) in enumerate(ims):
        x, y = (k % per) * (w + 4), (k // per) * (h + 4)
        S.paste(im, (x, y)); d.rectangle([x, y, x + 74, y + 24], fill=(0, 0, 0)); d.text((x + 3, y + 1), f"{tt:.2f}", font=F, fill=(255, 230, 0))
    S.save(out / "審片_全片.jpg", quality=82)


talk = any(c.get("keep_audio") for c in cuts)
audio_notes = []
if talk and len(bounds) > 1:
    import array, math
    raw = subprocess.run([FF, "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    pcm = array.array("h"); pcm.frombytes(raw[:len(raw) // 2 * 2])

    def db(t0, t1):
        a, b = max(0, int(t0 * 16000)), min(len(pcm), int(t1 * 16000))
        if b <= a:
            return -90.0
        rms = math.sqrt(sum(x * x for x in pcm[a:b]) / (b - a))
        return 20 * math.log10(max(rms, 1) / 32768)

    floor = sorted(db(i * 0.25, i * 0.25 + 0.25) for i in range(int(total / 0.25)))[max(0, int(total / 0.25) // 10)]
    for i, b in enumerate(bounds[:-1], 1):
        if not (cuts[i - 1].get("keep_audio") or cuts[i].get("keep_audio")):
            continue
        before, after = db(b - 0.05, b), db(b, b + 0.05)
        if before > floor + 14 and after > floor + 14:
            audio_notes.append(f"接點 {i}→{i + 1}(成品 {b:.2f} 秒)前後 0.05 秒都還有明顯的聲音,可能切在字中間——對照逐字稿的字邊界,把切點挪到停頓處")
        elif abs(before - after) > 22:
            audio_notes.append(f"接點 {i}→{i + 1}(成品 {b:.2f} 秒)前後音量落差很大,聽起來可能會「啪」一下,確認一下這個接點")


print(f"成品 {total:.1f} 秒、{len(cuts)} 刀；剪輯清單加總 {bounds[-1] if bounds else 0:.1f} 秒")
lens = [cut_len(c) for c in cuts]
print("每刀長度:", " ".join(f"{x:.1f}" for x in lens))
warn = []
for i, x in enumerate(lens, 1):
    if x < 0.7:
        warn.append(f"第 {i} 刀只有 {x:.1f} 秒,太短,觀眾看不清楚")
use = {}
for i, c in enumerate(cuts, 1):
    use.setdefault(c["clip"], []).append((i, float(c.get("in", 0)), float(c.get("out", 0))))
for clip, us in use.items():
    for a in range(len(us)):
        for b in range(a + 1, len(us)):
            if us[a][1] < us[b][2] and us[b][1] < us[a][2]:
                warn.append(f"第 {us[a][0]} 刀和第 {us[b][0]} 刀用到 {clip} 的同一段畫面(重複)")
    if len(us) >= 3 and not talk:
        warn.append(f"{clip} 用了 {len(us)} 次,畫面可能單調")
if abs(total - (bounds[-1] if bounds else 0)) > 1.0:
    warn.append("成品長度和剪輯清單差超過 1 秒,檢查是否有片段沒剪到")
warn += audio_notes
if talk:
    n_j = sum(1 for i in range(1, len(cuts)) if cuts[i - 1].get("keep_audio") or cuts[i].get("keep_audio"))
    print(f"接點聲音:檢查了 {n_j} 個接點," + ("沒有切在字中間、沒有音量突然落差" if not audio_notes else f"{len(audio_notes)} 個要注意(見下面)"))
    print("口說片提醒:接點左右是同一個人是正常的(跳接);要看的是人的位置有沒有跳太大、字幕有沒有壓到臉。")
print("數字檢查:", "沒有問題" if not warn else "")
for w_ in warn:
    print("  ⚠️", w_)
print("接點圖:", out / "審片_接點.jpg"); print("全片圖:", out / "審片_全片.jpg")

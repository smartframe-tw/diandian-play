#!/usr/bin/env python3
"""Vlog 開場卡：從素材讀拍攝日期與地點，做出藍諾 NZ vlog 那種「地圖風」全螢幕開場卡。

樣式＝B-Roll 工作室的 vox.html（backdrop=map：等高線地圖、紅色虛線路線＋定位點、
地點英文小標、大標題＋螢光筆重點字、紅色手寫副標、四角日期與 DAY IN THE LIFE）。

兩個步驟：
  ① 建議（讀 IR 的日期＋GPS，猜地點）：
       ~/diandian-muse/py vlog_title.py suggest <素材資料夾>/_ir/ir.json
     印出 JSON：date、gps、place_zh、place_en…——地點只是「建議」，一定要跟用戶確認一句。
  ② 產出開場卡影片：
       ~/diandian-muse/py vlog_title.py make --title "溪邊玩水的一天" --key 一天 \
           --tag "先不要叫我上岸" --place-en "YILAN, TAIWAN" --place-short "YILAN ／ TW" \
           --date 2026.09.27 --out <素材資料夾>/_title.mp4 [--dur 4] [--landscape]
     產出的 mp4 當成 EDL 的一顆 cut（{"clip": "_title.mp4", "in": 0, "out": 3.95}）。

有 Node＋Chrome 時用動畫版（逐字彈出、紅圈手繪）；沒有就自動退回靜態版（同樣版面＋緩慢推近），
不會卡住。
"""
import argparse, json, math, random, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent
TEMPLATE = SKILLS / "broll-animation-studio" / "templates" / "vox.html"
ENGINE = SKILLS / "broll-animation-studio" / "engine"


PLACES = [
    ("臺北", "TAIPEI, TAIWAN", 25.04, 121.56), ("新北", "NEW TAIPEI, TAIWAN", 25.01, 121.46),
    ("基隆", "KEELUNG, TAIWAN", 25.13, 121.74), ("桃園", "TAOYUAN, TAIWAN", 24.99, 121.30),
    ("新竹", "HSINCHU, TAIWAN", 24.80, 120.97), ("苗栗", "MIAOLI, TAIWAN", 24.56, 120.82),
    ("臺中", "TAICHUNG, TAIWAN", 24.15, 120.67), ("彰化", "CHANGHUA, TAIWAN", 24.08, 120.54),
    ("南投", "NANTOU, TAIWAN", 23.91, 120.68), ("日月潭", "SUN MOON LAKE, TAIWAN", 23.86, 120.92),
    ("雲林", "YUNLIN, TAIWAN", 23.71, 120.43), ("嘉義", "CHIAYI, TAIWAN", 23.48, 120.45),
    ("阿里山", "ALISHAN, TAIWAN", 23.51, 120.80), ("臺南", "TAINAN, TAIWAN", 22.99, 120.21),
    ("高雄", "KAOHSIUNG, TAIWAN", 22.63, 120.30), ("屏東", "PINGTUNG, TAIWAN", 22.55, 120.55),
    ("墾丁", "KENTING, TAIWAN", 21.95, 120.80), ("宜蘭", "YILAN, TAIWAN", 24.70, 121.74),
    ("花蓮", "HUALIEN, TAIWAN", 23.99, 121.60), ("臺東", "TAITUNG, TAIWAN", 22.76, 121.14),
    ("澎湖", "PENGHU, TAIWAN", 23.57, 119.58), ("金門", "KINMEN, TAIWAN", 24.43, 118.32),
    ("馬祖", "MATSU, TAIWAN", 26.16, 119.95),
    ("東京", "TOKYO, JAPAN", 35.68, 139.69), ("大阪", "OSAKA, JAPAN", 34.69, 135.50),
    ("京都", "KYOTO, JAPAN", 35.01, 135.77), ("福岡", "FUKUOKA, JAPAN", 33.59, 130.40),
    ("札幌", "SAPPORO, JAPAN", 43.06, 141.35), ("沖繩", "OKINAWA, JAPAN", 26.21, 127.68),
    ("首爾", "SEOUL, KOREA", 37.57, 126.98), ("釜山", "BUSAN, KOREA", 35.18, 129.08),
    ("香港", "HONG KONG", 22.32, 114.17), ("澳門", "MACAU", 22.20, 113.54),
    ("上海", "SHANGHAI, CHINA", 31.23, 121.47), ("北京", "BEIJING, CHINA", 39.90, 116.40),
    ("曼谷", "BANGKOK, THAILAND", 13.76, 100.50), ("清邁", "CHIANG MAI, THAILAND", 18.79, 98.98),
    ("普吉島", "PHUKET, THAILAND", 7.88, 98.39), ("新加坡", "SINGAPORE", 1.35, 103.82),
    ("吉隆坡", "KUALA LUMPUR, MALAYSIA", 3.14, 101.69), ("峇里島", "BALI, INDONESIA", -8.34, 115.09),
    ("河內", "HANOI, VIETNAM", 21.03, 105.85), ("胡志明市", "HO CHI MINH, VIETNAM", 10.82, 106.63),
    ("峴港", "DA NANG, VIETNAM", 16.05, 108.20), ("馬尼拉", "MANILA, PHILIPPINES", 14.60, 120.98),
    ("宿霧", "CEBU, PHILIPPINES", 10.32, 123.89), ("薄荷島", "BOHOL, PHILIPPINES", 9.85, 124.14),
    ("雪梨", "SYDNEY, AUSTRALIA", -33.87, 151.21), ("墨爾本", "MELBOURNE, AUSTRALIA", -37.81, 144.96),
    ("奧克蘭", "AUCKLAND, NEW ZEALAND", -36.85, 174.76), ("皇后鎮", "QUEENSTOWN, NEW ZEALAND", -45.03, 168.66),
    ("瓦納卡", "WANAKA, NEW ZEALAND", -44.70, 169.13), ("倫敦", "LONDON, UK", 51.51, -0.13),
    ("巴黎", "PARIS, FRANCE", 48.86, 2.35), ("羅馬", "ROME, ITALY", 41.90, 12.50),
    ("巴塞隆納", "BARCELONA, SPAIN", 41.39, 2.17), ("冰島", "REYKJAVIK, ICELAND", 64.15, -21.94),
    ("紐約", "NEW YORK, USA", 40.71, -74.01), ("洛杉磯", "LOS ANGELES, USA", 34.05, -118.24),
    ("舊金山", "SAN FRANCISCO, USA", 37.77, -122.42), ("溫哥華", "VANCOUVER, CANADA", 49.28, -123.12),
    ("夏威夷", "HONOLULU, HAWAII", 21.31, -157.86), ("杜拜", "DUBAI, UAE", 25.20, 55.27),
    ("伊斯坦堡", "ISTANBUL, TURKEY", 41.01, 28.98),
]


COUNTRY_CODE = {"TAIWAN": "TW", "JAPAN": "JP", "KOREA": "KR", "CHINA": "CN", "THAILAND": "TH",
                "MALAYSIA": "MY", "INDONESIA": "ID", "VIETNAM": "VN", "PHILIPPINES": "PH",
                "AUSTRALIA": "AU", "NEW ZEALAND": "NZ", "UK": "UK", "FRANCE": "FR", "ITALY": "IT",
                "SPAIN": "ES", "ICELAND": "IS", "USA": "US", "CANADA": "CA", "HAWAII": "US",
                "UAE": "AE", "TURKEY": "TR"}


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def suggest(ir_path):
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    sm = ir.get("summary") or {}
    gps = sm.get("gps")
    dr = sm.get("date_range")
    out = {"date": dr[0].replace("-", ".") if dr else None, "gps": gps,
           "place_zh": None, "place_en": None, "place_short": None, "confidence": "none"}
    if gps:
        best = min(PLACES, key=lambda p: km(gps, (p[2], p[3])))
        d = km(gps, (best[2], best[3]))
        in_tw = 21.5 < gps[0] < 26.5 and 118 < gps[1] < 122.5
        if d < (60 if in_tw else 120):
            city, country = (best[1].split(", ") + [""])[:2]
            code = COUNTRY_CODE.get(country, "")
            out.update(place_zh=best[0], place_en=best[1],
                       place_short=f"{city} ／ {code}" if code else city,
                       confidence="nearby" if d < 25 else "region", distance_km=round(d, 1))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if out["place_zh"]:
        print(f"\n📍 建議地點：{out['place_zh']}（{out['place_en']}，距離約 {out['distance_km']} 公里）"
              "——只是建議，請跟用戶確認一句再用")
    else:
        print("\n📍 素材沒有 GPS 或不在對照表裡 → 直接問用戶：這支是在哪裡拍的？")


def split_title(title, key):
    """「一人公司的一天」+ key「一天」→ 第一行「一人公司」、第二行「的＋一天(重點)」。"""
    if key and title.endswith(key):
        head = title[: -len(key)]
        if head.endswith("的") and len(head) > 1:
            return [[{"t": head[:-1]}], [{"t": "的"}, {"t": key, "key": True}]]
        return [[{"t": head}], [{"t": key, "key": True}]] if head else [[{"t": key, "key": True}]]
    if key and key in title:
        a, b = title.split(key, 1)
        return [[{"t": a}] if a else [], [{"t": key, "key": True}] + ([{"t": b}] if b else [])]
    half = (len(title) + 1) // 2
    return [[{"t": title[:half]}], [{"t": title[half:], "key": True}]]


def ffmpeg_bin():
    try:
        from static_ffmpeg import run
        return run.get_or_fetch_platform_executables_else_raise()[0]
    except Exception:
        return shutil.which("ffmpeg") or "ffmpeg"


def render_animated(cfg, out, dur):
    node = shutil.which("node")
    if not (node and TEMPLATE.exists() and (ENGINE / "render-template.mjs").exists()):
        return False
    if not (ENGINE / "node_modules").exists():
        npm = shutil.which("npm")
        if not npm:
            return False

        r = subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=str(ENGINE),
                           capture_output=True, text=True)
        if r.returncode:
            return False
    html = TEMPLATE.read_text(encoding="utf-8")
    a = html.index("const CONFIG = {")
    b = html.index("};", a) + 2
    html = html[:a] + "const CONFIG = " + json.dumps(cfg, ensure_ascii=False, indent=1) + ";" + html[b:]
    tmp = Path(tempfile.mkdtemp(prefix="vlogtitle_"))
    try:


        page = tmp / "vlogtitle.html"
        page.write_text(html, encoding="utf-8")
        r = subprocess.run([node, str(ENGINE / "render-template.mjs"), str(page), str(out),
                            f"--dur={dur}", "--fps=30", f"--ffmpeg={ffmpeg_bin()}"],
                           capture_output=True, text=True)
        page.unlink(missing_ok=True)
        return r.returncode == 0 and Path(out).exists()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def render_static(cfg, out, dur):
    """沒有 Node/Chrome 時的備援：同版面的靜態卡＋緩慢推近（用 photo_motion，不會抖）。"""
    from PIL import Image, ImageDraw, ImageFont
    portrait = cfg["orientation"] == "portrait"
    W, H = (1080, 1920) if portrait else (1920, 1080)
    paper, ink, red, yellow = (239, 232, 216), (28, 26, 24), (205, 70, 50), (242, 196, 64)
    im = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(im)
    rnd = random.Random(7)
    for _ in range(9):
        cx, cy, r = rnd.randint(0, W), rnd.randint(0, H), rnd.randint(120, 320)
        for k in range(4):
            rr = r - k * 38
            if rr > 20:
                d.ellipse((cx - rr * 1.3, cy - rr, cx + rr * 1.3, cy + rr), outline=(205, 197, 180), width=2)
    pts = [(W * 0.05, H * 0.82), (W * 0.35, H * 0.70), (W * 0.55, H * 0.58), (W * 0.72, H * 0.35), (W * 0.9, H * 0.18)]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = int(math.hypot(x1 - x0, y1 - y0) / 22)
        for i in range(0, n, 2):
            a, b = i / n, min(1, (i + 1) / n)
            d.line((x0 + (x1 - x0) * a, y0 + (y1 - y0) * a, x0 + (x1 - x0) * b, y0 + (y1 - y0) * b), fill=red, width=6)
    px, py = pts[-1]
    d.ellipse((px - 22, py - 44, px + 22, py), fill=red); d.ellipse((px - 8, py - 30, px + 8, py - 14), fill=paper)

    def font(name, size):

        for f in [Path.home() / "Library/Fonts" / name, Path("/System/Library/Fonts/PingFang.ttc"),
                  Path("/System/Library/Fonts/STHeiti Medium.ttc"), Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
                  Path(str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf")), Path(str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"))]:
            if f.exists():
                try:
                    return ImageFont.truetype(str(f), size)
                except Exception:
                    pass
        return ImageFont.load_default()
    big, small, mono = font("SourceHanSansTC-Heavy.otf", 130 if portrait else 120), \
        font("NotoSansCJKtc-Bold_0.otf", 44), font("NotoSansCJKtc-Medium.otf", 30)
    d.text((W / 2, H * 0.22), cfg["eyebrow"], font=small, fill=red, anchor="mm")
    y = H * 0.44
    for line in cfg["lines"]:
        txt = "".join(w["t"] for w in line)
        tw = d.textlength(txt, font=big)
        x = W / 2 - tw / 2
        for w in line:
            ww = d.textlength(w["t"], font=big)
            if w.get("key"):
                d.rectangle((x - 6, y - 10, x + ww + 6, y + 70), fill=yellow)
                d.ellipse((x - 40, y - 90, x + ww + 40, y + 95), outline=red, width=6)
            d.text((x, y), w["t"], font=big, fill=ink, anchor="lm")
            x += ww
        y += 170
    if cfg.get("tag"):
        d.text((W * 0.1, y + 10), cfg["tag"], font=small, fill=red, anchor="lm")
    for txt, xy, anc in [(cfg["metaTL"], (30, 40), "la"), (cfg["metaBL"], (30, H - 40), "ld"),
                         (cfg["metaBR"], (W - 30, H - 40), "rd")]:
        if txt:
            d.text(xy, txt, font=mono, fill=(120, 112, 100), anchor=anc)
    png = Path(out).with_suffix(".png")
    im.save(png)
    sys.path.insert(0, str(HERE))
    import photo_motion
    photo_motion.render(png, Path(out), W, H, 30, dur, "in", 0.04, ffmpeg_bin())
    png.unlink(missing_ok=True)
    return True


def make(a):
    if len(a.tag or "") > 7:
        print(f"⚠️ 副標「{a.tag}」有 {len(a.tag)} 個字,超過 7 個字會被地圖的箭頭和虛線壓到,建議改短")
    cfg = {
        "orientation": "landscape" if a.landscape else "portrait",
        "backdrop": "map",
        "eyebrow": a.place_en or "",
        "lines": json.loads(a.lines) if a.lines else split_title(a.title, a.key),
        "tag": a.tag or "",
        "metaTL": a.date or "",
        "metaTR": "",
        "metaBL": "DAY IN THE LIFE",
        "metaBR": a.place_short or "",
        "timing": {"start": 0.3, "stagger": 0.28},
        "motion": "rise",
        "camera": {"push": 1.06, "drift": 1},
        "accent": a.accent or "",
    }
    out = Path(a.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    how = "動畫版"
    if a.static or not render_animated(cfg, out, a.dur):
        how = "靜態版（這台電腦沒有 Node/Chrome，或動畫輸出失敗）"
        render_static(cfg, out, a.dur)
    print(f"✅ 開場卡（{how}）：{out}  長度 {a.dur}s")
    print(f'   EDL 放在第 2 顆（先放 1–2 秒最精彩的畫面當開頭）：{{"clip": "{out.name}", "in": 0, "out": {a.dur - 0.05:.2f}}}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("suggest"); s.add_argument("ir")
    m = sub.add_parser("make")
    m.add_argument("--title", required=True, help="例：溪邊玩水的一天")
    m.add_argument("--key", default="", help="要畫螢光筆＋紅圈的重點字，例：一天")
    m.add_argument("--lines", help='進階：自己指定分行 JSON，例 [[{"t":"一人公司"}],[{"t":"的"},{"t":"一天","key":true}]]')
    m.add_argument("--tag", default="", help="紅色手寫副標（從素材或用戶的話長出來，不要自己編空泛句）")
    m.add_argument("--place-en", default="", help="例：YILAN, TAIWAN")
    m.add_argument("--place-short", default="", help="右下角小字，例：YILAN ／ TW")
    m.add_argument("--date", default="", help="例：2026.09.27")
    m.add_argument("--accent", default="", help="主色，預設紅；例 #068B94")
    m.add_argument("--dur", type=float, default=4.0)
    m.add_argument("--landscape", action="store_true")
    m.add_argument("--static", action="store_true", help="強制用靜態版")
    m.add_argument("--out", required=True)
    a = ap.parse_args()
    suggest(a.ir) if a.cmd == "suggest" else make(a)


if __name__ == "__main__":
    main()

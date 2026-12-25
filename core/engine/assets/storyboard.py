#!/usr/bin/env python3
"""Beat Cut Editor — 分鏡預覽(3.4 新增):正式輸出之前,把剪輯清單攤成看得到的預覽,用戶點頭才剪。

產出(都放在剪輯清單旁邊的「_預覽」資料夾):
  分鏡總覽.jpg   一張圖看完(手機也能看)
  試看版.mp4     低畫質快速試看(有聲音;沒有字幕特效,只看順序、長度、接點、配樂)
  分鏡預覽.html  可以點的預覽頁,最下面自動產生「修改清單」,複製貼回給 Irene 就會照改

兩種版面,工具自己判斷:
  畫面型(卡點、Vlog):每一刀的頭/中/尾三格＋為什麼選＋字幕;每刀可選 保留/拿掉/短一點/長一點/換掉
  口說型(大部分是保留原聲的講話):每一刀都是同一個人,看縮圖沒意義 →
      改成列出「剪掉了哪些地方(幾秒、原本在講什麼)」和「完整字幕」,
      每個剪掉的地方可以選 照剪/留著,字幕直接改

剪輯清單每一刀可多寫 "note"(為什麼選這段／這一刀剪掉了什麼),預覽會顯示。
用法: ~/diandian-muse/py storyboard.py <edl.json> [--no-proxy]
"""
import base64, html, json, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from media_tools import find_ffmpeg_pair

FF, FP = find_ffmpeg_pair()
if not FF:
    sys.exit("找不到 ffmpeg,請重跑 bash ~/diandian-muse/安裝.sh")
_FONTS = [str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), "/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc",
          "/System/Library/Fonts/PingFang.ttc", str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"), str(__import__("pathlib").Path.home() / ".cut-helper" / "素材" / "字型" / "SourceHanSansTC-Bold.otf"),
          "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/Library/Fonts/Arial Unicode.ttf"]
PHOTO = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")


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


def has_audio(p):
    r = subprocess.run([FP, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return r.stdout.strip() != ""


def grab(src, t, out, h=360):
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


def b64(f):
    return "data:image/jpeg;base64," + base64.b64encode(Path(f).read_bytes()).decode()


edl_path = Path(sys.argv[1]).expanduser().resolve()
edl = json.loads(edl_path.read_text(encoding="utf-8"))
base = edl_path.parent
out = base / "_預覽"; out.mkdir(exist_ok=True)
cuts = edl.get("cuts", [])
texts = sorted(edl.get("texts") or [], key=lambda x: x["start"])
music = edl.get("music") or {}
mname = Path(music.get("file", "")).stem or "沒有配樂"
tmp = Path(tempfile.mkdtemp())


def clip_path(name):
    p = Path(name)
    return p if p.is_absolute() else base / name


def cut_len(c):
    if "dur" in c:
        return float(c["dur"])
    return (float(c["out"]) - float(c["in"])) / float(c.get("speed", 1) or 1)


cards, t = [], 0.0
for i, c in enumerate(cuts, 1):
    L = cut_len(c)
    cards.append({"n": i, "clip": Path(c["clip"]).name, "path": clip_path(c["clip"]), "in": c.get("in"), "out": c.get("out"),
                  "len": L, "start": t, "note": c.get("note", ""), "audio": bool(c.get("keep_audio")),
                  "speed": c.get("speed", 1), "photo": clip_path(c["clip"]).suffix.lower() in PHOTO,
                  "subs": [x for x in texts if t - 1e-6 <= x["start"] < t + L - 1e-6], "frames": []})
    t += L
total = t
talk_len = sum(cd["len"] for cd in cards if cd["audio"])
TALK = total > 0 and talk_len / total > 0.5

for cd in cards:
    if cd["photo"]:
        im = Image.open(cd["path"]).convert("RGB"); im.thumbnail((400, 360))
        f = tmp / f"{cd['n']}_0.jpg"; im.save(f); cd["frames"] = [f]
    else:
        a, z = float(cd["in"] or 0), float(cd["out"] or 0)
        pts = [a + 0.05] if TALK else [a + 0.05, (a + z) / 2, max(a, z - 0.1)]
        for k, tt in enumerate(pts):
            f = grab(cd["path"], tt, tmp / f"{cd['n']}_{k}.jpg", 360)
            if f.exists():
                cd["frames"].append(f)


def load_words(clip: Path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    import footage
    for cand in (*filter(None, [footage.transcript_for(clip)]), base / "_ir" / (clip.name + ".transcript.json"), clip.with_name(clip.name + ".transcript.json"),
                 base / (clip.name + ".transcript.json")):
        if cand.exists():
            try:
                d = json.loads(cand.read_text(encoding="utf-8"))
                segs = d.get("segments", []) if isinstance(d, dict) else d
                return [w for s in segs for w in s.get("words", [])]
            except Exception:
                return []
    return []


removed = []
if TALK:
    by_clip = {}
    for cd in cards:
        if cd["audio"] and not cd["photo"]:
            by_clip.setdefault(cd["path"], []).append(cd)
    for clip, cs in by_clip.items():
        words = load_words(clip)
        clip_d = dur(clip)
        cs = sorted(cs, key=lambda x: float(x["in"]))
        edges = [(0.0, float(cs[0]["in"]), "開頭")]
        edges += [(float(a["out"]), float(b["in"]), "中間") for a, b in zip(cs, cs[1:])]
        edges += [(float(cs[-1]["out"]), clip_d, "結尾")]
        for a, z, where in edges:
            if z - a < 0.08:
                continue


            def gone(w):
                L = max(w["end"] - w["start"], 0.01)
                return (min(w["end"], z) - max(w["start"], a)) / L >= 0.7
            said = "".join(w["word"] for w in words if gone(w)).strip(" ,，。")
            after = next((cd["start"] for cd in cards if cd["path"] == clip and abs(float(cd["in"]) - z) < 1e-6), None)
            removed.append({"clip": clip.name, "a": a, "z": z, "len": z - a, "where": where,
                            "said": said, "at": after if after is not None else total})
src_total = sum(dur(p) for p in {cd["path"] for cd in cards if cd["audio"] and not cd["photo"]}) if TALK else 0


F1, F2, F0 = font(26), font(20), font(30)
if TALK:
    Wd = 1300
    S = Image.new("RGB", (Wd, 4000), (250, 248, 244)); d = ImageDraw.Draw(S)
    d.text((20, 16), f"剪輯預覽（口說）｜原片 {src_total:.1f} 秒 → 成品 {total:.1f} 秒｜配樂：{mname}", font=F0, fill=(24, 57, 76))
    x = 20
    for cd in cards[:8]:
        if cd["frames"]:
            im = Image.open(cd["frames"][0]); im.thumbnail((150, 260)); S.paste(im, (x, 66)); x += im.width + 8
    y = 66 + 270
    d.text((20, y), f"剪掉的地方（共 {len(removed)} 處、{sum(r['len'] for r in removed):.1f} 秒）", font=F1, fill=(180, 60, 40)); y += 40
    for i, r in enumerate(removed, 1):
        line = f"{i}. {r['where']} {r['a']:.1f}–{r['z']:.1f} 秒（{r['len']:.1f} 秒）：" + (f"「{r['said']}」" if r["said"] else "沒有講話（停頓／空白）")
        for ln in wrap(d, line, F2, Wd - 40, 2):
            d.text((20, y), ln, font=F2, fill=(60, 60, 60)); y += 28
    y += 16
    d.text((20, y), f"字幕（共 {len(texts)} 則）", font=F1, fill=(24, 57, 76)); y += 40
    colw, y0, col = (Wd - 40) // 2, y, 0
    half = (len(texts) + 1) // 2
    for i, x_ in enumerate(texts):
        if i == half:
            col, y = 1, y0
        d.text((20 + col * colw, y), wrap(d, f"{x_['start']:5.1f}  {x_['text']}", F2, colw - 20, 1)[0], font=F2, fill=(30, 30, 30)); y += 28
    S = S.crop((0, 0, Wd, max(y0 + half * 28, y) + 30))
else:
    ims = [[Image.open(f) for f in cd["frames"]] for cd in cards]
    fw = max((im.width for row in ims for im in row), default=200)
    cw, ch, per = fw * 3 + 36, 360 + 140, 2
    rows = (len(cards) + per - 1) // per
    S = Image.new("RGB", (per * cw + 16, rows * ch + 80), (250, 248, 244)); d = ImageDraw.Draw(S)
    d.text((16, 14), f"分鏡總覽｜共 {len(cards)} 刀、{total:.1f} 秒｜配樂：{mname}", font=F0, fill=(24, 57, 76))
    for k, (cd, row) in enumerate(zip(cards, ims)):
        x, y = 16 + (k % per) * cw, 70 + (k // per) * ch
        d.text((x, y), wrap(d, f"第 {cd['n']} 刀  {cd['start']:.1f}–{cd['start'] + cd['len']:.1f} 秒（{cd['len']:.1f} 秒）  {cd['clip']}", F1, cw - 24, 1)[0], font=F1, fill=(20, 20, 20))
        for j, im in enumerate(row):
            S.paste(im, (x + j * (fw + 10), y + 38))
        yy = y + 38 + 360 + 6
        if cd["note"]:
            for ln in wrap(d, "為什麼選：" + cd["note"], F2, cw - 24):
                d.text((x, yy), ln, font=F2, fill=(90, 90, 90)); yy += 26
        if cd["subs"]:
            for ln in wrap(d, "字幕：" + "／".join(s_["text"] for s_ in cd["subs"]), F2, cw - 24, 1):
                d.text((x, yy), ln, font=F2, fill=(160, 90, 0))
S.save(out / "分鏡總覽.jpg", quality=85)


proxy_ok = False
if "--no-proxy" not in sys.argv and cuts:
    W, H = (360, 640) if edl.get("orientation", "portrait") == "portrait" else (640, 360)
    any_audio = any(cd["audio"] for cd in cards)
    parts = []
    for cd, c in zip(cards, cuts):
        o = tmp / f"p{cd['n']:02d}.mp4"
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=24,format=yuv420p"
        L = cd["len"]
        if cd["photo"]:
            cmd = [FF, "-v", "error", "-y", "-loop", "1", "-t", f"{L:.3f}", "-i", str(cd["path"])]
            src_a = False
        else:
            sp = float(c.get("speed", 1) or 1)
            if sp != 1:
                vf = f"setpts=PTS/{sp}," + vf
            cmd = [FF, "-v", "error", "-y", "-ss", f"{float(c['in']):.3f}", "-t", f"{float(c['out']) - float(c['in']):.3f}", "-i", str(cd["path"])]
            src_a = cd["audio"] and sp == 1 and has_audio(cd["path"])
        if any_audio:
            if src_a:
                cmd += ["-map", "0:v:0", "-map", "0:a:0", "-af", "aresample=44100,apad", "-ac", "2"]
            else:
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v:0", "-map", "1:a"]
            cmd += ["-t", f"{L:.3f}", "-c:a", "aac", "-b:a", "96k"]
        else:
            cmd += ["-an"]
        subprocess.run(cmd + ["-vf", vf, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", str(o)], capture_output=True)
        if o.exists():
            parts.append(o)
    if parts:
        ins = sum((["-i", str(p)] for p in parts), [])
        n = len(parts)
        mp = clip_path(music["file"]) if music.get("file") else None
        has_m = bool(mp and mp.exists())
        cmd = [FF, "-v", "error", "-y"] + ins
        if has_m:
            cmd += ["-ss", str(music.get("start", 0)), "-i", str(mp)]
        if any_audio:
            fc = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a0]"
            if has_m:
                mv = float(music.get("volume", 0.12 if TALK else 0.6))
                fc += f";[{n}:a]volume={mv}[m];[a0][m]amix=inputs=2:duration=first:normalize=0[a]"
            else:
                fc += ";[a0]anull[a]"
            cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:a", "aac", "-b:a", "96k"]
        else:
            fc = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
            cmd += ["-filter_complex", fc, "-map", "[v]"]
            if has_m:
                cmd += ["-map", f"{n}:a", "-shortest", "-c:a", "aac", "-b:a", "96k"]
        subprocess.run(cmd + ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-movflags", "+faststart",
                              str(out / "試看版.mp4")], capture_output=True)
        proxy_ok = (out / "試看版.mp4").exists()


E = html.escape
if TALK:
    rem_html = "".join(f"""
<div class="rem" data-i="{i}" data-label="{E(r['where'])} {r['a']:.1f}–{r['z']:.1f} 秒">
  <div><b>{i}. {E(r['where'])}</b>　原片 {r['a']:.1f}–{r['z']:.1f} 秒（{r['len']:.1f} 秒）　成品第 {r['at']:.1f} 秒的接點</div>
  <div class="said">{('原本在講：「' + E(r['said']) + '」') if r['said'] else '沒有講話（停頓／空白）'}</div>
  <label><input type="radio" name="r{i}" value="" checked>照剪</label>
  <label><input type="radio" name="r{i}" value="留著別剪">留著別剪</label>
</div>""" for i, r in enumerate(removed, 1)) or "<p class='nosub'>這一版沒有剪掉任何地方。</p>"
    ELEMENTS = [("", "＋ 加元素"),
                ("關鍵字標色", "關鍵字標色（整句大字，重點詞變色）"),
                ("放大一個詞", "放大一個詞（句子裡把一個詞放大）"),
                ("單字爆點", "單字爆點（一兩個字放超大，像「但是」）"),
                ("劃掉換字", "劃掉換字（舊說法劃掉換新的，可加計時器）"),
                ("角落清單", "角落清單（旁邊一項一項列出來）"),
                ("圖示一排", "圖示一排（軟體、品牌圖示一個一個出現）"),
                ("整頁清單", "整頁清單（整個畫面換成清單，螢光筆畫重點）"),
                ("片頭標題", "片頭標題"),
                ("圓章＋選項", "圓章＋選項（二選一、贈品）"),
                ("角落小標籤", "角落小標籤（提醒現在在講什麼）"),
                ("地點標籤", "地點標籤"),
                ("放我的圖", "放我的圖（產品照、截圖）"),
                ("音效", "音效")]
    opts = "".join(f'<option value="{E(v)}">{E(l)}</option>' for v, l in ELEMENTS)
    sub_html = "".join(
        f'<div class="srow{" num" if any(ch.isdigit() for ch in x["text"]) else ""}" data-t="{x["start"]:.1f}"><span>{x["start"]:.1f}</span>'
        f'<input class="sub" data-old="{E(x["text"])}" value="{E(x["text"])}">'
        f'<select class="el">{opts}</select>'
        f'<input class="elmemo" placeholder="內容（可不填）" hidden><div class="elhint" hidden></div></div>' for x in texts) \
        or "<p class='nosub'>這一版沒有字幕。</p>"
    strip = "".join(f'<img src="{b64(cd["frames"][0])}" alt="">' for cd in cards[:10] if cd["frames"])
    notes = "".join(f"<li>第 {cd['n']} 段（成品 {cd['start']:.1f}–{cd['start'] + cd['len']:.1f} 秒）：{E(cd['note'])}</li>" for cd in cards if cd["note"])
    body = f"""
<p class="sum">原片 {src_total:.1f} 秒 → 成品 {total:.1f} 秒，剪掉 {sum(r['len'] for r in removed):.1f} 秒｜配樂：{E(mname)}｜這是正式輸出前的預覽，確認或修改後才會開始剪。</p>
{{VIDEO}}
<div class="frames small">{strip}</div>
<div class="all"><b>整支的調整</b>（可不填）<br>
節奏 <select id="pace"><option value="">不變</option><option>停頓再剪緊一點</option><option>放鬆一點，停頓留多一些</option></select>
　語助詞 <select id="filler"><option value="">不變</option><option>「然後」「就是」這類多剪一點</option><option>都不要剪，保留原本講話的樣子</option></select>
　配樂 <select id="mu"><option value="">不變</option><option>換一首</option><option>不要配樂</option><option>音樂大聲一點</option><option>音樂小聲一點</option></select><br>
<input id="allmemo" placeholder="其他想法" style="min-width:320px;margin-top:8px"></div>
<h2>剪掉的地方（{len(removed)} 處）</h2>{rem_html}
{('<h2>Irene 的說明</h2><ul class="notes">' + notes + '</ul>') if notes else ''}
<h2>字幕與畫面元素（{len(texts)} 則）</h2>
<p class="hint2">錯字直接改。想在哪一句加東西，就在那一句右邊選；「內容」可以不填，Irene 會照那句話幫你想，做之前會先給你看位置。<br>
一支 30–60 秒的片加 2–4 個就很夠，加太多會亂。這些元素都是「字」，長相會跟你的字幕同一套。</p>
<div class="all">強調色（整支片只用一個） <select id="elstyle"><option value="">照我平常的風格</option><option>黃</option><option>橘</option><option>青綠</option><option>薄荷綠</option><option>粉紅</option><option>白（不變色，只放大）</option></select></div>
<div class="subs">{sub_html}</div>"""
    script = """
function build(){
  const L=[];
  document.querySelectorAll('.rem').forEach(s=>{const a=s.querySelector('input[type=radio]:checked').value;s.classList.toggle('off',!!a);if(a)L.push(s.dataset.label+'：'+a);});
  document.querySelectorAll('.sub').forEach(i=>{if(i.value!==i.dataset.old)L.push('字幕「'+i.dataset.old+'」改成「'+i.value+'」')});
  let n=0;
  document.querySelectorAll('.srow').forEach(r=>{
    const el=r.querySelector('.el'),m=r.querySelector('.elmemo');if(!el)return;
    m.hidden=!el.value;r.classList.toggle('has',!!el.value);
    const h=r.querySelector('.elhint'),txt=r.querySelector('.sub').value+' '+m.value;let tip='';
    const mv=m.value.trim(),idx=[...document.querySelectorAll('.srow')].indexOf(r);
    if(el.value==='關鍵字標色'||el.value==='放大一個詞')tip='「內容」可以填你想強調的那個詞（例：剪片）；不填的話 Irene 會從這一句挑。這一句會變成大字，原本的字幕會拿掉。';
    if(el.value==='單字爆點')tip=mv.length>4?'單字爆點只放一到四個字（例：但是、結果、為什麼）。':'「內容」填要放大的那一兩個字；不填就用這一句本身（太長的話 Irene 會挑轉折的那個詞）。';
    if(el.value==='劃掉換字'&&!/[→>＞]/.test(mv))tip='請在「內容」填「舊的說法→新的說法」（例：三天→幾分鐘）。想加倒數的計時器就再寫一句（例：計時器從 72 小時跳到 4 分鐘）。';
    if((el.value==='角落清單'||el.value==='整頁清單')&&!/[、,，\/]/.test(mv))tip='請在「內容」填要列的項目，用頓號分開（例：拍攝、運鏡、剪輯）；不填的話 Irene 會從你這一段講過的項目整理。';
    if(el.value==='圖示一排')tip='記得把圖示的圖片檔一起傳給 Irene（軟體圖示、品牌標誌），Irene 不會自己上網抓。';
    if(el.value==='片頭標題'&&idx>2)tip='片頭標題通常放在最前面幾句。';
    if(el.value==='片頭標題'&&idx<=2&&!mv)tip='「內容」填標題（例：口袋裡的電影院）；想加副標就用斜線分開（例：口袋裡的電影院／Pocket 3 & 4 & 4P）。';
    if(el.value==='圓章＋選項'&&!/[\/／、]/.test(mv))tip='請在「內容」填圓章的字和選項（例：二選一：一張機票／AI 團隊一整年）。';
    if(el.value==='角落小標籤'&&!mv)tip='「內容」填標籤上的字（例：設定：紋理 -2）；不填就從這一句整理。';
    if(el.value==='地點標籤'&&!mv)tip='「內容」填地名（例：紐西蘭・瓦納卡）。';
    if(el.value==='放我的圖')tip='記得把圖片檔一起傳給 Irene（產品照、截圖都可以）。';
    h.textContent=tip;h.hidden=!tip;
    if(el.value){n++;L.push('第 '+r.dataset.t+' 秒「'+r.querySelector('.sub').value+'」加元素：'+el.value+(m.value.trim()?'，內容：'+m.value.trim():''));}
  });
  const es=document.getElementById('elstyle');if(es&&es.value&&n)L.push('強調色：'+es.value);
  [['pace','節奏'],['filler','語助詞'],['mu','配樂']].forEach(([id,n])=>{const v=document.getElementById(id).value;if(v)L.push(n+'：'+v)});
  const am=document.getElementById('allmemo').value.trim();if(am)L.push('其他：'+am);
  document.getElementById('out').value=L.length?('請照這份修改清單調整後再剪：\\n'+L.join('\\n')):'預覽沒問題，照這樣剪。';
}"""
else:
    rows_html = []
    for cd in cards:
        imgs = "".join(f'<img src="{b64(f)}" alt="">' for f in cd["frames"])
        subs = "".join(f'<input class="sub" data-old="{E(s_["text"])}" value="{E(s_["text"])}">' for s_ in cd["subs"]) or '<span class="nosub">這段沒有字幕</span>'
        tags = ("<span class='tag'>保留現場聲音</span>" if cd["audio"] else "") + (f"<span class='tag'>速度 {cd['speed']}</span>" if cd["speed"] != 1 else "")
        rows_html.append(f"""
<section class="cut" data-n="{cd['n']}">
  <div class="head"><b>第 {cd['n']} 刀</b><span>{cd['start']:.1f}–{cd['start'] + cd['len']:.1f} 秒・長 {cd['len']:.1f} 秒</span><span class="clip">{E(cd['clip'])}（原片 {cd['in']}–{cd['out']} 秒）</span>{tags}</div>
  <div class="frames">{imgs}</div>
  <p class="note">{('為什麼選這段：' + E(cd['note'])) if cd['note'] else ''}</p>
  <div class="subs">{subs}</div>
  <div class="acts">
    <label><input type="radio" name="a{cd['n']}" value="" checked>保留</label>
    <label><input type="radio" name="a{cd['n']}" value="拿掉">拿掉</label>
    <label><input type="radio" name="a{cd['n']}" value="短一點">短一點</label>
    <label><input type="radio" name="a{cd['n']}" value="長一點">長一點</label>
    <label><input type="radio" name="a{cd['n']}" value="換成別的畫面">換掉</label>
    <input class="memo" placeholder="想補充的話（可不填）">
  </div>
</section>""")
    body = f"""
<p class="sum">共 {len(cards)} 刀、{total:.1f} 秒｜配樂：{E(mname)}｜這是正式輸出前的預覽，確認或修改後才會開始剪。</p>
{{VIDEO}}
<div class="all"><b>整支的調整</b>（可不填）<br>
配樂 <select id="mu"><option value="">不變</option><option>換一首</option><option>不要配樂</option></select>
　總長 <select id="len"><option value="">不變</option><option>再短一點</option><option>再長一點</option></select>
　<input id="allmemo" placeholder="其他想法" style="min-width:220px"></div>
{''.join(rows_html)}"""
    script = """
function build(){
  const L=[];
  document.querySelectorAll('.cut').forEach(s=>{
    const n=s.dataset.n,a=s.querySelector('input[type=radio]:checked').value,m=s.querySelector('.memo').value.trim();
    s.classList.toggle('off',a==='拿掉');
    if(a||m)L.push('第'+n+'刀：'+[a,m].filter(Boolean).join('，'));
    s.querySelectorAll('.sub').forEach(i=>{if(i.value!==i.dataset.old)L.push('第'+n+'刀字幕「'+i.dataset.old+'」改成「'+i.value+'」')});
  });
  const mu=document.getElementById('mu').value,le=document.getElementById('len').value,am=document.getElementById('allmemo').value.trim();
  if(mu)L.push('配樂：'+mu);if(le)L.push('總長：'+le);if(am)L.push('其他：'+am);
  document.getElementById('out').value=L.length?('請照這份修改清單調整後再剪：\\n'+L.join('\\n')):'預覽沒問題，照這樣剪。';
}"""

video = ('<video controls playsinline src="試看版.mp4"></video><p class="hint">低畫質試看：'
         + ('聽聽看每個接點順不順；' if TALK else '只看順序、長度和配樂；') + '字幕與特效正式輸出才會加上。</p>') if proxy_ok else ""
page = f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>剪輯預覽</title><style>
:root{{--ink:#18394c;--line:#e3ddd3;--bg:#f7f4ee;--acc:#f5c518}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:#222;font:16px/1.6 -apple-system,"PingFang TC","Microsoft JhengHei",sans-serif}}
main{{max-width:880px;margin:0 auto;padding:20px 16px 130px}}
h1{{font-size:26px;color:var(--ink);margin:8px 0 2px}}h2{{font-size:19px;color:var(--ink);margin:22px 0 8px}}.sum{{color:#555;margin:0 0 14px}}
video{{width:240px;border-radius:10px;background:#000;display:block}}.hint{{color:#777;font-size:14px;margin:6px 0 18px}}
.cut,.rem,.all{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin:0 0 12px}}
.cut.off,.rem.off{{opacity:.5}}.head{{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:baseline}}.head b{{font-size:19px;color:var(--ink)}}
.head span{{color:#555;font-size:14px}}.tag{{background:#eef3f6;border-radius:99px;padding:0 9px}}
.frames{{display:flex;gap:6px;overflow-x:auto;margin:10px 0 6px}}.frames img{{height:220px;border-radius:6px}}.frames.small img{{height:130px}}
.note{{margin:4px 0;color:#666;font-size:14px}}.said{{color:#8a4b00;margin:4px 0 6px}}.rem label{{margin-right:16px;cursor:pointer}}
.notes{{color:#555;font-size:15px;padding-left:20px}}
.sub{{display:block;width:100%;font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:8px;margin:4px 0}}
.srow{{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;padding:2px 6px;border-radius:8px}}.srow.has{{background:#fff6d6}}.srow.num span::after{{content:"＃";color:#d08a00;margin-left:2px}}
.srow span{{width:44px;color:#999;font-size:13px;text-align:right}}.srow .sub{{flex:1;min-width:150px;width:auto;margin:2px 0}}
.srow select,.srow .elmemo{{font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:#fff}}
.srow .el{{width:128px;flex:none;color:#18394c}}.srow .elmemo{{flex:1 1 100%;margin-left:52px}}.hint2{{color:#666;font-size:14px;margin:0 0 10px}}
.elhint{{flex:1 1 100%;margin-left:52px;color:#a8580a;font-size:13px;line-height:1.5}}
.nosub{{color:#aaa;font-size:14px}}
.acts{{display:flex;flex-wrap:wrap;gap:6px 14px;margin-top:8px;align-items:center}}.acts label{{cursor:pointer}}
.memo{{flex:1;min-width:180px;font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px}}
.all input,.all select{{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:8px}}
footer{{position:fixed;left:0;right:0;bottom:0;background:var(--ink);color:#fff;padding:10px 16px}}
footer div{{max-width:880px;margin:0 auto;display:flex;gap:10px;align-items:center}}
footer textarea{{flex:1;height:58px;font:14px/1.4 inherit;border-radius:8px;border:0;padding:6px 8px}}
footer button{{background:var(--acc);border:0;border-radius:8px;padding:12px 16px;font:inherit;font-weight:700;color:var(--ink);cursor:pointer}}
</style></head><body><main>
<h1>剪輯預覽</h1>
{body.replace("{VIDEO}", video)}
</main>
<footer><div><textarea id="out" readonly></textarea><button id="cp">複製修改清單</button></div></footer>
<script>{script}
document.addEventListener('input',build);document.addEventListener('change',build);build();
document.getElementById('cp').onclick=()=>{{const t=document.getElementById('out');t.select();navigator.clipboard&&navigator.clipboard.writeText(t.value);document.execCommand('copy');document.getElementById('cp').textContent='已複製，貼回給 Irene';}};
</script></body></html>"""
(out / "分鏡預覽.html").write_text(page, encoding="utf-8")
print(("口說型預覽｜" if TALK else "畫面型預覽｜") + f"共 {len(cards)} 刀、{total:.1f} 秒" + (f"｜剪掉 {len(removed)} 處" if TALK else ""))
print("分鏡總覽圖:", out / "分鏡總覽.jpg")
print("試看版:", (out / "試看版.mp4") if proxy_ok else "沒有產生")
print("預覽頁:", out / "分鏡預覽.html")


"""Word／PDF 腳本轉文字。
Word 不靠額外套件（直接讀 docx 裡的 XML）；PDF 要 pymupdf。
- 段落、表格照原本順序；表格每一列寫成「欄名：內容 ｜ 欄名：內容」，影部／聲部不會混在一起。
- 圖片存到 out_dir/圖片/，在原位置留「［參考圖3：完整路徑］」，背景 AI 用 Read 打開看。
  這些圖只是參考（解析度低）：看懂要什麼畫面就好，不直接放進成片；真的要用就重製。
- 影片：內嵌的存到 out_dir/影片/，連結留「［影片連結：網址］」；一般網址留「［連結：網址］」。
用法：~/diandian-muse/py docx_script.py 腳本.docx|腳本.pdf [輸出資料夾]
"""
import html
import io
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".avi", ".wmv", ".webm", ".mkv", ".mpg", ".mpeg"}
VIDEO_HOST = re.compile(r"youtu\.?be|vimeo|tiktok|instagram\.com/reel|facebook\.com/.*/videos|fb\.watch|\.(mp4|mov|m4v|webm)(\?|$)", re.I)
NOTE = ("［參考圖］是客戶放的示意圖，解析度低：看懂要什麼畫面就好，不直接放進成片；"
        "真的要用那張圖，要重製（重拍、找素材、或本機重做），不能直接拿來用。")


def _link(url):
    return f"［影片連結：{url}］" if VIDEO_HOST.search(url) else f"［連結：{url}］"


def _head(kind, n_img, n_vid, saved):
    bits = []
    if n_img:
        bits.append(f"{n_img} 張參考圖（位置標成［參考圖N］" + ("，用 Read 打開路徑就看得到）" if saved else "）"))
    if n_vid:
        bits.append(f"{n_vid} 支影片（［影片N］或［影片連結］）")
    return (f"（這份 {kind} 有" + "、".join(bits) + "。" + NOTE + "）\n\n") if bits else ""


def _rels(z):
    try:
        x = z.read("word/_rels/document.xml.rels").decode("utf-8", "ignore")
    except KeyError:
        return {}
    out = {}
    for m in re.finditer(r"<Relationship\b[^>]*>", x):
        tag = m.group(0)
        i = re.search(r'Id="([^"]+)"', tag)
        t = re.search(r'Target="([^"]+)"', tag)
        if i and t:
            out[i.group(1)] = t.group(1)
    return out


def _top(xml, tag):
    """只取最外層的 <w:tr>／<w:tc>"""
    out, depth, start = [], 0, None
    for m in re.finditer(r"<w:tbl[ >]|</w:tbl>|<%s[ >]|</%s>" % (tag, tag), xml):
        g = m.group(0)
        if g.startswith("<w:tbl"):
            depth += 1
        elif g == "</w:tbl>":
            depth -= 1
        elif g.startswith("</"):
            if depth == 0 and start is not None:
                out.append(xml[start:m.end()])
                start = None
        elif depth == 0 and start is None:
            start = m.start()
    return out


def _save(d, name, b):
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_bytes(b)
    return p


def convert(src, out_dir=None, data=None):
    """回傳 Markdown 文字。out_dir 給了才存圖片；沒給就只留「［圖N］」記號。"""
    z = zipfile.ZipFile(io.BytesIO(data) if data is not None else str(src))
    x = z.read("word/document.xml").decode("utf-8", "ignore")
    rels = _rels(z)
    img_dir = Path(out_dir).resolve() / "圖片" if out_dir else None
    stem = Path(src).stem if src else "腳本"
    n_img = [0]
    n_vid = [0]
    saved = {}

    def media(rid, link=False):
        """r:embed 圖片／影片；r:link 外部影片網址"""
        tgt = rels.get(rid) or ""
        if link or re.match(r"https?://", tgt):
            if not tgt:
                return ""
            n_vid[0] += 1 if VIDEO_HOST.search(tgt) else 0
            return _link(tgt)
        if PurePosixPath(tgt).suffix.lower() in VIDEO_EXT:
            if rid in saved:
                return saved[rid]
            n_vid[0] += 1
            k = n_vid[0]
            mark = f"［影片{k}］"
            if img_dir is not None:
                try:
                    name = str(PurePosixPath("word") / tgt).replace("word/../", "")
                    p = _save(img_dir.parent / "影片", f"{stem}_影片{k:02d}{PurePosixPath(tgt).suffix.lower()}", z.read(name))
                    mark = f"［影片{k}：{p}］"
                except KeyError:
                    pass
            saved[rid] = mark
            return mark
        return image(rid)

    def image(rid):
        if rid in saved:
            return saved[rid]
        n_img[0] += 1
        k = n_img[0]
        tgt = rels.get(rid)
        mark = f"［參考圖{k}］"
        if tgt and img_dir is not None:
            name = str(PurePosixPath("word") / tgt) if not tgt.startswith("/") else tgt.lstrip("/")
            name = str(PurePosixPath(name)).replace("word/../", "")
            try:
                b = z.read(name)
                img_dir.mkdir(parents=True, exist_ok=True)
                p = img_dir / f"{stem}_圖{k:02d}{PurePosixPath(name).suffix.lower()}"
                p.write_bytes(b)
                mark = f"［參考圖{k}：{p}］"
            except KeyError:
                pass
        saved[rid] = mark
        return mark

    def para_text(p):
        out = []
        for m in re.finditer(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>|<w:tab/>|<w:br/>|r:embed=\"([^\"]+)\"|<v:imagedata[^>]*r:id=\"([^\"]+)\"|r:link=\"([^\"]+)\"|<w:hyperlink[^>]*r:id=\"([^\"]+)\"", p, re.S):
            if m.group(1) is not None:
                out.append(html.unescape(m.group(1)))
            elif m.group(2) or m.group(3):
                out.append(media(m.group(2) or m.group(3)))
            elif m.group(4) or m.group(5):
                out.append(media(m.group(4) or m.group(5), link=True))
            elif m.group(0) == "<w:tab/>":
                out.append(" ")
            else:
                out.append("\n")
        return "".join(out).strip()

    def cell_text(c):
        ps = [para_text(p) for p in re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", c, re.S)]
        return "／".join(t.replace("\n", "／") for t in ps if t)

    body = re.search(r"<w:body>(.*)</w:body>", x, re.S)
    body = body.group(1) if body else x
    lines = []
    pos = 0

    tok = re.compile(r"<w:tbl>|<w:tbl\s|<w:p[ >]|<w:p/>")
    while True:
        m = tok.search(body, pos)
        if not m:
            break
        if m.group(0).startswith("<w:tbl"):
            depth, i = 0, m.start()
            for t in re.finditer(r"<w:tbl[ >]|</w:tbl>", body[m.start():]):
                depth += 1 if t.group(0) != "</w:tbl>" else -1
                if depth == 0:
                    i = m.start() + t.end()
                    break
            tbl = body[m.start():i]
            inner = tbl[tbl.index(">") + 1:tbl.rindex("</w:tbl>")]
            rows = _top(inner, "w:tr")
            grid = [[cell_text(c) for c in _top(r[r.index(">") + 1:r.rindex("</w:tr>")], "w:tc")] for r in rows]
            head = grid[0] if grid else []

            use_head = sum(1 for h in head if h) >= 2 and all(len(h) <= 12 and "［" not in h for h in head)
            lines.append("")
            lines.append("【表格】" + ("欄位：" + " ｜ ".join(h for h in head if h) if use_head else ""))
            for r in (grid[1:] if use_head else grid):
                if not any(r):
                    continue
                if use_head:
                    cells = [f"{head[j] if j < len(head) and head[j] else '欄' + str(j + 1)}：{v}" for j, v in enumerate(r) if v]
                else:
                    cells = [v for v in r if v]
                lines.append("・" + " ｜ ".join(cells))
            lines.append("")
            pos = i
        else:
            e = body.find("</w:p>", m.start())
            e = len(body) if e < 0 else e + 6
            if m.group(0) == "<w:p/>":
                e = m.end()
            t = para_text(body[m.start():e])
            lines.append(t)
            pos = e
    txt = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    for u in dict.fromkeys(re.findall(r'<wp15:webVideoPr[^>]*\bsrc="([^"]+)"', x)):
        n_vid[0] += 1
        txt += "\n" + _link(html.unescape(u))
    return _head("Word", n_img[0], n_vid[0], img_dir is not None) + txt


def convert_pdf(src, out_dir=None, data=None):
    """PDF：每頁照上到下排；表格用 find_tables 分欄；圖片、內嵌影片、連結放回原位置。"""
    try:
        import pymupdf
    except Exception:
        import fitz as pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf") if data is not None else pymupdf.open(str(src))
    base = Path(out_dir).resolve() if out_dir else None
    stem = Path(src).stem if src else "腳本"
    n_img, n_vid = 0, 0
    done_x = {}
    lines = []

    def inside(b, r):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return r[0] - 2 <= cx <= r[2] + 2 and r[1] - 2 <= cy <= r[3] + 2

    for pno, page in enumerate(doc, 1):
        items = []

        marks = []
        for info in page.get_image_info(xrefs=True):
            b = info["bbox"]
            if (b[2] - b[0]) < 24 or (b[3] - b[1]) < 24:
                continue
            x = info.get("xref") or 0
            if x in done_x:
                mk = done_x[x]
            else:
                n_img += 1
                mk = f"［參考圖{n_img}］"
                if base is not None and x:
                    try:
                        im = doc.extract_image(x)
                        p = _save(base / "圖片", f"{stem}_圖{n_img:02d}.{im.get('ext', 'png')}", im["image"])
                        mk = f"［參考圖{n_img}：{p}］"
                    except Exception:
                        pass
                done_x[x] = mk
            marks.append((b, mk))

        for a in page.annots() or []:
            try:
                fi = a.file_info if a.type[0] == pymupdf.PDF_ANNOT_FILE_ATTACHMENT else None
            except Exception:
                fi = None
            nm = (fi or {}).get("filename", "")
            if nm and Path(nm).suffix.lower() in VIDEO_EXT:
                n_vid += 1
                mk = f"［影片{n_vid}］"
                if base is not None:
                    try:
                        mk = f"［影片{n_vid}：{_save(base / '影片', f'{stem}_影片{n_vid:02d}{Path(nm).suffix.lower()}', a.get_file())}］"
                    except Exception:
                        pass
                marks.append((tuple(a.rect), mk))
        for ln in page.get_links():
            u = ln.get("uri")
            if u:
                n_vid += 1 if VIDEO_HOST.search(u) else 0
                marks.append((tuple(ln["from"]), _link(u)))

        tabs = []
        try:
            tabs = page.find_tables().tables
        except Exception:
            pass
        used = []
        for t in tabs:
            r = tuple(t.bbox)
            used.append(r)
            grid = []
            for row in t.rows:
                cells = []
                for c in row.cells:
                    if c is None:
                        cells.append("")
                        continue
                    tx = page.get_textbox(c).strip().replace("\n", "／")
                    tx += "".join(mk for b, mk in marks if inside(b, c))
                    cells.append(tx)
                grid.append(cells)
            head = grid[0] if grid else []
            use_head = sum(1 for h in head if h) >= 2 and all(len(h) <= 12 and "［" not in h for h in head)
            out = ["", "【表格】" + ("欄位：" + " ｜ ".join(h for h in head if h) if use_head else "")]
            for row in (grid[1:] if use_head else grid):
                if not any(row):
                    continue
                if use_head:
                    out.append("・" + " ｜ ".join(f"{head[j] if j < len(head) and head[j] else '欄' + str(j + 1)}：{v}" for j, v in enumerate(row) if v))
                else:
                    out.append("・" + " ｜ ".join(v for v in row if v))
            items.append((r[1], r[0], "\n".join(out + [""])))

        for b in page.get_text("blocks"):
            if b[6] != 0 or any(inside(b[:4], r) for r in used):
                continue
            t = b[4].strip()
            if t:
                items.append((b[1], b[0], t))
        for b, mk in marks:
            if not any(inside(b, r) for r in used):
                items.append((b[1], b[0], mk))
        items.sort(key=lambda i: (round(i[0] / 6), i[1]))
        head = f"（第 {pno} 頁）" if len(doc) > 1 else ""
        if base is not None:
            try:
                pp = base / "頁面" / f"{stem}_第{pno:02d}頁.png"
                pp.parent.mkdir(parents=True, exist_ok=True)
                page.get_pixmap(dpi=80).save(str(pp))
                head += f"［第 {pno} 頁整頁參考圖：{pp}］"
            except Exception:
                pass
        if head:
            lines.append(head)
        lines += [i[2] for i in items]

    try:
        for nm in doc.embfile_names():
            fn = doc.embfile_info(nm).get("filename") or nm
            if Path(fn).suffix.lower() in VIDEO_EXT:
                n_vid += 1
                mk = f"［影片{n_vid}］"
                if base is not None:
                    mk = f"［影片{n_vid}：{_save(base / '影片', f'{stem}_影片{n_vid:02d}{Path(fn).suffix.lower()}', doc.embfile_get(nm))}］"
                lines.append(mk)
    except Exception:
        pass
    txt = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return _head("PDF", n_img, n_vid, base is not None) + txt


def convert_any(src, out_dir=None, data=None):
    return (convert_pdf if str(src).lower().endswith(".pdf") else convert)(src, out_dir, data)


def convert_to(src, out_dir):
    """轉好存成 out_dir/<檔名>.md，回傳 md 路徑。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / (Path(src).stem + ".md")
    md.write_text(convert_any(src, out_dir), encoding="utf-8")
    return md


if __name__ == "__main__":
    src = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else src.parent / "_ir" / "腳本轉檔"
    print(convert_to(src, out))

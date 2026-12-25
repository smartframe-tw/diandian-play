#!/usr/bin/env python3

"""點點剪｜資料來源核對：AI 上網查的東西剪之前要確認，不靠 AI 自己說「查過了」。

讀腳本最後的「【資料來源】」，一行一筆「・事實（來源：媒體 網址）」，程式逐筆打開網址：
  ✅ 找得到：頁面打得開，事實裡的關鍵字、數字在頁面上對得上
  ⚠️ 對不太上：頁面打得開，但只對上一部分（可能是 AI 轉述過頭、或寫錯）
  ❌ 找不到／打不開：網址打不開，或頁面裡找不到這件事（AI 可能編的）
  ⚠️ 沒附網址
每筆附上頁面裡最像的一句（摘句），用戶可以自己對。

也能核對素材清單（_ir/審查/素材清單.json）裡每張圖的來源網址打不打得開：check_urls()。

用法：~/diandian-muse/py source_check.py <腳本.md> [--json 輸出檔]
"""
import html
import json
import os
import re
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
URL_RE = re.compile(r"https?://[^\s（）()<>「」，。、；]+")
STOP = set("的了是在和與及或也都就而但被把對於從為以這那有個一不人們中上下來去說到會要可能已經")


def browsers():
    import chrome
    if chrome.path():
        yield chrome.path()


def headless_dom(url, wait_ms=12000):
    """要跑 JS 才有內容的頁面（脆、部分新聞網）：用電腦內建的 Edge／Chrome 開。"""
    for b in browsers():
        try:
            r = subprocess.run([b, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", f"--virtual-time-budget={wait_ms}", "--dump-dom", url],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.stdout and len(r.stdout) > 500:
                return r.stdout
        except Exception:
            continue
    return ""


def youtube_text(url):
    """YouTube 影片：標題＋說明＋字幕（含自動字幕）當成頁面內容來核對，不下載影片。"""
    import tempfile
    ytd = shutil.which("yt-dlp")
    cmd = [ytd] if ytd else [sys.executable, "-m", "yt_dlp"]
    with tempfile.TemporaryDirectory() as td:
        try:
            r = subprocess.run(cmd + ["--skip-download", "--no-playlist", "--write-subs", "--write-auto-subs", "--sub-langs", "zh-TW,zh-Hant,zh,zh-Hans,zh.*",
                                      "--sub-format", "vtt", "--encoding", "utf-8", "--print", "%(title)s\n%(channel)s\n%(description)s",
                                      "--no-simulate", "-o", str(Path(td) / "s.%(ext)s"), url],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            return "", str(e)[:80]
        subs = ""
        for v in sorted(Path(td).glob("*.vtt"))[:1]:
            lines = [l for l in v.read_text(encoding="utf-8", errors="replace").splitlines()
                     if l.strip() and "-->" not in l and not l.startswith(("WEBVTT", "Kind:", "Language:"))]
            subs = "。".join(dict.fromkeys(re.sub(r"<[^>]+>", "", l).strip() for l in lines))
        txt = (r.stdout or "") + "\n" + subs
        return (f"<p>{html.escape(txt)}</p>" if txt.strip() else ""), ("" if txt.strip() else "影片讀不到（可能私人或已刪除）")


def fetch(url):
    """回傳 (網頁 HTML, 錯誤說明)。先用一般下載，內容太少或被擋再用無頭瀏覽器。"""
    if re.search(r"(youtube\.com|youtu\.be)/", url):
        return youtube_text(url)
    raw, err = "", ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read(6_000_000)
            cs = r.headers.get_content_charset() or (re.search(rb'charset=["\']?([\w-]+)', data[:3000]) or [None, b"utf-8"])[1].decode()
            raw = data.decode(cs, errors="replace")
    except Exception as e:
        err = str(getattr(e, "code", "") or getattr(e, "reason", "") or e)[:80]
    if len(text_of(raw)) < 300:
        dom = headless_dom(url)
        if len(text_of(dom)) > len(text_of(raw)):
            raw, err = dom, ""
    return raw, (err if not raw else "")


def text_of(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", h or "")
    metas = " ".join(re.findall(r'(?is)<meta[^>]+(?:name|property)=["\'](?:og:title|og:description|description|twitter:description)["\'][^>]+content=["\']([^"\']+)', h))
    t = html.unescape(re.sub(r"(?s)<[^>]+>", " ", h)) + " " + html.unescape(metas)
    return re.sub(r"\s+", " ", t)


def norm(s):
    return re.sub(r"[\s\W_]+", "", (s or "").replace("臺", "台")).lower()


def keys_of(fact):
    """事實裡要對的關鍵：數字（年份、金額、人數）、英文詞、中文雙字詞。"""
    f = norm(fact)
    nums = set(re.findall(r"\d{2,}", f))
    words = set(re.findall(r"[a-z]{3,}", f))
    cjk = re.sub(r"[^\u4e00-\u9fff]", "|", f)
    bi = {c[i:i + 2] for c in cjk.split("|") for i in range(len(c) - 1) if not (set(c[i:i + 2]) <= STOP)}
    return nums, words, bi


def best_quote(text, bi, nums):
    """頁面裡跟事實最像的一句，給人自己對。"""
    best, score = "", 0
    for s in re.split(r"(?<=[。！？!?；;])|\s{2,}", text):
        s = s.strip()
        if not 8 <= len(s) <= 400:
            continue
        n = norm(s)
        sc = sum(b in n for b in bi) + 2 * sum(x in n for x in nums)
        if sc > score:
            best, score = s, sc
    return (best[:90] + "…") if len(best) > 90 else best


def judge(fact, page_html):
    text = text_of(page_html)
    t = norm(text)
    nums, words, bi = keys_of(fact)
    if not bi and not nums and not words:
        return "⚠️", "這筆沒寫清楚是什麼事", ""
    miss_n = [x for x in nums if x not in t]

    f = norm(fact)
    cov = [False] * len(f)
    i = 0
    while i < len(f):
        j = i + 2
        while j <= len(f) and f[i:j] in t:
            j += 1
        if j - 1 - i >= 2:
            for k in range(i, j - 1):
                cov[k] = True
            i = j - 1
        else:
            i += 1
    core = [k for k, c in enumerate(f) if c not in STOP]
    score = sum(cov[k] for k in core) / len(core) if core else 0
    runs, cur = [], ""
    for k, c in enumerate(f):
        if not cov[k] and "一" <= c <= "鿿" and c not in STOP:
            cur += c
        else:
            if len(cur) >= 2:
                runs.append(cur)
            cur = ""
    if len(cur) >= 2:
        runs.append(cur)
    quote = best_quote(text, bi, nums)
    lack = [*sorted(miss_n), *runs][:4]
    lack_s = f"，頁面上找不到「{'」「'.join(lack)}」" if lack else ""
    if score >= 0.8 and not miss_n:
        return "✅", "頁面上對得上", quote
    if score >= 0.5 and not (miss_n and score < 0.7):
        return "⚠️", "只對上一部分" + lack_s + "，請點開確認", quote
    return "❌", "頁面裡找不到這件事（可能是 AI 編的或網址放錯）" + lack_s + "，請點開確認", quote


def parse_sources(script):
    """抓「【資料來源】」後面每一行（到下一個【】段落或結尾）。"""
    m = re.search(r"【\s*資料來源\s*】(.*?)(?=\n\s*【|\Z)", script or "", re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        line = line.strip().lstrip("・-*•").strip()
        if len(line) < 4:
            continue
        urls = [u.rstrip(".)）」』") for u in URL_RE.findall(line)]
        fact = re.sub(r"[（(]\s*來源[:：].*$", "", URL_RE.sub("", line)).strip(" ，,：:（()）")
        out.append({"fact": fact or line, "line": line, "url": urls[0] if urls else ""})
    return out


def check_one(s):
    if not s["url"]:
        return {**s, "status": "⚠️", "why": "沒附網址，沒辦法核對", "quote": ""}
    page, err = fetch(s["url"])
    if not page:
        return {**s, "status": "❌", "why": f"網址打不開（{err or '沒有回應'}）", "quote": ""}
    st, why, q = judge(s["fact"], page)
    return {**s, "status": st, "why": why, "quote": q}


def check_script(script):
    src = parse_sources(script)
    with ThreadPoolExecutor(6) as ex:
        return list(ex.map(check_one, src))


def check_urls(urls):
    """素材清單的來源網址：只看打不打得開。回傳 {網址: (True/False, 說明)}"""
    def one(u):
        if not u or not u.startswith("http"):
            return u, (False, "沒附來源網址")
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                return u, (r.status < 400, "打得開")
        except Exception as e:
            code = getattr(e, "code", None)
            if code in (401, 403, 429):
                return u, (True, "網站擋程式讀取，請自己點開看")
            return u, (False, f"打不開（{code or getattr(e, 'reason', e)}）")
    with ThreadPoolExecutor(6) as ex:
        return dict(ex.map(one, set(urls)))


if __name__ == "__main__":
    for _st in (sys.stdout, sys.stderr):
        try:
            _st.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    res = check_script(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in res:
        print(r["status"], r["fact"][:50], "|", r["url"], "|", r["why"], "|", r["quote"][:60])

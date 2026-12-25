#!/usr/bin/env python3

"""點點剪｜參考資料網址錄影：用戶貼的參考資料網址，
程式一個一個打開、拿掉網頁廣告，標題先停 2.5 秒再慢慢往下滑，錄成 1920×1080 影片，剪片時穿插在畫面上，
證明「真的有這些資料」。程式做，不靠 AI 記得去錄。

每個網址存：
  網頁_NN_網站.mp4   ＝捲動錄影（約 8～12 秒，沒有聲音）；剪的時候整段或截一段用，不要再自己加推近
  網頁_NN_網站.png   ＝第一個畫面（給用戶確認素材時看）

用法：~/diandian-muse/py url_shots.py <輸出資料夾> <網址1> [<網址2> ...]
  網址裡列了很多個網站（例如整理頁），要把列出的每個網站網址都找出來、各自給這支錄，不要只錄整理頁。
"""
import asyncio
import html
import os
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def browser():
    import chrome
    return chrome.path()


def site_name(url):
    h = urlparse(url).netloc.lower()
    return re.sub(r"^(www\.|m\.)", "", h)


def page_title(url):
    if "youtube.com" in url or "youtu.be" in url:
        try:
            import json
            from urllib.parse import quote
            d = json.loads(urllib.request.urlopen(f"https://www.youtube.com/oembed?url={quote(url, safe='')}&format=json", timeout=10).read())
            return f"{d.get('author_name', '')} YouTube｜{d.get('title', '')}"[:80]
        except Exception:
            pass
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"})
        raw = urllib.request.urlopen(req, timeout=12).read(300000).decode("utf-8", "ignore")
        m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
        return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:80] if m else ""
    except Exception:
        return ""


def shot(url, out, w, h):
    b = browser()
    if not b:
        return False
    prof = tempfile.mkdtemp(prefix="ddshot_")
    try:
        subprocess.run([b, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--hide-scrollbars", "--mute-audio", "--no-first-run",
                        f"--user-data-dir={prof}", f"--user-agent={UA}", "--lang=zh-TW", f"--window-size={w},{h}", "--force-device-scale-factor=1.5",
                        "--virtual-time-budget=9000", f"--screenshot={out}", url],
                       capture_output=True, timeout=60)
    except Exception:
        return False
    return Path(out).is_file() and Path(out).stat().st_size > 15000


AD_JS = r"""
(() => {
  const AD = /(^|[\s_-])(ad|ads|adv|advert|advertisement|adsbygoogle|adslot|ad-slot|ad-container|adbox|gpt|dfp|taboola|outbrain|sponsor|sponsored|promo|banner-ad|popup|modal|cookie|consent|gdpr|subscribe|newsletter)([\s_-]|$)/i;
  const AD_SRC = /doubleclick|googlesyndication|adservice|amazon-adsystem|taboola|outbrain|criteo|adnxs|teads|popin|aotter|onead|innity|clickforce|vm5|scupio|appier/i;
  const kill = el => { try { el.remove(); } catch (e) {} };
  document.querySelectorAll('ins.adsbygoogle,[id^="google_ads"],[id^="div-gpt-ad"],[data-ad],[data-ad-slot],[data-google-query-id],[aria-label*="廣告"],[aria-label*="Advertisement"]').forEach(kill);
  document.querySelectorAll('iframe').forEach(f => { if (AD_SRC.test(f.src || '') || !/youtube|vimeo/.test(f.src || '')) kill(f); });
  document.querySelectorAll('div,section,aside,span,a,figure').forEach(el => {
    const c = (typeof el.className === 'string' ? el.className : '') + ' ' + (el.id || '');
    if (AD.test(c) || /donat|support(?!ed)|sponsor|subscri|newsletter|appdownload|download-?app|fixedad|related|recommend|comment/i.test(c)) kill(el);
  });
  document.querySelectorAll('div,section,aside,p,span').forEach(el => {
    const t = (el.innerText || '').trim();
    if (/^(廣告|贊助|AD|Advertisement|Sponsored|推薦閱讀廣告)$/i.test(t) && el.parentElement && el.parentElement.offsetHeight < 700) kill(el.parentElement);
  });
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed' || cs.position === 'sticky') {
      const r = el.getBoundingClientRect();
      if (!(r.top <= 0 && r.height < 110 && cs.position !== 'fixed') ) kill(el);   // 留一般的頂端選單（sticky），浮動廣告、彈窗、cookie 條拿掉
    }
  }
  // 標準廣告尺寸（728x90、300x250、970x250…）的圖片、連結、框，連同只包它的外框一起拿掉
  const SIZES = [[728,90],[970,90],[970,250],[300,250],[336,280],[300,600],[160,600],[120,600],[320,50],[320,100],[300,100],[468,60],[250,250],[200,200],[980,120],[1200,250],[640,150]];
  const isAdSize = (w, h) => SIZES.some(([W, H]) => Math.abs(w - W) <= 8 && Math.abs(h - H) <= 8);
  document.querySelectorAll('img,iframe,a,div,ins,canvas,video').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 100 && isAdSize(Math.round(r.width), Math.round(r.height)) && !el.closest('article p, h1')) {
      let t = el;
      while (t.parentElement && t.parentElement !== document.body && t.parentElement.children.length === 1) t = t.parentElement;
      kill(t);
    }
  });
  document.querySelectorAll('img').forEach(im => { if (AD_SRC.test(im.src || '') || /\/(ads?|banners?|adv)\//i.test(im.src || '')) kill(im.closest('a') || im); });
  if (!window.__ddObs) {   // 之後才插進來的廣告也拿掉
    window.__ddObs = new MutationObserver(() => { clearTimeout(window.__ddT); window.__ddT = setTimeout(() => { try { document.querySelectorAll('ins.adsbygoogle,[id^="google_ads"],[id^="div-gpt-ad"],iframe').forEach(e => { if (!/youtube|vimeo/.test(e.src || '')) kill(e); }); } catch (e) {} }, 50); });
    window.__ddObs.observe(document.body, { childList: true, subtree: true });
  }
  document.documentElement.style.overflow = 'auto'; document.body.style.overflow = 'auto';
  document.documentElement.style.scrollBehavior = 'auto';
  return Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);
})()
"""

END_JS = r"""
(() => {   // 只留文章：找段落文字最多的區塊，旁邊欄位、廣告列、頁尾藏起來（網站名稱那列留著當證明），回傳文章底部位置
  let best = window.__ddMain || null;
  if (!best) {
    let score = 0;
    for (const el of document.querySelectorAll('article,main,section,div')) {
      const r = el.getBoundingClientRect();
      if (r.width < 300) continue;
      let t = 0; el.querySelectorAll('p').forEach(p => t += (p.innerText || '').length);
      const s = t - r.height * 0.3;
      if (s > score) { score = s; best = el; }
    }
    if (!best || score < 150) return -1;
    window.__ddMain = best;
    const h1 = document.querySelector('h1');
    if (h1 && !best.contains(h1)) {   // 標題在文章區塊外面：往上找同時包住標題和內文的那層
      let a = best; while (a && !a.contains(h1)) a = a.parentElement;
      if (a && a !== document.body && a.getBoundingClientRect().height < best.getBoundingClientRect().height + 1500) best = window.__ddMain = a;
    }
    const keep = el => el.tagName === 'HEADER' || !!el.querySelector('img[src*="logo" i],img[alt*="logo" i],[class*="logo" i] img,svg[class*="logo" i]') && el.getBoundingClientRect().height < 220;
    let a = best;
    while (a && a.parentElement && a !== document.body) {
      for (const sib of a.parentElement.children) {
        if (sib !== a && !keep(sib) && !['SCRIPT','STYLE','LINK'].includes(sib.tagName)) sib.style.setProperty('display', 'none', 'important');
      }
      a = a.parentElement;
    }
    best.style.setProperty('margin-left', 'auto', 'important');
    best.style.setProperty('margin-right', 'auto', 'important');
    best.style.setProperty('float', 'none', 'important');
  }
  let bottom = 0;   // 捲到最後一段正文（25 字以上的段落）就停，不捲進留言、推薦、頁尾
  const bad = el => !!el.closest('footer,nav,aside,[class*="footer" i],[id*="footer" i],[class*="foot" i],[class*="copyright" i]');
  let ft = Infinity;
  document.querySelectorAll('footer,[class*="footer" i],[id*="footer" i]').forEach(f => { const r = f.getBoundingClientRect(); if (r.height > 30) ft = Math.min(ft, r.top); });
  best.querySelectorAll('p').forEach(x => { const r = x.getBoundingClientRect(); if (r.height > 0 && r.bottom < ft && !bad(x) && (x.innerText || '').trim().length >= 25) bottom = Math.max(bottom, r.bottom); });
  if (!bottom) bottom = best.getBoundingClientRect().bottom;
  return bottom + window.scrollY + 60;
})()
"""

TEXT_END_JS = r"""
(() => {
  const bad = el => !!el.closest('footer,nav,aside,header,[class*="footer" i],[id*="footer" i],[class*="foot" i],[class*="copyright" i],[class*="menu" i],[class*="sidebar" i]');
  let ft = Infinity;
  document.querySelectorAll('footer,[class*="footer" i],[id*="footer" i]').forEach(f => { const r = f.getBoundingClientRect(); if (r.height > 30) ft = Math.min(ft, r.top); });
  let bottom = 0;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const n = w.currentNode, el = n.parentElement;
    if (!el || (n.textContent || '').trim().length < 25 || bad(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.height > 0 && r.width > 200 && r.bottom < ft) bottom = Math.max(bottom, r.bottom);
  }
  return (bottom || 720) + window.scrollY + 60;
})()
"""


def free_port():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def record(url, out_mp4, thumb, hold=2.5, fps=30):
    """真的開瀏覽器錄捲動：拿掉廣告 → 停 hold 秒 → 慢慢往下滑 → 最後停 1 秒。成功回 True。"""
    import asyncio
    import json
    import time
    b = browser()
    if not b:
        return False
    port = free_port()
    prof = tempfile.mkdtemp(prefix="ddrec_")
    pr = subprocess.Popen([b, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--hide-scrollbars", "--mute-audio", "--no-first-run",
                           "--no-default-browser-check", f"--user-data-dir={prof}", f"--user-agent={UA}", "--lang=zh-TW",
                           "--window-size=1280,720", f"--remote-debugging-port={port}", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ws_url = None
        for _ in range(50):
            try:
                tl = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2).read())
                ws_url = next(t["webSocketDebuggerUrl"] for t in tl if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.2)
        if not ws_url:
            return False
        return asyncio.run(_record(ws_url, url, Path(out_mp4), Path(thumb), hold, fps))
    except Exception:
        return False
    finally:
        pr.kill()


async def _record(ws_url, url, out_mp4, thumb, hold, fps):
    import base64
    import json
    import websockets
    async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
        n = [0]
        events = []

        async def call(method, **params):
            n[0] += 1
            i = n[0]
            await ws.send(json.dumps({"id": i, "method": method, "params": params}))
            while True:
                m = json.loads(await ws.recv())
                if m.get("id") == i:
                    return m.get("result", {})
                events.append(m.get("method"))

        async def js(expr):
            r = await call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
            return (r.get("result") or {}).get("value")

        await call("Page.enable")
        await call("Emulation.setDeviceMetricsOverride", width=1280, height=720, deviceScaleFactor=1.5, mobile=False)
        await call("Page.navigate", url=url)
        for _ in range(60):
            if await js("document.readyState") == "complete":
                break
            await asyncio.sleep(0.25)
        await asyncio.sleep(2.5)
        h = await js(AD_JS) or 720
        e0 = await js(END_JS)
        if not e0 or e0 < 0:
            e0 = await js(TEXT_END_JS)
        e0 = int(e0 or h)
        h = e0
        dist = max(0, min(int(h) - 720, 2200))
        for y in range(0, dist + 1, 400):
            await js(f"window.scrollTo(0,{y})")
            await asyncio.sleep(0.15)
        await asyncio.sleep(1.2)
        await js(AD_JS)
        end = int(await js(END_JS) or -1)
        if end < 0:
            end = int(await js(TEXT_END_JS) or 720)
        end = min(end, e0 + 400)
        dist = max(0, min(end - 720, 2200))
        await js("window.scrollTo(0,0)")
        await asyncio.sleep(0.6)
        await js(AD_JS)

        async def grab():
            r = await call("Page.captureScreenshot", format="jpeg", quality=88)
            return base64.b64decode(r["data"])

        frames = []
        zoom_from = None
        first = await grab()
        tj = thumb.with_suffix(".first.jpg")
        tj.write_bytes(first)
        frames += [first] * int(hold * fps)
        if dist >= 400:
            dur = max(4.0, min(8.0, dist / 300))
            k = int(dur * fps)
            for i in range(1, k + 1):
                t = i / k
                e = t * t * (3 - 2 * t)
                await js(f"window.scrollTo(0,{round(dist * e)})")
                frames.append(await grab())
            frames += [frames[-1]] * int(1.0 * fps)
        else:
            frames += [first] * int(5.5 * fps)
            zoom_from = int(hold * fps)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
                          "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:white"
                          + ("" if zoom_from is None else
                             f",scale=3840:2160,zoompan=z='if(lt(on,{zoom_from}),1,1+0.15*(3-2*min(1,(on-{zoom_from})/{int(4.5 * fps)}))"
                             f"*pow(min(1,(on-{zoom_from})/{int(4.5 * fps)}),2))':x='iw*0.4-iw/zoom*0.4':y='ih*0.25-ih/zoom*0.25':d=1:s=1920x1080:fps={fps}"),
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out_mp4)],
                         stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f)
    p.stdin.close()
    p.wait()

    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tj), "-vf", "scale=1920:-2", str(thumb)], capture_output=True)
    tj.unlink(missing_ok=True)
    return out_mp4.is_file() and out_mp4.stat().st_size > 30000 and len(first) > 15000


def shoot(outdir, urls):
    """回傳素材清單格式的 list；截不到的寫 file=None、why=原因。"""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    def one(a):
        i, u = a
        name = re.sub(r"[^\w.-]", "_", site_name(u))[:30]
        mp4 = outdir / f"網頁_{i:02d}_{name}.mp4"
        png = outdir / f"網頁_{i:02d}_{name}.png"
        title = page_title(u)
        ok = record(u, mp4, png)
        credit = f"資料來源：{title or site_name(u)}"
        if not ok:
            return {"file": None, "source": u, "why": "錄不到（網站擋程式、要登入，或打不開）"}
        return {"file": mp4.name, "thumb": png.name, "type": "網站錄影", "source": u,
                "credit": credit, "title": title,
                "use": "穿插：旁白講到這份資料時放上來，證明真的有這份資料；錄影已經是標題停 2.5 秒再慢慢往下滑，整段或截一段用，角落標 credit"}

    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, enumerate(urls, 1)))


if __name__ == "__main__":
    for _st in (sys.stdout, sys.stderr):
        try:
            _st.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    for r in shoot(sys.argv[1], sys.argv[2:]):
        print(("OK  " + r["file"] + "  " + r["credit"]) if r.get("file") else ("NG  " + r["source"] + "  " + r["why"]))


"""點點剪｜讀畫面上的字。

優先用 RapidOCR（~/diandian-muse/py -m pip install rapidocr_onnxruntime，免費、離線，灰底黃字這種低對比也讀得到，一張約 1～2 秒）；
沒裝就退回 Windows 內建的文字辨識（Windows.Media.Ocr，繁中 zh-Hant-TW，快但低對比讀不到）。
兩個都沒有（例如 Mac 沒裝 RapidOCR）：回傳 None，呼叫的地方當作「跳過」，不擋。

  ocr_images([圖檔…]) → {圖檔: [{"text": 一行字, "x","y","w","h": 位置（0～1，畫面比例）, "words": [...]}]} 或 None
  frames_text(影片, [秒…]) → {秒: 同上的行清單} 或 None（抽格存暫存再讀）
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import tempfile

PS = r'''
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$lang = [Windows.Globalization.Language]::new("zh-Hant-TW")
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if (-not $eng) { "NOENGINE"; exit }
$out = @{}
foreach ($p in [IO.File]::ReadAllLines($args[0], [Text.Encoding]::UTF8)) {
  if (-not $p) { continue }
  $f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
  $s = Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $d = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $b = Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $r = Await ($eng.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
  $W = [double]$b.PixelWidth; $H = [double]$b.PixelHeight
  $lines = @()
  foreach ($l in $r.Lines) {
    $ws = @($l.Words | % { @{ t = $_.Text; x = $_.BoundingRect.X / $W; y = $_.BoundingRect.Y / $H; w = $_.BoundingRect.Width / $W; h = $_.BoundingRect.Height / $H } })
    $lines += ,@{ text = $l.Text; words = $ws }
  }
  $out[$p] = $lines
  $s.Dispose()
}
[IO.File]::WriteAllText($args[1], (ConvertTo-Json $out -Depth 6 -Compress), [Text.UTF8Encoding]::new($false))
"OK"
'''


def _box(words):
    xs = [w["x"] for w in words]
    ys = [w["y"] for w in words]
    x2 = [w["x"] + w["w"] for w in words]
    y2 = [w["y"] + w["h"] for w in words]
    return min(xs), min(ys), max(x2) - min(xs), max(y2) - min(ys)


_RAPID = None


def _rapid(paths):
    global _RAPID
    try:
        if _RAPID is None:
            import logging
            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
            from rapidocr_onnxruntime import RapidOCR
            _RAPID = RapidOCR()
        import cv2
    except Exception:
        return None
    res = {}
    for p in paths:
        im = cv2.imread(p)
        if im is None:
            res[p] = []
            continue
        H, W = im.shape[:2]
        r, _ = _RAPID(im)
        out = []
        for box, text, score in (r or []):
            if float(score) < 0.5:
                continue
            xs = [pt[0] for pt in box]
            ys = [pt[1] for pt in box]
            out.append({"text": text, "x": min(xs) / W, "y": min(ys) / H, "w": (max(xs) - min(xs)) / W,
                        "h": (max(ys) - min(ys)) / H, "score": float(score)})
        res[p] = out
    return res


def ocr_images(paths):
    paths = [str(pathlib.Path(p).resolve()) for p in paths]
    got = _rapid(paths) if paths else {}
    if got is not None:
        return got
    if os.name != "nt" or not paths:
        return None if os.name != "nt" else {}
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="dd_ocr_"))
    try:
        (tmp / "in.txt").write_text("\n".join(paths), encoding="utf-8")
        (tmp / "ocr.ps1").write_text(PS, encoding="utf-8-sig")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(tmp / "ocr.ps1"),
                            str(tmp / "in.txt"), str(tmp / "out.json")], capture_output=True, text=True,
                           errors="replace", timeout=60 + 3 * len(paths),
                           creationflags=0x08000000)
        if "OK" not in r.stdout:
            return None
        raw = json.loads((tmp / "out.json").read_text(encoding="utf-8-sig") or "{}")
    except Exception:
        return None
    finally:
        for x in tmp.glob("*"):
            x.unlink(missing_ok=True)
        tmp.rmdir()
    res = {}
    for p in paths:
        lines = raw.get(p) or []
        if isinstance(lines, dict):
            lines = [lines]
        out = []
        for l in lines:
            ws = l.get("words") or []
            if isinstance(ws, dict):
                ws = [ws]
            if not ws:
                continue
            x, y, w, h = _box(ws)
            text = "".join(z["t"] for z in ws) if all(re.match(r"^[⺀-￿]+$", z["t"]) for z in ws) else l.get("text", "")
            out.append({"text": text, "x": x, "y": y, "w": w, "h": h, "words": ws})
        res[p] = out
    return res


def _small(img):
    import cv2
    im = cv2.imread(str(img), cv2.IMREAD_GRAYSCALE)
    return None if im is None else cv2.resize(im, (160, 90), interpolation=cv2.INTER_AREA).astype("float32")


def _same(a, b):
    """兩格幾乎一樣（鏡頭沒動、字沒換）：小塊也沒有變才算，換一行字就讀得到。"""
    if a is None or b is None:
        return False
    d = abs(a - b)
    return d.mean() < 1.5 and d.reshape(9, 10, 16, 10).mean(axis=(1, 3)).max() < 5


def frames_text(video, secs, width=960, deadline=None):
    """抽影片幾個時間點的畫面來讀字（快取在暫存，同一支片同一秒不重讀）。
    跟前一格幾乎一樣的不重讀；deadline（time.time()）到了就停，回傳讀完的。"""
    import time
    video = pathlib.Path(video)
    st = video.stat()
    tag = hashlib.md5(f"{video.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:12]
    d = pathlib.Path(tempfile.gettempdir()) / "diandian_ocr" / tag
    d.mkdir(parents=True, exist_ok=True)
    cache_f = d / "ocr.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    need = []
    for t in secs:
        k = f"{t:.2f}"
        if k in cache:
            continue
        img = d / f"{k}.jpg"
        if not img.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", k, "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={width}:-2", "-q:v", "3", str(img)], capture_output=True,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        if img.exists():
            need.append((k, img))
        if deadline and time.time() > deadline:
            break
    last = (None, None)
    for n in range(0, len(need), 1 if _RAPID or _rapid([]) is not None else 40):
        part = need[n:n + 1] if _RAPID else need[n:n + 40]
        if deadline and time.time() > deadline:
            break
        if _RAPID:
            k, img = part[0]
            sm = _small(img)
            if last[1] in cache and _same(sm, last[0]):
                cache[k] = cache[last[1]]
                continue
            last = (sm, k)
        got = ocr_images([str(i) for _, i in part])
        if got is None:
            return None
        for k, img in part:
            cache[k] = got.get(str(img.resolve()), [])
    for _, img in need:
        img.unlink(missing_ok=True)
    if need:
        cache_f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return {t: cache[f"{t:.2f}"] for t in secs if f"{t:.2f}" in cache}


def clean(s):
    """比對用：只留中文、英數。"""
    return re.sub(r"[^\w⺀-鿿]", "", s or "")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    r = ocr_images(sys.argv[1:])
    if r is None:
        sys.exit("這台電腦沒有 Windows 繁中文字辨識，跳過")
    for p, lines in r.items():
        print(f"== {pathlib.Path(p).name}")
        for l in lines:
            print(f"  {l['text']}  @({l['x']:.2f},{l['y']:.2f}) {l['w']:.2f}x{l['h']:.2f}")

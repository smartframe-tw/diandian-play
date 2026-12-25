"""AI 配音（用戶自己的 Gemini 金鑰）：把每個鏡頭的「字」一次念完，再照念的長度排鏡頭。

金鑰只從環境變數 GEMINI_API_KEY 或 設定/gemini_key.txt 讀，不印出來、不寫進紀錄。同一份稿、同一個聲音只配一次，重剪不會再花錢。
"""
import base64
import hashlib
import io
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

VOICES = {"女聲・親切年輕": "Leda", "女聲・溫柔療癒": "Vindemiatrix", "男聲・親切年輕": "Puck", "男聲・穩重專業": "Charon"}
STYLE = "台灣腔國語，自然口語，不是播音腔，音色從頭到尾保持一致。"
_B = os.environ.get("DIANDIAN_GEMINI_BASE", "")          # 測試用假伺服器：只認本機網址，金鑰不會被帶去別的地方
BASE = _B if re.match(r"http://127\.0\.0\.1:\d+$", _B) else "https://generativelanguage.googleapis.com/v1beta"
MODEL = "gemini-3.8-flash-tts"
TAIL = 0.45      # 最後一句念完，畫面再留一下


class Fail(Exception):
    pass


def load_key(home):
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    f = Path(home) / "設定" / "gemini_key.txt"
    if not k and f.is_file():
        k = f.read_text(encoding="utf-8-sig").strip()
    if not k:
        raise Fail("還沒有 Gemini 金鑰。請用戶在安全輸入框填自己的金鑰（不要貼在對話裡），存成環境變數 GEMINI_API_KEY 或 設定/gemini_key.txt。不想用配音，就把剪輯表的「配音」改成 null。")
    return k


def why(code, msg):
    m = msg.lower()
    if code == 401 or "api key" in m:
        t = "Google 說這把金鑰不能用，請用戶到 Google AI Studio 重新建立一把"
    elif code == 429:
        t = "Google 說用量滿了，等一兩分鐘再跑一次；一直這樣，多半是要到 Google AI Studio 開通付費"
    elif code == 403 or re.search(r"billing|\bpaid\b|failed_precondition", m):
        t = "這把金鑰還沒開通付費，或沒有權限用配音"
    elif code >= 500:
        t = "Google 那邊暫時出問題，等一下再跑一次"
    else:
        t = "Gemini 配音沒有成功"
    return f"{t}（Google 原文 {code}：{msg[:160]}）。不想等，就把剪輯表的「配音」改成 null，先剪沒有配音的。"


def call(text, voice, key):
    body = {"model": MODEL, "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}
    for i in range(3):
        try:
            q = urllib.request.Request(BASE + "/interactions", data=json.dumps(body).encode(), method="POST",
                                       headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            with urllib.request.urlopen(q, timeout=300) as r:
                js = json.loads(r.read() or b"{}")
            break
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                raw = json.loads(raw)["error"]["message"]
            except Exception:
                pass
            if e.code in (429, 500, 503) and i < 2:
                time.sleep(10 * (i + 1))
                continue
            raise Fail(why(e.code, str(raw).replace(key, "（金鑰）")))
        except Exception as e:
            if i < 2:
                time.sleep(4)
                continue
            raise Fail(f"連不上 Gemini（{type(e).__name__}），確認可以連外網再跑一次")
    for st in js.get("steps", []):
        for c in st.get("content") or []:
            if c.get("type") == "audio":
                with wave.open(io.BytesIO(base64.b64decode(c["data"]))) as w:
                    return w.getframerate(), w.readframes(w.getnframes())
    raise Fail("Gemini 沒有回傳聲音，再跑一次")


def groups(rows):
    """[(句子, [鏡頭編號…])]：「字」留空的鏡頭接續前一句的聲音。開頭留空的鏡頭＝還沒開始念。"""
    lead, out = [], []
    for i, r in enumerate(rows):
        t = re.sub(r"\s+", " ", str(r.get("字") or "")).strip()
        if t:
            out.append((t, [i]))
        elif out:
            out[-1][1].append(i)
        else:
            lead.append(i)
    return lead, out


def fit(rows, idx, need, room):
    """一句話的長度分給它的鏡頭；照片不限長度，影片最多到素材結束。回還差幾秒。"""
    left, todo = need, list(idx)
    while todo:
        share = left / len(todo)
        small = [i for i in todo if room[i] < share - 1e-6]
        if not small:
            for i in todo:
                rows[i]["秒"] = round(share, 3)
            return 0.0
        for i in small:
            rows[i]["秒"] = round(room[i], 3)
            left -= room[i]
            todo.remove(i)
    return max(0.0, left)


def dub(folder, plan, meta, home, align_pause):
    """配好音、改好鏡頭秒數。回 (旁白檔的相對路徑, [(起, 迄, 字)…])。"""
    rows = plan["鏡頭"]
    name = plan["配音"] if isinstance(plan["配音"], str) else "女聲・親切年輕"
    voice = VOICES.get(name)
    if not voice:
        raise Fail(f"沒有「{name}」這個聲音，能用的：{'、'.join(VOICES)}")
    lead, gs = groups(rows)
    if not gs:
        raise Fail("要配音，但是每個鏡頭的「字」都是空的。字就是要念的稿，先寫好。")
    for i, r in enumerate(rows, 1):      # 先檢查再配音，不要花了錢才說不行
        if r.get("檔") not in meta:
            raise Fail(f"第 {i} 個鏡頭的檔名不對：{r.get('檔')}。能用的：{'、'.join(meta)}")
    lines = [t if re.search(r"[。！？!?…]$", t) else t + "。" for t, _ in gs]
    d = Path(folder) / "_ir" / "work" / "配音"
    d.mkdir(parents=True, exist_ok=True)
    raw = d / (hashlib.md5((voice + STYLE + MODEL + "\n".join(lines)).encode()).hexdigest()[:12] + ".wav")
    if not raw.is_file():
        print(f"配音中：{name}，{len(lines)} 句、{sum(map(len, lines))} 字（用你自己的 Gemini 額度）", flush=True)
        sr, pcm = call("\n".join(lines), voice, load_key(home))
        tmp = raw.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
        os.replace(tmp, raw)
    got = align_pause(raw, lines) if len(lines) > 1 else None
    with wave.open(str(raw)) as w:
        total = w.getnframes() / w.getframerate()
    if len(lines) > 1 and not got:
        raise Fail("對不出每一句的時間：把句子寫短一點、每句都不一樣，再跑一次。")
    start = [0.0] + [round((got[i][1] + got[i + 1][0]) / 2, 3) for i in range(len(lines) - 1)] if got else [0.0]
    ends = start[1:] + [total + TAIL]
    room = {i: 60.0 if meta[r["檔"]]["類型"] == "照片" else max(0.5, meta[r["檔"]]["長度"] - 0.05) for i, r in enumerate(rows)}
    short = []
    for n, ((t, idx), a, b) in enumerate(zip(gs, start, ends), 1):
        miss = fit(rows, idx, b - a, room)
        if miss > 0.02:
            short.append(f"第 {n} 句「{t[:12]}」要 {b - a:.1f} 秒，畫面少 {miss:.1f} 秒")
        for i in idx:
            rows[i]["原聲"] = False
            if meta[rows[i]["檔"]]["類型"] == "影片":      # 念得比較久，起點往前挪，不要超過素材結尾
                rows[i]["起"] = round(max(0.0, min(float(rows[i].get("起") or 0), meta[rows[i]["檔"]]["長度"] - rows[i]["秒"] - 0.03)), 2)
    if short:
        raise Fail("；".join(short) + "。在那個鏡頭後面加一個「字」留空的鏡頭（畫面會接著放），再跑一次，不會重新配音。")
    off = sum(float(rows[i].get("秒") or 0) for i in lead)
    out = raw
    if off > 0.01:
        out = d / "旁白.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(raw), "-af", f"adelay={round(off * 1000)}:all=1", str(out)], check=True)
    subs = []
    for i, (t, _) in enumerate(gs):
        a, b = (got[i][0], got[i][1]) if got else (0.0, total)
        subs.append((round(off + a, 3), round(off + b, 3), t))
    return out.relative_to(folder).as_posix(), subs

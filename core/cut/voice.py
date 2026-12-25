#!/usr/bin/env python3

"""點點剪配音：AI 配音一律走這支，聲音和平台照用戶在頁面選的，AI 不能自己挑。

用法：
  ~/diandian-muse/py voice.py "<素材資料夾>" --text-file 旁白.txt --out 旁白.wav     整篇一次配（同一個聲音）
  ~/diandian-muse/py voice.py "<素材資料夾>" --sample                                念一句給用戶試聽 → _ir/審查/配音.wav
  加 --同意付費：用戶在對話裡親口同意花錢時才加（頁面已勾同意就不用加；背景模式 Hook 會擋這個參數）

聲音（session.json 的 cut_helper.voice.ai.pick）：
  {"kind":"mine","name":…}   用戶存的角色（~/.cut-helper/聲音庫.json：voice／base_tone／speed／model／moods{情緒:{f0,sample,saved}}；
                             照描述做的多 type:designed、desc、gender；複製本人的多 type:replicated、source、consent 兩段錄音）
  {"kind":"muse"}            Muse 自己的聲音（免費，有中國腔）：你用自己的語音功能念好，再加 --配好的檔 <聲音檔> 收進來
  {"kind":"gemini"}          挑一個聲音：照 ai.gender＋ai.tone（特質）對到 Gemini 內建聲音
  {"kind":"gemini","desc":…,"voice":"voice_…"}   用戶自己寫的描述：Gemini Voice design 做的聲音；沒有 voice＝沒試聽過，這裡自己做一次並記住，重配不會換聲音
情緒：voice.ai.mood（MOODS 其中一個）；voice.ai.mood_note 是用戶自己寫的，有寫就只照它。所有聲音都能選。
  有存樣本的情緒配完比音高，差 25% 以上重配一次，還不行 ref_ok False（--sample exit 3）
聲音特質跟情緒分開（Google 官方建議）：特質在做聲音時就決定，speech_metadata.style 只放口氣和情緒。
一律用 Gemini；舊設定寫「本機免費」的也當 Gemini。
讀音：配音前先把讀音表的字詞換成同音常用字（只換念的，字幕照原字）：
  core/cut/讀音表.json（共用）＋ _ir/讀音.json（這支片），格式 {"陳大文": "陳大聞"}。
  換完還有罕用字（Big5 次常用字或更少見）就先停下來列出來：寫進 _ir/讀音.json，或確定念得對加 --讀音確認過。
每次配完量一次音高，前後差太多（男女聲跳來跳去）就標「不一致」，出片關卡會擋。紀錄在 _ir/配音紀錄.json。
"""
import base64
import json
import math
import os
import re
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8")
    except Exception:
        pass

MY_VOICES = Path.home() / ".cut-helper" / "聲音庫.json"
MY_KEY = Path.home() / ".cut-helper" / "gemini_key.txt"
_B = os.environ.get("DIANDIAN_GEMINI_BASE", "")
BASE = _B if re.match(r"http://127\.0\.0\.1:\d+$", _B) else "https://generativelanguage.googleapis.com/v1beta"
MODEL = os.environ.get("AITOOL_GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
VOICE_MODEL = "gemini-3.8-flash-tts"
SR, CHUNK = 24000, 300
SAMPLES = Path.home() / ".cut-helper" / "聲音樣本"
DESIGNS = Path.home() / ".cut-helper" / "聲音設計.json"

MOODS = {"平靜": "語氣平靜自然", "開心": "語氣開心、有精神、帶點笑意",
         "生氣": "語氣不滿、生氣，但不要吼叫", "難過": "語氣低落難過，說得慢一點",
         "興奮": "語氣興奮、期待，節奏快一點", "溫柔": "語氣溫柔、輕聲細語", "感動": "語氣感動，微微哽咽，真誠",
         "嚴肅": "語氣嚴肅認真，不帶笑意", "緊張": "語氣緊張、有點急促", "害怕": "語氣害怕，聲音微微發抖",
         "驚訝": "語氣驚訝，不敢相信", "尷尬": "語氣尷尬，有點不知所措，吞吞吐吐", "嫌棄": "語氣嫌棄、受不了",
         "無奈": "語氣無奈，像在嘆氣", "俏皮": "語氣俏皮，像在開玩笑", "神秘": "語氣神秘，壓低聲音像在說秘密",
         "照內容自然變化": "情緒跟著內容自然變化，不要從頭到尾一個樣"}
F0_TOL = 0.25

PRESET = {("男聲", "穩重專業"): "Charon", ("男聲", "親切年輕"): "Puck", ("男聲", "活潑有精神"): "Sadachbia",
          ("男聲", "溫柔療癒"): "Umbriel", ("男聲", "低沉磁性"): "Algieba", ("男聲", "知性"): "Sadaltager", ("男聲", "可愛俏皮"): "Fenrir",
          ("女聲", "穩重專業"): "Kore", ("女聲", "親切年輕"): "Leda", ("女聲", "活潑有精神"): "Laomedeia",
          ("女聲", "溫柔療癒"): "Vindemiatrix", ("女聲", "低沉磁性"): "Gacrux", ("女聲", "知性"): "Erinome", ("女聲", "可愛俏皮"): "Zephyr"}
TONES = ["親切年輕", "穩重專業", "活潑有精神", "溫柔療癒", "低沉磁性", "知性", "可愛俏皮"]
TRY_TEXT = "哈囉，你聽聽看這個聲音。之後你的影片，就由我來幫你講。"
LOCK = threading.RLock()


class Fail(Exception):
    """用戶看得懂的失敗原因。頁面伺服器也會叫這支，所以不能直接結束程式。"""


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def die(msg):
    print("ERROR: " + msg, flush=True)
    sys.exit(1)


def company_voices():
    return {}


def my_voices():
    try:
        return json.loads(MY_VOICES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def read(p):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def clean(s, n=120):
    """用戶自己寫的描述、情緒：一行、拿掉會被命令列當成指令的符號（公司聲音走 cmd）。"""
    return re.sub(r"[\s\"&|<>^%!`$\\]+", " ", str(s or "")).strip(" 。")[:n]


def mood_of(ch):
    """這次的情緒：用戶自己寫的優先，沒寫才用點選的。"""
    ai = ((ch.get("voice") or {}).get("ai")) or {}
    m = ai.get("mood")
    return clean(ai.get("mood_note")) or (m if m in MOODS else "平靜")


def my_voice(name):
    """聲音庫一筆，統一成新格式。舊格式（有 tone 沒 moods）：tone 當 base_tone、moods 空的，不改寫檔案。"""
    v = my_voices().get(name)
    if not v:
        return None
    v = dict(v)
    v.setdefault("base_tone", v.get("tone"))
    v.setdefault("moods", {})
    return v


def with_mood(base, mood):
    """同一個角色＋情緒，每次組出來的文字要一模一樣。mood 是 MOODS 的名字，或用戶自己寫的一句。"""
    base, mood = base or "", MOODS.get(mood, mood)
    if not base:
        return mood + "。"
    add = "，" + mood
    tail = "，音色從頭到尾保持一致"
    if tail in base:
        i = base.index(tail)
        return base[:i] + add + base[i:]
    return base.rstrip("。") + add + "。"


BASE_TONE = "台灣腔國語，自然口語，不是播音腔，音色從頭到尾保持一致。"
DESIGN_TONE = "自然口語，不是播音腔"


def design_key(desc, gender):
    return f"{'男聲' if gender == '男聲' else '女聲'}｜{desc}"


def pick_of(ch):
    """session 的選擇 → (kind, 顯示名, gemini 聲音, 語氣（已含情緒）, 語速, 公司別名, 模型)"""
    ai = (ch.get("voice") or {}).get("ai") or {}
    p = ai.get("pick") or {}
    mood = mood_of(ch)
    speed = (ai.get("speed_pct") or 100) / 100
    if p.get("kind") == "muse":
        return "muse", "Muse 自己的聲音", None, None, 1, None, None
    if p.get("kind") == "company":
        return "company", p.get("key"), None, None, speed, p.get("key"), MODEL
    if p.get("kind") == "mine":
        v = my_voice(p.get("name")) or {"voice": p.get("voice"), "base_tone": p.get("tone"), "speed": p.get("speed")}
        return ("mine", p.get("name"), v.get("voice"), with_mood(v.get("base_tone"), mood),
                speed if abs(speed - 1) > 0.01 else v.get("speed") or 1, None, v.get("model") or MODEL)
    desc = clean(p.get("desc"), 300)
    voice = p.get("voice") if re.fullmatch(r"\w{2,60}", str(p.get("voice") or "")) else None
    if desc:
        voice = (read(DESIGNS).get(design_key(desc, ai.get("gender"))) or {}).get("id") or voice
        return "gemini", "照描述做的聲音：" + desc[:24], voice, with_mood(DESIGN_TONE, mood), speed, None, MODEL
    voice = voice or PRESET.get((ai.get("gender"), ai.get("tone")), "Charon")
    return "gemini", voice, voice, with_mood(p.get("tone") or BASE_TONE, mood), speed, None, MODEL


LINK = MY_KEY.parent / "gemini_安全連接.json"


def has_key():
    try:
        return bool(load_key())
    except Fail:
        return False


def linked():
    """用戶的金鑰在 Muse 的安全連接裡（試念過一句才算）。這裡只記「有接」，不碰金鑰。"""
    try:
        return bool(json.loads(LINK.read_text(encoding="utf-8")).get("試念過"))
    except (OSError, ValueError):
        return False


def load_key():
    k = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_TTS_API_KEY") or "").strip()
    if not k and MY_KEY.is_file():
        k = MY_KEY.read_text(encoding="utf-8-sig").strip()
    if not k:
        raise Fail("還沒設定 Gemini 配音金鑰：請用戶自己貼在你的安全連接（連接器）裡，不要貼在對話、不要存成檔案；接好用它念一句給他聽，跑 dd.sh 試配音 <那句的聲音檔>，再跑一次")
    return k


def api(method, path, body=None, tries=1, timeout=300):
    """叫 Gemini。錯誤訊息裡萬一帶到金鑰就先遮掉。"""
    key = load_key()
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for i in range(tries):
        try:
            req = urllib.request.Request(f"{BASE}/{path}", data=data, method=method,
                                         headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                raw = json.loads(raw)["error"]["message"]
            except Exception:
                pass
            if e.code in (429, 500, 503) and i < tries - 1:
                time.sleep(10 * (i + 1))
                continue
            raise ApiError(e.code, str(raw).replace(key, "（金鑰）")[:400])
        except Exception as e:
            if i < tries - 1:
                time.sleep(5)
                continue
            raise Fail(f"連不上 Gemini，確認網路有通再試一次（{type(e).__name__}）")


def plain_error(e):
    """Google 的英文錯誤 → 用戶知道下一步做什麼。原文留在後面，回報問題時看得到。"""
    m = e.msg.lower()
    if "api key" in m or e.code == 401:
        t = "Google 說這把金鑰不能用，回 AI Studio 重新建立一把再貼上"
    elif re.search(r"\b200\b|(maximum|limit|too many)\D{0,30}voices", m):
        t = "你的 Google 帳號最多存 200 個聲音，已經滿了：先刪掉幾個不用的再做"
    elif e.code == 429:
        t = "Google 說現在用量滿了：等一兩分鐘再按一次；一直這樣的話，多半是還沒開通付費，到 Google AI Studio 的「帳單」看一下"
    elif re.search(r"billing|\bpaid\b|\btier\b|failed_precondition", m) or e.code == 403:
        t = "這把金鑰還沒開通付費，或沒有權限用這個功能：到 Google AI Studio 的「帳單」綁好付款方式再試"
    elif e.code >= 500:
        t = "Google 那邊暫時出問題，等一下再按一次"
    elif re.search(r"safety|policy|prohibited|blocked", m):
        t = "Google 不接受這個內容（可能像在模仿名人，或內容太敏感），換個寫法再試"
    else:
        t = "Gemini 沒有做成功"
    return f"{t}（Google 原文 {e.code}：{e.msg[:160]}）"


def split(text):
    parts = [s.strip() for s in re.split(r"(?<=[。！？!?；;…\n])", text) if s.strip()]
    out, cur = [], ""
    for s in parts:
        if cur and len(cur) + len(s) > CHUNK:
            out.append(cur)
            cur = ""
        cur += s
    return out + ([cur] if cur else [])


def synth(text, voice, style, model=None, tries=5):
    content = {"type": "text", "text": text}
    if style:
        content["annotations"] = [{"type": "speech_metadata", "style": style}]
    js = api("POST", "interactions", {"model": model or MODEL, "input": [{"type": "user_input", "content": [content]}],
                                      "response_format": {"type": "audio"},
                                      "generation_config": {"speech_config": [{"voice": voice}]}}, tries, 600)
    for st in js.get("steps", []):
        for c in st.get("content") or []:
            if c.get("type") == "audio":
                import io
                with wave.open(io.BytesIO(base64.b64decode(c["data"]))) as w:
                    return w.readframes(w.getnframes())
    raise Fail("Gemini 沒有回傳聲音，再試一次")


def gemini_direct(text, out, voice, style, speed, model=None, tries=5):
    gap = b"\x00\x00" * int(SR * 0.3)
    frames = gap.join(synth(c, voice, style, model, tries) for c in split(text))
    tmp = out.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(frames)
    af = ["-af", f"atempo={speed}"] if abs(speed - 1) > 0.01 else []
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(tmp), *af, str(out)], check=True)
    tmp.unlink(missing_ok=True)


def design(desc, gender, again=False):
    """照描述做一個聲音，回 id。做過的直接用，不重複花錢、同一支片也不會換聲音；again＝Google 那邊失效了，重做。"""
    with LOCK:
        d, k = read(DESIGNS), design_key(desc, gender)
        if (d.get(k) or {}).get("id") and not again:
            return d[k]["id"]
        text = desc if re.search(r"腔|口音|英文|英語|日文|日語|台語|臺語|粵語|客語|韓", desc) else desc + "。說台灣腔國語。"
        try:
            js = api("POST", "voices", {"store": True, "voice": {
                "model": VOICE_MODEL, "type": "prompted", "display_name": "diandian-" + time.strftime("%m%d%H%M%S"),
                "gender": "male" if gender == "男聲" else "female", "language_code": "zh-TW", "prompted": {"input": text}}})
        except ApiError as e:
            raise Fail(plain_error(e))
        if not js.get("id"):
            raise Fail("Gemini 沒有做出聲音，再按一次")
        d[k] = {"id": js["id"], "desc": desc, "gender": gender, "saved": time.strftime("%Y-%m-%d")}
        write(DESIGNS, d)
        return js["id"]


def replicate(source, consent):
    """兩段本人錄音 → Google 複製出來的聲音 id。"""
    def part(p):
        return {"mime_type": "audio/wav", "data": base64.b64encode(Path(p).read_bytes()).decode()}
    try:
        js = api("POST", "voices", {"store": True, "voice": {
            "model": VOICE_MODEL, "type": "replicated", "display_name": "diandian-" + time.strftime("%m%d%H%M%S"),
            "replicated": {"source_audio": part(source), "consent_audio": part(consent)}}})
    except ApiError as e:
        raise Fail(clone_error(e))
    if not js.get("id"):
        raise Fail("Google 沒有做出聲音，再按一次")
    return js["id"]


def clone_error(e):
    m = e.msg.lower()
    raw = f"（Google 原文：{e.msg[:160]}）"
    if e.code == 400 and "api key" not in m:
        if re.search(r"synthetic|synthid|watermark|c2pa|ai.generated", m):
            return "Google 聽起來像 AI 做的聲音：要用真人錄音，不能拿 AI 配音或處理過的聲音來做" + raw
        if re.search(r"(multiple|more than one|several) (speaker|voice)", m):
            return "錄音裡有兩個人以上的聲音：只能有你一個人講話，重錄一次" + raw
        if re.search(r"speaker|same (person|voice)|voices? (do|does) not match|voice mismatch", m):
            return "Google 聽起來兩段錄音不像同一個人：兩段都要你自己錄，用同一支麥克風、同一個地方，把第 ② 步重錄一次" + raw
        if re.search(r"consent|statement|phrase|transcript", m):
            return "同意聲明沒有念對：第 ② 步要照畫面那句一個字一個字念完，不要加字、漏字，重錄一次" + raw
        if re.search(r"duration|too short|too long|length|seconds", m):
            return "錄音長度不對：第 ① 步要 10～30 秒，重錄一次" + raw
        if re.search(r"nois|quality|unclear|no speech", m):
            return "錄音不夠清楚：找安靜的地方、只有你一個人講話，兩段都重錄一次" + raw
    return plain_error(e)


def lost(e, voice):
    """是不是「這個聲音在 Google 那邊不見了」（一年沒用、被刪、換了帳號）。400 也可能是別的問題，直接問 Google 這個 id 還在不在。"""
    if not str(voice).startswith("voice_") or e.code not in (400, 403, 404):
        return False
    try:
        api("GET", "voices/" + voice, timeout=30)
        return False
    except ApiError as e2:
        return e2.code in (400, 403, 404) and "api key" not in e2.msg.lower()


def remake(old, ch):
    """聲音失效：照描述做的用描述重做；複製的用留在本機的兩段錄音重做。聲音庫裡用到舊 id 的一起換新。"""
    ai = (ch.get("voice") or {}).get("ai") or {}
    p = ai.get("pick") or {}
    ent = (my_voice(p.get("name")) if p.get("kind") == "mine" else None) or {}
    desc = clean(ent.get("desc") or p.get("desc"), 300)
    with LOCK:
        if ent.get("type") == "replicated":
            src, con = Path(ent.get("source") or "?"), Path(ent.get("consent") or "?")
            if not (src.is_file() and con.is_file()):
                raise Fail(f"「{p.get('name')}」在 Google 那邊失效了，這台電腦也找不到當初的錄音：請到點點剪「AI 配音 → 複製我的聲音」重錄一次")
            print("這個聲音在 Google 那邊失效了，用留在這台電腦的錄音重做一次", flush=True)
            new = replicate(src, con)
        elif desc:
            print("這個聲音在 Google 那邊失效了，照原本的描述重做一次（聲音可能跟之前有一點不一樣）", flush=True)
            new = design(desc, ent.get("gender") or ai.get("gender"), again=True)
        else:
            raise Fail("這個聲音在 Google 那邊失效了，請到點點剪頁面重新挑一個聲音")
        lib = my_voices()
        for v in lib.values():
            if v.get("voice") == old:
                v["voice"] = new
        write(MY_VOICES, lib)
    return new


def speak(ch, text, out, tries=5):
    """照選好的聲音、情緒念出來。回傳用到的聲音 id。"""
    kind, label, voice, style, speed, _, model = pick_of(ch)
    ai = (ch.get("voice") or {}).get("ai") or {}
    if not voice and kind == "mine":
        raise Fail(f"聲音庫裡找不到「{label}」（可能刪掉了），請到點點剪頁面重新挑一個聲音")
    if not voice:
        voice = design(clean(ai["pick"]["desc"], 300), ai.get("gender"))
    try:
        try:
            gemini_direct(text, out, voice, style, speed, model, tries)
        except ApiError as e:
            if not lost(e, voice):
                raise
            voice = remake(voice, ch)
            gemini_direct(text, out, voice, style, speed, model, tries)
    except ApiError as e:
        raise Fail(plain_error(e))
    return voice


last_try = {}


def try_voice(ai):
    """頁面按「試聽」：用戶自己按的就是同意這一次的花費。"""
    if (ai.get("pick") or {}).get("kind") == "company":
        raise Fail("公司聲音送出後會先念一句給你聽，這裡不用試")
    ch = {"voice": {"type": "AI 配音", "ai": ai}}
    with LOCK:
        SAMPLES.mkdir(parents=True, exist_ok=True)
        out = SAMPLES / "_試聽.wav"
        voice = speak(ch, TRY_TEXT, out, tries=2)
        last_try.clear()
        last_try.update(voice=voice, mood=mood_of(ch), wav=str(out))
        return {"voice": voice, "audio": "data:audio/wav;base64," + base64.b64encode(out.read_bytes()).decode()}


def clean_name(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("._")[:20]


def store(name, ent, mood, wav=None):
    """聲音庫加一筆，或幫同一個角色加一種情緒樣本。"""
    name = clean_name(name)
    if not name:
        raise Fail("請幫聲音取個名字")
    with LOCK:
        lib = my_voices()
        old = lib.get(name)
        if old and old.get("voice") and old["voice"] != ent["voice"]:
            raise Fail(f"「{name}」已經是另一個聲音了，請取新名字")
        new = {**ent, **(old or {})}
        if "tone" in new:
            new["base_tone"] = new.get("base_tone") or new.pop("tone")
            new.pop("tone", None)
        new["moods"] = dict((old or {}).get("moods") or {})
        if wav:
            f0 = features(wav).get("f0")
            SAMPLES.mkdir(parents=True, exist_ok=True)
            dst = SAMPLES / f"{name}_{clean_name(mood)}.wav"
            import shutil
            shutil.copyfile(wav, dst)
            new["moods"][mood] = {"f0": f0, "sample": str(dst), "saved": time.strftime("%Y-%m-%d")}
        lib[name] = new
        write(MY_VOICES, lib)
    return name


def entry_of(ch):
    """現在選的聲音 → 存進聲音庫的內容。"""
    kind, label, voice, _, speed, _, model = pick_of(ch)
    ai = (ch.get("voice") or {}).get("ai") or {}
    p = ai.get("pick") or {}
    if kind == "company":
        raise Fail("公司內建的聲音不能存成我的聲音")
    if not voice:
        raise Fail("這個聲音還沒做出來，先按一次「試聽」")
    if kind == "mine":
        return {k: v for k, v in (my_voice(label) or {"voice": voice}).items() if k not in ("moods", "tone")}
    desc = clean(p.get("desc"), 300)
    return {"voice": voice, "base_tone": DESIGN_TONE if desc else p.get("tone") or BASE_TONE, "speed": speed, "model": model,
            **({"type": "designed", "desc": desc, "gender": ai.get("gender")} if desc else {})}


def save_tried(name, ai):
    """頁面試聽滿意 → 取名字存起來。剛試聽的那一段順便當樣本。"""
    ch = {"voice": {"type": "AI 配音", "ai": ai}}
    ent = entry_of(ch)
    if clean_name(name) in my_voices():
        raise Fail(f"「{clean_name(name)}」這個名字用過了，換一個")
    wav = last_try.get("wav") if last_try.get("voice") == ent["voice"] and last_try.get("mood") == mood_of(ch) else None
    try:
        return store(name, ent, mood_of(ch), wav)
    except (ImportError, subprocess.CalledProcessError):
        return store(name, ent, mood_of(ch))


REC = {"source": "你的聲音", "consent": "同意聲明"}
REC_SEC = {"source": (10, 30), "consent": (3, 20)}


def rec_file(part):
    return SAMPLES / f"_剛錄的_{part}.wav"


def take_recording(part, raw):
    """收一段錄音（頁面錄的或上傳的），轉成 Google 要的 24kHz 單聲道 WAV；不能用的先在這裡擋下來，不浪費一次。回秒數。"""
    if part not in REC:
        raise Fail("不認得這段錄音")
    lo, hi = REC_SEC[part]
    SAMPLES.mkdir(parents=True, exist_ok=True)
    with LOCK:
        src, out = SAMPLES / "_收到的錄音.tmp", SAMPLES / "_轉檔.wav"
        try:
            src.write_bytes(raw)
            r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(src), "-t", "61", "-vn", "-ac", "1", "-ar", str(SR),
                                "-c:a", "pcm_s16le", str(out)], capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0)
            if r.returncode or not out.is_file():
                raise Fail("這個檔讀不出聲音，換一個錄音檔（m4a、aac、mp3、wav 都可以）")
            from array import array
            with wave.open(str(out)) as w:
                x = array("h", w.readframes(w.getnframes()))
            sec, n = len(x) / SR, SR // 50
            db = [10 * math.log10(sum(v * v for v in x[i:i + n]) / n / 32768 ** 2 + 1e-12) for i in range(0, len(x) - n, n)]
            loud = sorted(db)[int(len(db) * .9)] if db else -120
            talk = sum(1 for v in db if v > max(-50, loud - 25)) / 50
            if loud < -55:
                raise Fail("沒有錄到聲音：檢查麥克風有沒有插好、有沒有被靜音，或改用手機錄好再上傳")
            if sec < lo:
                raise Fail(f"太短了，只有 {sec:.0f} 秒，要 {lo} 秒以上，再錄一次")
            if sec > hi + 1:
                raise Fail(f"太長了，{'超過 60' if sec > 60 else f'有 {sec:.0f}'} 秒，要 {hi} 秒以內。剪短或重錄一次")
            if loud < -40:
                raise Fail("聲音太小了：嘴巴離麥克風近一點（大約一個拳頭），再錄一次")
            if talk < (6 if part == "source" else 2):
                raise Fail("大部分是空白，幾乎沒有講話的聲音，照著稿子念完再錄一次")
            if sec > hi:
                with wave.open(str(out), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(x[:hi * SR].tobytes())
            os.replace(out, rec_file(part))
            return round(min(sec, hi), 1)
        finally:
            src.unlink(missing_ok=True)
            out.unlink(missing_ok=True)


def clone_voice(name):
    """兩段錄好的 → 複製出本人的聲音，存成「我的：〇〇」。錄音只留在這台電腦，失效時可以重做。"""
    name = clean_name(name)
    if not name:
        raise Fail("請幫你的聲音取個名字")
    with LOCK:
        if name in my_voices():
            raise Fail(f"「{name}」這個名字用過了，換一個")
        for k, t in REC.items():
            if not rec_file(k).is_file():
                raise Fail(f"還少一段：{t}")
        voice = replicate(rec_file("source"), rec_file("consent"))
        dst = {k: SAMPLES / f"{name}_原始錄音_{t}.wav" for k, t in REC.items()}
        for k, p in dst.items():
            os.replace(rec_file(k), p)

        return store(name, {"voice": voice, "base_tone": "", "speed": 1, "model": VOICE_MODEL, "type": "replicated",
                            "source": str(dst["source"]), "consent": str(dst["consent"])}, "平靜")


def delete_voice(name):
    """刪掉存的聲音：Google 那邊的先刪，成功才刪這台電腦的錄音和樣本。"""
    with LOCK:
        lib = my_voices()
        v = lib.get(name)
        if not v:
            raise Fail("找不到這個聲音，可能已經刪掉了")
        rest = {k: x for k, x in lib.items() if k != name}
        vid = str(v.get("voice") or "")
        if v.get("type") in ("designed", "replicated") and vid.startswith("voice_") and not any(x.get("voice") == vid for x in rest.values()):
            try:
                api("DELETE", "voices/" + vid, timeout=60)
            except ApiError as e:
                if e.code != 404:
                    raise Fail("Google 那邊沒有刪成功，先留著沒動。" + plain_error(e))
            write(DESIGNS, {k: x for k, x in read(DESIGNS).items() if x.get("id") != vid})
        write(MY_VOICES, rest)
        used = json.dumps(rest, ensure_ascii=False)
        for f in [v.get("source"), v.get("consent"), *[(m or {}).get("sample") for m in (v.get("moods") or {}).values()]]:
            f = Path(f) if f else None
            if f and f.parent == SAMPLES and json.dumps(str(f), ensure_ascii=False) not in used:
                f.unlink(missing_ok=True)


def pitch_windows(wav_path, win=6.0):
    import numpy as np
    tmp = Path(str(wav_path) + ".16k.wav")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(wav_path), "-ac", "1", "-ar", "16000", str(tmp)], check=True)
    with wave.open(str(tmp)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    tmp.unlink(missing_ok=True)
    fl, hop = 640, 320
    f0 = []
    for i in range(0, len(x) - fl, hop):
        fr = x[i:i + fl] - x[i:i + fl].mean()
        if np.sqrt((fr ** 2).mean()) < 0.02:
            f0.append(0); continue
        ac = np.correlate(fr, fr, "full")[fl - 1:]
        lo, hi = 16000 // 400, 16000 // 70
        lag = lo + int(np.argmax(ac[lo:hi]))
        f0.append(16000 / lag if ac[lag] > 0.35 * ac[0] else 0)
    f0 = np.array(f0)
    per = int(win * 16000 / hop)
    meds = []
    for i in range(0, len(f0), per):
        seg = f0[i:i + per]
        v = seg[seg > 0]
        if len(v) > per * 0.25:
            meds.append(float(np.median(v)))
    return meds


def features(wav_path):
    """聲音特徵：音高中位數＋音色（有聲音的地方平均頻譜，24 段對數頻帶）。存樣本、比對樣本用。"""
    import numpy as np
    tmp = Path(str(wav_path) + ".feat.wav")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(wav_path), "-ac", "1", "-ar", "16000", str(tmp)], check=True)
    with wave.open(str(tmp)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    tmp.unlink(missing_ok=True)
    fl, hop = 1024, 512
    win = np.hanning(fl)
    edges = np.geomspace(80, 7600, 25)
    freqs = np.fft.rfftfreq(fl, 1 / 16000)
    idx = [(freqs >= edges[i]) & (freqs < edges[i + 1]) for i in range(24)]
    bands = []
    for i in range(0, len(x) - fl, hop):
        fr = x[i:i + fl]
        if np.sqrt((fr ** 2).mean()) < 0.02:
            continue
        sp = np.abs(np.fft.rfft(fr * win)) ** 2
        bands.append(np.log10(np.array([sp[m].mean() for m in idx]) + 1e-10))
    env = np.mean(bands, axis=0) if bands else np.zeros(24)
    env = env - env.mean()
    meds = pitch_windows(wav_path, 2.0)
    return {"f0": round(float(np.median(meds)), 1) if meds else None, "env": [round(float(v), 3) for v in env]}


def compare(f, ref):
    """跟存的樣本比：音高差幾 %、音色差多少（頻帶形狀的平均差）。"""
    import numpy as np
    dp = abs(f["f0"] / ref["f0"] - 1) if f.get("f0") and ref.get("f0") else 0
    dt = float(np.abs(np.array(f["env"]) - np.array(ref["env"])).mean()) if f.get("env") and ref.get("env") else 0
    return round(dp, 3), round(dt, 3)


def check_consistent(wav_path):
    try:
        meds = pitch_windows(wav_path)
    except Exception as e:
        return {"ok": True, "note": f"沒量到音高（{e}）"}
    if len(meds) < 3:
        return {"ok": True, "windows": [round(m) for m in meds]}
    import numpy as np
    lo, hi = float(np.percentile(meds, 10)), float(np.percentile(meds, 90))

    ok = hi / lo < 1.42
    return {"ok": ok, "low_hz": round(lo), "high_hz": round(hi), "ratio": round(hi / lo, 2), "windows": [round(m) for m in meds]}


def log(ir, rec):
    p = ir / "配音紀錄.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = []
    d = [r for r in d if r.get("out") != rec["out"]] + [rec]
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def save_voice(folder, name, mood):
    """把這支片的試聽（_ir/審查/配音.wav）存成「角色（情緒）」樣本。回傳 (ok, 訊息)。"""
    folder, mood = Path(folder), clean(mood) or "平靜"
    try:
        sess = json.loads((folder / "_ir" / "session.json").read_text(encoding="utf-8"))
    except Exception:
        return False, "找不到這支片的設定檔"
    wav = folder / "_ir" / "審查" / "配音.wav"
    if not wav.is_file():
        return False, "還沒有試聽的配音檔，請先試聽一次"
    try:
        name = store(name, entry_of(sess.get("cut_helper") or {}), mood, wav)
    except Fail as e:
        return False, str(e)
    except Exception as e:
        return False, f"量不到這段聲音的音高：{e}"
    return True, (f"「{name}（{mood}）」存好了。之後選同一個情緒，聲音會很接近；"
                  "換別的情緒，聲音會稍微不一樣，這是正常的。")


def ref_check(kind, label, mood, wav):
    """跟存的樣本比音高。回 (f0差比例或None, 有無樣本)"""
    if kind != "mine":
        return None
    m = ((my_voice(label) or {}).get("moods") or {}).get(mood) or {}
    if not m.get("f0"):
        return None
    try:
        f0 = features(wav).get("f0")
    except Exception:
        return None
    if not f0:
        return None
    return abs(f0 / m["f0"] - 1)


def readings(ir):
    d = {}
    for p in (Path(__file__).resolve().parent / "讀音表.json", ir / "讀音.json"):
        try:
            d.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return {k: v for k, v in d.items() if k and isinstance(v, str)}


def rare_chars(text):
    """Big5 常用字（A440–C67E）以外的中文字＝罕用字，配音容易念錯。"""
    out = []
    for i, c in enumerate(text):
        if not ("\u3400" <= c <= "\u9fff") or c in out:
            continue
        try:
            b = c.encode("big5")
            common = 0xA440 <= (b[0] << 8 | b[1]) <= 0xC67E
        except Exception:
            common = False
        if not common:
            out.append(c)
    return out


def apply_readings(ir, text, confirmed):
    rd = readings(ir)
    used = {k: v for k, v in rd.items() if k in text}
    for k in sorted(used, key=len, reverse=True):
        text = text.replace(k, used[k])
    rare = rare_chars(text)
    if rare and not confirmed:
        ctx = []
        for c in rare:
            i = text.index(c)
            ctx.append(f"「{c}」（…{text[max(0, i - 6):i + 4]}…）")
        die("這些字配音可能念錯，先處理再配：" + "、".join(ctx) + "\n"
            f"做法：在 {ir / '讀音.json'} 寫 {{\"原字詞\": \"同音常用字\"}}（只影響念法，字幕照原字），"
            "或確定念得對就加 --讀音確認過。")
    return text, used


def main(argv):
    if not argv:
        sys.exit(__doc__)
    folder = Path(argv[0]).resolve()
    ir = folder / "_ir"
    sess = json.loads((ir / "session.json").read_text(encoding="utf-8"))
    ch = sess.get("cut_helper") or {}
    typ, pick = (ch.get("voice") or {}).get("type"), ((ch.get("voice") or {}).get("ai") or {}).get("pick")
    if typ == "用我的聲音" and not pick:
        die("這支片選的是舊版的「用我的聲音」：請用戶打開點點剪頁面，在「AI 配音 → 複製我的聲音」做好自己的聲音，再送出一次")
    if typ not in ("AI 配音", "用我的聲音"):
        die("這支片頁面沒選「AI 配音」，不用 voice.py")
    a = argv[1:]
    sample = "--sample" in a
    agreed = "--同意付費" in a or bool(ch.get("paid_ok"))
    text = None
    if "--text-file" in a:
        text = Path(a[a.index("--text-file") + 1]).read_text(encoding="utf-8-sig").strip()
    elif "--text" in a:
        text = a[a.index("--text") + 1]
    if sample:
        src = text or ""
        if not src and (ir / "審查" / "腳本.md").is_file():
            src = re.sub(r"^.*?(旁白／字幕|旁白)[:：]", "", (ir / "審查" / "腳本.md").read_text(encoding="utf-8"), flags=re.S)
        sents = [s for s in re.split(r"(?<=[。！？!?\n])", src or "大家好，這是配音試聽。") if len(s.strip()) > 4]
        text = "".join(sents[:2]).strip()[:80] or "大家好，這是配音試聽。"
        out = ir / "審查" / "配音.wav"
    else:
        if not text or "--out" not in a:
            die("要給 --text-file（或 --text）和 --out")
        out = Path(a[a.index("--out") + 1]).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    orig_text = text
    text, used_readings = apply_readings(ir, text, "--讀音確認過" in a)
    if used_readings:
        print("讀音替換：" + "、".join(f"{k}→{v}" for k, v in used_readings.items()), flush=True)
    platform = "Gemini"
    kind, label, gvoice, tone, speed, ckey, model = pick_of(ch)
    mood = mood_of(ch)

    if not agreed and kind != "muse":
        die("Gemini 配音要花錢（1 分鐘約 NT$0.5），用戶還沒同意：頁面沒勾「同意花費」。先問用戶，他親口同意再加 --同意付費")
    if kind == "muse" or "--配好的檔" in a or (linked() and not has_key()):
        src = next((Path(a[a.index(k) + 1]).expanduser() for k in ("--配好的檔", "--muse檔") if k in a[:-1]), None)
        if not src or not src.is_file():
            if kind == "muse":
                die("用戶選的是「Muse 自己的聲音」（免費，不用金鑰）：用你自己的語音功能，照他選的" + str(((ch.get("voice") or {}).get("ai") or {}).get("gender") or "女聲")
                    + "，把下面這段整篇一次念成聲音檔，再跑同一行、最後加 --配好的檔 <聲音檔>：\n" + text)
            want = {"model": model, "voice": gvoice, "style": tone, "speed": speed, "text": text}
            if not gvoice:
                want["voice"] = "（用戶自己描述的聲音，先用 Voice design 做：" + str(((ch.get("voice") or {}).get("ai") or {}).get("pick", {}).get("desc") or label) + "）"
            die("Gemini 金鑰在你的安全連接裡，程式碰不到：用那個連接照下面的設定叫 Gemini 配音，整篇一次配完、不要換聲音，存成 wav，"
                "再跑同一行、最後加 --配好的檔 <聲音檔>。不要把金鑰拿出來、不要存成檔案：\n" + json.dumps(want, ensure_ascii=False, indent=1))
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ar", "48000", "-ac", "1", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode or not out.is_file():
            die("這個聲音檔讀不進來：" + r.stderr[-200:])
        chk = check_consistent(out)
        log(ir, {"out": str(out), "kind": kind, "voice": label, "voice_id": gvoice or "muse", "platform": "Muse" if kind == "muse" else "Gemini（安全連接）", "sample": sample, "mood": mood,
                 "time": time.strftime("%m-%d %H:%M"), "readings": used_readings, "text": orig_text, **chk})
        print(f"OK -> {out}")
        return
    if not agreed:
        die("Gemini 配音要花錢（1 分鐘約 NT$0.5），用戶還沒同意：頁面沒勾「同意花費」。"
            "對話模式先問用戶，用戶親口同意再加 --同意付費；背景模式不能自己加。")

    def generate():
        if kind != "company":
            return speak(ch, text, out)
        die(f"這台沒有聲音「{ckey}」，請改選 Gemini 的聲音")
        return ckey
    used = generate()
    if not out.is_file():
        die("配音檔沒有產生：" + str(out))
    chk = check_consistent(out)
    rec = {"out": str(out), "kind": kind, "voice": label, "voice_id": used, "platform": platform, "sample": sample, "mood": mood,
           "time": time.strftime("%m-%d %H:%M"), "readings": used_readings, "text": orig_text, **chk}
    diff = ref_check(kind, label, mood, out)
    if diff is not None and diff > F0_TOL:
        print(f"跟存的樣本音高差 {round(diff * 100)}%，自動重配一次", flush=True)
        used = generate()
        chk = check_consistent(out)
        rec.update(chk, voice_id=used)
        diff = ref_check(kind, label, mood, out)
    if diff is not None:
        rec["ref_ok"] = diff <= F0_TOL
        if not rec["ref_ok"]:
            rec["ref_note"] = f"這次跟你存的「{label}（{mood}）」樣本差 {round(diff * 100)}%"
    log(ir, rec)
    print(f"OK -> {out}")
    print(f"聲音：{label}（{platform}）｜音高 {chk.get('low_hz', '?')}～{chk.get('high_hz', '?')} Hz｜"
          + ("聲音一致" if chk["ok"] else "⚠ 聲音前後不一致（可能男女聲混在一起），出片關卡會擋，請重配"))
    if rec.get("ref_ok") is False:
        print("⚠ " + rec["ref_note"] + "（重配過一次還是差太多），請用戶聽聽看要不要接受")
        sys.exit(3 if sample else (0 if chk["ok"] else 2))
    sys.exit(0 if chk["ok"] else 2)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Fail as e:
        die(str(e))

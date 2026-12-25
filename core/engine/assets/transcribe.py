#!/usr/bin/env python3
"""Beat Cut Editor — 語音轉逐字稿工具（對話類影片用）.

用 faster-whisper 把影片的語音轉成帶時間戳的逐字稿,
產出 <影片名>.transcript.json:句子段落 + 每字時間戳。
Claude 讀這份檔決定:哪句保留、哪段停頓/吃螺絲剪掉、字幕怎麼上。

用法: ~/diandian-muse/py transcribe.py <影片或音檔> [--model small] [--lang zh]
      ~/diandian-muse/py transcribe.py <影片> --model medium     # 人多/口音雜/收音差的案子
      ~/diandian-muse/py transcribe.py <影片> --no-vad           # 極少數情況才用(見下)

**預設就開語音偵測(VAD)、且不讓模型參考前文**——這兩個預設是踩過坑才改的:
- 沒開 VAD:沒人講話的空檔(只有配樂、環境音)模型會自己編一句出來,
  最常見的是「請不吝點贊 訂閱 轉發」這類從訓練資料學來的口頭禪。
- 讓模型參考前文:一旦某句猜歪,後面會跟著歪,嚴重時整段鎖死在同一句話上重複輸出。
實測(26 支祝福影片串成的 13 分鐘片):改完之後漏掉的段落從 4 段變 0 段,
憑空生出來的句子從 4 句變 0 句。

轉完會自動跑一次體檢(transcript_check.py),覆蓋率低就直接告訴你,不要等剪完才發現。

**同一支已經有逐字稿就直接沿用**(不再等十幾分鐘重跑):逐字稿比影片新、
而且這次的設定沒有比上次更講究(模型沒有升級、語言/VAD/參考前文沒改)就沿用,
照樣跑體檢。要硬是重跑加 --force。
"""
import argparse
import json
import os
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "2")
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


MODEL_RANK = {"tiny": 0, "base": 1, "small": 2, "medium": 3,
              "large-v1": 4, "large-v2": 4, "large-v3": 4, "large": 4, "turbo": 4,
              "large-v3-turbo": 4}

DEFAULT_OPTIONS = {"model": "small", "lang": "zh", "vad": True, "keep_context": False,
                   "glossary": ""}

GLOSSARY_NAMES = ("客戶詞表.txt", "詞表.txt")
BASE_PROMPT = "以下是繁體中文的口語內容。"
PROMPT_MAX_CHARS = 160


def load_glossary(explicit, media_dir: Path):
    """讀客戶詞表，回傳 (詞清單, 檔案路徑或 None)。
    格式：一行一個正確詞；或「錯字→正確詞」／「錯字=正確詞」，取右邊。# 開頭是註解。"""
    path = None
    if explicit:
        path = Path(explicit).expanduser()
        if not path.exists():
            sys.exit(f"找不到詞表: {path}")
    else:
        for folder in (media_dir, media_dir.parent):
            for name in GLOSSARY_NAMES:
                if (folder / name).exists():
                    path = folder / name
                    break
            if path:
                break
    if not path:
        return [], None
    terms = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for sep in ("→", "->", "="):
            if sep in line:
                line = line.split(sep)[-1].strip()
                break
        if line and line not in terms:
            terms.append(line)
    return terms, path


def build_prompt(terms):
    if not terms:
        return BASE_PROMPT
    body, used = "", []
    for t in terms:
        if len(body) + len(t) + 1 > PROMPT_MAX_CHARS:
            break
        body += t + "、"
        used.append(t)
    return f"{BASE_PROMPT}常出現的詞：{body.rstrip('、')}。"


def _rank(name: str):
    n = (name or "").lower()
    for prefix in ("distil-",):
        n = n[len(prefix):] if n.startswith(prefix) else n
    return MODEL_RANK.get(n.split(".")[0])


def reusable(dst: Path, media: Path, wanted: dict):
    """回傳 (能不能沿用, 原因)。"""
    if not dst.exists():
        return False, "還沒有逐字稿"
    try:
        old = json.loads(dst.read_text(encoding="utf-8"))
    except Exception:
        return False, "舊逐字稿讀不懂"
    if not old.get("segments"):
        return False, "舊逐字稿是空的"
    if dst.stat().st_mtime < media.stat().st_mtime:
        return False, "影片比逐字稿新(可能換過檔)"
    prev = {**DEFAULT_OPTIONS, **(old.get("options") or {})}
    if "options" not in old and old.get("model"):
        prev["model"] = old["model"]
    for key in ("lang", "vad", "keep_context", "glossary"):
        if prev[key] != wanted[key]:
            return False, f"這次的 {key} 設定跟上次不同"
    if prev["model"] != wanted["model"]:
        a, b = _rank(prev["model"]), _rank(wanted["model"])
        if a is None or b is None or b > a:
            return False, f"這次用 {wanted['model']} 模型(上次 {prev['model']})"
    return True, f"上次用 {prev['model']} 模型"


def save_json_atomic(path: Path, data) -> None:
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def to_traditional(text: str) -> str:
    """Whisper 常輸出簡體;有 opencc 就轉繁體(台灣用語),沒有就原樣返回。"""
    try:
        from opencc import OpenCC
        return OpenCC("s2twp").convert(text)
    except ImportError:
        return text


PAUSE = 0.6
MAX_UNITS = 16
BREAKERS = "。，、！？；：,.!?;:"


def _units(text):
    """全形字算 1,半形算 0.5——中英混排的句子長度才不會估錯。"""
    return sum(1.0 if ord(c) > 0x2E80 else 0.5 for c in text)


def resegment(segs):
    """把 VAD 合併出來的長句,依停頓與標點拆回一句一句。

    開 VAD 之後模型常常把一整段(十幾二十秒)吐成一句,直接拿去做字幕會變一大塊,
    做 B 軌剪輯也看不出哪裡可以下刀。這裡用**每字時間戳**拆:
    先斷在明顯停頓,再斷在標點,最後才依長度硬斷。沒有字級時間戳就原樣返回。
    """
    out = []
    for seg in segs:
        words = seg.get("words") or []
        if not words:
            out.append(seg)
            continue
        cur = []
        for i, w in enumerate(words):
            gap = w["start"] - words[i - 1]["end"] if i else 0.0
            units = _units("".join(x["word"] for x in cur))
            at_break = bool(cur) and cur[-1]["word"].strip()[-1:] in BREAKERS
            cut = (gap >= PAUSE
                   or (units >= MAX_UNITS and (at_break or gap >= 0.35))
                   or units >= MAX_UNITS * 1.6)
            if cur and cut:
                out.append(_pack(cur))
                cur = []
            cur.append(w)
        if cur:
            out.append(_pack(cur))
    return _merge_scraps([s for s in out if s["text"].strip()])


def _merge_scraps(segs, min_units=3.0, max_gap=1.2, forward_gap=4.0):
    """把「祝」「吳」這種一兩個字的碎片黏回隔壁句。

    斷在停頓上有個副作用:講者停頓前只講了一個字(「祝……侯師姐生日快樂」),
    那個字會自己變成一句。字幕上會看到孤零零一個字閃過去,很難看。
    """
    segs = list(segs)
    i = 0
    while i < len(segs):
        seg = segs[i]
        if _units(seg["text"]) >= min_units or len(segs) == 1:
            i += 1
            continue
        prev, nxt = (segs[i - 1] if i else None), (segs[i + 1] if i + 1 < len(segs) else None)
        gap_prev = seg["start"] - prev["end"] if prev else 999
        gap_next = nxt["start"] - seg["end"] if nxt else 999


        if gap_next > forward_gap and gap_prev > max_gap:
            i += 1
            continue
        if gap_next <= forward_gap:
            segs[i + 1] = _join(seg, nxt)
            segs.pop(i)
        else:
            segs[i - 1] = _join(prev, seg)
            segs.pop(i)
    return segs


def _join(a, b):
    words = (a.get("words") or []) + (b.get("words") or [])
    if words:
        return _pack(words)
    return {"start": a["start"], "end": b["end"], "text": a["text"] + b["text"], "words": []}


def _pack(words):
    text = "".join(w["word"] for w in words).strip()
    return {"start": round(words[0]["start"], 3), "end": round(words[-1]["end"], 3),
            "text": text, "words": words}


def cuda_dirs():
    """顯卡聽寫要的 cuBLAS／cuDNN：pip 裝的 nvidia-* 或 PyTorch 自己帶的都可以，沒有就用 CPU"""
    import importlib.util as u
    out = []
    for name, sub in (("nvidia", "*/bin"), ("torch", "lib")):
        try:
            s = u.find_spec(name)
            for root in (s.submodule_search_locations or []) if s else []:
                out += [d for d in Path(root).glob(sub) if any(d.glob("cu*64*.dll"))]
        except Exception:
            pass
    return out


class Listener:
    """聽寫模型：只載入一次，好幾支輪流用。有 NVIDIA 顯卡先用顯卡，用不了自動換 CPU。"""
    def __init__(self, name, threads=4):
        self.name, self.model, self.device, self.threads = name, None, None, threads

    def _open(self, device):
        from faster_whisper import WhisperModel
        kw = {}
        if os.environ.get("IRENE_MODELS"):

            kw["download_root"] = os.environ["IRENE_MODELS"]
        if device == "cpu":
            kw["cpu_threads"] = self.threads
        print(f"載入 whisper {self.name} 模型（{'顯卡' if device == 'cuda' else 'CPU'}；第一次會下載,請稍等)...", flush=True)
        self.model = WhisperModel(self.name, device=device, compute_type="int8_float16" if device == "cuda" else "int8", **kw)
        self.device = device

    def _gpu(self):
        if os.environ.get("DD_WHISPER_CPU"):
            return False
        try:
            if os.name == "nt":
                for d in cuda_dirs():
                    os.add_dll_directory(str(d))
                    os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
            import ctranslate2
            return ctranslate2.get_cuda_device_count() > 0
        except Exception:
            return False

    def run(self, media, kwargs):
        """回傳 (段落清單, info)。顯卡記憶體不夠、少驅動檔都是聽到一半才會出錯，所以整支聽完才算數"""
        from faster_whisper import WhisperModel
        import inspect
        allowed = set(inspect.signature(WhisperModel.transcribe).parameters)
        dropped = [k for k in kwargs if k not in allowed]
        if dropped and not self.model:
            print(f"（你的 faster-whisper 版本較舊，這些設定用不到：{'、'.join(dropped)}）")
        kwargs = {k: v for k, v in kwargs.items() if k in allowed}
        if not self.model and self._gpu():
            try:
                self._open("cuda")
            except Exception as e:
                print(f"（顯卡聽寫用不了，改用 CPU：{str(e)[:120]}）", flush=True)
                self.model = None
        if not self.model:
            self._open("cpu")
        try:
            segs, info = self.model.transcribe(str(media), **kwargs)
            return list(segs), info
        except RuntimeError as e:
            if self.device != "cuda":
                raise
            print(f"（顯卡聽寫用不了，改用 CPU：{str(e)[:120]}）", flush=True)
            self.model = None
            self._open("cpu")
            segs, info = self.model.transcribe(str(media), **kwargs)
            return list(segs), info


def cached_models():
    """這台已經下載過哪些模型"""
    root = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub")
    if os.name == "nt" and not str(Path.home()).isascii():
        root = Path(os.environ.get("IRENE_MODELS", "."))
    return {n for n in ("small", "medium") if any(root.glob(f"models--Systran--faster-whisper-{n}/snapshots/*/model.bin"))}


def auto_model():
    """一次聽全部素材用哪個：medium 錯字少很多，但要顯卡或夠快的 CPU，而且已經下載過（1.5 GB，不在剪片時才下載）；其他用 small"""
    return "medium" if "medium" in cached_models() and (Listener("")._gpu() or (int(os.environ.get("DIANDIAN_CPU") or os.cpu_count() or 4)) >= 16) else "small"


def all_media(folder, args):
    """--all：這支片的全部素材一次聽完，模型只載入一次。進度寫 _ir/聽寫進度.json，每支的逐字稿放 _ir/<檔名>.transcript.json"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    import footage
    folder = Path(folder).resolve()
    prog = (Path(args.outdir) if args.outdir else folder / "_ir") / "聽寫進度.json"
    prog.parent.mkdir(parents=True, exist_ok=True)
    files = footage.videos(folder, args.extra or [], footage.VIDEO | {".mp3", ".m4a", ".wav", ".aac"})
    files = [f for f in files if "配樂" not in str(f.parent.name)]
    ear, done, talk, bad = Listener(args.model, args.threads), 0, [], []
    say = lambda st: save_json_atomic(prog, {"state": st, "done": done, "total": len(files), "model": args.model, "有人講話": talk, "失敗": bad})
    say("running")
    for f in files:
        dst = Path(args.outdir) / (f.name + ".json") if args.outdir else footage.transcript_for(f) or folder / "_ir" / (f.name + ".transcript.json")
        try:
            one(f, dst, args, ear)
            segs = json.loads(dst.read_text(encoding="utf-8")).get("segments") or []
            n = sum(len(s["text"]) for s in segs)
            if n >= 4:
                talk.append({"檔": footage.key(f, folder) or f.name, "字數": n, "逐字稿": str(dst)})
        except Exception as e:
            bad.append({"檔": f.name, "原因": str(e)[:200]})
            print(f"  {f.name}：聽不了（{e}），跳過", flush=True)
            if isinstance(e, MemoryError) or any(k in str(e).lower() for k in ("alloc", "memory")):
                return say("記憶體不夠")
        done += 1
        say("running")
    say("done")
    print(f"全部聽完：{done} 支，{len(talk)} 支有人講話")


def cache_of(media, wanted):
    """聽過的存一份在自己電腦（跟這支片放哪、叫什麼名字無關）：還在點選時先聽好，送出後、下一支片都直接用"""
    import hashlib
    s = media.stat()
    k = hashlib.md5(json.dumps([str(media), s.st_size, int(s.st_mtime), wanted], sort_keys=True).encode()).hexdigest()
    return Path.home() / ".cut-helper" / "聽寫快取" / f"{k}.json"


def one(src, dst, args, ear):
    """聽一支、存成 dst。已經聽過就沿用。"""
    media = src.resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    for stale in dst.parent.glob(dst.name + ".tmp-*"):
        stale.unlink(missing_ok=True)
    terms, gpath = load_glossary(args.glossary, src.parent)
    prompt = build_prompt(terms)
    import hashlib
    gsig = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:8] if terms else ""
    wanted = {"model": args.model, "lang": args.lang,
              "vad": not args.no_vad, "keep_context": args.keep_context,
              "glossary": gsig}
    if terms:
        print(f"用客戶詞表 {gpath.name}（{len(terms)} 個詞）當辨識提示", flush=True)
    if not args.force:
        ok, why = reusable(dst, media, wanted)
        if ok:
            print(f"已有逐字稿,直接沿用({why}): {dst}")
            print("(要重跑加 --force)")
            if not args.no_check:
                run_check(media, dst)
            return

        try:
            old = cache_of(media, wanted)
            if old.is_file():
                save_json_atomic(dst, json.loads(old.read_text(encoding="utf-8")))
                print(f"之前聽過,直接用: {dst}")
                if not args.no_check:
                    run_check(media, dst)
                return
        except Exception:
            pass

    print(f"轉錄中: {media.name}", flush=True)
    kwargs = dict(
        language=args.lang, word_timestamps=True,
        initial_prompt=prompt,
        vad_filter=not args.no_vad,
        vad_parameters=dict(threshold=0.35, min_silence_duration_ms=500,
                            speech_pad_ms=200),
        condition_on_previous_text=args.keep_context,
    )
    segments, info = ear.run(media, kwargs)

    out = {"file": media.name, "language": info.language,
           "duration": round(info.duration, 2),
           "model": args.model, "options": wanted, "segments": []}
    raw = []
    for seg in segments:
        raw.append({
            "start": round(seg.start, 3), "end": round(seg.end, 3),
            "text": to_traditional(seg.text.strip()),
            "words": [{"start": round(w.start, 3), "end": round(w.end, 3),
                       "word": to_traditional(w.word)} for w in (seg.words or [])],
        })
    out["segments"] = resegment(raw)
    for entry in out["segments"]:
        print(f"  {entry['start']:7.2f}–{entry['end']:7.2f}  {entry['text']}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    save_json_atomic(dst, out)
    try:
        c = cache_of(media, wanted)
        c.parent.mkdir(parents=True, exist_ok=True)
        save_json_atomic(c, out)
        for x in c.parent.glob("*.json"):
            if x.stat().st_mtime < __import__("time").time() - 30 * 86400:
                x.unlink()
    except OSError:
        pass
    print(f"\n完成: {dst}")

    if not args.no_check:
        run_check(media, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media", help="影片或音檔路徑；加 --all 時給這支片的資料夾")
    ap.add_argument("--all", action="store_true", help="這支片的全部素材一次聽完（模型只載入一次，比一支一支跑快很多）")
    ap.add_argument("--extra", nargs="*", help="--all 時一起聽的其他素材資料夾")
    ap.add_argument("--outdir", help=argparse.SUPPRESS)
    ap.add_argument("--model", default=None,
                    help="whisper 模型 (tiny/base/small/medium, 預設 small)")
    ap.add_argument("--lang", default="zh", help="語言代碼,預設 zh")
    ap.add_argument("--out", default=None,
                    help="逐字稿輸出路徑(預設放素材資料夾的 _ir/,沒有就放素材旁邊)")
    ap.add_argument("--no-vad", action="store_true",
                    help="關掉語音偵測(只在 VAD 把很小聲的講話整個吃掉時才用)")
    ap.add_argument("--keep-context", action="store_true",
                    help="讓模型參考前文(預設關閉;開了容易整段鎖死重複同一句)")
    ap.add_argument("--glossary", default=None,
                    help="客戶詞表（人名、產品名；一行一詞，或 錯字→正確詞）。"
                         "沒指定時，素材資料夾或上一層有 客戶詞表.txt／詞表.txt 就自動用")
    ap.add_argument("--no-check", action="store_true", help="跳過轉完的自動體檢")
    ap.add_argument("--force", action="store_true",
                    help="已經有逐字稿也重跑(預設會直接沿用,省等待時間)")
    args = ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
    try:
        import speed
        args.threads = max(2, speed.cores() * 2 // 3)
    except Exception:
        args.threads = max(2, (os.cpu_count() or 8) // 2)
    if args.all:
        args.model = args.model or auto_model()
        args.no_check = True
        if args.outdir and args.model not in cached_models():
            return print("模型還沒下載過，不在背景先聽")
        return all_media(args.media, args)
    args.model = args.model or "small"


    src = Path(args.media).expanduser()
    media = src.resolve()
    if not media.exists():
        sys.exit(f"找不到檔案: {media}")

    if args.out:
        dst = Path(args.out).expanduser()
    else:
        ir_dir = src.parent / "_ir"
        base = ir_dir if ir_dir.is_dir() else src.parent
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cut"))
        import footage
        dst = footage.transcript_for(src) or base / (src.name + ".transcript.json")
    one(src, dst, args, Listener(args.model, args.threads))


def run_check(media: Path, dst: Path) -> None:
    """轉完(或沿用)立刻體檢:漏句、幻覺當場抓出來,不要等剪完才發現(這是 3.2.0 的鐵律)。"""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from transcript_check import check
        print("\n— 逐字稿體檢 —")
        ok, cov, holes, _ = check(media, dst, 0.8)
        if not ok:
            print("   → 這份逐字稿還不能拿去剪。先用 --model medium 重跑，"
                  "或確認那幾段是不是真的沒人在講話。")
    except Exception as exc:
        print(f"（體檢跳過：{exc}）")


if __name__ == "__main__":
    main()

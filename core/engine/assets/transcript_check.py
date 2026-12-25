#!/usr/bin/env python3
"""Beat Cut Editor — 逐字稿體檢（漏句／幻覺自動抓）.

語音辨識有兩種典型災難,**交片前不檢查就會流到用戶手上**:
1. **整段漏掉**——明明有人在講,逐字稿就是沒有那一段,後面字幕全部對不上
2. **沒人講話時自己編**——空檔或只有配樂的地方,生出一句根本沒人說過的話
   (最常見的是「請不吝點贊 訂閱 轉發」這類從訓練資料學來的口頭禪)

這支工具用 VAD(語音活動偵測)量出「這支素材到底有幾秒在講話」,
再對比逐字稿蓋到幾秒,算出**覆蓋率**。低於門檻就是紅燈,要重跑不要硬剪。

用法:
    ~/diandian-muse/py transcript_check.py <素材> [<素材2> ...]        # 自動找逐字稿
    ~/diandian-muse/py transcript_check.py <素材> --transcript <稿.json>
    ~/diandian-muse/py transcript_check.py <素材> --min 0.8            # 自訂紅燈門檻

離開碼:0=全過,1=有素材沒過(Irene 看到 1 就要重跑那幾支,不可直接剪)
"""
import argparse
import json
import sys
from pathlib import Path


HALLUCINATION_WORDS = [
    "訂閱", "点赞", "點贊", "點讚", "轉發", "转发", "打賞", "打赏",
    "明镜与点点栏目", "明鏡與點點欄目", "字幕由", "字幕组", "字幕組",
    "Amara.org", "请不吝", "請不吝",
]


def find_transcript(media):
    """逐字稿可能在素材旁邊,也可能在素材資料夾的 _ir/ 底下。

    ⚠️ 全檔不要用 `Path | None` 這種型別寫法:用戶的 macOS 內建 Python 3.9 會直接報錯。
    """
    for cand in (media.parent / "_ir" / (media.name + ".transcript.json"),
                 media.parent / (media.name + ".transcript.json"),
                 media.with_suffix(media.suffix + ".transcript.json")):
        if cand.exists():
            return cand
    return None


def speech_spans(media: Path):
    """用 VAD 量出真正有人在講話的區間(秒)。回傳 [(start, end), ...]。"""
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    audio = decode_audio(str(media), sampling_rate=16000)
    opts = VadOptions(threshold=0.35, min_silence_duration_ms=500, speech_pad_ms=200)
    ts = get_speech_timestamps(audio, opts, sampling_rate=16000)
    return [(t["start"] / 16000.0, t["end"] / 16000.0) for t in ts]


def merge(spans):
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def overlap(a, b):
    """a、b 兩組區間的交集總秒數。"""
    total, j = 0.0, 0
    for s, e in a:
        while j < len(b) and b[j][1] <= s:
            j += 1
        k = j
        while k < len(b) and b[k][0] < e:
            total += max(0.0, min(e, b[k][1]) - max(s, b[k][0]))
            k += 1
    return total


def subtract(a, b):
    """a 扣掉 b 之後剩下的區間(用來找「有人在講、逐字稿卻沒有」的地方)。"""
    out = []
    for s, e in a:
        cur = s
        for bs, be in b:
            if be <= cur or bs >= e:
                continue
            if bs > cur:
                out.append((cur, min(bs, e)))
            cur = max(cur, be)
            if cur >= e:
                break
        if cur < e:
            out.append((cur, e))
    return out


def find_hallucinations(segs, speech):
    """回傳 [(等級, 理由, 秒數, 文字)]。等級:red=一定要處理 / yellow=提醒一下。

    三種抓法:
      red    黑名單字眼(訓練資料學來的「訂閱轉發」那類)
      red    逐字稿寫了字,但 VAD 說那段根本沒人在講話 = 憑空生出來的
      yellow 同一句連續重複三次以上(可能是幻覺,也可能真的在唱歌/重複喊口號,所以只提醒)
    """
    hits, run = [], []
    for seg in list(segs) + [{"text": "\x00", "start": 0, "end": 0}]:
        if run and seg["text"] == run[-1]["text"]:
            run.append(seg)
            continue
        if len(run) >= 3:
            hits.append(("yellow", f"同一句連續重複 {len(run)} 次（也可能是真的在唱歌或喊口號，聽一下）",
                         run[0]["start"], run[0]["text"]))
        run = [seg]

    for seg in segs:
        if any(bad in seg["text"] for bad in HALLUCINATION_WORDS):
            hits.append(("red", "訓練資料的口頭禪，沒有人這樣講", seg["start"], seg["text"]))
            continue
        dur = seg["end"] - seg["start"]
        if dur >= 1.5 and seg["text"].strip():


            on_speech = overlap([(seg["start"], seg["end"])], speech)
            if on_speech < 0.4:
                hits.append(("red", "這段其實沒人在講話，字是憑空生出來的",
                             seg["start"], seg["text"]))
    return hits


def check(media: Path, transcript: Path, min_cov: float, quiet=False):
    data = json.loads(transcript.read_text(encoding="utf-8"))
    segs = data.get("segments", [])
    said = merge([(s["start"], s["end"]) for s in segs])
    speech = merge(speech_spans(media))
    speech_sec = sum(e - s for s, e in speech)
    covered = overlap(speech, said)
    cov = covered / speech_sec if speech_sec > 0.5 else 1.0


    holes = [(s, e, round(e - s, 1)) for s, e in subtract(speech, said) if e - s >= 2.0]

    halluc = find_hallucinations(segs, speech)
    reds = [h for h in halluc if h[0] == "red"]
    ok = cov >= min_cov and not holes and not reds

    if not quiet:
        mark = "✅" if ok else "🔴"
        print(f"{mark} {media.name}")
        print(f"   有人講話 {speech_sec:.0f}s ／ 逐字稿蓋到 {covered:.0f}s "
              f"→ 覆蓋率 {cov*100:.0f}%（門檻 {min_cov*100:.0f}%）")
        for s, e, d in holes[:5]:
            print(f"   🔴 漏掉 {s:.1f}–{e:.1f}s（{d}s 有人在講，逐字稿沒有）")
        if len(holes) > 5:
            print(f"   🔴 還有 {len(holes)-5} 段漏掉")
        for lv, why, at, text in halluc[:6]:
            print(f"   {'🔴' if lv == 'red' else '🟡'} {at:.1f}s {why}：「{text}」")
    return ok, cov, holes, halluc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media", nargs="+", help="素材檔(可多個)")
    ap.add_argument("--transcript", default=None, help="指定逐字稿(只在單一素材時有效)")
    ap.add_argument("--min", type=float, default=0.8, help="覆蓋率紅燈門檻,預設 0.8")
    args = ap.parse_args()

    bad = []
    for m in args.media:
        media = Path(m).expanduser()
        if not media.exists():
            print(f"🔴 找不到檔案: {media}")
            bad.append(media.name)
            continue
        tr = Path(args.transcript).expanduser() if args.transcript and len(args.media) == 1 \
            else find_transcript(media)
        if tr is None or not tr.exists():
            print(f"🔴 {media.name}:找不到逐字稿,先跑 transcribe.py")
            bad.append(media.name)
            continue
        ok, *_ = check(media, tr, args.min)
        if not ok:
            bad.append(media.name)

    if bad:
        print(f"\n🔴 {len(bad)} 支沒過:{'、'.join(bad)}")
        print("   → 用更大的模型重跑(--model medium),或確認那幾段是不是真的沒人講話。")
        print("   → 沒處理完不要進剪輯,字幕會對不上。")
        sys.exit(1)
    print("\n✅ 全部通過,可以進剪輯。")


if __name__ == "__main__":
    main()

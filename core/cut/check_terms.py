
"""中國用語檢查（台灣用語）：程式比對，AI 不用讀詞表，只看到比對到的那幾行，幾乎不花用量。

詞表：
  banned_words.json   自己定的，一律擋（例：數字人、視頻）
  terms_tw.json       從 zhtw（MIT 授權，github.com/rajatim/zhtw）的詞庫整理、分兩級：
                      擋＝台灣人一看就知道是中國用語；提醒＝台灣也有人用、看情境；簡體字一律擋
要加減：改那兩個 .json，不用改程式。某個詞在你們這裡是對的，加進 terms_tw.json 的「略過」。

用法：
  ~/diandian-muse/py check_terms.py <檔案或資料夾> [...]       → 列出比對到的；有「擋」結束代碼 1
  ~/diandian-muse/py check_terms.py --hook [路徑關鍵字 ...]     → 當 Claude Code Hook 用（PostToolUse，matcher Write|Edit|MultiEdit），
                                                   只查路徑含關鍵字的檔；有「擋」要 AI 當場改，「提醒」只附註
  import：scan(文字) → [(等級, 詞, 建議, 第幾行, 那行)]
"""
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
EXT = (".srt", ".ass", ".vtt", ".txt", ".md", ".html", ".csv", ".json")
_T = None
_SIMP = {}


def terms():
    global _T
    if _T is None:
        block, warn, skip = {}, {}, set()
        try:
            d = json.loads((HERE / "terms_tw.json").read_text(encoding="utf-8"))
            block.update(d.get("擋", {}))
            warn.update(d.get("提醒", {}))
            skip = set(d.get("略過", []))
            _SIMP.update(d.get("簡體字", {}))
        except Exception:
            pass
        try:
            block.update(json.loads((HERE / "banned_words.json").read_text(encoding="utf-8"))["words"])
        except Exception:
            pass
        for k in skip:
            block.pop(k, None)
            warn.pop(k, None)
        for k in block:
            warn.pop(k, None)

        _T = sorted([(k, v, "擋") for k, v in block.items()] + [(k, v, "提醒") for k, v in warn.items()],
                    key=lambda x: -len(x[0]))
    return _T


def scan(text, simp_check=True):
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        if not re.search(r"[一-鿿]", line):
            continue
        used = [False] * len(line)
        for k, v, lv in terms():
            i = line.find(k)
            while i >= 0:
                if not any(used[i:i + len(k)]) and not (v in line and line.find(v) <= i < line.find(v) + len(v)):
                    for j in range(i, i + len(k)):
                        used[j] = True
                    hits.append((lv, k, v, n, line.strip()))
                i = line.find(k, i + len(k))
        kana = re.search(r"[぀-ヿ]", line)
        simp = [] if kana or not simp_check else [c for i, c in enumerate(line) if c in _SIMP and not used[i]]
        if simp:
            hits.append(("擋", "".join(dict.fromkeys(simp)), "".join(_SIMP[c] for c in dict.fromkeys(simp)) + "（簡體字）", n, line.strip()))
    return hits


NO_SIMP = re.compile(r"台語|台羅|粵語|廣東話|客語|日文|日語")


def scan_file(p):
    try:
        return scan(pathlib.Path(p).read_text(encoding="utf-8-sig", errors="ignore"), not NO_SIMP.search(str(p)))
    except Exception:
        return []


def describe(hits, name="", limit=8):
    b = [h for h in hits if h[0] == "擋"]
    w = [h for h in hits if h[0] == "提醒"]
    out = []
    if b:
        out.append(f"中國用語（要改）{name}：" + "；".join(f"第{h[3]}行「{h[1]}」→「{h[2]}」" for h in b[:limit]) +
                   (f"…共 {len(b)} 處" if len(b) > limit else ""))
    if w:
        out.append(f"可能是中國用語（看情境，台灣通常用右邊）{name}：" +
                   "；".join(f"第{h[3]}行「{h[1]}」→「{h[2]}」" for h in w[:limit]) + (f"…共 {len(w)} 處" if len(w) > limit else ""))
    return "\n".join(out)


def hook(include):
    """Claude Code Hook 模式（PostToolUse：Write|Edit|MultiEdit）。寫完檔就查；有「擋」就要 AI 當場改，「提醒」只附註。
    include：路徑要含其中一個字串才查（不給＝全部查）。任何錯誤一律放行。"""
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="ignore") or "{}")
        p = ((d.get("tool_input") or {}).get("file_path") or "").replace("\\", "/")
        skip = [k[1:] for k in include if k.startswith("!")]
        include = [k for k in include if not k.startswith("!")]
        if not p.lower().endswith(EXT) or (include and not any(k in p for k in include)) or any(k in p for k in skip):
            return
        h = scan_file(p)
        if not h:
            return
        msg = describe(h, "（" + pathlib.Path(p).name + "）")
        if any(x[0] == "擋" for x in h):
            out = {"decision": "block", "reason": "【台灣用語檢查】" + msg + "\n請當場改掉再繼續（這是在講規定、引用原文、台語漢字的，可以不改，回報時說明）。"}
        else:
            out = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "【台灣用語提醒】" + msg}}
        sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
    except Exception:
        pass


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--hook":
        hook(sys.argv[2:])
        sys.exit(0)
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    bad = False
    for a in sys.argv[1:]:
        p = pathlib.Path(a)
        files = [f for f in p.rglob("*") if f.suffix.lower() in EXT] if p.is_dir() else [p]
        for f in files:
            h = scan_file(f)
            if h:
                print(f"== {f}\n{describe(h, limit=30)}")
                bad = bad or any(x[0] == "擋" for x in h)
    sys.exit(1 if bad else 0)

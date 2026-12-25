#!/usr/bin/env python3

"""點點剪｜越用越像你：每支片過案後，AI 把這次用戶改過的地方整理成「我的習慣」。

存放：~/.cut-helper/我的習慣/
  習慣.md        要 AI 判斷的偏好（例：喜歡溫暖色調、片頭不要太花），每次剪片前背景總管把它放進給 AI 的說明。
  檢查/<名稱>.py  可以用程式量的（例：字幕一行最多 14 字、片頭不超過 3 秒、配樂比旁白小 15dB），
                 出片關卡（gate.py）每次都跑，沒過就擋下來要 AI 修。
  工具/<名稱>.py  AI 為這位用戶自己寫過的程式（內建做不到的特別手法，diy_hook 規定先存在 <素材資料夾>/_ir/自製/），
                 過案時整理成可以重用的版本，下次剪片先拿來用。
                 通用的（別的用戶也會需要）另外寫回報草稿，用戶同意才用 feedback.py 送給點點剪改進。

檢查檔的格式（AI 產生時照這個寫）：
    NAME = "字幕一行最多 14 字"            # 一句話，關卡報告會顯示
    def check(video, srt, sess):          # video、srt 是路徑字串（srt 可能是 None），sess 是 session.json 的 cut_helper
        return []                         # 沒問題回空清單；有問題回 ["第 12 句 16 字：……", …]

用法：
  ~/diandian-muse/py habits.py run <影片> [字幕] [session.json]   跑全部檢查，印 JSON {"fail": [...], "warn": [...]}
  ~/diandian-muse/py habits.py test <檢查檔.py> <影片> [字幕]       試跑一支（AI 寫完先拿這支成片試，要通過才算寫好）
  ~/diandian-muse/py habits.py list                              列出目前的習慣和檢查
  ~/diandian-muse/py habits.py done <素材資料夾>                    整理完做記號（finish.py 看到記號才刪審片紀錄）
  ~/diandian-muse/py habits.py learn <素材資料夾>                   印出過案後的整理步驟（用戶貼檢討報告提示詞時用）
"""
import json
import subprocess
import sys
from pathlib import Path

HOME = Path.home() / ".cut-helper" / "我的習慣"
MD = HOME / "習慣.md"
CHK = HOME / "檢查"
TOOLS = HOME / "工具"
TIMEOUT = 120
MAX_LINES = 30


def rule_text():
    """給背景剪片 AI 的一段說明：用戶的習慣。沒有就回空字串。"""
    t = ""
    if MD.is_file():
        body = MD.read_text(encoding="utf-8").strip()
        if body:
            t += ("- **這位用戶的習慣**（之前過案的片學到的，沒跟這次頁面選項衝突就照做；衝突以這次頁面選的為準）：\n"
                  + "\n".join("  " + l for l in body.splitlines() if l.strip()) + "\n")
    chks = sorted(CHK.glob("*.py")) if CHK.is_dir() else []
    if chks:
        t += f"- 用戶還有 {len(chks)} 條自動檢查（{CHK}），出片關卡會跑，剪的時候就照著做。\n"
    tl = tools_list()
    if tl:
        t += f"- 用戶以前存的自製工具（{TOOLS}，要做同樣的事先用它們，不要重寫）：\n" + "\n".join("  - " + x for x in tl) + "\n"
    return t


def tools_list():
    """我的習慣/工具 裡每支程式：「檔名：第一行說明」。"""
    out = []
    for f in sorted(TOOLS.glob("*")) if TOOLS.is_dir() else []:
        if f.suffix.lower() not in (".py", ".html", ".js", ".mjs"):
            continue
        first = ""
        for ln in f.read_text(encoding="utf-8", errors="ignore").splitlines()[:12]:
            ln = ln.strip().strip('#"/*<!-> ').strip()
            if ln and not ln.startswith(("-*-", "!/usr", "coding", "import", "from ")):
                first = ln[:80]
                break
        out.append(f"{f.name}：{first}" if first else f.name)
    return out


def own_code(folder):
    d = Path(folder) / "_ir" / "自製"
    return [f for f in sorted(d.glob("*")) if f.is_file() and f.suffix.lower() in (".py", ".html", ".js", ".mjs", ".ps1")] if d.is_dir() else []


def needs_learn(folder):
    """過案後要不要先整理（有審片紀錄、或有自製程式），而且還沒整理。"""
    f = Path(folder)
    return ((f / "_審片意見").is_dir() or bool(own_code(f))) and not is_done(f)


def _one(f: Path, video, srt, sess_path):
    code = ("import json,sys,runpy\n"
            "g=runpy.run_path(sys.argv[1])\n"
            "s={}\n"
            "if sys.argv[4]:\n"
            "    try: s=json.load(open(sys.argv[4],encoding='utf-8')).get('cut_helper',{}) or {}\n"
            "    except Exception: s={}\n"
            "r=g['check'](sys.argv[2], sys.argv[3] or None, s) or []\n"
            "print(json.dumps({'name': g.get('NAME', ''), 'fail': [str(x) for x in r]}, ensure_ascii=False))\n")
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(f), str(video), str(srt or ""), str(sess_path or "")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT,
                           creationflags=0x08000000 if sys.platform == "win32" else 0)
        out = json.loads(p.stdout.strip().splitlines()[-1])
        return out.get("name") or f.stem, out.get("fail", []), None
    except subprocess.TimeoutExpired:
        return f.stem, [], f"超過 {TIMEOUT} 秒，跳過"
    except Exception as e:
        return f.stem, [], f"檢查檔出錯，跳過（{e}）：請修 {f}"


def run(video, srt=None, sess_path=None):
    fail, warn = [], []
    for f in sorted(CHK.glob("*.py")) if CHK.is_dir() else []:
        name, bad, err = _one(f, video, srt, sess_path)
        if err:
            warn.append(f"你的習慣「{name}」：{err}")
        elif bad:
            fail.append(f"你的習慣「{name}」沒做到（用戶之前改過，照他的習慣修）：" + "；".join(bad[:5]))
    return fail, warn


def tools_prompt(folder):
    code = own_code(folder)
    if not code:
        return "5. "
    import feedback
    fb = Path(__file__).with_name("feedback.py")
    return (
        f"5. 這支片有 {len(code)} 支 AI 自己寫的程式（內建做不到的手法）：" + "、".join(f.name for f in code) + f"（在 {Path(folder) / '_ir' / '自製'}）。逐支判斷：\n"
        f"   - 整理成能重用的版本存到 {TOOLS}：拿掉寫死的這支片路徑、片名、台詞，改成參數；檔案開頭第一行寫一句「做什麼用」，再寫用法。"
        "已經有做同樣事的工具就合併進去，不要多一支。只跟這支片內容有關、換一支片就用不到的，不用存。\n"
        "   - 再判斷是「通用」還是「個人」：通用＝別的用戶剪同類型的片也會需要、點點剪內建該有卻沒有（例：旁白片的分段對時、某種常見轉場）；"
        "個人＝只是這位用戶自己的口味或特別要求。個人的存進工具就好。"
        f"通用的寫一份回報 {Path(folder) / '_ir' / '自製' / '回報.md'}：點點剪缺什麼、這次怎麼補的、整理後的程式全文，"
        f"再跑 ~/diandian-muse/py \"{fb}\" --摘要 \"建議內建：<一句話>\" --內容 \"<回報.md>\" --資料夾 \"{folder}\" --預覽。"
        "**不要自己加 --送出**：最後回報時用白話問用戶「這個做法別人也用得到，要不要送給點點剪改進」，他說好才送。\n6. "
    )


def learn_prompt(folder: Path):
    """過案後給背景 AI 的指示：把這次用戶改過的地方整理成習慣。"""
    return (
        "審片過案了。最後一步「越用越像你」：把這位用戶這次審片改過的地方，整理成以後每支片都適用的習慣。\n"
        f"1. 讀這支片所有審片意見：{folder / '_審片意見'} 底下每一份 .md（每一版的修改清單、要刪的段落、字幕改了什麼），"
        f"和 {folder / '_ir' / '修改對照.json'}、{folder / '_ir' / '背景備註.md'}（有的話）。\n"
        "（沒有審片意見就跳過 1～4。）\n"
        "2. 挑出「下次換一支片也會一樣要求」的：例如字幕長度、字級、片頭長短、節奏快慢、配樂大小聲、喜歡或討厭的特效、色調、用詞。"
        "只跟這支片內容有關的（某句講錯、某個畫面換掉、錯字）不算，不要記。一條都沒有就什麼都不做。\n"
        f"3. 每一條分兩種：\n"
        f"   - 可以用程式量出來的（數字、秒數、字數、音量、有沒有用某個特效 id）→ 在 {CHK} 寫一支檢查檔，格式照 {Path(__file__)} 開頭的說明；"
        "門檻照用戶實際改成的樣子定，不要更嚴。寫完用 "
        f"~/diandian-muse/py \"{Path(__file__)}\" test <檢查檔> \"<這支成片>\" \"<字幕>\" 試跑，這支過案的成片一定要通過，沒過就是門檻訂錯，改到通過。"
        "再用 ffmpeg 在 _ir 做一支幾秒的「故意不合格」小片（或小字幕檔）試跑，一定要抓到，抓不到就是檢查寫錯（例：問題持續到片尾、沒有結束時間的情況），改到抓得到；試完刪掉那支小片。"
        "只用 Python 內建模組和 ffprobe／ffmpeg，不連網路、不改任何檔案、不刪檔。\n"
        f"   - 要 AI 判斷的（風格、感覺、取捨）→ 寫進 {MD}，一條一行，開頭「- 」，結尾標〔月-日〕，一句話講清楚要怎麼做。\n"
        f"4. 已經有的習慣先讀過（~/diandian-muse/py \"{Path(__file__)}\" list）：同一件事就改那一條、不要重複加；這次的要求跟舊的相反，以這次為準，"
        f"直接改掉或刪掉舊的。{MD.name} 最多 {MAX_LINES} 條，滿了合併相近的或刪最舊的。\n"
        + tools_prompt(folder) +
        f"做完（就算一條都沒有）執行 ~/diandian-muse/py \"{Path(__file__)}\" done \"{folder}\"，最後用一兩句話回報新增或修改了哪幾條。"
    )


DONE = "習慣已整理.txt"


def mark_done(folder: Path):
    ir = Path(folder) / "_ir"
    ir.mkdir(exist_ok=True)
    (ir / DONE).write_text("過案後已整理用戶習慣\n", encoding="utf-8")


def is_done(folder: Path):
    return (Path(folder) / "_ir" / DONE).is_file()


def main():
    a = sys.argv[1:]
    if a and a[0] == "learn":
        print(learn_prompt(Path(a[1]).resolve()))
        return
    if a and a[0] == "done":
        mark_done(Path(a[1]))
        print("已記下：這支片的習慣整理好了")
        return
    if not a or a[0] == "list":
        print(f"== {MD} ==")
        print(MD.read_text(encoding="utf-8") if MD.is_file() else "（還沒有）")
        print(f"== {CHK} ==")
        for f in sorted(CHK.glob("*.py")) if CHK.is_dir() else []:
            print("-", f.name)
        return
    if a[0] == "run":
        f, w = run(a[1], a[2] if len(a) > 2 else None, a[3] if len(a) > 3 else None)
        print(json.dumps({"fail": f, "warn": w}, ensure_ascii=False, indent=1))
    elif a[0] == "test":
        name, bad, err = _one(Path(a[1]), a[2], a[3] if len(a) > 3 else None, None)
        if err:
            print(f"✗ {name}：{err}")
            sys.exit(1)
        print(f"✓ {name}：通過" if not bad else f"✗ {name}：" + "；".join(bad))
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()


"""點點剪｜不重複造輪子的 Hook（Claude Code PreToolUse／Write、Bash）。外掛裝好就生效，用戶電腦也一樣。

：上次的 AI 接到任務自己寫了一千行合成程式，點點剪明明有工具；用戶的 Claude 也會這樣，浪費用戶的用量。
- 在點點剪的片裡，AI 要寫「做影片、聲音、動畫」的程式時先擋一次，列出內建工具和用戶以前存的自製工具。
- 內建真的做不到（用戶要的手法比較特別）才自己寫：檔案前幾行寫「內建做不到：〈缺什麼〉」，存到 <素材資料夾>/_ir/自製/。
  過案時 habits.py 會整理：個人用法存進「我的習慣/工具」下次直接用；通用的寫成回報草稿，用戶同意才送給點點剪改進。
- 例外：外掛自己的程式、我的習慣資料夾、照範本複製的動畫（flat_lib／l3d_lib／b3d_lib）、ddrender 產生的 render.py。
- 任何意外錯誤一律放行，不卡住工作。
- 背景剪片（DIANDIAN_AUTO）時，不准改點點剪自己的程式：實剪，AI 被檢查擋下就直接去改檢查程式。
"""
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CODE = re.compile(r"\.(py|js|mjs|cjs|ts|html?|ps1|bat|sh)$", re.I)
MEDIA = re.compile(r"ffmpeg|moviepy|\bcv2\b|from PIL|import PIL|ImageDraw|pydub|soundfile|\.mp4|\.wav|\.mov|"
                   r"<canvas|@keyframes|requestAnimationFrame|gsap|three\.|drawtext|xfade|amix|overlay=", re.I)
TEMPLATE = re.compile(r"flat_lib\.js|l3d_lib\.js|b3d_lib|_工具/fx\.js|_工具/fit\.js|import ddrender|ddrender\.main")
MARK = re.compile(r"內建做不到\s*[:：]\s*\S.{3,}")
BASH_WRITE = re.compile(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*[\"']?([^\s\"'|;&<>]+\.(?:py|js|mjs|cjs|html?|ps1))(?![\w.])", re.I)


def out(reason):
    sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                               "permissionDecisionReason": reason}}, ensure_ascii=False).encode("utf-8"))
    sys.exit(0)


def film_folder(paths):
    for p in paths:
        for x in [p, *p.parents][:6]:
            if (x / "_ir" / "session.json").is_file():
                return x
    return None


def inside(p, base):
    try:
        p.resolve().relative_to(base.resolve())
        return True
    except Exception:
        return False


def plugin_of(p):
    """這個路徑在哪一份點點剪外掛裡（不管裝在哪）；不在就 None"""
    p = Path(p)
    for x in [p, *p.parents]:
        f = x / ".claude-plugin" / "plugin.json"
        if f.is_file():
            try:
                return x if "diandian" in str(json.loads(f.read_text(encoding="utf-8")).get("name")) else None
            except Exception:
                return None
    return None


def bash_targets(cmd, cwd):
    """指令會寫到、改到、刪到的檔（看得出來的才算）"""
    var = {m[1]: m[2].strip("\"'") for m in re.finditer(r"(?:^|[\s;&(])([A-Za-z_]\w*)=(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|]+)", cmd)}
    for k in sorted(var, key=len, reverse=True):
        cmd = cmd.replace("${" + k + "}", var[k]).replace("$" + k, var[k])
    q = r"(\"[^\"\n]+\"|'[^'\n]+'|[^\s\"'|;&<>()]+)"
    got = []
    here = Path(cwd)
    shell = re.sub(r"<<-?\s*[\"']?(\w+)[\"']?(.*?)\n\s*\1\b", r"\2", cmd, flags=re.S) if "<<" in cmd and "<<<" not in cmd else cmd
    shell = re.sub(r"(<<[^\n]*)\n.*", r"\1", shell, flags=re.S)
    for part in re.split(r"&&|\|\||[;\n|]", shell):
        part = part.strip().lstrip("({ ")
        arg = [a.strip("\"'") for a in re.findall(q, part)]
        if not arg:
            continue
        bare = re.sub(r"(>\s*)?(\"[^\"]*\"|'[^']*')", lambda m: m[0] if m[1] else " ", part)
        hit = re.findall(r"(?<![0-9&=-])>>?\s*" + q, bare)
        if arg[0] == "cd" and len(arg) > 1:
            here = here / _win(arg[1])
        elif arg[0] == "tee":
            hit += arg[1:]
        elif arg[0] in ("sed", "perl") and any(re.match(r"-[a-zA-Z]*i", a) for a in arg[1:]):
            hit += arg[2:]
        elif arg[0] in ("cp", "mv", "install") and len(arg) > 2:
            hit += arg[1:] if arg[0] == "mv" else arg[-1:]
        elif arg[0] in ("rm", "truncate"):
            hit += arg[1:]
        got += [here / _win(h.strip("\"'")) for h in hit]
    s = r"[rf]?[\"']([^\"'\n]+)[\"']"
    names = {m[1]: m[2] for m in re.finditer(r"\b(\w+)\s*=\s*(?:\w+\.)?(?:Path\()?\s*" + s, cmd)}
    for m in re.finditer(r"open\(\s*(?:" + s + r"|(\w+))\s*,\s*(?:mode=)?[\"'][wa]|Path\(\s*" + s + r"\s*\)\.write_|\b(\w+)\.write_(?:text|bytes)", cmd):
        f = m[1] or m[3] or names.get(m[2] or m[4] or "")
        if f:
            got.append(here / _win(f))
    return got


def _win(p):
    m = re.match(r"/([a-zA-Z])/(.*)", p) if os.name == "nt" else None
    return f"{m[1]}:/{m[2]}" if m else p


def keep_plugin(tool, ti, cwd):
    """背景剪片時改到點點剪自己的程式：擋。暫存檔（__pycache__、素材包下載）是程式自己寫的，不經過這裡。"""
    fs = [Path(cwd) / ti["file_path"]] if tool in ("Write", "Edit", "MultiEdit") and ti.get("file_path") else bash_targets(ti.get("command") or "", cwd) if tool == "Bash" else []
    for f in fs:
        if plugin_of(f):
            out(f"不能改點點剪自己的程式（{f.name}）：下次更新會被蓋掉，檢查也會失準。\n"
                "- 檢查擋下來的，先照它說的改這支片的清單或素材。\n"
                "- 真的是檢查弄錯：換一個不會被擋的做法把片子剪完，並在 _ir/背景備註.md 寫一行「檢查誤擋：〈它說什麼、為什麼不對〉」，用戶會看到。\n"
                "- 這支片要用的特別程式，寫在 <素材資料夾>/_ir/自製/。")


def tools_text():
    try:
        sys.path.insert(0, str(HERE))
        import habits
        t = habits.tools_list()
        return ("\n- 用戶以前存的自製工具（先看能不能直接用）：\n" + "\n".join(f"  - {x}" for x in t)) if t else ""
    except Exception:
        return ""


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", errors="ignore")
    d = json.loads(raw) if raw.strip() else {}
    tool, ti = d.get("tool_name"), d.get("tool_input") or {}
    cwd = Path(d.get("cwd") or ".")
    if os.environ.get("DIANDIAN_AUTO"):
        keep_plugin(tool, ti, cwd)
    if tool == "Write":
        fp, body = ti.get("file_path") or "", ti.get("content") or ""
    elif tool == "Bash":
        cmd = ti.get("command") or ""
        m = BASH_WRITE.search(cmd)
        if not m or "<<" not in cmd:
            return
        fp, body = m.group(1), cmd
    else:
        return
    if not CODE.search(fp):
        return
    if tool == "Bash" and not Path(fp).is_absolute():
        for c in re.findall(r"(?:^|[;&(\n])\s*cd\s+[\"']?([^\"';&|\n]+?)[\"']?\s*(?=[;&\n])", ti.get("command", "")[:m.start()]):
            cwd = cwd / _win(c)
    p = Path(fp) if Path(fp).is_absolute() else cwd / fp
    if inside(p, ROOT) or inside(p, Path.home() / ".cut-helper" / "我的習慣"):
        return
    sys.path.insert(0, str(HERE))
    import footage
    folder = film_folder([p.parent, *sorted(footage.films_in(cwd), key=lambda x: -(x / "_ir" / "session.json").stat().st_mtime)[:1], cwd])
    if not folder and os.environ.get("DIANDIAN_AUTO") != "1":
        return
    if not MEDIA.search(body) or TEMPLATE.search(body):
        return
    head = "\n".join(body.splitlines()[:15])
    own = (folder / "_ir" / "自製") if folder else Path("<素材資料夾>/_ir/自製")
    if MARK.search(head):
        if folder and not inside(p, own):
            out(f"自製程式要存到 {own}（不要放暫存資料夾：系統會清掉，上次就這樣弄丟整套程式），檔名照用途取，例「旁白分段對時.py」。")
        return
    out("點點剪有內建工具，先用內建的，不要自己重寫：\n"
        f"- 整支合成、轉場、色調、字幕對時、混音、審片版／高畫質 → 寫 _ir/work/成片清單.json，跑 ~/diandian-muse/py \"{HERE / 'ddrender.py'}\" --init \"<素材資料夾>\" 產生 render.py（格式在 ddrender.py 開頭）\n"
        "- 動畫、字卡 → 先查特效目錄；扁平說明／輕 3D 複製 扁平動畫、輕3D 範本改題目，用 flat_render.py 輸出，再放進清單的「疊圖」\n"
        "- 多行排字 textcard.py；配音 voice.py；配樂 music_bed.py；色調 apply_look.py；網頁錄影 url_shots.py；"
        "開合嘴 cheap_talk.py；本機生圖、去背 local_gen.py；讀畫面上的字 ocr.py；素材內容 content_index.py（都在 " + str(HERE) + "）"
        + tools_text() +
        f"\n內建真的做不到（用戶要的手法比較特別）才自己寫：檔案前幾行加一行註解「內建做不到：〈哪個工具缺什麼〉」，存到 {own}。"
        "過案時會整理：個人用法存進用戶的「我的習慣」下次直接用，通用的寫成回報給點點剪改進。")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass


"""點點剪｜LUT 跟素材色域對不上就擋（上次：Canon C-Log3 素材色域是 BT.709，
卻套了「Canon Log3 (cinema) to Rec709」（給 Cinema Gamut 用的），臉一下太紅一下太黃，連調三版）。

看兩邊：
- 素材：ffprobe 的 color_primaries（bt709／bt2020…）。
- LUT：檔名＋.cube 檔頭（TITLE、# Gamut : …）。檔名不可靠（這次錯的那個被改名成 clog3.cube），所以一定讀檔頭。
判斷：素材 bt709 卻套 cinema／Cinema Gamut／BT2020／S-Gamut 輸入的 LUT → 擋；素材 bt2020 卻套 BT709 輸入的 → 擋。看不出來的不擋。

用法：
  ~/diandian-muse/py lut_check.py <影片> <lut.cube>      # 單獨檢查，印 OK 或問題
  也是 PreToolUse(Bash) Hook：指令裡有 lut3d 就自動檢查 -i 的影片跟用到的 .cube。任何意外一律放行。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


WIDE = re.compile(r"cinema[\s_-]*gamut|\(\s*cinema\s*\)|^\s*cinema\s*$|log[\s_-]*\d?[\s_-]*cinema(?![a-z])|bt\.?2020|rec\.?2020|s-?gamut|v-?gamut|"
                  r"(?<![a-z])(?:dci[\s_-]?|display[\s_-]?)?p3(?:[\s_-]?d\d\d)?(?![a-z0-9])|wide[\s_-]*gamut", re.I)
NARROW = re.compile(r"bt\.?709|rec\.?709", re.I)
JY_LUT = Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro" / "User Data" / "Resources" / "Lut"


def primaries(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_primaries",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "").strip().split(",")[0].lower()


def lut_input(cube):
    """LUT 要的輸入色域：'wide'、'709' 或 None（看不出來）。"""
    cube = Path(cube)
    head = ""
    try:
        with open(cube, encoding="utf-8", errors="ignore") as f:
            for _ in range(40):
                ln = f.readline()
                if not ln:
                    break
                if re.match(r"\s*[-\d.]+\s+[-\d.]+\s+[-\d.]+\s*$", ln):
                    break
                head += ln
    except Exception:
        pass
    m = re.search(r"#\s*Gamut\s*:\s*(.+?)\s+to\s+", head, re.I)
    src = m.group(1) if m else ""
    if not src:
        t = re.search(r'TITLE\s+"([^"]+)"', head)
        src = (t.group(1) if t else "") + " " + cube.stem
        src = re.split(r"\bto\b|-to-|_to_", src, maxsplit=1, flags=re.I)[0] + " " + (m.group(0) if (m := re.search(r"\([^)]*\)", src)) else "")
    if WIDE.search(src):
        return "wide"
    if NARROW.search(src):
        return "709"
    return None


def suggest():
    try:
        return [p.name for p in JY_LUT.iterdir() if p.is_dir() and p.name.upper().startswith("BT709_")][:3]
    except Exception:
        return []


def check(video, cube):
    """回問題文字或 None。"""
    pr, need = primaries(video), lut_input(cube)
    if not pr or pr in ("unknown", "unspecified") or not need:
        return None
    if pr == "bt709" and need == "wide":
        alt = suggest()
        return (f"LUT 跟素材色域對不上：{Path(video).name} 的色域是 BT.709，{Path(cube).name} 是給寬色域（Cinema Gamut／BT.2020）用的，"
                "套下去臉會偏紅偏黃。改用輸入是 BT.709 的 LUT" + (f"，剪映內建就有：{'、'.join(alt)}" if alt else "（Canon 是 BT709_CanonLog3-to-BT709_WideDR）"))
    if pr == "bt2020" and need == "709":
        return f"LUT 跟素材色域對不上：{Path(video).name} 的色域是 BT.2020，{Path(cube).name} 是給 BT.709 用的，改用 BT2020 開頭的 LUT"
    return None


VID = re.compile(r"\.(mp4|mov|mxf|mts|m4v|avi|mkv)$", re.I)


def from_command(cmd, cwd):
    """從 ffmpeg 指令抓 -i 影片和 lut3d 的 .cube。"""
    ins = [a or b or c for a, b, c in re.findall(r"-i\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))", cmd)]
    cubes = [c.replace("\\:", ":").replace("\\\\", "\\") for c in re.findall(r"([^\s'\"=;,\[\]]+?\.cube)", cmd, re.I)]
    fix = lambda p: Path(p) if Path(p).is_absolute() else Path(cwd) / p
    return [fix(v) for v in ins if VID.search(v)], [fix(c) for c in cubes]


def hook():
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="ignore") or "{}")
        if d.get("tool_name") != "Bash":
            return
        cmd = (d.get("tool_input") or {}).get("command") or ""
        if "lut3d" not in cmd or ".cube" not in cmd.lower() or "色域已確認" in cmd:
            return
        vids, cubes = from_command(cmd, d.get("cwd") or ".")
        bad = [m for v in vids if v.is_file() for c in cubes if c.is_file() for m in [check(v, c)] if m]
        if bad:
            sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                    "permissionDecisionReason": "\n".join(dict.fromkeys(bad)) +
                                    "\n（確定相機真的設成寬色域、只是檔案標錯，指令最後加註解 # 色域已確認 就放行）"}}, ensure_ascii=False).encode("utf-8"))
    except Exception:
        return


if __name__ == "__main__":
    if len(sys.argv) >= 3:
        print(check(sys.argv[1], sys.argv[2]) or "OK")
    else:
        hook()

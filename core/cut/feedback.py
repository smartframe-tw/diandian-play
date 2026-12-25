"""點點剪封測回報：用戶的 Claude 把卡關、bug、踩坑寫成報告，用戶看過同意才送到公司的 Google 表單。

用法：
  ~/diandian-muse/py feedback.py --摘要 "一句話" --內容 報告.md [--資料夾 素材資料夾] --預覽
      → 把「要送出的全文」存成 報告.md 旁邊的 _送出全文.txt 並印出來，給用戶看
  ~/diandian-muse/py feedback.py --摘要 "一句話" --內容 報告.md [--資料夾 素材資料夾] --送出
      → 用戶說「好」才跑這個

程式自動附上：點點剪版本、作業系統、這支片在頁面選的設定、目前進度、背景總管紀錄最後 60 行。
不附：影片、照片、聲音、金鑰。電腦使用者名稱換成 ~，看起來像金鑰的字串會遮掉。
送出後在 ~/.cut-helper/回報紀錄/ 留一份副本。
"""
import argparse
import datetime
import json
import platform
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

FORM = "https://docs.google.com/forms/d/e/1FAIpQLScOK-7mct6TcgoBXhOYKok4lncA0aIbCtGg3QH63oHsVijAmQ/formResponse"
F_SUMMARY = "entry.1395907096"
F_BODY = "entry.1694673580"
MAX_CHARS = 30000
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


PICK = ["mode", "has_footage", "form", "ratio", "rhythm", "sfx", "music_use", "music_source", "mood", "tone",
        "transition", "title_cards", "motion_fx", "length", "speed", "checkpoints", "no_footage_source", "paid_ok"]


def version():
    return (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip()


def scrub(s: str) -> str:
    home = str(Path.home())
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        s = s.replace(h, "~")
    s = re.sub(r"(?i)((?:[a-z]:|/[a-z])?[\\/]+users[\\/]+)[^\\/\s\"'<>|:*?]+", r"\1[帳號]", s)
    s = re.sub(r"(?i)https?://(?:drive|docs|photos)\.google\.com/[^\s\"'<>)\]}，。、）」]*", "[雲端連結已遮]", s)
    s = re.sub(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", "[信箱已遮]", s)
    s = re.sub(r"(?i)\b(bearer\s+)[\w.\-~+/=]{8,}", r"\1[已遮]", s)

    s = re.sub(r"(?i)https?://[\w\-]+(?:\.[\w\-]+)*\.trycloudflare\.com[^\s\"'<>)\]}，。、）」]*", "[手機連結已遮]", s)
    s = re.sub(r"(?i)[\w\-]+\.trycloudflare\.com", "[手機連結已遮]", s)
    s = re.sub(r"(?i)((?:[?&]|&amp;|%3F|%26)(?:k|key|token|auth|sig|signature|access_token|code|pwd|password|resourcekey)(?:=|%3D))[^&\s\"'<>)\]}，。、）」]+", r"\1[已遮]", s)
    s = re.sub(r"(?i)\b((?:rk|ddk)=)[0-9A-Za-z_\-]{8,}", r"\1[已遮]", s)
    s = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[金鑰已遮]", s)
    s = re.sub(r"sk-[0-9A-Za-z_\-]{16,}", "[金鑰已遮]", s)
    s = re.sub(r"\b(gh[pousr]_|hf_)[0-9A-Za-z]{20,}", "[金鑰已遮]", s)

    s = re.sub(r"(?i)(pass(?:word|wd)|密碼|金鑰|api[_ \-]?key|secret(?:[_ \-]?key)?|(?-i:_KEY))(?!\w)[\"']?\s*[:=：]\s*(?!\[金鑰已遮)\S+", r"\1: [已遮]", s)
    return re.sub(r"(?i)(key|token)(?!\w)([\"']?\s*[:=：]\s*)([\"']?)([^\s\"',;)\]}]+)", _scrub_word, s)


def _scrub_word(m):
    """key、token 後面可能是程式碼（key=lambda、key=len、key=str.lower）：看起來像金鑰的才遮。"""
    name, sep, quote, v = m.groups()
    keep = (v.startswith("[") or re.match(r"(lambda|None|True|False|str|int|float|bool|bytes|list|dict|tuple|self)(?![\w\-+/=])", v)
            or re.match(r"[A-Za-z_][\w.]*[(\[]", v))
    if not keep and "=" in sep and not quote:
        keep = re.fullmatch(r"[A-Za-z_.]+", v) and ("_" in v or "." in v or len(v) < (16 if name.lower() == "key" else 8))
        keep = keep or (name.lower() == "key" and len(v) < 6 and v.isascii())
    return m.group(0) if keep else f"{name}: [已遮]"


def context(folder):
    out = [f"點點剪版本：{version()}",
           f"電腦：{platform.system()} {platform.release()}（{platform.machine()}），Python {platform.python_version()}"]
    if not folder:
        return "\n".join(out)
    ir = Path(folder) / "_ir"
    try:
        ch = json.loads((ir / "session.json").read_text(encoding="utf-8")).get("cut_helper", {})
        out.append("頁面選項：" + json.dumps({k: ch.get(k) for k in PICK if ch.get(k) is not None}, ensure_ascii=False))
    except Exception:
        out.append("頁面選項：（讀不到 session.json）")
    try:
        p = json.loads((ir / "進度.json").read_text(encoding="utf-8"))
        out.append(f"目前進度：{p.get('stage')}｜{p.get('label')}｜版本數 {len(p.get('versions') or [])}")
    except Exception:
        pass
    log = ir / "背景總管.log"
    if log.is_file():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
        out.append("── 背景總管紀錄（最後 60 行）──\n" + "\n".join(lines))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--摘要", dest="summary", required=True)
    ap.add_argument("--內容", dest="body", required=True, help="Claude 寫好的報告檔（.md／.txt）")
    ap.add_argument("--資料夾", dest="folder")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--預覽", dest="preview", action="store_true")
    g.add_argument("--送出", dest="send", action="store_true")
    a = ap.parse_args()

    body_file = Path(a.body)
    text = body_file.read_text(encoding="utf-8")
    full = scrub(f"{text.strip()}\n\n════ 自動附上的資訊 ════\n{context(a.folder)}")
    if len(full) > MAX_CHARS:
        full = full[:MAX_CHARS] + "\n…（太長，後面截掉）"
    summary = scrub(a.summary)[:200]

    if a.preview:
        p = body_file.with_name("_送出全文.txt")
        p.write_text(f"摘要：{summary}\n\n{full}", encoding="utf-8")
        print(f"摘要：{summary}\n\n{full}\n\n（全文存在 {p}，用戶看過說「好」再加 --送出）")
        return

    data = urllib.parse.urlencode({F_SUMMARY: summary, F_BODY: full}).encode("utf-8")
    try:
        with urllib.request.urlopen(urllib.request.Request(FORM, data=data), timeout=30) as r:
            ok = r.status == 200
    except Exception as e:
        print(f"送不出去：{e}。請檢查網路再試一次；一直不行就把 {body_file} 用 Email 寄給老師。")
        sys.exit(1)
    keep = Path.home() / ".cut-helper" / "回報紀錄"
    keep.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    (keep / f"{stamp}.txt").write_text(f"摘要：{summary}\n\n{full}", encoding="utf-8")
    print(f"OK 已送出，謝謝回報！副本在 {keep / (stamp + '.txt')}" if ok else "送出時表單回了奇怪的狀態，請再試一次。")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

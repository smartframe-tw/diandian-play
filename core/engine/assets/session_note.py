#!/usr/bin/env python3
"""Beat Cut Editor — 把用戶的決定記進 _ir/session.json(一次記一項,不會蓋掉之前記的).

用戶每回答一題、每拍板一件事,就跑一次這支工具記下來。對話斷掉(額度用完、被關掉)之後,
新的對話靠這個檔知道「用戶已經選過什麼」,才不會把同樣的問題再問一遍。

用法:
    ~/diandian-muse/py session_note.py <素材資料夾> length="30 秒" mood=開心
    ~/diandian-muse/py session_note.py <素材資料夾> picked="美食組:蔥餅、鬆餅、漢堡、飲料" stage=選片
    ~/diandian-muse/py session_note.py <素材資料夾> picked='["IMG_2606.mov", "IMG_2613.mov"]'
    ~/diandian-muse/py session_note.py <素材資料夾>                 # 不帶東西:只印目前記了什麼

- 只改這次帶的欄位,其他欄位原封不動;值寫 - 代表把那一項清掉
- 值是 [ 或 { 開頭會當成 JSON 讀(清單、物件),其餘一律當文字
- 常用欄位:track(A/B/C/D)、mode(vlog)、length、mood、style、cards、music、
  picked、excluded、speakers、stage(剛過完哪一關)。要記別的自己取名就好
- updated(更新時間)自動填,不用帶
- 沒有 _ir/ 會自動建;寫檔是「先寫暫存檔再改名」,寫到一半斷掉不會把舊的弄壞
"""
import json
import os
import sys
import time
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

LABELS = {"track": "軌道", "mode": "模式", "length": "長度", "mood": "感覺", "style": "風格",
          "cards": "圖卡", "music": "配樂", "picked": "選了", "excluded": "不想出現",
          "speakers": "講話的人", "stage": "做到", "updated": "更新於"}


def parse_value(raw: str):
    raw = raw.strip()
    if raw[:1] in "[{":
        try:
            return json.loads(raw)
        except Exception:
            return raw
    return raw


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        sys.exit(__doc__)
    folder = Path(args[0]).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"找不到資料夾: {folder}")
    pairs = []
    for a in args[1:]:
        if "=" not in a or not a.split("=", 1)[0].strip():
            sys.exit(f"看不懂「{a}」——要寫成 欄位=內容,例如 length=\"30 秒\"")
        k, v = a.split("=", 1)
        pairs.append((k.strip(), v))

    path = folder / "_ir" / "session.json"
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            bak = path.with_name(f"session.broken-{time.strftime('%Y%m%d-%H%M%S')}.json")
            os.replace(path, bak)
            print(f"⚠️ 原本的 session.json 讀不懂,已另存成 {bak.name},重新記")
            data = {}

    if pairs:
        for k, v in pairs:
            if v.strip() == "-":
                data.pop(k, None)
            else:
                data[k] = parse_value(v)
        data["updated"] = time.strftime("%Y-%m-%d %H:%M")
        path.parent.mkdir(parents=True, exist_ok=True)
        for stale in path.parent.glob("session.json.tmp-*"):
            stale.unlink(missing_ok=True)
        tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        print(f"✅ 記下來了({len(pairs)} 項)。目前記著:")
    elif not data:
        print("還沒記任何決定")
        return
    else:
        print("目前記著:")
    for k, v in data.items():
        shown = "、".join(str(x) for x in v) if isinstance(v, list) else v
        print(f"  • {LABELS.get(k, k)}:{shown}")


if __name__ == "__main__":
    main()

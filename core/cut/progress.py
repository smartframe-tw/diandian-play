#!/usr/bin/env python3

"""剪片時，AI 每做完一個大步驟呼叫一次，點點剪頁面的進度條就會跟著動。
用法：~/diandian-muse/py progress.py "<素材資料夾>" <百分比 0-85> "<一句話>"
      ~/diandian-muse/py progress.py "<素材資料夾>" --等你 "<要用戶回對話做什麼>"    ← 只有一定要到對話做的事才用（登入、按權限視窗）；
        要他看東西、問他事情，一律用 ask_user.py 放在頁面上
用戶回答後，繼續做時照第一行再呼叫一次，頁面就恢復。
"""
import json
import os
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    folder, pct, label = Path(sys.argv[1]), sys.argv[2], " ".join(sys.argv[3:]) or ""
    p = folder / "_ir" / "進度.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    wait = pct in ("--等你", "--wait")
    try:
        pct = max(0, min(85, float(pct)))
    except ValueError:
        pct = d.get("pct", 0)
    if d.get("stage") == "等你審" and d.get("cp") and not wait:
        print("ok（頁面正在等用戶審「" + str(d["cp"]) + "」，先不換畫面）")
        sys.exit(0)
    if d.get("mode") == "對話":
        d["stage"] = "請回對話看一下" if wait else "收尾" if d.get("stage") == "收尾" else "修改中" if d.get("reviewed_once") else "剪輯中"
        d["review_url"] = None
        d.pop("paste", None)
        if d["stage"] == "收尾":
            pct = 100
    d.update(pct=pct, label=label[:60], updated=time.strftime("%H:%M:%S"))
    d.setdefault("stage", "剪輯中")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in range(60):
        try:
            os.replace(tmp, p)
            break
        except PermissionError:
            if i == 59:
                raise
            time.sleep(0.1)
    print("ok")

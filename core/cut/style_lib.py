
"""點點剪｜學來的風格。

不改點點剪的程式：學到的樣子存成「資料」，放在用戶自己的資料夾，頁面每次打開都會讀，
有幾個就多長出幾個選項（排在內建選項後面，附樣張）。點點剪更新也不會蓋掉。

存放：~/.cut-helper/學來的風格/<種類>/<名稱>/
  風格.json   {"name", "kind", "summary"(一句話，頁面上顯示), "做法"(怎麼做出一樣的樣子，至少 30 字),
               "範本": [這個資料夾裡可以直接重用的檔名…], "from"(學自哪支參考片), "film"(哪支片學的), "made"}
  樣張.png    頁面上的預覽圖（必要；用範本實際做出來的一格，不是參考片截圖）
  其他檔      範本本身：html、py、json、字型…（「範本」列的檔都要在）

種類：字卡、片名標題、動畫（節奏已經有「我的範本」）。
頁面選了學來的風格 → session 的 title_cards／title_anim.style／motion_fx 是「學來的：名稱」，
送出時 resolve() 寫入 card_learned／title_learned／fx_learned（資料夾、做法、範本），
特效 id 用「MY:名稱」（card_ids／title_ids／fx_ids），特效紀錄照樣每用一次寫一筆。

用法：
  ~/diandian-muse/py style_lib.py list
  ~/diandian-muse/py style_lib.py save <種類> <名稱> --preview 樣張.png --summary "一句話" --how 做法.txt --files 範本1 範本2 … [--from 參考片] [--film 素材資料夾]
  ~/diandian-muse/py style_lib.py check <素材資料夾>      → 這支片參考影片勾了要學、還沒存的種類；沒有退出碼 0
  ~/diandian-muse/py style_lib.py remove <種類> <名稱>
  ~/diandian-muse/py style_lib.py rename <種類> <名稱> <新名稱>
"""
import json
import re
import shutil
import sys
import time
from pathlib import Path

LIB = Path.home() / ".cut-helper" / "學來的風格"
KINDS = {"字卡": "card", "片名標題": "title", "動畫": "fx", "轉場": "trans"}
PREFIX = "學來的："
PREVIEWS = ("樣張.png", "樣張.jpg", "樣張.webp")

LEARN_MAP = {"字卡": "字卡", "片頭片名標題": "片名標題", "動畫": "動畫", "轉場": "轉場"}
SKIP_FILE = "學來的風格_略過.txt"


def safe(name):
    return re.sub(r'[\\/:*?"<>|]', "_", str(name or "").strip())[:40]


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def preview_of(d):
    return next((d / n for n in PREVIEWS if (d / n).is_file()), None)


def validate(d):
    d = Path(d)
    err = []
    j = _read(d / "風格.json")
    if not isinstance(j, dict):
        return ["沒有 風格.json（或格式不對）"]
    if j.get("kind") not in KINDS:
        err.append(f"kind 要是 {'、'.join(KINDS)} 其中一個")
    if not str(j.get("name") or "").strip():
        err.append("沒有 name")
    if not str(j.get("summary") or "").strip():
        err.append("沒有 summary（頁面上顯示的一句話）")
    if len(str(j.get("做法") or "")) < 30:
        err.append("「做法」太短：寫清楚字型、字重、顏色、位置、出場動態、秒數，讓下一支片做得出一樣的樣子")
    files = j.get("範本") or []
    if not files:
        err.append("「範本」是空的：至少放一個可以直接重用的範本檔（html／py／json）")
    miss = [f for f in files if not (d / f).is_file()]
    if miss:
        err.append("「範本」列的檔不在資料夾裡：" + "、".join(miss))
    if not preview_of(d):
        err.append("沒有樣張（樣張.png）：用範本實際做出來的一格")
    return err


def list_all():
    out = []
    if not LIB.is_dir():
        return out
    for kind in KINDS:
        kd = LIB / kind
        if not kd.is_dir():
            continue
        for d in sorted(kd.iterdir(), key=lambda x: x.stat().st_mtime):
            if not d.is_dir() or validate(d):
                continue
            j = _read(d / "風格.json")
            out.append({"kind": kind, "name": j["name"], "v": PREFIX + j["name"], "summary": j.get("summary", ""),
                        "from": j.get("from"), "made": j.get("made"), "preview": preview_of(d).name})
    return out


def get(kind, name):
    d = LIB / kind / safe(name)
    if not d.is_dir() or validate(d):
        return None
    j = _read(d / "風格.json")
    return {"name": j["name"], "dir": str(d), "做法": j.get("做法"), "範本": [str(d / f) for f in j.get("範本", [])],
            "樣張": str(preview_of(d)), "summary": j.get("summary")}


def resolve(ch):
    """session 的 cut_helper 選了學來的風格 → 補 *_learned 和 MY: id。look_map.resolve() 之後呼叫，蓋掉它的聯集。"""
    out = {}

    def one(kind, val, prefix):
        if isinstance(val, str) and "＋" in val and PREFIX in val:
            parts = [x for x in val.split("＋") if x]
            mine = [get(kind, x[len(PREFIX):]) for x in parts if x.startswith(PREFIX)]
            mine = [g for g in mine if g]
            if mine:
                out[prefix + "_learned"] = mine[0]
                for k in ("_ids", "_ids_external"):
                    out[prefix + k] = list(ch.get(prefix + k) or []) + ["MY:" + g["name"] for g in mine]
            return
        if isinstance(val, str) and val.startswith(PREFIX):
            g = get(kind, val[len(PREFIX):])
            if g:
                out[prefix + "_learned"] = g
                out[prefix + "_ids"] = out[prefix + "_ids_external"] = ["MY:" + g["name"]]
                out[prefix + "_missing"] = False
            else:
                out[prefix + "_learned"] = {"error": f"學來的風格「{val}」找不到或不完整，照 AI 幫你搭做"}
    one("字卡", ch.get("title_cards"), "card")
    one("動畫", ch.get("motion_fx"), "fx")
    one("轉場", ch.get("transition"), "trans")
    if out.get("trans_learned", {}).get("dir"):
        out["transition_spec"] = {"類型": "學來的", "做法": "照 trans_learned 的做法和範本，每個接點都用這一種"}
    ta = ch.get("title_anim")
    if isinstance(ta, dict):
        one("片名標題", ta.get("style"), "title")
    return out


def wanted(sess):
    """參考影片勾了要學、而且能存成風格的種類。"""
    ch = (sess or {}).get("cut_helper") or {}
    ref = ch.get("reference") or {}
    kinds = []
    for v in (ref.get("videos") or []) if isinstance(ref, dict) else []:
        for x in (v or {}).get("learn") or []:
            for k, kind in LEARN_MAP.items():
                if str(x).startswith(k) and kind not in kinds:
                    kinds.append(kind)
    return kinds


def pending(folder):
    """這支片參考影片要學、但還沒存進風格庫的種類。寫了 _ir/學來的風格_略過.txt 就不算。"""
    folder = Path(folder)
    if (folder / "_ir" / SKIP_FILE).is_file():
        return []
    sess = _read(folder / "_ir" / "session.json") or {}
    have = {x["kind"] for x in list_all()
            if (_read(LIB / x["kind"] / safe(x["name"]) / "風格.json") or {}).get("film") == str(folder.resolve())}
    return [k for k in wanted(sess) if k not in have]


def save(kind, name, preview, summary, how, files, src=None, film=None):
    if kind not in KINDS:
        raise SystemExit(f"種類要是 {'、'.join(KINDS)}")
    name = safe(name)
    if not name:
        raise SystemExit("要有名稱")
    how_t = Path(how).read_text(encoding="utf-8") if how and Path(how).is_file() else str(how or "")
    d = LIB / kind / name
    tmp = d.with_name(name + ".新")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    names = []
    for f in files:
        f = Path(f)
        if f.is_dir():
            shutil.copytree(f, tmp / f.name)
        elif f.is_file():
            shutil.copy2(f, tmp / f.name)
        else:
            raise SystemExit(f"範本檔不存在：{f}")
        names.append(f.name)
    pv = Path(preview)
    if not pv.is_file():
        raise SystemExit(f"樣張不存在：{pv}")
    shutil.copy2(pv, tmp / ("樣張" + pv.suffix.lower()))
    (tmp / "風格.json").write_text(json.dumps({
        "name": name, "kind": kind, "summary": summary.strip(), "做法": how_t.strip(), "範本": names,
        "from": src, "film": str(Path(film).resolve()) if film else None, "made": time.strftime("%Y-%m-%d %H:%M")},
        ensure_ascii=False, indent=1), encoding="utf-8")
    err = validate(tmp)
    if err:
        shutil.rmtree(tmp)
        raise SystemExit("沒存：" + "；".join(err))
    if d.exists():
        shutil.rmtree(d)
    tmp.rename(d)
    q = {"字卡": "字卡風格", "片名標題": "片頭片名標題", "動畫": "動畫特效"}[kind]
    print(f"存好了 → {d}（下次在「{q}」那一題會多一個「{PREFIX}{name}」）")
    return d


def remove(kind, name):
    d = LIB / kind / safe(name)
    if d.is_dir() and LIB in d.parents:
        shutil.rmtree(d)
        return True
    return False


def rename(kind, name, new):
    d, nd = LIB / kind / safe(name), LIB / kind / safe(new)
    if not d.is_dir() or nd.exists() or not safe(new):
        return False
    j = _read(d / "風格.json")
    j["name"] = safe(new)
    (d / "風格.json").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    d.rename(nd)
    return True


def _arg(a, k, many=False):
    if k not in a:
        return [] if many else None
    i = a.index(k) + 1
    if not many:
        return a[i] if i < len(a) else None
    out = []
    while i < len(a) and not a[i].startswith("--"):
        out.append(a[i]); i += 1
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "list":
        for x in list_all():
            print(f"{x['kind']}｜{x['name']}｜{x['summary']}")
    elif a[0] == "save" and len(a) >= 3:
        save(a[1], a[2], _arg(a, "--preview"), _arg(a, "--summary") or "", _arg(a, "--how"), _arg(a, "--files", True),
             _arg(a, "--from"), _arg(a, "--film"))
    elif a[0] == "check" and len(a) >= 2:
        p = pending(a[1])
        print(("參考影片要學、還沒存成風格：" + "、".join(p)) if p else "學來的風格都存好了（或這支片沒有要學的）")
        sys.exit(1 if p else 0)
    elif a[0] == "remove" and len(a) >= 3:
        print("刪了" if remove(a[1], a[2]) else "找不到")
    elif a[0] == "rename" and len(a) >= 4:
        print("改好了" if rename(a[1], a[2], a[3]) else "改不了（找不到或新名字已經有了）")
    else:
        sys.exit(__doc__)

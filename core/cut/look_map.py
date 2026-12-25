"""點點剪｜風格對照表的讀取與展開（server.py、gate.py、apply_look.py 共用）。

風格對照.json 是色調、轉場、字卡風格、動畫特效風格的唯一來源。resolve() 把用戶選的名字換成確定值：
  tone_filter      一條 ffmpeg 濾鏡字串（"null"＝原色不調；"@ref"＝照參考圖，由 apply_look.py 算）
  transition_spec  轉場做法（xfade 名稱＋秒數＋音效，或硬切）；AI 看著辦＝{"類型":"ai","choose_from":{名稱: 做法}}
  card_ids / card_ids_external   字卡可以用的特效 id（全部／可給外部的）
  fx_ids / fx_ids_external       動畫特效可以用的 id（全部／可給外部的）
  title_ids / title_ids_external 片頭片名標題動畫可以用的 id
  字卡風格、動畫特效風格可以複選，用「＋」連起來（例：綜藝快閃＋人物動畫），結果是幾個選項的聯集
  card_styles / fx_styles / title_styles  {範本 id: [只能用的款式]}；沒列的範本＝每一款都能用
"""
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
MAP_PATH = HERE / "風格對照.json"
ALIAS = {"看著辦": "AI 看著辦"}


def load():
    try:
        return json.loads(MAP_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def _union(group):
    ids, ext = [], []
    for v in group.values():
        ids += [i for i in v.get("ids", []) if i not in ids]
        ext += [i for i in v.get("ids_external", []) if i not in ext]
    return ids, ext


def _sty(entries):
    """幾個選項合起來時的款式限制：有一個選項沒限制那個範本，就整個不限制；不然取聯集。"""
    out, free = {}, set()
    for v in entries:
        lim = v.get("款式") or {}
        for i in v.get("ids", []):
            if i in lim:
                out.setdefault(i, [])
                out[i] += [c for c in lim[i] if c not in out[i]]
            else:
                free.add(i)
    return {i: c for i, c in out.items() if i not in free}


def _styles(m, group_key, name, ai_name, none_names, out, prefix, unmapped):
    g = m[group_key]
    if name in none_names or (name in g and g[name].get("種類") == "無"):
        out[prefix + "_ids"], out[prefix + "_ids_external"], out[prefix + "_missing"] = [], [], False
        return
    if name == ai_name or name is None:
        out[prefix + "_ids"], out[prefix + "_ids_external"] = _union(g)
        out[prefix + "_styles"] = _sty(v for v in g.values() if isinstance(v, dict))
        out[prefix + "_missing"] = False
        return
    if isinstance(name, str) and "＋" in name:
        ns = [n for n in name.split("＋") if n]
        bad = [n for n in ns if n not in g and not n.startswith("學來的：")]
        unmapped += [f"{group_key}：{n}" for n in bad]
        es = [g[n] for n in ns if n in g and g[n].get("種類") != "無"]
        if es:
            out[prefix + "_ids"], out[prefix + "_ids_external"] = _union({str(k): e for k, e in enumerate(es)})
            out[prefix + "_styles"] = _sty(es)
            out[prefix + "_missing"] = any(bool(e.get("缺範本")) for e in es)
            return
    if name in g:
        out[prefix + "_styles"] = _sty([g[name]])
        out[prefix + "_ids"] = list(g[name]["ids"])
        out[prefix + "_ids_external"] = list(g[name]["ids_external"])
        out[prefix + "_missing"] = bool(g[name]["缺範本"])
        return
    unmapped.append(f"{group_key}：{name}")
    out[prefix + "_ids"], out[prefix + "_ids_external"] = _union(g)
    out[prefix + "_missing"] = False


def resolve(ch, m=None):
    """ch＝session 的 cut_helper。回傳要寫進 ch 的欄位（免費課／參考片學轉場時對應欄位是 None）。"""
    m = m or load()
    if not m:
        return {}
    out, unmapped = {}, []
    tone = ch.get("tone")
    if tone:
        t = m["色調"].get(tone)
        if t:
            out["tone_filter"], out["tone_mode"] = t["filter"], t["模式"]
        else:
            unmapped.append("色調：" + str(tone))
    tr = ch.get("transition")
    if tr:
        tr = ALIAS.get(tr, tr)
        if tr == m["AI選項"]["轉場"]:
            out["transition_spec"] = {"類型": "ai", "choose_from": {k: v for k, v in m["轉場"].items()}}
        elif tr in m["轉場"]:
            out["transition_spec"] = m["轉場"][tr]
        else:
            unmapped.append("轉場：" + str(tr))
    if ch.get("title_cards"):
        _styles(m, "字卡風格", ch["title_cards"], m["AI選項"]["字卡風格"], ("不要字卡", "不要"), out, "card", unmapped)
    if ch.get("motion_fx"):
        _styles(m, "動畫特效風格", ch["motion_fx"], m["AI選項"]["動畫特效風格"], ("不要",), out, "fx", unmapped)
    ta = ch.get("title_anim")
    if ta:
        g = (m.get("片名標題") or {}).get("風格") or {}
        st = ta.get("style") if isinstance(ta, dict) else None
        if st in g and g[st].get("ids"):
            out["title_ids"], out["title_ids_external"] = list(g[st]["ids"]), list(g[st]["ids_external"])
            out["title_styles"] = _sty([g[st]])
        else:
            out["title_ids"], out["title_ids_external"] = title_union(m)
            out["title_styles"] = _sty(v for v in g.values() if isinstance(v, dict))
    out["look_map_version"] = m.get("版本")
    if unmapped:
        out["look_unmapped"] = unmapped
    return out


def title_union(m=None):
    """片名標題所有風格可用的 id（全部／可給外部的）。"""
    m = m or load() or {}
    return _union((m.get("片名標題") or {}).get("風格") or {})


def id_info(m=None):
    """id → {"名稱", "目錄", "可給外部", …}。有幾筆只寫了名稱（F36、F42、F43、F47），補成一樣的格式，
    可不可以給外部看它有沒有在風格的 ids_external 裡。"""
    m = m or load() or {}
    ext = {i for g in m.values() if isinstance(g, dict) for v in g.values() if isinstance(v, dict) for i in v.get("ids_external") or []}
    return {i: v if isinstance(v, dict) else {"名稱": str(v), "目錄": "公司自製動態特效庫", "可給外部": i in ext}
            for i, v in (m.get("id資訊") or {}).items()}

# -*- coding: utf-8 -*-
# 點點剪 1.2.0（Muse 版）　© 智影視界 SMART FRAME　授權見最外層 LICENSE.txt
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
    m = m or load() or {}
    return _union((m.get("片名標題") or {}).get("風格") or {})


def id_info(m=None):
    m = m or load() or {}
    ext = {i for g in m.values() if isinstance(g, dict) for v in g.values() if isinstance(v, dict) for i in v.get("ids_external") or []}
    return {i: v if isinstance(v, dict) else {"名稱": str(v), "目錄": "公司自製動態特效庫", "可給外部": i in ext}
            for i, v in (m.get("id資訊") or {}).items()}

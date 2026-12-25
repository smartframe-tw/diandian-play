#!/usr/bin/env python3

"""點點剪過案收尾：過案後只留需要的部分，其他自動刪掉，再打開資料夾並選好成片。
背景總管和對話過案時都跑這支，不靠說明檔記。
留：最終成片、它的 .srt 和 _字幕樣式.json、素材、_ir 裡的配音配樂、程式、設定、紀錄、還沒送出的回報草稿。
刪：之前的版本、整個 _審片意見 資料夾（加 --留舊版 就都不動，舊版改搬進「舊版」資料夾）、_ir 裡能從素材重做的暫存。
成片打不開、長度不對、或 _ir 已經換成另一支片：什麼都不刪，印一句原因。

用法：~/diandian-muse/py finish.py "<最終成片.mp4>"
審片版（720p）會被擋下來，要先輸出高畫質；素材本身就是低畫質、真的不能出 1080p 才加 --審片版也可以。
哪些算舊版：_ir/進度.json 的 versions 清單，加上同資料夾裡「<片名>_vN.mp4／_審片版.mp4」而且旁邊有同名 _字幕樣式.json 的（點點剪輸出才有）。
連同同名的 .srt、_字幕樣式.json 一起刪。只是檔名像、認不出是點點剪輸出的一律不動，素材原檔不會動。加 --不清暫存 就不清 _ir。
"""
import json
import re
import shutil
import subprocess
try:
    import nowin
except ImportError:
    pass
import sys
from pathlib import Path

TAKEN_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".srt"}
HERE = Path(__file__).resolve().parent


def base(stem):
    """去掉版本號：上次_v3、上次 第2版、上次_修改2 → 上次"""
    stem = re.sub(r"(_字幕樣式|[ _-]*審片版)+$", "", stem)
    return re.sub(r"[ _-]*(v\d+|第\d+版|修改\d*)$", "", stem, flags=re.I).strip()


def own_name(stem, title):
    """檔名是不是點點剪給這支片舊版取的名字：<片名>_v2、<片名>_v2_審片版、<片名>_審片版"""
    return bool(re.fullmatch(re.escape(title) + r"([ _-]+v\d+([ _-]*審片版)?|[ _-]*審片版)", stem, re.I))


def film_title(final: Path, sess_title):
    """這支成片的片名。ddrender 遇到素材跟片名同名，會把高畫質改叫 <片名>_成片.mp4（_成片2…），要認回原本的片名。
    只有片名對得上、或同名的檔真的在旁邊才去尾巴；片名本來就叫「〇〇_成片」的不動。"""
    if sess_title == final.stem:
        return final.stem
    m = re.fullmatch(r"(.+)_成片\d*", final.stem)
    if m and (sess_title == m[1] or any(
            f.stem.lower() == m[1].lower() and f.suffix.lower() in TAKEN_EXT for f in final.parent.iterdir())):
        return m[1]
    return base(final.stem)


def own_versions(folder: Path, title):
    """同資料夾裡點點剪自己輸出的舊版：名字對、旁邊又有同名 _字幕樣式.json（用戶自己的檔不會有）"""
    return {f.resolve() for f in folder.glob("*.mp4")
            if own_name(f.stem, title) and f.with_name(f.stem + "_字幕樣式.json").is_file()}


def read_json(p: Path):
    """讀不到、壞掉就當空的"""
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def as_dict(x):
    """格式不對（清單、文字、null）就當空的，收尾不能因為紀錄檔怪就整支停掉"""
    return x if isinstance(x, dict) else {}


def used_sources(ir: Path, folder: Path):
    """剪接清單、成片清單裡當素材用的檔，一律不刪"""
    cuts, plan = read_json(ir / "work" / "剪接清單.json"), read_json(ir / "work" / "成片清單.json")
    rows = list(cuts) if isinstance(cuts, list) else []
    if isinstance(plan, dict):
        rows += [x for k in ("鏡頭", "疊圖") for x in (plan.get(k) if isinstance(plan.get(k), list) else [])]
    return {(folder / str(x.get("src") or x.get("file"))).resolve()
            for x in rows if isinstance(x, dict) and (x.get("src") or x.get("file"))}


def find_ir(video: Path):
    for d in [video.parent, *video.parents][:4]:
        if (d / "_ir").is_dir():
            return d / "_ir"
    return None


def main(final: Path):
    final = final.resolve()
    sys.path.insert(0, str(HERE))
    import quality
    import tidy
    bad = tidy.opens(final)
    if bad:
        print(f"還不能收尾，什麼都沒刪：{bad}：{final}。重新跑 _ir/work/render.py --final 輸出一次，再執行這支。")
        sys.exit(2)
    if "--審片版也可以" not in sys.argv and not quality.is_full(final):
        w, h, _ = quality.size(final)
        fw, fh = quality.FULL[quality.ratio_of(final)]
        print(f"這是審片版（{w}x{h}），還不能收尾：先跑 _ir/work/render.py --final 輸出高畫質（{fw}x{fh}），"
              "再用高畫質成片執行這支。")
        sys.exit(2)
    import habits
    if (habits.needs_learn(final.parent)
            and "--留舊版" not in sys.argv and "--略過習慣" not in sys.argv):
        print("還不能收尾：審片紀錄刪掉前，要先整理用戶的習慣和這支片的自製程式。照下面做完再執行這支一次：\n\n" + habits.learn_prompt(final.parent))
        sys.exit(3)
    ir = find_ir(final)
    sess = as_dict(read_json(ir / "session.json")) if ir else {}
    prog = as_dict(read_json(ir / "進度.json")) if ir else {}
    title = film_title(final, sess.get("title"))
    keep = {final, final.with_suffix(".srt"), final.with_name(final.stem + "_字幕樣式.json")}
    if ir:
        keep |= used_sources(ir, ir.parent)
    olds = own_versions(final.parent, title) | {Path(v).resolve() for v in prog.get("versions") or []}
    olds -= keep

    film, stop, why = tidy.examine(final, ir, [v for v in olds if v.suffix.lower() == ".mp4" and v.parent == final.parent])
    another = stop in (tidy.NEWER, tidy.OTHER)
    if stop:
        print(f"⚠ 先什麼都不刪：{stop}")
        olds = set()
    keep_old = "--留舊版" in sys.argv
    moved = []
    old_dir = final.parent / "舊版"
    for v in sorted(olds):
        if not v.exists() or v.parent != final.parent:
            continue
        mates = [v.with_suffix(".srt"), v.with_name(v.stem + "_字幕樣式.json")]
        for f in [v, *[x for x in mates if x not in keep and x.exists()]]:
            try:
                if keep_old:
                    old_dir.mkdir(exist_ok=True)
                    shutil.move(str(f), str(old_dir / f.name))
                else:
                    f.unlink()
                moved.append(f.name)
            except Exception as e:
                print(f"處理不了 {f.name}：{e}")
    if not keep_old and not stop and old_dir.is_dir():
        for v in own_versions(old_dir, title) - keep:
            for f in (v, v.with_suffix(".srt"), v.with_name(v.stem + "_字幕樣式.json")):
                if f.is_file() and f not in keep:
                    f.unlink()
                    moved.append(f.name)
        try:
            old_dir.rmdir()
        except OSError:
            pass
    rv = final.parent / "_審片意見"
    if rv.is_dir() and not keep_old and not stop and not tidy.is_link(rv):
        shutil.rmtree(rv, ignore_errors=True)
    if ir and not stop and as_dict(sess.get("cut_helper")).get("export_srt") is False and final.with_suffix(".srt").is_file():
        (ir / "work").mkdir(exist_ok=True)
        shutil.move(str(final.with_suffix(".srt")), str(ir / "work" / final.with_suffix(".srt").name))
    if ir and not another and (ir / "進度.json").is_file():
        try:
            d = json.loads((ir / "進度.json").read_text(encoding="utf-8"))
            d.update(stage="完成", pct=100, final=str(final), label="完成！成片資料夾已打開")
            (ir / "進度.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
    if ir and "--不清暫存" not in sys.argv:
        if why:
            if not stop:
                print(f"⚠ 暫存先不清：{why}")
            line = f"暫存先沒清：{why}"
        else:
            try:
                n, freed = tidy.clean(film)
                line = tidy.summary(film, freed)
                print(line)
            except Exception as e:
                line = "暫存沒有清完，不影響影片"
                print(f"⚠ 暫存沒有清完：{type(e).__name__}：{e}")
        if not another and (ir / "進度.json").is_file():
            try:
                d = json.loads((ir / "進度.json").read_text(encoding="utf-8"))
                d["label"] = "完成！成片資料夾已打開。" + line.split("\n")[0]
                (ir / "進度.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception:
                pass
    op = HERE / "open_folder.py"
    if op.is_file():
        subprocess.Popen([sys.executable, str(op), str(final)])
    if stop:
        pass
    elif moved:
        print(f"舊版 {len(moved)} 個檔" + (f"搬到 {old_dir}" if keep_old else "已刪除"))
    else:
        print("沒有舊版")
    print(f"成片：{final}")


if __name__ == "__main__":
    main(Path([a for a in sys.argv[1:] if not a.startswith('--')][0]))

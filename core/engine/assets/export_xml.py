#!/usr/bin/env python3
"""Beat Cut Editor — 把 AI 初剪匯出成專業剪輯軟體的時間軸.

讓「AI 初剪」能落到 DaVinci / Final Cut / Premiere 的時間軸上繼續精修——
初剪本來就該被接手,不該只能拿到一個改不了的 mp4。

輸入:render.py 用的同一份 EDL JSON
輸出:
  <name>.fcpxml          → Final Cut Pro / DaVinci Resolve（File → Import → XML/Timeline）
  <name>_premiere.xml    → Premiere Pro（File → Import,FCP7 XML/xmeml）
  <name>.srt             → 字幕(若 EDL 有 texts),各家都能匯入

用法: ~/diandian-muse/py export_xml.py <edl.json> [--out <資料夾>]
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape
from media_tools import find_ffmpeg_pair


def find_ffprobe():
    _, fp = find_ffmpeg_pair()
    if not fp:
        sys.exit("找不到 ffprobe；請先安裝 ffmpeg")
    return fp


FFPROBE = find_ffprobe()


def probe(path):
    r = subprocess.run([FFPROBE, "-v", "quiet", "-print_format", "json",
                        "-show_streams", "-select_streams", "v:0", str(path)],
                       capture_output=True, text=True)
    try:
        v = json.loads(r.stdout)["streams"][0]
    except Exception:
        return 30.0, 1920, 1080
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den or 1)
    rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = int(v.get("width", 1920)), int(v.get("height", 1080))
    if abs(rot) % 180 == 90:
        w, h = h, w
    return fps, w, h


def fr(sec, fps):
    return int(round(max(sec, 0) * fps))


def srt_ts(s):
    ms = int(round(s * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    sec, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"


def build(edl, base):
    """整理成 [(絕對路徑, in, out, 時間軸起點, 長度)]。"""
    items, t = [], 0.0
    for c in edl["cuts"]:
        p = Path(c["clip"])
        if not p.is_absolute():
            p = base / p
        spd = float(c.get("speed", 1.0))
        cin, cout = float(c["in"]), float(c["out"])
        dur = (cout - cin) / spd
        items.append({"path": p, "in": cin, "out": cout, "start": t,
                      "dur": dur, "speed": spd})
        t += dur
    return items, t


def write_fcpxml(items, total, fps, W, H, out: Path):
    """FCPXML 1.9 — Final Cut Pro 原生;DaVinci Resolve 也吃。"""
    tb = int(round(fps))
    assets, fmts, seen = [], [], {}
    for i, it in enumerate(items, 1):
        key = str(it["path"])
        if key in seen:
            continue
        f_fps, w, h = probe(it["path"])
        fid = f"r{len(seen)*2+1}"
        aid = f"a{len(seen)+1}"
        seen[key] = (aid, fid)
        fmts.append(f'<format id="{fid}" name="FFVideoFormat" frameDuration="1/{tb}s" '
                    f'width="{w}" height="{h}"/>')
        assets.append(
            f'<asset id="{aid}" name="{escape(it["path"].stem)}" start="0s" '
            f'hasVideo="1" hasAudio="1" format="{fid}" '
            f'duration="{fr(3600, tb)}/{tb}s">'
            f'<media-rep kind="original-media" '
            f'src="{escape(it["path"].resolve().as_uri())}"/></asset>')
    clips = []
    for it in items:
        aid, fid = seen[str(it["path"])]
        off = f'{fr(it["start"], tb)}/{tb}s'
        st = f'{fr(it["in"], tb)}/{tb}s'
        du = f'{fr(it["dur"], tb)}/{tb}s'
        rate = ('' if abs(it["speed"] - 1.0) < 1e-6
                else f'<timeMap><timept time="0s" value="0s"/>'
                     f'<timept time="{du}" value="{fr(it["out"]-it["in"], tb)}/{tb}s"/>'
                     f'</timeMap>')
        clips.append(f'<asset-clip ref="{aid}" offset="{off}" start="{st}" '
                     f'duration="{du}" name="{escape(it["path"].stem)}">{rate}</asset-clip>')
    xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
 <resources>
  <format id="r0" name="FFVideoFormat" frameDuration="1/{tb}s" width="{W}" height="{H}"/>
  {"".join(fmts)}
  {"".join(assets)}
 </resources>
 <library>
  <event name="Beat Cut Editor">
   <project name="{escape(out.stem)}">
    <sequence format="r0" duration="{fr(total, tb)}/{tb}s"
              tcStart="0s" tcFormat="NDF">
     <spine>{"".join(clips)}</spine>
    </sequence>
   </project>
  </event>
 </library>
</fcpxml>'''
    out.write_text(xml, encoding="utf-8")


def write_xmeml(items, total, fps, W, H, out: Path):
    """FCP7 XML (xmeml) — Premiere Pro 吃這個(它不讀 fcpxml)。"""
    tb = int(round(fps))
    vclips, aclips = [], []
    for i, it in enumerate(items, 1):
        s = fr(it["start"], tb)
        e = fr(it["start"] + it["dur"], tb)
        cin = fr(it["in"], tb)
        cout = fr(it["in"] + it["dur"] * it["speed"], tb)
        fileid = f"file-{i}"
        fdef = (f'<file id="{fileid}"><name>{escape(it["path"].name)}</name>'
                f'<pathurl>{escape(it["path"].resolve().as_uri())}</pathurl>'
                f'<rate><timebase>{tb}</timebase></rate>'
                f'<media><video><samplecharacteristics><width>{W}</width>'
                f'<height>{H}</height></samplecharacteristics></video>'
                f'<audio><channelcount>2</channelcount></audio></media></file>')
        vclips.append(
            f'<clipitem id="v{i}"><name>{escape(it["path"].stem)}</name>'
            f'<start>{s}</start><end>{e}</end><in>{cin}</in><out>{cout}</out>'
            f'{fdef}</clipitem>')
        aclips.append(
            f'<clipitem id="a{i}"><name>{escape(it["path"].stem)}</name>'
            f'<start>{s}</start><end>{e}</end><in>{cin}</in><out>{cout}</out>'
            f'<file id="{fileid}"/><sourcetrack><mediatype>audio</mediatype>'
            f'<trackindex>1</trackindex></sourcetrack></clipitem>')
    xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="4">
 <sequence>
  <name>{escape(out.stem)}</name>
  <duration>{fr(total, tb)}</duration>
  <rate><timebase>{tb}</timebase><ntsc>FALSE</ntsc></rate>
  <media>
   <video>
    <format><samplecharacteristics><width>{W}</width><height>{H}</height>
     <rate><timebase>{tb}</timebase></rate></samplecharacteristics></format>
    <track>{"".join(vclips)}</track>
   </video>
   <audio><track>{"".join(aclips)}</track></audio>
  </media>
 </sequence>
</xmeml>'''
    out.write_text(xml, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edl")
    ap.add_argument("--out")
    args = ap.parse_args()
    p = Path(args.edl).expanduser().resolve()
    edl = json.loads(p.read_text(encoding="utf-8"))
    base = p.parent
    outdir = Path(args.out).resolve() if args.out else base
    outdir.mkdir(parents=True, exist_ok=True)
    name = Path(edl.get("output", p.stem)).stem

    items, total = build(edl, base)
    if not items:
        sys.exit("EDL 沒有 cuts")
    fps = float(edl.get("fps", 30))
    W, H = ((1080, 1920) if edl.get("orientation", "portrait") == "portrait"
            else (1920, 1080))

    f1 = outdir / f"{name}.fcpxml"
    f2 = outdir / f"{name}_premiere.xml"
    write_fcpxml(items, total, fps, W, H, f1)
    write_xmeml(items, total, fps, W, H, f2)
    print(f"✅ Final Cut / DaVinci: {f1.name}   （File → Import → XML／Timeline）")
    print(f"✅ Premiere Pro:        {f2.name}   （File → Import,選這個 xml）")

    texts = edl.get("texts") or []
    if texts:
        f3 = outdir / f"{name}.srt"
        lines = []
        for i, t in enumerate(sorted(texts, key=lambda x: x["start"]), 1):
            lines.append(f"{i}\n{srt_ts(t['start'])} --> {srt_ts(t['end'])}\n{t['text']}\n")
        f3.write_text("\n".join(lines), encoding="utf-8")
        print(f"✅ 字幕:                {f3.name}   （時間軸匯入後再匯入字幕）")
    print(f"\n共 {len(items)} 刀 / 總長 {total:.1f} 秒 / {W}x{H} @ {fps:g}fps")
    print("⚠️ 素材若移動位置,匯入後在軟體內用「重新連結媒體」指回去即可。")


if __name__ == "__main__":
    main()

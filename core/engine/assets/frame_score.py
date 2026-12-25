#!/usr/bin/env python3
"""
候選幀評分工具 —— 從一批抽出的影格中排除爛幀並排序。

用法：
    python frame_score.py <候選幀資料夾> [--top 8] [--fps 5] [--start 00:12:08]

必要套件：opencv-python numpy
選用套件：mediapipe（有裝才會做臉部偵測與眨眼判斷）

⚠️ 這支腳本只能排除技術上的爛幀（模糊、過曝、眨眼）。
   「表情對不對、貼不貼合標題」機器判斷不了，一定要讓使用者挑。
"""

import argparse
import csv
import shutil
import sys
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    sys.exit("需要 opencv-python 與 numpy：pip install opencv-python numpy")


try:
    import mediapipe as mp
    HAS_MP = hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh")
except Exception:
    HAS_MP = False


LEFT_EYE = [33, 160, 158, 133, 153, 144]
RIGHT_EYE = [362, 385, 387, 263, 373, 380]


def timecode_to_seconds(tc: str) -> float:
    parts = [float(p) for p in tc.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def seconds_to_timecode(sec: float) -> str:
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def eye_aspect_ratio(landmarks, idx, w, h):
    pts = [(landmarks[i].x * w, landmarks[i].y * h) for i in idx]
    vert = (np.linalg.norm(np.subtract(pts[1], pts[5]))
            + np.linalg.norm(np.subtract(pts[2], pts[4]))) / 2
    horiz = np.linalg.norm(np.subtract(pts[0], pts[3]))
    return vert / horiz if horiz else 0.0


def skin_face_box(img):
    """沒有 mediapipe 時的替代方案:用膚色(YCbCr)估主體在哪、多大。

    跟 render.py 的 reframe_crop 用同一組門檻,行為一致。
    ⚠️ 只能量位置與大小,判斷不了眨眼——眨眼一定要 mediapipe。
    """
    ycc = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycc, (80, 133, 77), (245, 175, 130))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n <= 1:
        return None
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, area = stats[i]

    if area < img.shape[0] * img.shape[1] * 0.004:
        return None
    return x, y, w, h


def blank_regions(gray):
    """把畫面切九宮格，回傳最平坦（適合放字）的區塊名稱。"""
    h, w = gray.shape
    names = [["左上", "上", "右上"], ["左", "中", "右"], ["左下", "下", "右下"]]
    scored = []
    for r in range(3):
        for c in range(3):
            cell = gray[r * h // 3:(r + 1) * h // 3, c * w // 3:(c + 1) * w // 3]
            scored.append((float(cell.std()), names[r][c]))
    scored.sort()
    return [name for _, name in scored[:3]]


def analyse(path, mesh):
    img = cv2.imread(str(path))
    if img is None:
        return None
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    row = {
        "檔名": path.name,
        "清晰度": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1),
        "亮度": round(float(gray.mean()), 1),
        "對比": round(float(gray.std()), 1),


        "高光%": round(float((gray >= 250).mean()) * 100, 1),
        "暗部%": round(float((gray <= 16).mean()) * 100, 1),
        "臉寬佔比": "",
        "眼睛開合": "",
        "偵測方式": "—",
        "留白區": " / ".join(blank_regions(gray)),
        "淘汰原因": "",
    }

    if mesh is not None:
        res = mesh.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if res.multi_face_landmarks:
            lm = res.multi_face_landmarks[0].landmark
            xs = [p.x for p in lm]
            row["臉寬佔比"] = round((max(xs) - min(xs)) * 100, 1)
            ear = (eye_aspect_ratio(lm, LEFT_EYE, w, h)
                   + eye_aspect_ratio(lm, RIGHT_EYE, w, h)) / 2
            row["眼睛開合"] = round(ear, 3)
            row["偵測方式"] = "mediapipe"
        else:
            row["淘汰原因"] = "偵測不到臉"
    else:
        box = skin_face_box(img)
        if box:
            row["臉寬佔比"] = round(box[2] / w * 100, 1)
            row["偵測方式"] = "膚色(估算)"
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--fps", type=float, default=5.0,
                    help="抽幀時用的 fps，用來回推時間碼")
    ap.add_argument("--start", default=None,
                    help="抽幀起點時間碼，例 00:12:08")
    args = ap.parse_args()

    folder = Path(args.folder)
    files = sorted(p for p in folder.iterdir()
                   if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not files:
        sys.exit(f"{folder} 裡面沒有圖片")

    if not HAS_MP:
        print("⚠️  沒有 mediapipe，改用膚色偵測估臉的位置與大小；"
              "眨眼判斷不可用，請自己看一下眼睛有沒有閉起來\n")

    mesh = None
    if HAS_MP:
        try:
            mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True, max_num_faces=1, refine_landmarks=True)
        except Exception as e:
            print(f"⚠️  mediapipe 初始化失敗（{e}），改用純畫質評分\n")

    rows = [r for r in (analyse(p, mesh) for p in files) if r]
    if mesh is not None:
        mesh.close()


    sharp_median = float(np.median([r["清晰度"] for r in rows]))
    ears = [r["眼睛開合"] for r in rows if r["眼睛開合"] != ""]
    ear_mean = float(np.mean(ears)) if ears else None

    for i, r in enumerate(rows):
        reasons = [r["淘汰原因"]] if r["淘汰原因"] else []
        if r["清晰度"] < sharp_median * 0.6:
            reasons.append("模糊")
        if r["高光%"] > 12:
            reasons.append("過曝")
        if r["暗部%"] > 35 and r["亮度"] < 60:
            reasons.append("太暗")
        if r["對比"] < 25:
            reasons.append("畫面太平")
        if isinstance(r["臉寬佔比"], float):

            lo, hi = (6, 70) if r["偵測方式"].startswith("膚色") else (8, 55)
            if r["臉寬佔比"] < lo:
                reasons.append("臉太小")
            if r["臉寬佔比"] > hi:
                reasons.append("臉太滿沒空間放字")
        if ear_mean and r["眼睛開合"] != "" and r["眼睛開合"] < ear_mean * 0.7:
            reasons.append("可能眨眼")
        r["淘汰原因"] = "、".join(reasons)

        if args.start:
            t = timecode_to_seconds(args.start) + i / args.fps
            r["時間碼"] = seconds_to_timecode(t)
        else:
            r["時間碼"] = f"第 {i + 1} 張"

    keep = [r for r in rows if not r["淘汰原因"]]
    keep.sort(key=lambda r: r["清晰度"], reverse=True)

    fields = ["時間碼", "檔名", "清晰度", "亮度", "對比", "高光%", "暗部%",
              "臉寬佔比", "眼睛開合", "偵測方式", "留白區", "淘汰原因"]
    out_csv = folder / "score.csv"
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    top_dir = folder / f"top{args.top}"
    top_dir.mkdir(exist_ok=True)
    for r in keep[:args.top]:
        shutil.copy2(folder / r["檔名"], top_dir / r["檔名"])

    print(f"共 {len(rows)} 幀，通過 {len(keep)} 幀，淘汰 {len(rows) - len(keep)} 幀")
    print(f"評分表：{out_csv}")
    print(f"前 {args.top} 名：{top_dir}\n")
    for r in keep[:args.top]:
        print(f"  {r['時間碼']}  {r['檔名']}  清晰度 {r['清晰度']}  留白：{r['留白區']}")
    if len(rows) - len(keep):
        print("\n淘汰的：")
        for r in rows:
            if r["淘汰原因"]:
                print(f"  {r['檔名']} —— {r['淘汰原因']}")
    print("\n⚠️ 這只排除了技術爛幀。表情貼不貼合標題，請務必讓使用者挑。")


if __name__ == "__main__":
    main()

#!/usr/bin/env bash
# 點點剪 Muse 版安裝。可以重複跑。只動這個資料夾，不改系統、不連其他服務（少套件時從 PyPI 下載 3 個）。
set -u
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$D" || exit 1
echo "點點剪 $(cat VERSION.txt)　安裝在 $D"
command -v python3 >/dev/null || { echo "ERROR: 沒有 python3"; exit 1; }
for x in ffmpeg ffprobe; do command -v $x >/dev/null || { echo "ERROR: 沒有 $x。先裝 ffmpeg（例：sudo apt-get install -y ffmpeg），再跑一次這支"; exit 1; }; done
if ! python3 -c 'import numpy, PIL, cv2' 2>/dev/null; then
  echo "安裝 numpy、Pillow、opencv（約 1 分鐘）"
  [ -x .venv/bin/python ] || python3 -m venv --system-site-packages .venv || { echo "ERROR: 建不了 .venv（例：sudo apt-get install -y python3-venv）"; exit 1; }
  .venv/bin/python -m pip install -q --disable-pip-version-check numpy Pillow || { echo "ERROR: 套件下載失敗，網路好了再跑一次這支"; exit 1; }
  .venv/bin/python -m pip install -q --disable-pip-version-check opencv-python-headless || echo "△ opencv 沒裝成：還是能剪，只是不會自動防手震"
fi
bash dd.sh 自檢

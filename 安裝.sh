#!/usr/bin/env bash
# 點點剪 Muse 版安裝。可以重複跑。只動這個資料夾，不改系統、不用管理員權限（少的東西從 PyPI、GitHub 下載到這裡）。
set -u
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$D" || exit 1
echo "點點剪 $(cat VERSION.txt)　安裝在 $D"
command -v python3 >/dev/null || { echo "ERROR: 沒有 python3"; exit 1; }
export PATH="$D/.venv/bin:$PATH"
need=""; for x in ffmpeg ffprobe; do command -v $x >/dev/null || need=1; done
if [ -n "$need" ] || ! python3 -c 'import numpy, PIL, cv2' 2>/dev/null; then
  if [ ! -x .venv/bin/pip ]; then
    # 有些系統的 venv 不帶 pip：先建空的，再抓 pip 進來
    python3 -m venv --system-site-packages .venv 2>/dev/null || { python3 -m venv --clear --system-site-packages --without-pip .venv && curl -fsSL https://bootstrap.pypa.io/get-pip.py | .venv/bin/python - -q; } || { echo "ERROR: 建不了 .venv（例：sudo apt-get install -y python3-venv）"; exit 1; }
  fi
  P=".venv/bin/python -m pip install -q --disable-pip-version-check"
  if ! .venv/bin/python -c 'import numpy, PIL, cv2' 2>/dev/null; then
    echo "安裝 numpy、Pillow、opencv（約 1 分鐘）"
    $P numpy Pillow || { echo "ERROR: 套件下載失敗，網路好了再跑一次這支"; exit 1; }
    $P opencv-python-headless || echo "△ opencv 沒裝成：還是能剪，只是不會自動防手震"
  fi
  if [ -n "$need" ]; then
    echo "這台沒有 ffmpeg，下載一份放在點點剪資料夾裡（約 1 分鐘）"
    $P static-ffmpeg && .venv/bin/python backend/剪片程式/裝ffmpeg.py || { echo "ERROR: ffmpeg 下載失敗，網路好了再跑一次這支"; exit 1; }
  fi
fi
bash dd.sh 自檢

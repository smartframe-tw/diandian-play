#!/usr/bin/env bash
# 點點剪安裝。可以重複跑，做過的不會重做；中斷了直接再跑一次。
# 只動這個資料夾和 ~/.cut-helper（素材、設定），不用管理員權限。
set -u
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$D" || exit 1
[ -f "$D/.home" ] && export HOME="$(cat "$D/.home")"      # 要跟原本的 ~/.cut-helper 分開放時才有這個檔
echo "點點剪 v$(cat VERSION.txt)　安裝在 $D"
no() { echo "ERROR: $1"; exit 1; }
command -v python3 >/dev/null || no "沒有 python3"
python3 -c 'import sys;sys.exit(sys.version_info<(3,9))' || no "python3 太舊，要 3.9 以上"
free=$(df -Pk "$HOME" | awk 'NR==2{print int($4/1024/1024)}')
[ -d "$HOME/.cut-helper/素材" ] && want=4 || want=8
[ "${free:-99}" -ge $want ] || no "硬碟空間不夠：要 ${want} GB，現在剩 ${free} GB。清出空間再跑一次"

echo "【1/6】Python 套件"
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  python3 -m venv .venv 2>/dev/null || { python3 -m venv --clear --without-pip .venv && curl -fsSL https://bootstrap.pypa.io/get-pip.py | .venv/bin/python - -q; } || no "建不了 .venv（例：sudo apt-get install -y python3-venv）"
fi
P=".venv/bin/python -m pip install -q --disable-pip-version-check --retries 5 --timeout 60"
$P numpy Pillow playwright websockets || no "套件下載失敗，網路好了再跑一次"
$P faster-whisper "av<19" opencc-python-reimplemented || no "語音辨識套件下載失敗，再跑一次"
$P mediapipe || echo "△ mediapipe 沒裝成：嘴型對不對得上這一項不會查，其他不受影響"
$P rapidocr_onnxruntime || echo "△ rapidocr 沒裝成：不會讀畫面上的字查行距，其他不受影響"
$P -U yt-dlp || echo "△ yt-dlp 沒裝成：不能貼網址下載素材，其他不受影響"
# 上面幾個會帶進需要螢幕的 opencv，雲端電腦載不起來就換成不用螢幕的
if ! .venv/bin/python -c 'import cv2' 2>/dev/null; then
  .venv/bin/python -m pip uninstall -y -q opencv-python opencv-contrib-python opencv-python-headless opencv-contrib-python-headless 2>/dev/null
  $P --force-reinstall --no-deps opencv-contrib-python-headless || no "opencv 裝不起來"
  .venv/bin/python -c 'import cv2' || no "opencv 載不起來"
fi

echo "【2/6】ffmpeg"
ok_ff() { command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null && ffmpeg -hide_banner -filters 2>/dev/null | grep -q ' subtitles '; }
export PATH="$D/.venv/bin:$PATH"
if ! ok_ff; then
  $P static-ffmpeg && .venv/bin/python - <<'PY' || no "ffmpeg 下載失敗，再跑一次"
import os, static_ffmpeg.run as r
a, b = r.get_or_fetch_platform_executables_else_raise()
for s, n in ((a, "ffmpeg"), (b, "ffprobe")):
    d = os.path.join(".venv", "bin", n)
    if not os.path.exists(d):
        os.symlink(os.path.abspath(s), d)
PY
  hash -r; ok_ff || no "這支 ffmpeg 不能燒字幕"
fi

echo "【3/6】做動畫用的瀏覽器（約 100 MB，只給點點剪用）"
export PLAYWRIGHT_BROWSERS_PATH="$D/.browser"
.venv/bin/python -m playwright install chromium-headless-shell >/dev/null || no "瀏覽器下載失敗，再跑一次"
# 動畫程式要 node 和 playwright-core：用 playwright 套件自己帶的那份
PWD_=$(.venv/bin/python -c 'import playwright,os;print(os.path.join(os.path.dirname(playwright.__file__),"driver"))')
mkdir -p .node/node_modules && ln -sfn "$PWD_/node" .node/node && ln -sfn "$PWD_/package" .node/node_modules/playwright-core
mkdir -p core/engine/assets/overlay/node_modules && ln -sfn "$PWD_/package" core/engine/assets/overlay/node_modules/playwright-core

echo "【4/6】素材包：配樂、特效範本、字型（1.2 GB）"
bash py core/cut/get_assets.py || exit 1

echo "【5/6】語音辨識模型（約 480 MB）"
NOHEAR=""; bash py core/muse.py 模型 || { NOHEAR=1; echo "△ 語音辨識模型沒下載成功：其他功能照常，只有「自動聽寫講話」還不能用。照 README_安裝說明.md「裝不起來」補裝"; }

echo "【6/6】自檢：做動畫、燒字幕、剪一支 6 秒的測試片"
DD_NOHEAR="$NOHEAR" bash dd.sh 自檢

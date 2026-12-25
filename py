#!/usr/bin/env bash
# 點點剪的 Python：環境都設好了。~/diandian-muse/py core/cut/gate.py …；只寫檔名（gate.py）也找得到。
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$D/.home" ] && export HOME="$(cat "$D/.home")"      # 要跟原本的 ~/.cut-helper 分開放時才有這個檔
export DIANDIAN_HOME="$D" PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH="$D/.browser" NODE_PATH="$D/.node/node_modules"
export PATH="$D/.venv/bin:$D/.venv/Scripts:$D/.node:$PATH"
PY="$D/.venv/bin/python"; [ -x "$PY" ] || PY="$D/.venv/Scripts/python.exe"; [ -x "$PY" ] || PY=python3
while [ "${1:-}" = "-3" ]; do shift; done
f="${1:-}"
if [ -n "$f" ] && [ "${f#-}" = "$f" ] && [ ! -e "$f" ]; then
  for x in "$D/$f" "$D/core/cut/$f" "$D/core/engine/assets/$f"; do
    if [ -f "$x" ]; then shift; set -- "$x" "$@"; break; fi
  done
fi
exec "$PY" "$@"

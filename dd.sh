#!/usr/bin/env bash
# 點點剪指令入口：bash dd.sh 自檢｜開始｜出片｜檢查
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$D/.venv/bin:$PATH"
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 DIANDIAN_HOME="$D"
PY="$D/.venv/bin/python"; [ -x "$PY" ] || PY=python3
exec "$PY" "$D/backend/剪片程式/點點剪.py" "$@"

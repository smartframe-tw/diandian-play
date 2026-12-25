#!/usr/bin/env bash
# 點點剪指令入口。用法看 README_安裝說明.md，或 bash dd.sh 說明
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${1:-}" = 特效 ]; then shift; exec bash "$D/py" "$D/core/cut/fx_render.py" "$@"; fi
exec bash "$D/py" "$D/core/muse.py" "$@"

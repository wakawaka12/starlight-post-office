#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GAME_DIR="${SCRIPT_DIR}/game"
PORT="${PORT:-8765}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未找到 python3，请先安装 Python 3。"
  exit 1
fi

URL="http://127.0.0.1:${PORT}/index.html"
echo "=================================================="
echo "  《夏末的星轨邮局》 Starlight Post Office"
echo "  本地启动地址: ${URL}"
echo "  按 Ctrl+C 停止本地服务器"
echo "=================================================="

if command -v xdg-open >/dev/null 2>&1; then
  (sleep 0.6 && xdg-open "${URL}" >/dev/null 2>&1 || true) &
elif command -v open >/dev/null 2>&1; then
  (sleep 0.6 && open "${URL}" >/dev/null 2>&1 || true) &
fi

exec python3 -m http.server "${PORT}" --bind 127.0.0.1 --directory "${GAME_DIR}"

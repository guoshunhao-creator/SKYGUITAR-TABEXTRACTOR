#!/usr/bin/env bash
# 一键停止 GuitarTabExtract 网页服务（目前只支持 macOS）。前台、后台启动的服务都能停止。
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
DATA="${GTE_LIBRARY:-$DIR/library}"
PID_FILE="$DATA/server.pid"

PIDS=""
if [ -f "$PID_FILE" ]; then
  P="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$P" ] && kill -0 "$P" 2>/dev/null && ps -p "$P" -o command= | grep -q "webapp.server"; then
    PIDS="$P"
  fi
fi
# 没有进程号记录时（如直接用 python -m webapp.server 启动），按本项目的 Python 路径查找
if [ -z "$PIDS" ]; then
  PIDS="$(pgrep -f "$DIR/.venv/bin/python -m webapp.server" || true)"
fi

if [ -z "$PIDS" ]; then
  rm -f "$PID_FILE"
  echo "服务没有在运行。"
  exit 0
fi

for P in $PIDS; do kill "$P" 2>/dev/null || true; done
# 最多等 5 秒正常退出，否则强制结束
for _ in 1 2 3 4 5 6 7 8 9 10; do
  ALIVE=""
  for P in $PIDS; do kill -0 "$P" 2>/dev/null && ALIVE="$ALIVE $P"; done
  [ -z "$ALIVE" ] && break
  sleep 0.5
done
if [ -n "${ALIVE:-}" ]; then
  for P in $ALIVE; do kill -9 "$P" 2>/dev/null || true; done
  echo "已强制停止（进程号 ${ALIVE}）"
else
  echo "已停止（进程号 $(echo $PIDS)）"
fi
rm -f "$PID_FILE"

#!/usr/bin/env bash
# 一键启动 GuitarTabExtract 网页界面（目前只支持 macOS）。
#
# 用法：
#   ./start.sh              前台运行：日志直接显示在终端，按 Ctrl+C 停止
#   ./start.sh -b           后台运行：关掉终端也继续运行，日志写入 library/server.log，用 ./stop.sh 停止
#   ./start.sh --open       启动后自动打开浏览器（默认不打开，自己在浏览器访问页面地址即可）
#   ./start.sh -b --port 9000   其余参数原样传给服务（--port、--cookies-from-browser、--video-dir 等）
#
# 前台、后台两种方式都会记录进程号到 library/server.pid，所以都可以在另一个终端用 ./stop.sh 停止。

set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

usage() { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; }

MODE=foreground
OPEN=""
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    -b|--background|--bg) MODE=background ;;
    -f|--foreground|--fg) MODE=foreground ;;
    --open) OPEN=--open ;;
    --no-open) OPEN="" ;;
    -h|--help) usage; exit 0 ;;
    *) ARGS+=("$1") ;;
  esac
  shift
done

PY="$DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "[错误] 还没有安装依赖，请先执行 ./setup.sh（或重新运行一键安装命令）。" >&2
  exit 1
fi

DATA="${GTE_LIBRARY:-$DIR/library}"
mkdir -p "$DATA"
PID_FILE="$DATA/server.pid"
LOG_FILE="$DATA/server.log"

# 已在运行就不重复启动
if [ -f "$PID_FILE" ]; then
  OLD="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$OLD" ] && kill -0 "$OLD" 2>/dev/null && ps -p "$OLD" -o command= | grep -q "webapp.server"; then
    echo "服务已在运行（进程号 ${OLD}）。如需重启，先执行 ./stop.sh"
    grep -h "打开浏览器访问" "$LOG_FILE" 2>/dev/null | tail -1 || true
    exit 0
  fi
  rm -f "$PID_FILE"  # 上次异常退出留下的旧记录
fi

CMD=("$PY" -m webapp.server ${OPEN:+"$OPEN"} ${ARGS[@]+"${ARGS[@]}"})

if [ "$MODE" = foreground ]; then
  echo "前台运行，按 Ctrl+C 停止（另一个终端执行 ./stop.sh 也可以停止）"
  echo $$ > "$PID_FILE"   # exec 后进程号不变，就是服务本身
  exec "${CMD[@]}"
fi

# 后台运行：脱离终端，日志追加到 server.log
echo "===== $(date '+%Y-%m-%d %H:%M:%S') 启动 =====" >> "$LOG_FILE"
START_LINE=$(( $(wc -l < "$LOG_FILE") ))  # 只看本次启动之后写入的日志（$(( )) 去掉 macOS wc 输出的前导空格）
new_log() { tail -n +"$START_LINE" "$LOG_FILE"; }
PYTHONUNBUFFERED=1 nohup "${CMD[@]}" >> "$LOG_FILE" 2>&1 < /dev/null &
PID=$!
echo "$PID" > "$PID_FILE"

# 等几秒确认启动成功，并显示访问地址
for _ in 1 2 3 4 5 6 7 8 9 10; do
  sleep 0.5
  if ! kill -0 "$PID" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "[错误] 启动失败，最近的日志：" >&2
    new_log | tail -20 >&2
    exit 1
  fi
  if new_log | grep -q "打开浏览器访问"; then
    sleep 1  # 打印地址后才绑定端口：再确认一次进程没有因端口被占用而退出
    if ! kill -0 "$PID" 2>/dev/null; then
      rm -f "$PID_FILE"
      echo "[错误] 启动失败，最近的日志：" >&2
      new_log | tail -20 >&2
      exit 1
    fi
    break
  fi
done
echo "已在后台启动（进程号 ${PID}）"
new_log | grep -h "打开浏览器访问" | tail -1 || true
echo "日志：$LOG_FILE    停止：./stop.sh"

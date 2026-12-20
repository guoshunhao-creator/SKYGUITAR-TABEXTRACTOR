#!/usr/bin/env bash
# 一键配置本地环境（macOS / Linux）：检查 ffmpeg、创建 .venv、安装 Python 依赖、建好工作目录。
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "==> 安装 ffmpeg（Homebrew）"
    brew install ffmpeg
  elif command -v apt-get >/dev/null 2>&1; then
    echo "==> 安装 ffmpeg（apt）"
    sudo apt-get update && sudo apt-get install -y ffmpeg
  else
    echo "[错误] 未找到 ffmpeg，请手动安装后重试。" >&2
    exit 1
  fi
fi

PY=${PYTHON:-python3}
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "[错误] 需要 Python 3.10+，当前：$("$PY" --version 2>&1)。可用 PYTHON=/path/to/python3.x ./setup.sh 指定。" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  echo "==> 创建虚拟环境 .venv"
  "$PY" -m venv .venv
fi

echo "==> 安装 Python 依赖"
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

mkdir -p mp4 pdf library

echo
echo "完成。启动网页界面：.venv/bin/python -m webapp.server  然后打开 http://127.0.0.1:8765"

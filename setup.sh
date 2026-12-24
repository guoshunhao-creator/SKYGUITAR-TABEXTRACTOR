#!/usr/bin/env bash
# 在已下载的项目目录里配置运行环境 —— 目前只支持 macOS。
# 检查 ffmpeg 和 deno（缺少时用 Homebrew 安装）、创建 .venv、安装 Python 依赖、建好工作目录。
# 从零安装（含 Homebrew、Python、下载项目）请用 install.sh，见 README。
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "[错误] setup.sh 目前只支持 macOS。其他系统请参考 README 的“手动配置”（未经测试）。" >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "==> 安装 ffmpeg（Homebrew）"
    brew install ffmpeg
  else
    echo "[错误] 未找到 ffmpeg 和 Homebrew。请先运行一键安装脚本 install.sh，或手动安装 ffmpeg。" >&2
    exit 1
  fi
fi

# YouTube 下载要用 JavaScript 运行环境（yt-dlp 求解 YouTube 的签名校验），没有 deno 和 node 时装 deno
if ! command -v deno >/dev/null 2>&1 && ! command -v node >/dev/null 2>&1 && [ ! -x "$HOME/.deno/bin/deno" ]; then
  if command -v brew >/dev/null 2>&1; then
    echo "==> 安装 deno（下载 YouTube 视频需要）"
    brew install deno
  else
    echo "[警告] 未找到 deno / node，下载 YouTube 视频可能报 403。可执行 brew install deno 后重启服务。" >&2
  fi
fi

PY=${PYTHON:-python3}
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "[错误] 需要 Python 3.11+，当前：$("$PY" --version 2>&1)。可执行 brew install python@3.12，" >&2
  echo "       再用 PYTHON=python3.12 ./setup.sh 指定。" >&2
  exit 1
fi

if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "==> 现有 .venv 的 Python 版本太旧，重新创建"
  rm -rf .venv
fi
if [ ! -d .venv ]; then
  echo "==> 创建虚拟环境 .venv（$("$PY" --version 2>&1)）"
  "$PY" -m venv .venv
fi

echo "==> 安装 Python 依赖"
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/python -m pip install -r requirements.txt --upgrade

mkdir -p mp4 pdf library

# 视频配音（字幕）的 Groq 配置：第一次时以样例为模板生成，API Key 在网页“设置”里填写
if [ ! -f llm.local.json ] && [ -f llm.example.json ]; then
  (umask 077 && cp llm.example.json llm.local.json)
fi

echo
echo "完成。启动：./start.sh（前台）或 ./start.sh -b（后台），停止：./stop.sh；也可在访达中双击 start.command"

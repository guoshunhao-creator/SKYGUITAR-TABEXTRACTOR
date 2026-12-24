#!/usr/bin/env bash
# GuitarTabExtract 一键安装脚本 —— 目前只支持 macOS（Apple Silicon / Intel 均可）。
#
# 用法（在“终端”里粘贴执行）：
#   curl -fsSL https://raw.githubusercontent.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR/main/install.sh | bash
#
# 会做的事：
#   1. 检查/安装 Xcode 命令行工具（提供 git）和 Homebrew
#   2. 用 Homebrew 安装 Python 3（3.11 以上）、ffmpeg 和 deno（下载 YouTube 视频需要的 JavaScript 运行环境）
#   3. 把项目下载（git clone）到 ~/GuitarTabExtract；已存在则更新到最新版本（git pull）
#   4. 创建 .venv 虚拟环境并安装 Python 依赖
#
# 可选环境变量：
#   GTE_DIR=/path/to/dir   安装目录（默认 ~/GuitarTabExtract）
#   GTE_BRANCH=main        分支（默认 main）
#
# 重复执行是安全的：已安装的部分会跳过，已有的数据（library/、downloadedVideo/、savedScores/、downloads/、
# subtitles/）和设置（含 llm.local.json 里的 Groq API Key）不会被改动。

set -euo pipefail

REPO_URL="https://github.com/guoshunhao-creator/SKYGUITAR-TABEXTRACTOR.git"
INSTALL_DIR="${GTE_DIR:-$HOME/GuitarTabExtract}"
BRANCH="${GTE_BRANCH:-main}"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31m[错误] %s\033[0m\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 0. 系统检查
if [ "$(uname -s)" != "Darwin" ]; then
  die "一键安装目前只支持 macOS。其他系统请参考 README 的“手动配置”（未经测试）。"
fi

# ---------------------------------------------------------------- 1. Xcode 命令行工具（git）
if ! xcode-select -p >/dev/null 2>&1; then
  say "安装 Xcode 命令行工具（会弹出系统对话框，请点“安装”）"
  xcode-select --install || true
  die "请在弹出的对话框里完成安装，然后重新执行本安装命令。"
fi

# ---------------------------------------------------------------- 2. Homebrew
load_brew() {
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    if [ -x "$b" ]; then eval "$("$b" shellenv)"; return 0; fi
  done
  command -v brew >/dev/null 2>&1
}

if ! load_brew; then
  say "安装 Homebrew（过程中需要输入本机登录密码）"
  # 通过管道运行本脚本时标准输入不是终端，Homebrew 安装程序需要从终端读取输入
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/tty
  load_brew || die "Homebrew 安装后仍找不到 brew 命令，请关闭终端重新打开后再执行本命令。"
fi

# ---------------------------------------------------------------- 3. Python 3.11+ 与 ffmpeg
find_python() {
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 &&
       "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
      command -v "$c"
      return 0
    fi
  done
  return 1
}

if ! PY="$(find_python)"; then
  say "安装 Python 3.12（macOS 自带的 Python 版本太旧）"
  brew install python@3.12
  PY="$(find_python)" || die "安装 Python 后仍找不到 3.11 以上版本。"
fi
echo "使用 Python：${PY}（$("$PY" --version 2>&1)）"

if ! command -v ffmpeg >/dev/null 2>&1; then
  say "安装 ffmpeg（视频抽帧、音频波形、视频配音需要，首次安装可能要几分钟）"
  brew install ffmpeg
fi

if ! command -v deno >/dev/null 2>&1 && ! command -v node >/dev/null 2>&1; then
  say "安装 deno（下载 YouTube 视频时 yt-dlp 需要的 JavaScript 运行环境）"
  brew install deno
fi

# ---------------------------------------------------------------- 4. 下载 / 更新项目
if [ -d "$INSTALL_DIR/.git" ]; then
  say "更新项目：$INSTALL_DIR"
  git -C "$INSTALL_DIR" pull --ff-only origin "$BRANCH" ||
    die "更新失败（可能本地改过项目文件）。可先在 $INSTALL_DIR 里执行 git status 查看。"
elif [ -e "$INSTALL_DIR" ] && [ -n "$(ls -A "$INSTALL_DIR" 2>/dev/null)" ]; then
  die "$INSTALL_DIR 已存在且不是本项目的 git 目录。请换一个目录：GTE_DIR=~/其他目录 再执行本命令。"
else
  say "下载项目到：$INSTALL_DIR"
  git clone --branch "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
fi

# ---------------------------------------------------------------- 5. 虚拟环境与依赖
cd "$INSTALL_DIR"
PYTHON="$PY" bash ./setup.sh
chmod +x start.sh stop.sh start.command 2>/dev/null || true

cat <<EOF

────────────────────────────────────────────
 安装完成！项目目录：$INSTALL_DIR

 启动方式（任选一种）：
   • 在“访达”中打开该目录，双击 start.command
   • 在终端执行：  cd "$INSTALL_DIR" && ./start.sh      （前台运行，Ctrl+C 停止）
                   cd "$INSTALL_DIR" && ./start.sh -b   （后台运行，./stop.sh 停止）

 启动后在浏览器访问 http://127.0.0.1:8765 。以后想升级到最新版，再执行一次本安装命令即可。
 要用“视频配音”（生成中文 / 英文字幕），先在网页右上角“设置”里填写 Groq API Key
 （在 https://console.groq.com/keys 免费创建）。
────────────────────────────────────────────
EOF

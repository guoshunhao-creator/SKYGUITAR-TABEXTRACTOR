#!/usr/bin/env bash
# macOS：在访达中双击本文件即可启动网页界面（前台运行，关闭此终端窗口或按 Ctrl+C 停止）。
# 等同于 ./start.sh；想在后台运行请在终端执行 ./start.sh -b，停止用 ./stop.sh。
cd "$(dirname "$0")"
./start.sh "$@" || read -r -p "按回车键关闭…" _

#!/bin/bash
# 若在本地 Mac 电脑上直接打包 .app，双击此脚本即可
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "未检测到 python3，请先前往 https://www.python.org/downloads/macos/ 安装 Python 3.11+"
  exit 1
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pyinstaller --noconfirm baixiaochun_mac.spec
codesign --force --deep --sign - "dist/白小纯桌宠.app"
QT_QPA_PLATFORM=offscreen "dist/白小纯桌宠.app/Contents/MacOS/白小纯桌宠" --smoke-test
echo "打包与自检全部通过！成品位于 dist/白小纯桌宠.app"
open dist

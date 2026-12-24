#!/bin/bash
# 白小纯桌宠 Mac 版：解除未签名下载隔离并启动应用
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP_PATH="$DIR/白小纯桌宠.app"

if [ ! -d "$APP_PATH" ]; then
  echo "未在当前目录找到「白小纯桌宠.app」，请确认已完整解压压缩包。"
  exit 1
fi

echo "正在解除 macOS 下载隔离属性..."
xattr -cr "$APP_PATH"
echo "放行完成！正在唤醒白小纯桌宠..."
open "$APP_PATH"

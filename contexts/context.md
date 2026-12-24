# 白小纯互动桌面宠物 macOS 版项目上下文

## 一、定位与特性
独立 macOS 工程目录 `desktop-pet-mac/`，完整复刻白小纯 V2 最新 18 帧透明 PNG + 3 帧原图蜡笔粒子 + 104 帧 300x300 无框 8 位透明 WebP 鬼畜舞（`dance_cutout.webp`）。

## 二、macOS 专属底层适配
- **全局键盘与防拖拽挂死**（`core/input_monitor.py`）：`pyobjc-framework-Quartz` 被动只读 `CGEventTapCreate(kCGEventTapOptionListenOnly)` + Carbon 硬件键码表 + `CGEventSourceButtonState` 33ms 物理左键校验。
- **窗口管理**（`ui/pet_window.py`）：禁用 `Qt.Tool`（防 macOS 失焦隐藏），改由 `.app` `Info.plist` `LSUIElement=True` 隐藏 Dock 图标；通过 `AppKit` 启用 `NSWindowCollectionBehaviorCanJoinAllSpaces` 跨桌面跟随并禁用系统矩形投影；切换苹果原生 `PingFang SC` 字体。
- **音频适配**（`core/audio_monitor.py`）：macOS 无免权限全局回环输出音量接口，保持零开销静默实现并隐藏无效菜单项。

## 三、云端与本地构建
- GitHub Actions 双架构自动编译：`.github/workflows/build-mac.yml`（`macos-26` arm64 + `macos-15-intel` x86_64，含 `codesign --deep --sign -`、`--smoke-test` 真机自检与 `ditto` 符号链接保真压缩）。
- 本地 Mac 一键脚本：`本地一键打包Mac应用.command`；终端用户放行脚本：`首次打开放行修复.command`。

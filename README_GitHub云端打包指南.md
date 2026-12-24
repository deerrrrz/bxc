# 白小纯桌宠 Mac 版 · GitHub 云端免费打包指南（3 步出 `.app` 成品）

由于 Windows 电脑本地无法编译 macOS 的 `.app` 应用，本工程已内置全自动 GitHub Actions 云端 Mac 打包流程（[.github/workflows/build-mac.yml](.github/workflows/build-mac.yml)），上传后 **免费云端真 Mac** 会自动为你编好 **M1~M4 芯片版** 和 **Intel 芯片版** 两个绿色压缩包。

## 第 1 步：在 GitHub 新建一个仓库
1. 登录 [https://github.com](https://github.com)，点击右上角 `+` -> `New repository`。
2. 仓库名填 `baixiaochun-pet-mac`（建议选 **Public** 公开仓库，GitHub Actions 的 macOS 免费额度完全不限量；选 Private 私有仓库每月也有免费额度够跑几十次）。
3. 点击 `Create repository`（不要勾选 README）。

## 第 2 步：把本文件夹推送到 GitHub
在 `d:\创作与探索\desktop-pet-mac` 目录打开 PowerShell，把下面命令中的 `<你的GitHub用户名>` 换成你自己的用户名后依次执行：

```powershell
cd "d:\创作与探索\desktop-pet-mac"
git init
git add .
git commit -m "feat: 初始化白小纯桌宠 macOS 版与自动构建"
git branch -M main
git remote add origin https://github.com/<你的GitHub用户名>/baixiaochun-pet-mac.git
git push -u origin main
```

## 第 3 步：下载成品 `.zip` 发给 Mac 朋友
1. 推送完成后，打开仓库顶部的 **`Actions`** 标签页，会看到 **`Build macOS Desktop Pet`** 正在自动运行（约 3~5 分钟，还会自动在真 Mac 上执行 `--smoke-test` 确认全部 18 帧与 104 帧透明 WebP 正常加载）。
2. 等两个任务都变成绿色对勾后，点进该次运行记录，滑到底部的 **`Artifacts`** 区域：
   - **M1 / M2 / M3 / M4 芯片 Mac**：下载 `baixiaochun-pet-mac-arm64`（内含 `白小纯桌宠_Mac_M芯片版_arm64.zip`）
   - **老款 Intel 芯片 Mac**：下载 `baixiaochun-pet-mac-intel`（内含 `白小纯桌宠_Mac_Intel版_x86_64.zip`）
3. 把对应的 `.zip` 直接发给用 Mac 的朋友即可！压缩包里已经附带了 `首次打开放行修复.command` 和 `使用说明_Mac版.txt`，对方完全不用装 Python。

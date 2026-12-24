# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('assets/sprites', 'assets/sprites')],
    hiddenimports=['Quartz', 'AppKit', 'Foundation', 'objc'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtQml',
        'PySide6.QtQuick',
        'PySide6.Qt3DCore',
        'PySide6.QtMultimedia',
        'PySide6.QtSql',
        'PySide6.QtNetwork',
        'PySide6.QtOpenGL',
        'PySide6.QtDesigner',
        'PySide6.QtSvg',
        'cv2',
        'numpy',
        'PIL',
        'tkinter',
        'unittest',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='白小纯桌宠',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # macOS Apple Silicon 严禁使用 UPX，否则会破坏代码签名
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app_icon.icns',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='白小纯桌宠',
)

app = BUNDLE(
    coll,
    name='白小纯桌宠.app',
    icon='assets/app_icon.icns',
    bundle_identifier='com.baixiaochun.desktoppet',
    info_plist={
        'CFBundleName': '白小纯桌宠',
        'CFBundleDisplayName': '白小纯桌宠',
        'CFBundleShortVersionString': '2.2.0',
        'CFBundleVersion': '2.2.0',
        'LSUIElement': True,  # 隐藏 Dock 图标，同时保证浮窗跨软件永不失焦消失
        'NSHighResolutionCapable': True,
        'NSInputMonitoringUsageDescription': '用于感知敲键盘节拍让白小纯同步拍键盘，绝不记录或上传任何按键内容。',
    },
)

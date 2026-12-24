"""
白小纯交互式桌面宠物 macOS 版入口
支持：
- 源码直接运行：python3 main.py
- PyInstaller .app Bundle 运行（自动识别 Contents/Frameworks 内的 assets/sprites）
- 自动化冒烟测试：QT_QPA_PLATFORM=offscreen ./白小纯桌宠 --smoke-test
"""

from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.pet_window import DesktopPetWindow


def _resolve_base_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("白小纯桌宠")

    sprites_dir = _resolve_base_dir() / "assets" / "sprites"
    pet = DesktopPetWindow(sprites_dir=sprites_dir)

    if "--smoke-test" in sys.argv:
        pet._fsm.trigger_dance()
        pet._snapshot = pet._fsm.tick(0.033)
        dance_frames = pet._dance_movie.frameCount() if pet._dance_movie is not None else 0
        if pet._dance_movie is not None:
            pet._dance_movie.jumpToFrame(10)
        pet.grab()
        print(
            f"[MAC_SMOKE_OK] sprites={len(pet._sprites)} "
            f"particles={len(pet._particles)} "
            f"dance_frames={dance_frames} "
            f"size={pet.width()}x{pet.height()}"
        )
        return 0

    pet.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

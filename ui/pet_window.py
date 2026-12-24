"""
白小纯 V2 满血版 macOS 无边框透明置顶桌宠窗口
macOS 专属工程适配：
- 全套 18 帧高精透明 PNG + 3 帧原图蓝色蜡笔粒子 + 104 帧 8 位半透明无框鬼畜舞 WebP
- 不使用 Qt.Tool（避免 macOS 点击其他窗口时桌宠隐身），改由 .app Info.plist LSUIElement=True 隐藏 Dock 图标
- 通过 AppKit 设置 NSWindow 跨桌面 Space 跟随且关闭系统幽灵投影
- 通过 Quartz CGEventTap 实现全局只读键盘同步 + CGEventSourceButtonState 33ms 防松手挂死
- 全面适配苹果原生 PingFang SC 字体与顶部菜单栏托盘图标，提供一键前往系统键盘权限授权入口
"""

from __future__ import annotations

import ctypes
import math
from pathlib import Path
import sys
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QIcon,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from core.audio_monitor import SystemAudioMeter
from core.input_monitor import (
    MacKeyboardMonitor,
    has_input_monitoring_permission,
    is_left_mouse_down,
    request_input_monitoring_permission,
)
from core.state_machine import PetMode, PetStateMachine, RenderSnapshot, TypingMood


SIZE_PRESETS: dict[str, int] = {
    "小号 (180px)": 180,
    "中号 (240px · 推荐)": 240,
    "大号 (300px)": 300,
}

REQUIRED_SPRITES = (
    "idle",
    "happy",
    "peek",
    "sleep",
    "typing_left",
    "typing_right",
    "typing_angry_left",
    "typing_angry_right",
    "camera",
    "gaming",
    "drink",
    "shy",
    "pout",
    "squish",
    "tsundere",
    "wave",
    "drag",
    "edge_peek",
)

PARTICLE_SPRITES = ("crown", "bear", "slash")

UI_FONT = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"
SYMBOL_FONT = "Apple Symbols" if sys.platform == "darwin" else "Segoe UI Symbol"


def _configure_macos_window(widget: QWidget) -> None:
    """在 macOS 上配置跨桌面 Space 跟随与隐藏系统矩形投影"""
    if sys.platform != "darwin":
        return
    try:
        import objc
        from AppKit import (
            NSWindowCollectionBehaviorCanJoinAllSpaces,
            NSWindowCollectionBehaviorFullScreenAuxiliary,
            NSWindowCollectionBehaviorStationary,
        )

        ns_view = objc.objc_object(c_void_p=ctypes.c_void_p(int(widget.winId())))
        ns_win = ns_view.window()
        if ns_win is not None:
            ns_win.setCollectionBehavior_(
                NSWindowCollectionBehaviorCanJoinAllSpaces
                | NSWindowCollectionBehaviorStationary
                | NSWindowCollectionBehaviorFullScreenAuxiliary
            )
            ns_win.setHasShadow_(False)
    except Exception:
        pass


class DesktopPetWindow(QWidget):
    """白小纯 V2 macOS 透明交互桌宠主窗体"""

    def __init__(self, sprites_dir: Path) -> None:
        super().__init__()
        self._sprites_dir = sprites_dir
        self._pet_size = 240
        self._always_on_top = True
        self._position_locked = False
        self._macos_configured = False

        # 状态机与 macOS 原生 Quartz 键盘监听（Mac 版默认关闭无原生接口的听歌踩点）
        self._fsm = PetStateMachine()
        self._fsm.music_groove_enabled = False
        self._keyboard_monitor = MacKeyboardMonitor()
        self._audio_meter = SystemAudioMeter()
        self._snapshot: RenderSnapshot = self._fsm.tick(0.0, 0.0)

        # 鼠标交互状态
        self._press_global_pos: QPoint | None = None
        self._press_local_pos: QPointF | None = None
        self._drag_offset: QPoint | None = None
        self._is_dragging = False
        self._last_drag_x = 0
        self._petting_accum = 0.0
        self._last_hover_head_pos: QPointF | None = None
        self._last_pet_trigger_at = 0.0

        # 加载全套 18 帧精灵图、3 帧原图涂鸦粒子与无框透明鬼畜舞 WebP
        self._sprites: dict[str, QPixmap] = {}
        self._particles: dict[str, QPixmap] = {}
        self._dance_movie: QMovie | None = None
        self._dance_playing = False
        self._load_assets()

        # 初始化透明置顶无边框窗口
        self._apply_window_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._apply_size(self._pet_size)
        self._move_to_bottom_right()

        # 顶部菜单栏托盘与中文右键菜单
        self._menu = self._build_context_menu()
        self._tray = self._build_system_tray()

        # 30fps 主循环
        self._last_tick_time = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

    def _load_assets(self) -> None:
        for key in REQUIRED_SPRITES:
            path = self._sprites_dir / f"{key}.png"
            pix = QPixmap(str(path))
            if pix.isNull():
                raise FileNotFoundError(f"缺少桌宠精灵图资产: {path}")
            self._sprites[key] = pix

        for key in PARTICLE_SPRITES:
            path = self._sprites_dir / f"particle_{key}.png"
            pix = QPixmap(str(path))
            if not pix.isNull():
                self._particles[key] = pix

        dance_path = self._sprites_dir / "dance_cutout.webp"
        if dance_path.exists():
            movie = QMovie(str(dance_path))
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
            if movie.isValid():
                self._dance_movie = movie

    def _apply_window_flags(self) -> None:
        # macOS 严禁加 Qt.Tool（失焦会隐藏窗口），通过 Info.plist LSUIElement=True 隐藏 Dock 图标
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        if self._always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _apply_size(self, pet_size: int) -> None:
        old_bottom_center = QPoint(self.x() + self.width() // 2, self.y() + self.height())
        had_shown = self.isVisible()

        self._pet_size = pet_size
        win_w = max(296, int(round(pet_size * 1.48)))
        win_h = int(round(pet_size * 1.46))
        self.setFixedSize(win_w, win_h)

        if had_shown:
            self.move(old_bottom_center.x() - win_w // 2, old_bottom_center.y() - win_h)

    def _character_rect(self) -> QRectF:
        x = (self.width() - self._pet_size) / 2.0
        bottom_pad = 0.0 if self._snapshot.is_edge_peek else 2.0
        y = self.height() - self._pet_size - bottom_pad
        return QRectF(x, y, float(self._pet_size), float(self._pet_size))

    def _screen_available_rect(self):
        screen = self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def _move_to_bottom_right(self) -> None:
        avail = self._screen_available_rect()
        if avail is None:
            return
        x = avail.right() - self.width() - 18
        y = avail.bottom() - self.height() + 1
        self.move(x, y)

    def _snap_to_bottom_edge(self) -> None:
        avail = self._screen_available_rect()
        if avail is None:
            return
        clamped_x = max(avail.left() - 20, min(avail.right() - self.width() + 20, self.x()))
        self.move(clamped_x, avail.bottom() - self.height() + 1)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._macos_configured:
            _configure_macos_window(self)
            self._macos_configured = True
        if not self._keyboard_monitor.is_active:
            self._keyboard_monitor.start()

    def closeEvent(self, event) -> None:
        self._keyboard_monitor.stop()
        super().closeEvent(event)

    def _finish_drag(self) -> None:
        """统一收口结束拖拽，支持松手贴合屏幕底边/程序坞探头"""
        self._is_dragging = False
        self._press_global_pos = None
        self._press_local_pos = None
        self._drag_offset = None
        avail = self._screen_available_rect()
        snapped = avail is not None and (self.y() + self.height()) >= (avail.bottom() + 24)
        self._fsm.end_drag(snapped_to_bottom_edge=snapped)
        if snapped:
            self._snap_to_bottom_edge()
        self._sync_mode_menu(self._fsm.mode)

    def _on_tick(self) -> None:
        now = time.monotonic()
        dt = min(0.08, max(0.005, now - self._last_tick_time))
        self._last_tick_time = now

        # 确定性防挂死：物理左键已松开时 33ms 内强制落地
        if (self._is_dragging or self._snapshot.is_dragging) and not is_left_mouse_down():
            self._finish_drag()

        # 消费后台 Quartz 线程采集到的全局键盘节拍
        for side, is_delete in self._keyboard_monitor.drain_events():
            self._fsm.on_key_pressed(side, is_delete)

        cursor_pos = QCursor.pos()
        char_rect = self._character_rect()
        center_global = self.mapToGlobal(char_rect.center().toPoint())
        self._fsm.update_mouse_position(
            mouse_x=cursor_pos.x(),
            mouse_y=cursor_pos.y(),
            pet_center_x=float(center_global.x()),
            pet_center_y=float(center_global.y()),
            pet_size=float(self._pet_size),
        )

        self._snapshot = self._fsm.tick(dt, audio_peak=self._audio_meter.sample_peak())

        # 按需启停无框透明跳舞动图 WebP（非跳舞态零 CPU 开销）
        if self._dance_movie is not None:
            if self._snapshot.is_dancing and not self._dance_playing:
                self._dance_movie.jumpToFrame(0)
                self._dance_movie.start()
                self._dance_playing = True
            elif not self._snapshot.is_dancing and self._dance_playing:
                self._dance_movie.stop()
                self._dance_playing = False

        if self._snapshot.ready_to_exit:
            self._keyboard_monitor.stop()
            self._tray.hide()
            QApplication.quit()
            return

        if abs(self._snapshot.stroll_dx_px) > 0.05 and not self._position_locked:
            avail = self._screen_available_rect()
            if avail is not None:
                nx = int(round(self.x() + self._snapshot.stroll_dx_px))
                min_x = avail.left() - int(self._pet_size * 0.10)
                max_x = avail.right() - self.width() + int(self._pet_size * 0.10)
                if nx <= min_x:
                    nx = min_x
                    self._fsm.reverse_stroll_direction()
                elif nx >= max_x:
                    nx = max_x
                    self._fsm.reverse_stroll_direction()
                self.move(nx, avail.bottom() - self.height() + 1)

        self.update()

    def _hit_zone(self, local_pos: QPointF) -> str | None:
        rect = self._character_rect()
        if not rect.contains(local_pos):
            return None
        rx = (local_pos.x() - rect.left()) / rect.width()
        ry = (local_pos.y() - rect.top()) / rect.height()

        if self._snapshot.is_edge_peek:
            return "head" if (0.20 <= rx <= 0.80 and 0.36 <= ry <= 1.0) else None
        if 0.24 <= rx <= 0.78 and 0.10 <= ry <= 0.50:
            return "head"
        if 0.42 <= rx <= 0.65 and 0.61 <= ry <= 0.78:
            return "camera"
        if 0.20 <= rx <= 0.82 and 0.50 < ry <= 0.96:
            return "body"
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global_pos = event.globalPosition().toPoint()
            self._press_local_pos = event.position()
            self._drag_offset = self._press_global_pos - self.frameGeometry().topLeft()
            self._last_drag_x = self._press_global_pos.x()
            self._is_dragging = False
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._refresh_dynamic_menu_items()
            self._menu.exec(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        local_pos = event.position()
        global_pos = event.globalPosition().toPoint()

        if event.buttons() & Qt.MouseButton.LeftButton:
            if not self._position_locked and self._press_global_pos is not None and self._drag_offset is not None:
                if not self._is_dragging and (global_pos - self._press_global_pos).manhattanLength() >= 6:
                    self._is_dragging = True
                    self._fsm.start_drag()
                if self._is_dragging:
                    dx = global_pos.x() - self._last_drag_x
                    self._last_drag_x = global_pos.x()
                    self._fsm.update_drag_velocity(float(dx))
                    self.move(global_pos - self._drag_offset)
            event.accept()
            return

        zone = self._hit_zone(local_pos)
        if zone == "head" and not self._snapshot.is_edge_peek:
            if self._last_hover_head_pos is not None:
                delta = math.hypot(
                    local_pos.x() - self._last_hover_head_pos.x(),
                    local_pos.y() - self._last_hover_head_pos.y(),
                )
                self._petting_accum += delta
                now = time.monotonic()
                if self._petting_accum >= self._pet_size * 0.72 and (now - self._last_pet_trigger_at) >= 3.0:
                    self._petting_accum = 0.0
                    self._last_pet_trigger_at = now
                    self._fsm.trigger_happy()
            self._last_hover_head_pos = local_pos
        else:
            self._last_hover_head_pos = None
            self._petting_accum = max(0.0, self._petting_accum - 4.0)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._is_dragging:
                self._finish_drag()
            elif self._press_local_pos is not None:
                zone = self._hit_zone(self._press_local_pos)
                self._press_global_pos = None
                self._press_local_pos = None
                self._drag_offset = None
                if zone is not None:
                    if self._snapshot.is_edge_peek:
                        self._fsm.say("嘘，我在底边偷偷看你呢~", 2.2)
                    elif self._fsm.register_poke_and_check_egg():
                        pass
                    elif zone == "camera":
                        self._fsm.trigger_camera()
                    elif zone == "head":
                        self._fsm.trigger_happy()
            else:
                self._press_global_pos = None
                self._press_local_pos = None
                self._drag_offset = None
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        # 快速连点/连戳按普通点击处理，绝不误锁敲键盘模式
        self.mousePressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        snap = self._snapshot
        rect = self._character_rect()
        sprite = self._sprites[snap.sprite_key]

        if snap.is_dragging:
            pivot_y = rect.top() + rect.height() * 0.24
            top_offset = -rect.height() * 0.24
        elif snap.is_edge_peek:
            pivot_y = rect.bottom()
            top_offset = -rect.height()
        else:
            pivot_y = rect.bottom() - rect.height() * 0.05
            top_offset = -(rect.height() * 0.95)

        pivot = QPointF(rect.center().x(), pivot_y)
        painter.save()
        painter.translate(
            pivot.x() + snap.offset_x * rect.width(),
            pivot.y() + snap.offset_y * rect.height(),
        )
        painter.rotate(snap.rotation_deg)
        painter.scale(snap.scale_x, snap.scale_y)
        draw_rect = QRectF(-rect.width() / 2.0, top_offset, rect.width(), rect.height())
        if snap.is_dancing and self._dance_movie is not None and not self._dance_movie.currentPixmap().isNull():
            frame_pix = self._dance_movie.currentPixmap()
            painter.drawPixmap(draw_rect, frame_pix, QRectF(frame_pix.rect()))
        else:
            painter.drawPixmap(draw_rect, sprite, QRectF(sprite.rect()))

        if snap.camera_flash > 0.01:
            lens_center = QPointF(draw_rect.width() * 0.05, -draw_rect.height() * 0.30)
            radius = rect.width() * (0.14 + 0.18 * snap.camera_flash)
            grad = QRadialGradient(lens_center, radius)
            grad.setColorAt(0.0, QColor(255, 255, 255, int(245 * snap.camera_flash)))
            grad.setColorAt(0.35, QColor(230, 245, 255, int(170 * snap.camera_flash)))
            grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(lens_center, radius, radius)

            star_len = radius * 1.25
            star_pen = QPen(QColor(255, 255, 255, int(220 * snap.camera_flash)), 2.2)
            star_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(star_pen)
            painter.drawLine(
                QPointF(lens_center.x() - star_len, lens_center.y()),
                QPointF(lens_center.x() + star_len, lens_center.y()),
            )
            painter.drawLine(
                QPointF(lens_center.x(), lens_center.y() - star_len),
                QPointF(lens_center.x(), lens_center.y() + star_len),
            )
        painter.restore()

        center = rect.center()
        for p in snap.particles:
            progress = p.age / max(p.lifetime, 0.001)
            if progress < 0.15:
                opacity = progress / 0.15
            elif progress > 0.65:
                opacity = (1.0 - progress) / 0.35
            else:
                opacity = 1.0
            opacity = max(0.0, min(1.0, opacity))

            px = center.x() + p.x * rect.width()
            py = center.y() + p.y * rect.height()

            painter.save()
            painter.setOpacity(opacity)
            painter.translate(px, py)
            painter.rotate(p.rotation)

            if p.kind in self._particles:
                p_pix = self._particles[p.kind]
                p_dim = rect.width() * 0.21 * p.scale
                p_rect = QRectF(-p_dim / 2.0, -p_dim / 2.0, p_dim, p_dim)
                painter.drawPixmap(p_rect, p_pix, QRectF(p_pix.rect()))
            elif p.kind in ("zzz", "note1", "note2"):
                symbol = "zZz" if p.kind == "zzz" else ("♪" if p.kind == "note1" else "♫")
                font_name = UI_FONT if p.kind == "zzz" else SYMBOL_FONT
                pt_size = max(11, int(rect.width() * (0.082 if p.kind == "zzz" else 0.105) * p.scale))
                font = QFont(font_name, pt_size)
                font.setBold(True)
                path = QPainterPath()
                path.addText(-8, 6, font, symbol)
                painter.setPen(QPen(QColor(255, 255, 255, 230), 3.0))
                painter.drawPath(path)
                painter.fillPath(path, QColor(86, 126, 220))
            painter.restore()

        if snap.bubble_text and snap.bubble_opacity > 0.01:
            self._paint_speech_bubble(painter, rect, snap.bubble_text, snap.bubble_opacity, snap.is_edge_peek)

        if snap.pomodoro_text:
            self._paint_pomodoro_badge(painter, rect, snap.pomodoro_text)

    def _paint_speech_bubble(
        self,
        painter: QPainter,
        char_rect: QRectF,
        text: str,
        opacity: float,
        is_edge_peek: bool,
    ) -> None:
        painter.save()
        painter.setOpacity(opacity)

        font = QFont(UI_FONT, max(10, int(self._pet_size * 0.050)))
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetricsF(font)
        bw = min(self.width() - 16.0, fm.horizontalAdvance(text) + 24.0)
        bh = fm.height() + 12.0

        bx = (self.width() - bw) / 2.0
        anchor_top = char_rect.top() + (char_rect.height() * 0.36 if is_edge_peek else char_rect.height() * 0.05)
        by = max(6.0, anchor_top - bh - 10.0)
        bubble_rect = QRectF(bx, by, bw, bh)

        painter.setBrush(QColor(255, 255, 255, 242))
        painter.setPen(QPen(QColor(110, 142, 212, 220), 1.8))
        painter.drawRoundedRect(bubble_rect, 11.0, 11.0)

        cx = self.width() / 2.0
        tail = QPolygonF([
            QPointF(cx - 5.5, by + bh - 0.8),
            QPointF(cx + 5.5, by + bh - 0.8),
            QPointF(cx, by + bh + 6.5),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 242))
        painter.drawPolygon(tail)
        painter.setPen(QPen(QColor(110, 142, 212, 220), 1.6))
        painter.drawLine(QPointF(cx - 5.5, by + bh), QPointF(cx, by + bh + 6.5))
        painter.drawLine(QPointF(cx + 5.5, by + bh), QPointF(cx, by + bh + 6.5))

        painter.setPen(QColor(42, 54, 82))
        painter.drawText(bubble_rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _paint_pomodoro_badge(self, painter: QPainter, char_rect: QRectF, text: str) -> None:
        painter.save()
        font = QFont(UI_FONT, max(9, int(self._pet_size * 0.046)))
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetricsF(font)
        bw = fm.horizontalAdvance(text) + 18.0
        bh = fm.height() + 6.0
        bx = (self.width() - bw) / 2.0
        by = char_rect.bottom() - bh - 2.0
        badge_rect = QRectF(bx, by, bw, bh)

        painter.setBrush(QColor(33, 66, 152, 225))
        painter.setPen(QPen(QColor(255, 255, 255, 210), 1.2))
        painter.drawRoundedRect(badge_rect, bh / 2.0, bh / 2.0)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: #FFFFFF;
                color: #1F2430;
                border: 1px solid #DCE3F0;
                border-radius: 8px;
                padding: 5px;
                font-family: "{UI_FONT}";
                font-size: 13px;
            }}
            QMenu::item {{
                padding: 6px 22px 6px 14px;
                border-radius: 5px;
            }}
            QMenu::item:selected {{
                background-color: #EAF1FF;
                color: #1D4ED8;
            }}
            QMenu::separator {{
                height: 1px;
                background: #E8EDF5;
                margin: 4px 8px;
            }}
            """
        )

        # 1. 快捷动作互动
        action_menu = menu.addMenu("找他互动")
        action_menu.addAction("摸摸头（大笑）").triggered.connect(lambda: self._fsm.trigger_happy())
        action_menu.addAction("请他喝珍珠奶茶").triggered.connect(lambda: self._fsm.trigger_drink())
        action_menu.addAction("戴耳机打一局手游").triggered.connect(lambda: self._fsm.trigger_gaming())
        action_menu.addAction("举相机咔嚓").triggered.connect(lambda: self._fsm.trigger_camera())
        action_menu.addAction("单手比耶打招呼").triggered.connect(lambda: self._fsm.trigger_wave())
        action_menu.addAction("出去 Q 弹蹦跶一圈").triggered.connect(self._on_trigger_stroll)
        action_menu.addAction("蝴蝶结鬼畜舞（透明动图）").triggered.connect(lambda: self._fsm.trigger_dance())
        action_menu.addSeparator()
        action_menu.addAction("戳他害羞（捧脸）").triggered.connect(lambda: self._fsm.trigger_shy())
        action_menu.addAction("戳他鼓腮（粉蝴蝶结）").triggered.connect(lambda: self._fsm.trigger_pout())
        action_menu.addAction("蝴蝶结双手挤脸呆萌").triggered.connect(lambda: self._fsm.trigger_squish())
        action_menu.addAction("蝴蝶结仰头傲娇").triggered.connect(lambda: self._fsm.trigger_tsundere())
        action_menu.addAction("逗一下（翻眼坏笑）").triggered.connect(lambda: self._fsm.trigger_peek_tease())

        # 2. 陪伴模式
        mode_menu = menu.addMenu("陪伴模式")
        self._mode_group = QActionGroup(self)
        self._mode_actions: dict[PetMode, QAction] = {}
        mode_labels = [
            (PetMode.AUTO, "智能活人陪伴（定时自动换动作）"),
            (PetMode.LOCK_TYPING, "常驻敲键盘"),
            (PetMode.LOCK_GAMING, "常驻摸鱼打手游"),
            (PetMode.EDGE_PEEK, "底边探头偷看"),
            (PetMode.LOCK_IDLE, "安静盘腿待机"),
        ]
        for mode_val, label in mode_labels:
            act = QAction(label, self, checkable=True)
            act.setChecked(mode_val == self._fsm.mode)
            act.triggered.connect(lambda checked, m=mode_val: self._on_select_mode(m))
            self._mode_group.addAction(act)
            mode_menu.addAction(act)
            self._mode_actions[mode_val] = act

        # 2.5 敲键盘表情
        typing_menu = menu.addMenu("敲键盘表情")
        self._typing_group = QActionGroup(self)
        self._typing_actions: dict[TypingMood, QAction] = {}
        typing_labels = [
            (TypingMood.AUTO, "智能切换（狂敲/连删自动冒火）"),
            (TypingMood.NORMAL, "锁定：正常表情敲键盘"),
            (TypingMood.ANGRY, "锁定：头顶冒火怒敲键盘"),
        ]
        for t_val, label in typing_labels:
            act = QAction(label, self, checkable=True)
            act.setChecked(t_val == self._fsm.typing_mood_lock)
            act.triggered.connect(lambda checked, m=t_val: self._on_select_typing_mood(m))
            self._typing_group.addAction(act)
            typing_menu.addAction(act)
            self._typing_actions[t_val] = act

        menu.addSeparator()
        self._act_kbd_perm = QAction("", self)
        self._act_kbd_perm.triggered.connect(self._on_kbd_permission_click)
        menu.addAction(self._act_kbd_perm)

        self._act_pomodoro = QAction("陪我专注 25 分钟（番茄钟）", self)
        self._act_pomodoro.triggered.connect(self._on_toggle_pomodoro)
        menu.addAction(self._act_pomodoro)

        tools_menu = menu.addMenu("陪伴开关")
        act_water = QAction("每小时喝水提醒", self, checkable=True)
        act_water.setChecked(self._fsm.water_reminder_enabled)
        act_water.triggered.connect(lambda c: setattr(self._fsm, "water_reminder_enabled", c))
        tools_menu.addAction(act_water)

        act_stroll = QAction("空闲时沿屏幕底边 Q 弹散步", self, checkable=True)
        act_stroll.setChecked(self._fsm.stroll_enabled)
        act_stroll.triggered.connect(lambda c: setattr(self._fsm, "stroll_enabled", c))
        tools_menu.addAction(act_stroll)

        act_bubble = QAction("显示手绘吐槽小气泡", self, checkable=True)
        act_bubble.setChecked(self._fsm.bubble_enabled)
        act_bubble.triggered.connect(lambda c: setattr(self._fsm, "bubble_enabled", c))
        tools_menu.addAction(act_bubble)

        size_menu = menu.addMenu("调整大小")
        size_group = QActionGroup(self)
        for label, px in SIZE_PRESETS.items():
            act = QAction(label, self, checkable=True)
            act.setChecked(px == self._pet_size)
            act.triggered.connect(lambda checked, s=px: self._apply_size(s))
            size_group.addAction(act)
            size_menu.addAction(act)

        menu.addSeparator()
        act_top = QAction("始终置顶", self, checkable=True)
        act_top.setChecked(self._always_on_top)
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_lock = QAction("锁定位置（防误拖）", self, checkable=True)
        act_lock.setChecked(self._position_locked)
        act_lock.triggered.connect(lambda c: setattr(self, "_position_locked", c))
        menu.addAction(act_lock)

        menu.addAction("归位到右下角").triggered.connect(self._reset_to_home)
        menu.addSeparator()
        menu.addAction("退出桌宠（比耶告别）").triggered.connect(self._fsm.start_exit_animation)
        self._refresh_dynamic_menu_items()
        return menu

    def _refresh_dynamic_menu_items(self) -> None:
        if self._keyboard_monitor.is_active:
            self._act_kbd_perm.setText("同步敲键盘监听：已开启 ✓")
        elif has_input_monitoring_permission():
            self._act_kbd_perm.setText("同步敲键盘监听：点我立即连接")
        else:
            self._act_kbd_perm.setText("同步敲键盘监听：未授权（点我前往授权）")

        if self._fsm.is_pomodoro_running:
            self._act_pomodoro.setText("取消当前专注番茄钟")
        else:
            self._act_pomodoro.setText("陪我专注 25 分钟（番茄钟）")
        self._sync_mode_menu(self._fsm.mode)
        if self._fsm.typing_mood_lock in self._typing_actions:
            self._typing_actions[self._fsm.typing_mood_lock].setChecked(True)

    def _on_kbd_permission_click(self) -> None:
        if self._keyboard_monitor.is_active:
            self._fsm.say("键盘同步已经开着啦，放心打字~", 2.2)
            return
        if has_input_monitoring_permission():
            if self._keyboard_monitor.start():
                self._fsm.say("同步敲键盘已连接成功！", 2.4)
                return
        request_input_monitoring_permission()
        self._fsm.say("在系统设置勾选「白小纯桌宠」后重开即可同步打字~", 3.6)

    def _on_select_typing_mood(self, mood: TypingMood) -> None:
        self._fsm.set_typing_mood_lock(mood)
        self._sync_mode_menu(self._fsm.mode)

    def _on_select_mode(self, mode: PetMode) -> None:
        self._fsm.set_mode(mode)
        if mode == PetMode.EDGE_PEEK:
            self._snap_to_bottom_edge()

    def _on_trigger_stroll(self) -> None:
        if self._position_locked:
            self._fsm.say("现在锁定位置啦，先取消锁定才能跑哦~", 2.4)
            return
        avail = self._screen_available_rect()
        prefer_dir = -1.0
        if avail is not None:
            left_space = self.x() - avail.left()
            right_space = avail.right() - (self.x() + self.width())
            prefer_dir = 1.0 if right_space > left_space else -1.0
            self.move(self.x(), avail.bottom() - self.height() + 1)
        self._fsm.trigger_stroll(prefer_dir=prefer_dir)
        self._sync_mode_menu(self._fsm.mode)

    def _on_toggle_pomodoro(self) -> None:
        if self._fsm.is_pomodoro_running:
            self._fsm.cancel_pomodoro()
        else:
            self._fsm.start_pomodoro(25)
        self._sync_mode_menu(self._fsm.mode)

    def _reset_to_home(self) -> None:
        if self._fsm.mode == PetMode.EDGE_PEEK:
            self._fsm.set_mode(PetMode.AUTO)
            self._sync_mode_menu(PetMode.AUTO)
        self._move_to_bottom_right()
        self.show()
        self.raise_()

    def _sync_mode_menu(self, mode: PetMode) -> None:
        if mode in self._mode_actions:
            self._mode_actions[mode].setChecked(True)

    def _toggle_always_on_top(self, checked: bool) -> None:
        self._always_on_top = checked
        self._apply_window_flags()
        self.show()
        _configure_macos_window(self)

    def _build_system_tray(self) -> QSystemTrayIcon:
        icon_pix = self._sprites["idle"].scaled(
            64,
            64,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        tray = QSystemTrayIcon(QIcon(icon_pix), self)
        tray.setToolTip("白小纯桌宠 Mac 版")
        tray.setContextMenu(self._menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        return tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._refresh_dynamic_menu_items()

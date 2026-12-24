"""
macOS 原生 Quartz 全局键盘节拍监听与物理鼠标左键检测
特性：
- 使用 CGEventTapCreate(kCGEventTapOptionListenOnly) 纯只读监听按键节拍，绝不拦截或延迟打字，绝不记录明文
- 采用 Apple Carbon 硬件虚拟键码区分左手区 / 右手区 / 空格 / 退格删除
- 提供 is_left_mouse_down() 读取实时物理鼠标左键状态，杜绝透明窗体丢松手事件导致悬空挂着
- 未授予 macOS「输入监控」权限时优雅降级不崩溃，并支持一键打开系统设置授权
"""

from __future__ import annotations

from collections import deque
import subprocess
import sys
import threading
import time


# macOS Carbon 硬件虚拟键码（HIToolbox/Events.h）
MAC_SPACE_KEYCODE = 49
MAC_DELETE_KEYCODES: frozenset[int] = frozenset({51, 117})  # Delete(Backspace) / Forward Delete

MAC_LEFT_HAND_KEYCODES: frozenset[int] = frozenset({
    53, 50, 18, 19, 20, 21, 23,      # Esc, `, 1, 2, 3, 4, 5
    48, 12, 13, 14, 15, 17,          # Tab, Q, W, E, R, T
    57, 0, 1, 2, 3, 5,               # CapsLock, A, S, D, F, G
    6, 7, 8, 9, 11,                  # Z, X, C, V, B
    56, 59, 58, 55,                  # Left Shift / Ctrl / Option / Command
    122, 120, 99, 118, 96,           # F1 ~ F5
})


def is_left_mouse_down() -> bool:
    """查询 macOS 物理鼠标左键实时是否处于按下态（无需额外系统权限）"""
    if sys.platform != "darwin":
        return True
    try:
        import Quartz

        return bool(
            Quartz.CGEventSourceButtonState(
                Quartz.kCGEventSourceStateCombinedSessionState,
                Quartz.kCGMouseButtonLeft,
            )
        )
    except Exception:
        return True


def has_input_monitoring_permission() -> bool:
    """检查当前进程是否已获得 macOS「输入监控」权限"""
    if sys.platform != "darwin":
        return False
    try:
        import Quartz

        return bool(Quartz.CGPreflightListenEventAccess())
    except Exception:
        return False


def request_input_monitoring_permission() -> None:
    """触发 macOS 系统授权弹窗并打开「隐私与安全性 -> 输入监控」页面"""
    if sys.platform != "darwin":
        return
    try:
        import Quartz

        Quartz.CGRequestListenEventAccess()
    except Exception:
        pass
    try:
        subprocess.Popen(
            ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


class MacKeyboardMonitor:
    """基于 Quartz CGEventTap 的后台只读键盘节拍监听器"""

    def __init__(self, min_interval_sec: float = 0.045) -> None:
        self._min_interval_sec = min_interval_sec
        self._last_trigger_time = 0.0
        self._queue: deque[tuple[str, bool]] = deque(maxlen=64)
        self._thread: threading.Thread | None = None
        self._runloop = None
        self._tap = None
        self._active = False

    @property
    def is_active(self) -> bool:
        return self._active

    def start(self) -> bool:
        """启动后台只读键盘事件监听；未授权时静默返回 False，不影响其余全部动作"""
        if sys.platform != "darwin":
            return False
        if self._active:
            return True
        if not has_input_monitoring_permission():
            return False

        ready = threading.Event()
        result = {"ok": False}

        def _worker() -> None:
            try:
                import Quartz

                def _callback(proxy, event_type, event, refcon):
                    if event_type in (
                        Quartz.kCGEventTapDisabledByTimeout,
                        Quartz.kCGEventTapDisabledByUserInput,
                    ):
                        if self._tap is not None:
                            Quartz.CGEventTapEnable(self._tap, True)
                        return event

                    if event_type != Quartz.kCGEventKeyDown:
                        return event

                    now = time.monotonic()
                    if now - self._last_trigger_time < self._min_interval_sec:
                        return event
                    self._last_trigger_time = now

                    keycode = int(
                        Quartz.CGEventGetIntegerValueField(
                            event, Quartz.kCGKeyboardEventKeycode
                        )
                    )
                    is_delete = keycode in MAC_DELETE_KEYCODES
                    if keycode == MAC_SPACE_KEYCODE:
                        side = "space"
                    elif keycode in MAC_LEFT_HAND_KEYCODES:
                        side = "left"
                    else:
                        side = "right"
                    self._queue.append((side, is_delete))
                    return event

                mask = Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
                tap = Quartz.CGEventTapCreate(
                    Quartz.kCGSessionEventTap,
                    Quartz.kCGHeadInsertEventTap,
                    Quartz.kCGEventTapOptionListenOnly,
                    mask,
                    _callback,
                    None,
                )
                if tap is None:
                    ready.set()
                    return

                self._tap = tap
                source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
                runloop = Quartz.CFRunLoopGetCurrent()
                self._runloop = runloop
                Quartz.CFRunLoopAddSource(runloop, source, Quartz.kCFRunLoopCommonModes)
                Quartz.CGEventTapEnable(tap, True)

                self._active = True
                result["ok"] = True
                ready.set()
                Quartz.CFRunLoopRun()
            except Exception:
                ready.set()
            finally:
                self._active = False

        self._thread = threading.Thread(target=_worker, name="MacKeyboardTap", daemon=True)
        self._thread.start()
        ready.wait(timeout=1.5)
        return result["ok"]

    def drain_events(self) -> list[tuple[str, bool]]:
        """在 Qt 主线程 33ms 定时循环中一次性取出全部按键节拍"""
        events: list[tuple[str, bool]] = []
        while self._queue:
            events.append(self._queue.popleft())
        return events

    def stop(self) -> None:
        self._active = False
        if sys.platform != "darwin":
            return
        try:
            import Quartz

            if self._tap is not None:
                Quartz.CGEventTapEnable(self._tap, False)
            if self._runloop is not None:
                Quartz.CFRunLoopStop(self._runloop)
        except Exception:
            pass

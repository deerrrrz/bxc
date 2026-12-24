"""
macOS 音频模块轻量占位实现
说明：macOS CoreAudio 不提供免权限全局回环输出峰值接口，Mac 版默认关闭听歌踩点以保证零额外权限门槛。
"""

from __future__ import annotations


class SystemAudioMeter:
    """保持与状态机统一接口的零开销占位监测器"""

    def sample_peak(self) -> float:
        return 0.0

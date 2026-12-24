"""
白小纯桌宠 V2 满血版行为状态机
核心能力：
1. 13 张透明精灵图完整状态流转与严格优先级仲裁
2. 活人感自动轮播调度器：无操作 14~28 秒自动切换日常动作（打手游/喝奶茶/举相机/偷瞄/大笑/散步），绝不干坐发呆
3. 连戳彩蛋：3.2 秒内连续点击角色 >= 4 次，随机触发「双手捧脸害羞」或「蝴蝶结鼓腮傲娇」
4. 听歌真踩点叠加层：连续检测到系统音乐 > 0.6 秒激活跟鼓点点头摇摆 + 蓝蜡笔音符 ♪ ♫
5. 实用陪伴：25 分钟专注陪卷番茄钟、每 60 分钟喝水提醒、23:30 深夜早睡关怀、任务栏贴边探头、底边 Q 弹散步与手绘小气泡
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import math
import random
import time


class PetState(str, Enum):
    WELCOME = "welcome"
    EXITING = "exiting"
    DRAGGING = "dragging"
    SHY = "shy"
    POUT = "pout"
    SQUISH = "squish"
    TSUNDERE = "tsundere"
    HAPPY = "happy"
    CAMERA = "camera"
    DRINK = "drink"
    DANCE = "dance"
    TYPING = "typing"
    EDGE_PEEK = "edge_peek"
    GAMING = "gaming"
    STROLLING = "strolling"
    PEEK_IDLE = "peek_idle"
    SLEEPING = "sleeping"
    IDLE = "idle"


class PetMode(str, Enum):
    AUTO = "auto"                # 智能活人陪伴（定时自动换动作 + 打字联动）
    LOCK_TYPING = "lock_typing"  # 常驻敲键盘
    LOCK_GAMING = "lock_gaming"  # 摸鱼打手游常驻
    EDGE_PEEK = "edge_peek"      # 任务栏底边探头贴边
    LOCK_IDLE = "lock_idle"      # 安静盘腿（仅保留主动交互与看鼠标）


class TypingMood(str, Enum):
    AUTO = "auto"      # 智能切换（狂敲/连删自动冒火）
    NORMAL = "normal"  # 锁定正常敲键盘
    ANGRY = "angry"    # 锁定头顶冒火怒敲键盘


@dataclass
class Particle:
    """飘浮装饰粒子（原图蜡笔贴图、zZz 或蓝蜡笔音符）"""
    kind: str       # "crown" | "bear" | "slash" | "zzz" | "note1" | "note2"
    x: float
    y: float
    vx: float
    vy: float
    age: float = 0.0
    lifetime: float = 1.6
    scale: float = 1.0
    rotation: float = 0.0
    wobble_phase: float = 0.0


@dataclass
class RenderSnapshot:
    """每一帧交给 UI 层的确定渲染快照"""
    sprite_key: str
    rotation_deg: float
    offset_x: float
    offset_y: float
    scale_x: float
    scale_y: float
    camera_flash: float
    particles: list[Particle]
    bubble_text: str | None
    bubble_opacity: float
    pomodoro_text: str | None
    stroll_dx_px: float
    is_edge_peek: bool
    is_dragging: bool
    is_dancing: bool
    ready_to_exit: bool


class PetStateMachine:
    """确定高效的 V2 桌宠行为与动画控制器（30fps 驱动）"""

    SLEEP_IDLE_SECONDS = 180.0       # 3 分钟无任何键鼠操作进入打盹
    TYPING_COOLDOWN_SECONDS = 2.2    # 停手 2.2 秒收起小键盘
    WELCOME_DURATION = 2.4
    EXIT_DURATION = 1.15
    HAPPY_DURATION = 2.6
    CAMERA_DURATION = 2.2
    CAMERA_FLASH_AT = 0.45
    DRINK_DURATION = 4.0
    DANCE_DURATION = 7.0
    GAMING_IDLE_DURATION = 7.2
    SHY_DURATION = 2.8
    POUT_DURATION = 3.0
    SQUISH_DURATION = 3.2
    TSUNDERE_DURATION = 3.2
    PEEK_IDLE_DURATION = 2.4

    MUSIC_PEAK_THRESHOLD = 0.025     # 系统音量激活阈值
    MUSIC_CONFIRM_SEC = 0.60         # 连续有声 0.6 秒才激活（过滤系统提示音）
    MUSIC_STOP_SEC = 0.90            # 静音 0.9 秒平稳停止摇摆

    def __init__(self) -> None:
        now = time.monotonic()
        self.state = PetState.WELCOME
        self.mode = PetMode.AUTO

        # 用户可开关功能项
        self.music_groove_enabled = True
        self.water_reminder_enabled = True
        self.stroll_enabled = False
        self.bubble_enabled = True

        # 核心时间戳与敲键盘情绪状态
        self._state_entered_at = now
        self._last_active_at = now
        self._last_key_at = 0.0
        self._typing_hand = "left"
        self.typing_mood_lock = TypingMood.AUTO
        self._typing_angry = False
        self._typing_angry_hold_until = 0.0
        self._last_angry_bubble_at = 0.0
        self._recent_key_times: deque[float] = deque(maxlen=24)
        self._recent_delete_times: deque[float] = deque(maxlen=12)
        self._recent_pokes: deque[float] = deque(maxlen=6)
        self._last_poke_kind = "pout"

        # 活人感自动轮播状态（完全独立于外部窗口滑鼠标/点击，只要没戳他就会定时换动作）
        self._next_idle_action_at = now + random.uniform(7.0, 12.0)
        self._last_auto_action: str | None = None

        # 定时健康与关怀
        self._next_water_at = now + 3600.0
        self._last_night_care_at = 0.0

        # 番茄钟
        self._pomodoro_end_at: float | None = None
        self._mode_before_pomodoro: PetMode = PetMode.AUTO

        # 听歌真踩点监测
        self._sound_sustained = 0.0
        self._silence_sustained = 0.0
        self._music_grooving = False
        self._music_energy = 0.0
        self._last_note_spawn = 0.0

        # 散步参数
        self._stroll_dir = -1.0  # -1 向左，+1 向右
        self._stroll_duration = 5.0
        self._stroll_ignore_mouse_until = 0.0
        self._mouse_near_pet = False

        # 手绘气泡状态
        self._bubble_text: str | None = None
        self._bubble_shown_at = 0.0
        self._bubble_duration = 2.6
        self._last_combo_bubble_at = 0.0

        # 粒子定时器
        self._last_slash_spawn = 0.0
        self._last_zzz_spawn = 0.0
        self._last_gaming_slash_spawn = 0.0
        self._last_dance_note_spawn = 0.0

        # 平滑动画变量
        self._current_rot = 0.0
        self._target_rot = 0.0
        self._current_ox = 0.0
        self._target_ox = 0.0
        self._bounce_energy = 0.9
        self._drag_angle = 0.0
        self._drag_ang_vel = 0.0
        self._drag_shake_energy = 0.0
        self._drag_was_shaken = False
        self._last_drag_fx_at = 0.0
        self._is_peeking_mouse = False
        self._last_mouse_global: tuple[int, int] | None = None
        self._ready_to_exit = False

        self.particles: list[Particle] = []

        # 开机欢迎气泡
        hour = datetime.now().hour
        if hour >= 23 or hour < 5:
            self.say("这么晚还开电脑呀，记得早点睡~", 2.8)
        elif hour < 11:
            self.say("早安！今天也陪你一起加油~", 2.6)
        else:
            self.say("回来啦，有我陪着你呢~", 2.4)

    def say(self, text: str, duration: float = 2.6) -> None:
        """显示一条克制的手绘小气泡（若用户关闭气泡则静默忽略）"""
        if not self.bubble_enabled:
            return
        self._bubble_text = text
        self._bubble_shown_at = time.monotonic()
        self._bubble_duration = duration

    def _enter_state(self, new_state: PetState) -> None:
        self.state = new_state
        self._state_entered_at = time.monotonic()

    def _schedule_next_idle_action(self, min_sec: float = 8.0, max_sec: float = 15.0) -> None:
        """安排下一次活人感自娱自乐动作（默认 8~15 秒，不干坐发呆）"""
        self._next_idle_action_at = time.monotonic() + random.uniform(min_sec, max_sec)

    def _return_to_base_state(self) -> None:
        """瞬时动作结束后回到当前模式对应的基准形态"""
        if self._pomodoro_end_at is not None:
            self._enter_state(PetState.TYPING)
        elif self.mode == PetMode.LOCK_TYPING:
            self._enter_state(PetState.TYPING)
        elif self.mode == PetMode.LOCK_GAMING:
            self._enter_state(PetState.GAMING)
        elif self.mode == PetMode.EDGE_PEEK:
            self._enter_state(PetState.EDGE_PEEK)
        else:
            self._enter_state(PetState.IDLE)
            self._schedule_next_idle_action()

    def set_mode(self, mode: PetMode) -> None:
        """切换主陪伴模式"""
        if self.state == PetState.EXITING:
            return
        self.mode = mode
        self._last_active_at = time.monotonic()
        if mode == PetMode.LOCK_TYPING:
            self._enter_state(PetState.TYPING)
            self.say("键盘就位，开卷！", 2.0)
        elif mode == PetMode.LOCK_GAMING:
            self._enter_state(PetState.GAMING)
            self.say("开一局手游摸会儿鱼~", 2.2)
        elif mode == PetMode.EDGE_PEEK:
            self._enter_state(PetState.EDGE_PEEK)
            self.say("躲在任务栏偷看你~", 2.2)
        elif mode == PetMode.LOCK_IDLE:
            self._enter_state(PetState.IDLE)
        else:
            self._enter_state(PetState.IDLE)
            self._schedule_next_idle_action()

    def start_pomodoro(self, minutes: int = 25) -> None:
        """启动专注陪卷番茄钟（期间自动切常驻敲键盘模式陪你一起卷）"""
        now = time.monotonic()
        self._mode_before_pomodoro = self.mode
        self._pomodoro_end_at = now + minutes * 60.0
        self._last_active_at = now
        self.mode = PetMode.LOCK_TYPING
        self._enter_state(PetState.TYPING)
        self._bounce_energy = 0.9
        self.say(f"专注 {minutes} 分钟，我陪你一起敲！", 2.6)

    def cancel_pomodoro(self) -> None:
        """提前取消番茄钟"""
        if self._pomodoro_end_at is not None:
            self._pomodoro_end_at = None
            self.mode = self._mode_before_pomodoro
            self._return_to_base_state()
            self.say("专注先暂停，歇一歇~", 2.0)

    @property
    def is_pomodoro_running(self) -> bool:
        return self._pomodoro_end_at is not None

    def register_poke_and_check_egg(self) -> bool:
        """
        记录一次主动点击；若 3.2 秒内连续戳满 4 次，
        在害羞 / 鼓腮 / 蝴蝶结挤脸 / 蝴蝶结仰头傲娇中不重复随机触发反差萌彩蛋！
        """
        now = time.monotonic()
        self._recent_pokes.append(now)
        recent = [t for t in self._recent_pokes if now - t <= 3.2]
        if len(recent) >= 4:
            self._recent_pokes.clear()
            pool = [k for k in ("shy", "pout", "squish", "tsundere") if k != self._last_poke_kind]
            chosen = random.choice(pool)
            self._last_poke_kind = chosen
            if chosen == "shy":
                self.trigger_shy()
            elif chosen == "pout":
                self.trigger_pout()
            elif chosen == "squish":
                self.trigger_squish()
            else:
                self.trigger_tsundere()
            return True
        return False

    def trigger_happy(self, with_bubble: bool = True) -> None:
        """摸头大笑 + 左/中/右错落飘原图皇冠与小熊"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        self._last_active_at = time.monotonic()
        self._enter_state(PetState.HAPPY)
        self._bounce_energy = 1.0
        if with_bubble:
            self.say(random.choice(["嘿嘿，好开心~", "再来摸一下嘛", "心情满分！"]), 2.2)

        slots = [(-0.36, -0.20), (-0.08, 0.08), (0.20, 0.36)]
        kinds = ["crown", "bear", random.choice(["crown", "bear"])]
        random.shuffle(kinds)
        for (xmin, xmax), kind in zip(slots, kinds):
            self.particles.append(
                Particle(
                    kind=kind,
                    x=random.uniform(xmin, xmax),
                    y=random.uniform(-0.48, -0.34),
                    vx=random.uniform(-0.04, 0.04),
                    vy=random.uniform(-0.22, -0.14),
                    lifetime=random.uniform(1.5, 2.0),
                    scale=random.uniform(0.78, 0.98),
                    rotation=random.uniform(-14.0, 14.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
        self._trim_particles()

    def trigger_shy(self) -> None:
        """连戳随机彩蛋 A：双手捧脸闭眼害羞"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        self._last_active_at = time.monotonic()
        self._enter_state(PetState.SHY)
        self._bounce_energy = 0.75
        self.say(random.choice(["别戳啦，会害羞的...", "哎呀脸都红啦~", "停停停别闹啦"]), 2.6)
        self.particles.append(
            Particle(
                kind="bear",
                x=random.uniform(-0.30, -0.16),
                y=-0.42,
                vx=-0.03,
                vy=-0.16,
                lifetime=1.7,
                scale=0.82,
                rotation=-10.0,
                wobble_phase=random.uniform(0, math.tau),
            )
        )
        self._trim_particles()

    def trigger_pout(self) -> None:
        """连戳随机彩蛋 B：粉红蝴蝶结鼓腮帮抱胸傲娇"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        self._last_active_at = time.monotonic()
        self._enter_state(PetState.POUT)
        self._bounce_energy = 0.85
        self.say(random.choice(["哼！不准再戳了！", "再戳我要生气了哦", "蝴蝶结都给你戳歪啦"]), 2.8)
        self.particles.append(
            Particle(
                kind="slash",
                x=0.33,
                y=-0.26,
                vx=0.04,
                vy=-0.12,
                lifetime=1.1,
                scale=0.92,
                rotation=8.0,
                wobble_phase=random.uniform(0, math.tau),
            )
        )
        self._trim_particles()

    def trigger_squish(self, is_auto: bool = False) -> None:
        """蝴蝶结双手挤脸发呆卖萌"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        if not is_auto:
            self._last_active_at = time.monotonic()
        self._enter_state(PetState.SQUISH)
        self._bounce_energy = 0.75
        if not is_auto or random.random() < 0.75:
            self.say(random.choice(["干嘛老捏我脸啦…", "脸都要挤成小鸭嘴了~", "好吧勉强让你看两秒"]), 2.8)
        self.particles.append(
            Particle(
                kind="bear",
                x=-0.30,
                y=-0.34,
                vx=-0.03,
                vy=-0.15,
                lifetime=1.45,
                scale=0.90,
                rotation=-8.0,
                wobble_phase=random.uniform(0, math.tau),
            )
        )
        self._trim_particles()

    def trigger_tsundere(self, is_auto: bool = False) -> None:
        """蝴蝶结仰头得意傲娇"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        if not is_auto:
            self._last_active_at = time.monotonic()
        self._enter_state(PetState.TSUNDERE)
        self._bounce_energy = 0.9
        if not is_auto or random.random() < 0.75:
            self.say(random.choice(["哼，本少爷才不理你~", "夸我两句我就勉强看你一眼！", "蝴蝶结怎么了，帅就完事了~"]), 2.8)
        self.particles.append(
            Particle(
                kind="crown",
                x=0.26,
                y=-0.42,
                vx=0.03,
                vy=-0.16,
                lifetime=1.5,
                scale=0.95,
                rotation=10.0,
                wobble_phase=random.uniform(0, math.tau),
            )
        )
        self._trim_particles()

    def trigger_camera(self, is_auto: bool = False) -> None:
        """举相机咔嚓拍照"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        if not is_auto:
            self._last_active_at = time.monotonic()
        self._enter_state(PetState.CAMERA)
        self._bounce_energy = 0.65
        self.say(random.choice(["咔嚓！拍到你啦~", "看镜头，三二一！"]), 2.2)

    def trigger_drink(self, custom_text: str | None = None, is_auto: bool = False) -> None:
        """捧珍珠奶茶咕嘟喝水"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        now = time.monotonic()
        if not is_auto:
            self._last_active_at = now
        self._next_water_at = now + 3600.0
        self._enter_state(PetState.DRINK)
        self._bounce_energy = 0.55
        text = custom_text or random.choice(["吨吨吨~ 奶茶真好喝", "喝口水润润嗓子~", "你也记得喝水呀！"])
        self.say(text, 2.8)

    def trigger_dance(self, is_auto: bool = False) -> None:
        """蝴蝶结无框透明鬼畜舞动画（完整播放 7 秒后自动恢复透明待机）"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        now = time.monotonic()
        if not is_auto:
            self._last_active_at = now
        self._last_dance_note_spawn = now
        self._enter_state(PetState.DANCE)
        self._bounce_energy = 0.9
        self.say(
            random.choice([
                "突然想跳一段鬼畜舞！",
                "看我蝴蝶结大旋风~",
                "绝活表演限时开跳！",
            ]),
            2.8,
        )
        for kind, px in (("note1", -0.36), ("crown", 0.0), ("note2", 0.36)):
            self.particles.append(
                Particle(
                    kind=kind,
                    x=px,
                    y=-0.42,
                    vx=random.uniform(-0.04, 0.04),
                    vy=random.uniform(-0.20, -0.14),
                    lifetime=1.6,
                    scale=random.uniform(0.9, 1.1),
                    rotation=random.uniform(-12.0, 12.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
        self._trim_particles()

    def trigger_gaming(self, is_auto: bool = False) -> None:
        """戴蓝白电竞耳机打手游"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        if not is_auto:
            self._last_active_at = time.monotonic()
        self._enter_state(PetState.GAMING)
        self._bounce_energy = 0.6
        self.say(random.choice(["决赛圈别吵，稳吃鸡！", "开一把和平精英练练手感~", "这波操作拉满！"]), 2.6)

    def trigger_wave(self) -> None:
        """单手比耶打招呼"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        self._last_active_at = time.monotonic()
        self._enter_state(PetState.WELCOME)
        self._bounce_energy = 0.9
        self.say("耶！我在呢~", 2.2)

    def trigger_peek_tease(self, is_auto: bool = False) -> None:
        """翻眼坏笑偷瞄"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        if not is_auto:
            self._last_active_at = time.monotonic()
        self._enter_state(PetState.PEEK_IDLE)
        self._bounce_energy = 0.7
        self.say(random.choice(["偷偷看你在摸鱼没~", "盯——", "你刚刚是不是偷懒了"]), 2.2)

    def trigger_stroll(self, prefer_dir: float | None = None) -> None:
        """主动触发沿任务栏 Q 弹蹦跶一圈（前 1.2 秒免受鼠标贴身刹停）"""
        if self.state in (PetState.DRAGGING, PetState.EXITING):
            return
        now = time.monotonic()
        self._last_active_at = now
        if self.mode == PetMode.EDGE_PEEK:
            self.mode = PetMode.AUTO
        self._stroll_dir = prefer_dir if prefer_dir in (-1.0, 1.0) else random.choice([-1.0, 1.0])
        self._stroll_duration = 5.5
        self._stroll_ignore_mouse_until = now + 1.2
        self._enter_state(PetState.STROLLING)
        self.say(random.choice(["出去蹦跶一圈~", "活动活动小短腿！", "沿任务栏巡逻去咯"]), 2.2)

    def start_exit_animation(self) -> None:
        """退出告别前比耶挥手 1.15 秒"""
        if self.state == PetState.EXITING:
            return
        self._enter_state(PetState.EXITING)
        self._bounce_energy = 0.85
        self.say("拜拜，下次见~", 1.2)

    def set_typing_mood_lock(self, mood: TypingMood) -> None:
        """切换敲键盘表情模式（智能切换 / 锁定正常 / 锁定发火怒敲）"""
        if self.state == PetState.EXITING:
            return
        self.typing_mood_lock = mood
        self._last_active_at = time.monotonic()
        if mood == TypingMood.ANGRY:
            self._typing_angry = True
            self.mode = PetMode.LOCK_TYPING
            self._enter_state(PetState.TYPING)
            self._bounce_energy = 0.85
            self.say("头顶冒火模式已开启！疯狂输出！", 2.4)
        elif mood == TypingMood.NORMAL:
            self._typing_angry = False
            self.mode = PetMode.LOCK_TYPING
            self._enter_state(PetState.TYPING)
            self.say("敲键盘切回正常表情啦~", 2.2)
        else:
            self._typing_angry = False
            self.say("敲键盘切回智能切换（狂敲/连删自动冒火）~", 2.4)

    def on_key_pressed(self, side: str, is_delete: bool = False) -> None:
        """响应 Win32 Raw Input 全局键盘节拍（支持狂敲 / 连按退格自动切换发火冒火敲键盘）"""
        if self.state in (PetState.EXITING, PetState.DRAGGING):
            return
        now = time.monotonic()
        was_sleeping = self.state == PetState.SLEEPING
        self._last_active_at = now

        if was_sleeping:
            self._bounce_energy = 1.0

        # 贴边探头、安静盘腿或常驻打游戏模式不切小键盘（但唤醒睡眠）
        if self.mode in (PetMode.LOCK_IDLE, PetMode.EDGE_PEEK, PetMode.LOCK_GAMING):
            if was_sleeping:
                self._return_to_base_state()
            return

        if side == "space":
            self._typing_hand = "right" if self._typing_hand == "left" else "left"
        else:
            self._typing_hand = side

        self._last_key_at = now
        self._recent_key_times.append(now)
        if is_delete:
            self._recent_delete_times.append(now)
        self._bounce_energy = max(self._bounce_energy, 0.55)

        recent_count = sum(1 for t in self._recent_key_times if now - t <= 2.0)
        recent_del = sum(1 for t in self._recent_delete_times if now - t <= 2.5)

        # 判定当前敲键盘表情：智能切换（狂敲 >=10键/2秒 或 连删 >=3次/2.5秒 自动发火）或手动锁定
        if self.typing_mood_lock == TypingMood.ANGRY:
            self._typing_angry = True
        elif self.typing_mood_lock == TypingMood.NORMAL:
            self._typing_angry = False
        else:
            triggered_by_del = recent_del >= 3 and is_delete
            triggered_by_speed = recent_count >= 10
            if triggered_by_del or triggered_by_speed or self.state == PetState.POUT:
                was_angry = self._typing_angry
                self._typing_angry = True
                self._typing_angry_hold_until = now + 3.2
                if not was_angry and (now - self._last_angry_bubble_at) >= 12.0:
                    self._last_angry_bubble_at = now
                    if triggered_by_del:
                        self.say(
                            random.choice(["又删？！写个字真费劲！", "退格键都要按冒烟啦！", "别删了别删了，头顶着火了！"]),
                            2.5,
                        )
                    else:
                        self.say(
                            random.choice(["手速拉满！键盘要敲冒烟啦！", "别催了别催了，头顶冒火了！", "啊啊啊疯狂输出中！"]),
                            2.5,
                        )
            elif now >= self._typing_angry_hold_until:
                self._typing_angry = False

        # 不粗暴打断刚触发 1 秒内的主动情绪交互（拍照/大笑/害羞/鼓腮/挤脸/仰头傲娇/跳舞/喝奶茶）
        protected = (
            PetState.CAMERA, PetState.HAPPY, PetState.SHY,
            PetState.POUT, PetState.SQUISH, PetState.TSUNDERE, PetState.DANCE, PetState.WELCOME,
        )
        if self.state not in protected or (now - self._state_entered_at) > 1.0:
            if self.state != PetState.TYPING:
                self._enter_state(PetState.TYPING)

        slash_cd = 0.52 if self._typing_angry else 0.65
        if (recent_count >= 6 or self._typing_angry) and (now - self._last_slash_spawn) >= slash_cd:
            self._last_slash_spawn = now
            self.particles.append(
                Particle(
                    kind="slash",
                    x=random.uniform(0.30, 0.40),
                    y=random.uniform(-0.18, -0.04),
                    vx=random.uniform(0.05, 0.10),
                    vy=random.uniform(-0.18, -0.10),
                    lifetime=0.95,
                    scale=random.uniform(0.82, 1.05),
                    rotation=random.uniform(-10.0, 14.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()
            if recent_count >= 14 and (now - self._last_combo_bubble_at) >= 25.0:
                self._last_combo_bubble_at = now
                self.say(random.choice(["手速拉满！", "键盘都要冒烟啦~", "稳住稳住！"]), 2.0)

    def start_drag(self) -> None:
        if self.state == PetState.EXITING:
            return
        now = time.monotonic()
        self._last_active_at = now
        self._enter_state(PetState.DRAGGING)
        self._drag_angle = 0.0
        self._drag_ang_vel = 0.0
        self._drag_shake_energy = 0.0
        self._drag_was_shaken = False
        self._last_drag_fx_at = now
        self.say(
            random.choice([
                "诶诶诶！放我下来！",
                "我啥也没干，真的！",
                "要拎我去哪儿呀？",
                "轻点拎，悬空啦~",
            ]),
            2.6,
        )
        # 拎起瞬间冒出惊慌双斜线特效
        self.particles.append(
            Particle(
                kind="slash",
                x=random.choice([-0.34, 0.34]),
                y=random.uniform(-0.34, -0.20),
                vx=random.uniform(-0.04, 0.04),
                vy=-0.14,
                lifetime=0.95,
                scale=0.90,
                rotation=random.uniform(-12.0, 12.0),
                wobble_phase=random.uniform(0, math.tau),
            )
        )
        self._trim_particles()

    def update_drag_velocity(self, dx_px: float) -> None:
        """
        以头顶/后衣领为悬挂支点，向阻尼单摆注入水平拖动角加速度：
        向右拖动 (dx > 0) -> 垂下的双腿滞后甩向左方 -> 顺时针角速度 (+vel)
        """
        clamped_dx = max(-45.0, min(45.0, dx_px))
        self._drag_ang_vel += clamped_dx * 3.4
        self._drag_ang_vel = max(-220.0, min(220.0, self._drag_ang_vel))

        # 检测剧烈左右猛甩 -> 触发眩晕气泡与惊慌双斜线
        self._drag_shake_energy += abs(clamped_dx)
        now = time.monotonic()
        if self._drag_shake_energy >= 260.0 and (now - self._last_drag_fx_at) >= 0.75:
            self._last_drag_fx_at = now
            self._drag_shake_energy = 80.0
            self._drag_was_shaken = True
            self.say(random.choice(["晃晕啦晃晕啦！！", "别甩了别甩了！", "要飞出去啦~"]), 2.0)
            self.particles.append(
                Particle(
                    kind="slash",
                    x=random.choice([-0.38, 0.38]),
                    y=random.uniform(-0.32, -0.14),
                    vx=random.uniform(-0.08, 0.08),
                    vy=-0.16,
                    lifetime=0.85,
                    scale=0.95,
                    rotation=random.uniform(-16.0, 16.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()

    def end_drag(self, snapped_to_bottom_edge: bool = False) -> None:
        """松开拖拽：靠近任务栏底边吸附探头，否则弹性落地"""
        self._last_active_at = time.monotonic()
        self._bounce_energy = 1.0
        if snapped_to_bottom_edge:
            self.mode = PetMode.EDGE_PEEK
            self._enter_state(PetState.EDGE_PEEK)
            self.say("趴在任务栏偷偷看你~", 2.2)
            return

        if self._drag_was_shaken:
            self.say(random.choice(["呼…终于脚踏实地了", "差点被你甩晕过去~"]), 2.2)
        if self.mode == PetMode.EDGE_PEEK:
            self.mode = PetMode.AUTO
        self._return_to_base_state()

    def reverse_stroll_direction(self) -> None:
        """碰到屏幕左右边界时调头"""
        self._stroll_dir = -self._stroll_dir

    def update_mouse_position(
        self,
        mouse_x: int,
        mouse_y: int,
        pet_center_x: float,
        pet_center_y: float,
        pet_size: float,
    ) -> None:
        """实时同步全局鼠标坐标，驱动偏头看鼠标、头顶偷瞄、防逃跑与睡眠唤醒"""
        now = time.monotonic()
        if self._last_mouse_global is not None:
            move_dist = math.hypot(mouse_x - self._last_mouse_global[0], mouse_y - self._last_mouse_global[1])
            if move_dist > 14.0:
                self._last_active_at = now
                if self.state == PetState.SLEEPING:
                    self._bounce_energy = 0.85
                    self._return_to_base_state()
        self._last_mouse_global = (mouse_x, mouse_y)

        rel_x = mouse_x - pet_center_x
        rel_y = mouse_y - pet_center_y
        dist = math.hypot(rel_x, rel_y)
        # 仅鼠标真靠近角色半身以内才拦停散步，日常滑过桌面其他区域不打断他自娱自乐
        self._mouse_near_pet = dist < pet_size * 0.55

        norm_x = max(-1.0, min(1.0, rel_x / max(pet_size * 2.4, 240.0)))
        self._target_rot = norm_x * 6.8
        self._target_ox = norm_x * 0.022

        above_head = (
            abs(rel_x) < pet_size * 0.55
            and -pet_size * 1.15 < rel_y < -pet_size * 0.34
        )
        self._is_peeking_mouse = above_head

    def _run_autonomous_idle_action(self) -> None:
        """活人感自娱自乐调度器：定时从未重复日常池挑一个自然动作"""
        candidates = ["gaming", "drink", "camera", "peek", "happy", "squish", "tsundere", "dance"]
        if self.stroll_enabled:
            candidates.append("stroll")
        if self._last_auto_action in candidates and len(candidates) > 1:
            candidates.remove(self._last_auto_action)

        action = random.choice(candidates)
        self._last_auto_action = action

        if action == "gaming":
            self.trigger_gaming(is_auto=True)
        elif action == "drink":
            self.trigger_drink(is_auto=True)
        elif action == "camera":
            self.trigger_camera(is_auto=True)
        elif action == "peek":
            self.trigger_peek_tease(is_auto=True)
        elif action == "happy":
            self.trigger_happy(with_bubble=False)
        elif action == "squish":
            self.trigger_squish(is_auto=True)
        elif action == "tsundere":
            self.trigger_tsundere(is_auto=True)
        elif action == "dance":
            self.trigger_dance(is_auto=True)
        elif action == "stroll":
            self._stroll_dir = random.choice([-1.0, 1.0])
            self._stroll_duration = random.uniform(3.8, 6.2)
            self._enter_state(PetState.STROLLING)

    def _trim_particles(self) -> None:
        if len(self.particles) > 14:
            self.particles = self.particles[-14:]

    def tick(self, dt: float, audio_peak: float = 0.0) -> RenderSnapshot:
        """30fps 驱动全部状态、音乐律动、番茄钟、粒子与散步物理"""
        now = time.monotonic()
        elapsed = now - self._state_entered_at

        # 0. 退出告别动画计时
        if self.state == PetState.EXITING:
            if elapsed >= self.EXIT_DURATION:
                self._ready_to_exit = True

        # 1. 番茄钟倒计时检测
        pomodoro_text: str | None = None
        if self._pomodoro_end_at is not None:
            rem = self._pomodoro_end_at - now
            if rem <= 0.0:
                self._pomodoro_end_at = None
                self.mode = self._mode_before_pomodoro
                self.trigger_happy(with_bubble=False)
                self.say("专注完成！起来活动一下喝口水~", 3.6)
            else:
                mins, secs = divmod(int(math.ceil(rem)), 60)
                pomodoro_text = f"专注 {mins:02d}:{secs:02d}"

        # 2. 听歌真踩点音频防误触滤波
        if self.music_groove_enabled and self.state not in (PetState.DRAGGING, PetState.SLEEPING, PetState.EXITING):
            if audio_peak >= self.MUSIC_PEAK_THRESHOLD:
                self._sound_sustained += dt
                self._silence_sustained = 0.0
                if self._sound_sustained >= self.MUSIC_CONFIRM_SEC:
                    self._music_grooving = True
            else:
                self._silence_sustained += dt
                if self._silence_sustained >= self.MUSIC_STOP_SEC:
                    self._music_grooving = False
                    self._sound_sustained = 0.0
            target_energy = min(1.0, audio_peak * 2.2) if self._music_grooving else 0.0
            self._music_energy = self._music_energy * 0.72 + target_energy * 0.28
        else:
            self._music_grooving = False
            self._sound_sustained = 0.0
            self._music_energy *= 0.8

        # 音乐律动期间飘出蓝色蜡笔音符 ♪ ♫
        if self._music_grooving and (now - self._last_note_spawn) >= 0.88:
            self._last_note_spawn = now
            self.particles.append(
                Particle(
                    kind=random.choice(["note1", "note2"]),
                    x=random.uniform(-0.36, 0.36),
                    y=random.uniform(-0.44, -0.30),
                    vx=random.uniform(-0.05, 0.05),
                    vy=random.uniform(-0.20, -0.13),
                    lifetime=1.7,
                    scale=random.uniform(0.85, 1.15),
                    rotation=random.uniform(-14.0, 14.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()

        # 3. 定时健康提醒（60 分钟喝水 & 深夜 23:30 关怀）
        if (
            self.water_reminder_enabled
            and self.state in (PetState.IDLE, PetState.GAMING)
            and self._pomodoro_end_at is None
            and now >= self._next_water_at
        ):
            self.trigger_drink("已经坐了一小时啦，快喝口水~", is_auto=True)

        hour = datetime.now().hour
        minute = datetime.now().minute
        is_late_night = (hour == 23 and minute >= 30) or (0 <= hour < 4)
        if is_late_night and (now - self._last_night_care_at) >= 2700.0 and self.state == PetState.IDLE:
            self._last_night_care_at = now
            self.say("这么晚还不睡呀，早点休息哦~", 3.2)

        # 4. 各状态定时结束与自动流转
        if self.state == PetState.WELCOME and elapsed >= self.WELCOME_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.HAPPY and elapsed >= self.HAPPY_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.SHY and elapsed >= self.SHY_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.POUT and elapsed >= self.POUT_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.SQUISH and elapsed >= self.SQUISH_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.TSUNDERE and elapsed >= self.TSUNDERE_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.CAMERA and elapsed >= self.CAMERA_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.DRINK and elapsed >= self.DRINK_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.DANCE and elapsed >= self.DANCE_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.PEEK_IDLE and elapsed >= self.PEEK_IDLE_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.GAMING and self.mode != PetMode.LOCK_GAMING and elapsed >= self.GAMING_IDLE_DURATION:
            self._return_to_base_state()
        elif self.state == PetState.STROLLING and (
            elapsed >= self._stroll_duration
            or (self._mouse_near_pet and now >= self._stroll_ignore_mouse_until)
        ):
            self._return_to_base_state()
        elif self.state == PetState.TYPING and self.mode == PetMode.AUTO and self._pomodoro_end_at is None:
            if now - self._last_key_at >= self.TYPING_COOLDOWN_SECONDS:
                self._enter_state(PetState.IDLE)
                self._schedule_next_idle_action(6.0, 12.0)
        elif self.state == PetState.IDLE:
            idle_sec = now - self._last_active_at
            if idle_sec >= self.SLEEP_IDLE_SECONDS and not self._music_grooving:
                self._enter_state(PetState.SLEEPING)
                self.say("困啦... 先眯一会儿", 2.4)
            elif self.mode == PetMode.AUTO and now >= self._next_idle_action_at:
                self._run_autonomous_idle_action()

        # 5. 状态专属持续粒子（睡眠 zZz / 打手游专注双斜线）
        if self.state == PetState.SLEEPING and (now - self._last_zzz_spawn) >= 1.65:
            self._last_zzz_spawn = now
            self.particles.append(
                Particle(
                    kind="zzz",
                    x=random.uniform(0.14, 0.28),
                    y=-0.38,
                    vx=random.uniform(0.03, 0.07),
                    vy=random.uniform(-0.17, -0.12),
                    lifetime=2.1,
                    scale=random.uniform(0.85, 1.15),
                    rotation=random.uniform(-8.0, 12.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()
        elif self.state == PetState.GAMING and (now - self._last_gaming_slash_spawn) >= 2.2:
            self._last_gaming_slash_spawn = now
            self.particles.append(
                Particle(
                    kind="slash",
                    x=random.uniform(0.32, 0.40),
                    y=random.uniform(-0.22, -0.10),
                    vx=0.04,
                    vy=-0.10,
                    lifetime=0.9,
                    scale=0.78,
                    rotation=10.0,
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()
        elif self.state == PetState.DANCE and (now - self._last_dance_note_spawn) >= 1.35:
            self._last_dance_note_spawn = now
            self.particles.append(
                Particle(
                    kind=random.choice(["note1", "note2"]),
                    x=random.uniform(-0.40, 0.40),
                    y=random.uniform(-0.46, -0.34),
                    vx=random.uniform(-0.04, 0.04),
                    vy=random.uniform(-0.18, -0.13),
                    lifetime=1.45,
                    scale=random.uniform(0.85, 1.08),
                    rotation=random.uniform(-12.0, 12.0),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )
            self._trim_particles()

        # 6. 更新粒子物理
        alive: list[Particle] = []
        for p in self.particles:
            p.age += dt
            if p.age < p.lifetime:
                p.x += (p.vx + math.sin(p.age * 4.5 + p.wobble_phase) * 0.032) * dt
                p.y += p.vy * dt
                alive.append(p)
        self.particles = alive

        # 7. 计算姿态平滑插值 + 音乐踩点叠加 + 散步跳跃
        self._bounce_energy = max(0.0, self._bounce_energy - dt * 4.2)
        lerp_rate = min(1.0, dt * 8.5)
        stroll_dx_px = 0.0
        offset_y = 0.0

        if self.state == PetState.DRAGGING:
            # 真实阻尼单摆方程：acc = -k * angle - c * vel，手停后自然回荡两三下稳住
            self._drag_shake_energy = max(0.0, self._drag_shake_energy - dt * 160.0)
            angular_acc = -48.0 * self._drag_angle - 5.2 * self._drag_ang_vel
            self._drag_ang_vel += angular_acc * dt
            self._drag_angle += self._drag_ang_vel * dt
            self._drag_angle = max(-28.0, min(28.0, self._drag_angle))
            # 叠加极轻的半空自然悬荡微摆
            gentle_dangle = math.sin(elapsed * 3.8) * 1.8
            self._current_rot = self._drag_angle + gentle_dangle
            self._current_ox *= 0.85
            offset_y -= 0.03 + abs(math.sin(elapsed * 3.8)) * 0.008
        elif self.state == PetState.SLEEPING:
            sleep_nod = math.sin(now * 1.35) * 3.5 + 3.2
            self._current_rot += (sleep_nod - self._current_rot) * lerp_rate
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state in (PetState.HAPPY, PetState.WELCOME, PetState.EXITING):
            happy_sway = math.sin(elapsed * 8.8) * 4.8
            self._current_rot += (happy_sway - self._current_rot) * min(1.0, dt * 14.0)
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state in (PetState.SHY, PetState.SQUISH):
            shy_sway = math.sin(elapsed * 5.2) * 3.4
            self._current_rot += (shy_sway - self._current_rot) * lerp_rate
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state == PetState.TSUNDERE:
            # 傲娇仰头得意轻微晃头
            smug_tilt = 2.6 + math.sin(elapsed * 4.4) * 2.2
            self._current_rot += (smug_tilt - self._current_rot) * lerp_rate
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state == PetState.POUT:
            # 傲娇气鼓鼓的小幅快速抖头
            pout_shake = math.sin(elapsed * 16.0) * 3.2 * max(0.25, 1.0 - elapsed / self.POUT_DURATION)
            self._current_rot += (pout_shake - self._current_rot) * min(1.0, dt * 16.0)
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state == PetState.TYPING:
            if self.typing_mood_lock == TypingMood.AUTO and self._typing_angry and now >= self._typing_angry_hold_until:
                self._typing_angry = False
            tilt_mag = 3.2 if self._typing_angry else 2.2
            typing_tilt = (-tilt_mag if self._typing_hand == "left" else tilt_mag) + self._target_rot * 0.35
            self._current_rot += (typing_tilt - self._current_rot) * min(1.0, dt * 15.0)
            self._current_ox += (self._target_ox * 0.5 - self._current_ox) * lerp_rate
        elif self.state == PetState.GAMING:
            game_sway = math.sin(elapsed * 4.6) * 2.8
            self._current_rot += (game_sway - self._current_rot) * lerp_rate
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state == PetState.DRINK:
            sip_nod = math.sin(elapsed * 3.4) * 2.4
            self._current_rot += (sip_nod - self._current_rot) * lerp_rate
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
        elif self.state == PetState.DANCE:
            # 拍立得鬼畜舞小剧场随节拍轻晃微弹
            dance_sway = math.sin(elapsed * 7.2) * 2.6
            self._current_rot += (dance_sway - self._current_rot) * min(1.0, dt * 14.0)
            self._current_ox += (0.0 - self._current_ox) * lerp_rate
            offset_y -= abs(math.sin(elapsed * 7.2)) * 0.014
        elif self.state == PetState.STROLLING:
            # Q 弹小步蹦跶：每次跳跃约 0.55 秒，腾空时水平前进
            hop_phase = (elapsed * 1.9) % 1.0
            hop_arc = math.sin(hop_phase * math.pi)
            offset_y -= hop_arc * 0.085
            stroll_dx_px = self._stroll_dir * (46.0 + 34.0 * hop_arc) * dt
            hop_tilt = self._stroll_dir * (5.5 * math.sin(hop_phase * math.tau))
            self._current_rot += (hop_tilt - self._current_rot) * min(1.0, dt * 14.0)
            self._current_ox *= 0.85
        elif self.state == PetState.EDGE_PEEK:
            # 贴边探头时小幅左右跟随鼠标倾斜，不上下离底
            self._current_rot += (self._target_rot * 0.55 - self._current_rot) * lerp_rate
            self._current_ox += (self._target_ox * 0.45 - self._current_ox) * lerp_rate
        else:
            self._current_rot += (self._target_rot - self._current_rot) * lerp_rate
            self._current_ox += (self._target_ox - self._current_ox) * lerp_rate

        # 叠加音乐真踩点摇摆与鼓点微弹（非贴边、非拖拽）
        final_rot = self._current_rot
        breath_freq = 1.4 if self.state == PetState.SLEEPING else 2.3
        breath_wave = math.sin(now * breath_freq)
        scale_x = 1.0 - breath_wave * 0.008
        scale_y = 1.0 + breath_wave * 0.013

        if self._music_energy > 0.02 and self.state != PetState.EDGE_PEEK:
            groove_wave = math.sin(now * 6.8)
            final_rot += groove_wave * (3.0 + 5.5 * self._music_energy)
            scale_y += self._music_energy * 0.032 * abs(groove_wave)
            scale_x -= self._music_energy * 0.018 * abs(groove_wave)
            offset_y -= self._music_energy * 0.016 * abs(groove_wave)

        if self._bounce_energy > 0.0 and self.state != PetState.EDGE_PEEK:
            pulse = math.sin(self._bounce_energy * math.pi)
            if self.state == PetState.TYPING:
                scale_y -= pulse * 0.025
                scale_x += pulse * 0.018
                offset_y += pulse * 0.012
            else:
                offset_y -= pulse * 0.035
                scale_y += pulse * 0.022
                scale_x -= pulse * 0.014

        # 8. 状态 -> 精灵图映射
        sprite_map = {
            PetState.WELCOME: "wave",
            PetState.EXITING: "wave",
            PetState.CAMERA: "camera",
            PetState.HAPPY: "happy",
            PetState.SHY: "shy",
            PetState.POUT: "pout",
            PetState.SQUISH: "squish",
            PetState.TSUNDERE: "tsundere",
            PetState.DRINK: "drink",
            PetState.DANCE: "idle",
            PetState.GAMING: "gaming",
            PetState.DRAGGING: "drag",
            PetState.PEEK_IDLE: "peek",
            PetState.EDGE_PEEK: "edge_peek",
            PetState.SLEEPING: "sleep",
            PetState.STROLLING: "idle",
        }
        if self.state == PetState.TYPING:
            if self._typing_angry:
                sprite_key = "typing_angry_left" if self._typing_hand == "left" else "typing_angry_right"
            else:
                sprite_key = "typing_left" if self._typing_hand == "left" else "typing_right"
        elif self.state == PetState.IDLE:
            sprite_key = "peek" if self._is_peeking_mouse else "idle"
        else:
            sprite_key = sprite_map[self.state]

        # 9. 相机快门白色星芒闪光
        camera_flash = 0.0
        if self.state == PetState.CAMERA:
            flash_dt = elapsed - self.CAMERA_FLASH_AT
            if 0.0 <= flash_dt <= 0.32:
                camera_flash = math.sin((flash_dt / 0.32) * math.pi)

        # 10. 手绘气泡淡入淡出透明度
        bubble_text = None
        bubble_opacity = 0.0
        if self.bubble_enabled and self._bubble_text is not None:
            b_age = now - self._bubble_shown_at
            if b_age < self._bubble_duration:
                bubble_text = self._bubble_text
                if b_age < 0.18:
                    bubble_opacity = b_age / 0.18
                elif b_age > self._bubble_duration - 0.45:
                    bubble_opacity = max(0.0, (self._bubble_duration - b_age) / 0.45)
                else:
                    bubble_opacity = 1.0
            else:
                self._bubble_text = None

        return RenderSnapshot(
            sprite_key=sprite_key,
            rotation_deg=final_rot,
            offset_x=self._current_ox,
            offset_y=offset_y,
            scale_x=scale_x,
            scale_y=scale_y,
            camera_flash=camera_flash,
            particles=list(self.particles),
            bubble_text=bubble_text,
            bubble_opacity=bubble_opacity,
            pomodoro_text=pomodoro_text,
            stroll_dx_px=stroll_dx_px,
            is_edge_peek=(self.state == PetState.EDGE_PEEK),
            is_dragging=(self.state == PetState.DRAGGING),
            is_dancing=(self.state == PetState.DANCE),
            ready_to_exit=self._ready_to_exit,
        )

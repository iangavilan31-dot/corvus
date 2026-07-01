"""
CORVUS Performance Governor — CPU/GPU/thermal protection with 4-mode throttling.

Modes:
  NORMAL    — full capability, no restrictions
  WARM      — reduce background work, lower poll rates
  HOT       — suspend non-essential background tasks, drop vision FPS
  EMERGENCY — minimum viable operation: voice + text only

Thresholds (all user-configurable via settings in future):
  WARM:      CPU > 70% OR GPU temp > 75°C
  HOT:       CPU > 82% OR GPU temp > 83°C OR RAM > 85%
  EMERGENCY: CPU > 93% OR GPU temp > 90°C OR RAM > 95%
"""
import asyncio
import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Optional


class PerfMode(IntEnum):
    NORMAL    = 0
    WARM      = 1
    HOT       = 2
    EMERGENCY = 3

    def __str__(self) -> str:
        return self.name


@dataclass
class PerfThresholds:
    # CPU %
    cpu_warm:      float = 70.0
    cpu_hot:       float = 82.0
    cpu_emergency: float = 93.0
    # GPU temp °C
    temp_warm:      float = 75.0
    temp_hot:       float = 83.0
    temp_emergency: float = 90.0
    # RAM %
    ram_hot:       float = 85.0
    ram_emergency: float = 95.0


class PerformanceGovernor:
    """
    Reads the latest SystemSnapshot from system_monitor and adjusts the
    CORVUS operational mode. Subsystems query current_mode before doing
    expensive work.
    """
    CHECK_INTERVAL = 5.0   # seconds between mode evaluations

    def __init__(self):
        self._mode:     PerfMode = PerfMode.NORMAL
        self._thresholds = PerfThresholds()
        self._running    = False
        self._on_mode_change: Optional[Callable] = None
        self._suspended_tasks: list[str] = []
        self._last_logged_mode: Optional[PerfMode] = None
        # Hysteresis: stay in a higher mode for at least this many checks
        # before downgrading, to avoid flip-flopping.
        self._checks_in_mode: int = 0
        self._HYSTERESIS_CHECKS = 3   # 3 × 5s = 15s before downgrade

    @property
    def mode(self) -> PerfMode:
        return self._mode

    @property
    def is_hot(self) -> bool:
        return self._mode >= PerfMode.HOT

    @property
    def is_emergency(self) -> bool:
        return self._mode == PerfMode.EMERGENCY

    @property
    def vision_fps_cap(self) -> float:
        """Maximum vision FPS allowed in current mode."""
        return {
            PerfMode.NORMAL:    7.0,
            PerfMode.WARM:      4.0,
            PerfMode.HOT:       2.0,
            PerfMode.EMERGENCY: 0.5,
        }[self._mode]

    @property
    def llm_allowed(self) -> bool:
        """Allow LLM inference in current mode."""
        return self._mode < PerfMode.EMERGENCY

    @property
    def background_agents_allowed(self) -> bool:
        return self._mode < PerfMode.HOT

    @property
    def clipboard_poll_interval(self) -> float:
        return {
            PerfMode.NORMAL:    1.5,
            PerfMode.WARM:      3.0,
            PerfMode.HOT:       8.0,
            PerfMode.EMERGENCY: 30.0,
        }[self._mode]

    @property
    def system_poll_interval(self) -> float:
        return {
            PerfMode.NORMAL:    15.0,
            PerfMode.WARM:      10.0,
            PerfMode.HOT:       6.0,
            PerfMode.EMERGENCY: 4.0,
        }[self._mode]

    def set_mode_change_callback(self, fn: Callable):
        self._on_mode_change = fn

    async def run(self):
        self._running = True
        from core.system_monitor import system_monitor
        while self._running:
            await asyncio.sleep(self.CHECK_INTERVAL)
            snap = system_monitor.snapshot
            target = self._compute_mode(snap)
            await self._apply_mode(target)

    def stop(self):
        self._running = False

    def _compute_mode(self, snap) -> PerfMode:
        cpu  = snap.cpu_percent
        temp = snap.gpu_temp_c
        ram  = snap.ram_percent

        if (cpu >= self._thresholds.cpu_emergency
                or temp >= self._thresholds.temp_emergency
                or ram  >= self._thresholds.ram_emergency):
            return PerfMode.EMERGENCY

        if (cpu >= self._thresholds.cpu_hot
                or temp >= self._thresholds.temp_hot
                or ram  >= self._thresholds.ram_hot):
            return PerfMode.HOT

        if (cpu >= self._thresholds.cpu_warm
                or temp >= self._thresholds.temp_warm):
            return PerfMode.WARM

        return PerfMode.NORMAL

    async def _apply_mode(self, target: PerfMode):
        if target > self._mode:
            # Always escalate immediately
            self._mode = target
            self._checks_in_mode = 0
            await self._on_changed()
        elif target < self._mode:
            # Hysteresis: require N consecutive checks at lower load
            self._checks_in_mode += 1
            if self._checks_in_mode >= self._HYSTERESIS_CHECKS:
                self._mode = target
                self._checks_in_mode = 0
                await self._on_changed()
        else:
            self._checks_in_mode = 0

    async def _on_changed(self):
        if self._mode == self._last_logged_mode:
            return
        self._last_logged_mode = self._mode
        emoji = {
            PerfMode.NORMAL:    "✅",
            PerfMode.WARM:      "⚠️",
            PerfMode.HOT:       "🔴",
            PerfMode.EMERGENCY: "🚨",
        }[self._mode]
        print(f"[PerfGovernor] {emoji} Mode → {self._mode}")

        if self._on_mode_change:
            await self._on_mode_change(str(self._mode))

    def status_dict(self) -> dict:
        return {
            "mode":      str(self._mode),
            "mode_int":  int(self._mode),
            "fps_cap":   self.vision_fps_cap,
            "llm_ok":    self.llm_allowed,
            "bg_agents": self.background_agents_allowed,
        }


perf_governor = PerformanceGovernor()

"""
CORVUS Watchdog — subsystem health monitor and adaptive throttling.

Runs as a background task checking:
  - Event loop responsiveness (latency > 2s → warn)
  - CPU utilisation  — throttles vision/ambient at high load
  - RAM utilisation  — warns if process exceeds 2 GB
  - Individual subsystem heartbeats (vision, voice, ambient)

Adaptive throttling:
  CPU < 40%   → vision every 60 s  (normal)
  CPU 40–65%  → vision every 120 s (reduced)
  CPU 65–80%  → vision every 240 s (minimal)
  CPU > 80%   → vision suspended   (emergency)

The watchdog does NOT restart crashed subsystems — it logs, notifies
the frontend, and applies throttling. The user or the startup function
handles restarts.
"""

import asyncio
import time
from datetime import datetime
from typing import Callable, Optional

WATCH_INTERVAL_SEC     = 30      # health check cadence
LOOP_LAG_WARN_SEC      = 2.0     # event loop latency threshold
RAM_WARN_MB            = 2048    # process RAM warning level
HEARTBEAT_STALE_SEC    = 120     # subsystem silent for this long → warn

_THROTTLE_TABLE = [
    (50, 0),     # CPU > 50% → suspend timed vision
    (30, 300),   # CPU > 30% → every 5 min at most
    (0,  180),   # idle → every 3 min (mostly irrelevant; vision_interval default is 0)
]


def _get_cpu() -> float:
    try:
        import psutil
        return psutil.cpu_percent(interval=None)
    except Exception:
        return 0.0


def _get_ram_mb() -> float:
    try:
        import psutil, os
        proc = psutil.Process(os.getpid())
        return proc.memory_info().rss / 1024 / 1024
    except Exception:
        return 0.0


def _vision_interval_for_cpu(cpu: float) -> int:
    for threshold, interval in _THROTTLE_TABLE:
        if cpu > threshold:
            return interval
    return 60


class Watchdog:

    def __init__(self):
        self._running: bool = False
        self._task: Optional[asyncio.Task] = None
        self._on_broadcast: Optional[Callable] = None
        self._heartbeats: dict[str, float] = {}   # subsystem → last ping time
        self._last_loop_check: float = time.time()
        self._current_vision_interval: int = 60
        self._apply_vision_interval: Optional[Callable] = None

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_broadcast(self, fn: Callable):
        self._on_broadcast = fn

    def set_vision_interval_fn(self, fn: Callable):
        """Pass a callable that accepts an int (seconds) to adjust vision rate."""
        self._apply_vision_interval = fn

    def ping(self, subsystem: str):
        """Call from each subsystem to report it's alive."""
        self._heartbeats[subsystem] = time.time()

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._loop())
        print("[Watchdog] Started")

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()

    def get_status(self) -> dict:
        now = time.time()
        stale = [s for s, t in self._heartbeats.items() if now - t > HEARTBEAT_STALE_SEC]
        return {
            "cpu": round(_get_cpu(), 1),
            "ram_mb": round(_get_ram_mb()),
            "vision_interval": self._current_vision_interval,
            "stale_subsystems": stale,
            "heartbeats": {k: round(now - v) for k, v in self._heartbeats.items()},
        }

    # ── Internal loop ─────────────────────────────────────────────────────────

    async def _loop(self):
        while self._running:
            try:
                await asyncio.sleep(WATCH_INTERVAL_SEC)
                await self._check_health()
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[Watchdog] Error: {e}")
                await asyncio.sleep(10)

    async def _check_health(self):
        now = time.time()

        # ── Event loop latency ────────────────────────────────────────────────
        loop_lag = now - self._last_loop_check - WATCH_INTERVAL_SEC
        self._last_loop_check = now
        if loop_lag > LOOP_LAG_WARN_SEC:
            print(f"[Watchdog] Event loop lag: {loop_lag:.1f}s (check for blocking calls)")
            await self._broadcast({
                "type": "watchdog_alert",
                "data": {"level": "warn", "msg": f"Event loop lag {loop_lag:.1f}s"},
            })

        # ── CPU throttling ────────────────────────────────────────────────────
        cpu = _get_cpu()
        new_interval = _vision_interval_for_cpu(cpu)
        if new_interval != self._current_vision_interval:
            self._current_vision_interval = new_interval
            print(f"[Watchdog] CPU {cpu:.0f}% → vision interval {new_interval}s")
            if self._apply_vision_interval:
                self._apply_vision_interval(new_interval)
            await self._broadcast({
                "type": "watchdog_throttle",
                "data": {"cpu": round(cpu), "vision_interval": new_interval},
            })

        # ── RAM check ─────────────────────────────────────────────────────────
        ram = _get_ram_mb()
        if ram > RAM_WARN_MB:
            print(f"[Watchdog] RAM {ram:.0f} MB — above {RAM_WARN_MB} MB threshold")
            await self._broadcast({
                "type": "watchdog_alert",
                "data": {"level": "warn", "msg": f"RAM usage {ram:.0f} MB"},
            })

        # ── Heartbeat staleness ───────────────────────────────────────────────
        stale = [s for s, t in self._heartbeats.items() if now - t > HEARTBEAT_STALE_SEC]
        for s in stale:
            print(f"[Watchdog] '{s}' silent for {now - self._heartbeats[s]:.0f}s")
        if stale:
            await self._broadcast({
                "type": "watchdog_alert",
                "data": {
                    "level": "warn",
                    "msg": f"Subsystems silent: {', '.join(stale)}",
                },
            })

        # ── Status broadcast (periodic) ───────────────────────────────────────
        await self._broadcast({
            "type": "watchdog_status",
            "data": {
                "cpu": round(cpu, 1),
                "ram_mb": round(ram),
                "vision_interval": self._current_vision_interval,
                "ts": datetime.now().isoformat(),
            },
        })

    async def _broadcast(self, msg: dict):
        if self._on_broadcast:
            try:
                await self._on_broadcast(msg)
            except Exception:
                pass


watchdog = Watchdog()

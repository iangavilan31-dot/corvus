"""
CORVUS Proactive Alert System — watches time + session context, fires alerts.

Tracks:
  - Session duration (work time)
  - Time of day (late night, early morning)
  - Inactivity (user gone?)
  - Activity streaks (deep work mode)
  - Custom thresholds (configurable)
"""
import asyncio
from datetime import datetime, timedelta
from typing import Callable, Optional
import uuid


class AlertLevel:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ProactiveAlerts:
    def __init__(self):
        self._on_alert: Optional[Callable] = None
        self._session_start = datetime.now()
        self._last_activity = datetime.now()
        self._last_break_suggestion = datetime.now() - timedelta(hours=1)
        self._break_interval_minutes = 90
        self._inactivity_threshold_minutes = 15
        self._running = False
        self._fired: set[str] = set()  # tracks one-time alerts

    def set_callback(self, on_alert: Callable):
        self._on_alert = on_alert

    def register_activity(self):
        """Call whenever user does something — resets inactivity clock."""
        self._last_activity = datetime.now()

    async def run(self):
        """Main alert monitoring loop — checks every 60 seconds."""
        self._running = True
        print("[CORVUS Alerts] Proactive alert system online")
        while self._running:
            await asyncio.sleep(60)
            try:
                await self._check_all()
            except Exception as e:
                print(f"[CORVUS Alerts] Check error: {e}")

    async def _check_all(self):
        now = datetime.now()
        session_minutes = (now - self._session_start).total_seconds() / 60
        inactivity_minutes = (now - self._last_activity).total_seconds() / 60
        since_break = (now - self._last_break_suggestion).total_seconds() / 60

        # ── Break reminder
        if since_break >= self._break_interval_minutes and inactivity_minutes < 5:
            hours = int(session_minutes // 60)
            mins = int(session_minutes % 60)
            duration = f"{hours}h {mins}m" if hours else f"{mins} minutes"
            await self._fire(
                f"You've been working for {duration}, sir. A short break would be advisable.",
                AlertLevel.MEDIUM,
                "break_reminder",
                cooldown_minutes=self._break_interval_minutes,
            )
            self._last_break_suggestion = now

        # ── Late night alert (midnight – 4 AM)
        if 0 <= now.hour < 4:
            await self._fire(
                f"It's {now.strftime('%I:%M %p')}, sir. You may want to consider rest.",
                AlertLevel.LOW,
                f"late_night_{now.strftime('%Y%m%d')}",
                one_time=True,
            )

        # ── Inactivity — user may have stepped away
        if inactivity_minutes >= self._inactivity_threshold_minutes:
            key = f"inactivity_{int(inactivity_minutes // 15)}"
            if key not in self._fired:
                await self._fire(
                    f"No activity detected for {int(inactivity_minutes)} minutes. Standing by, sir.",
                    AlertLevel.LOW,
                    key,
                    one_time=True,
                )

        # ── Deep work milestone (2h continuous)
        if session_minutes >= 120:
            await self._fire(
                "Two hours of continuous work logged, sir. Exceptional focus.",
                AlertLevel.LOW,
                "deep_work_2h",
                one_time=True,
            )

        # ── Session milestone (4h)
        if session_minutes >= 240:
            await self._fire(
                "Four-hour session, sir. Hydration and a proper break are recommended.",
                AlertLevel.MEDIUM,
                "session_4h",
                one_time=True,
            )

    async def _fire(
        self,
        message: str,
        level: str,
        key: str,
        cooldown_minutes: float = 0,
        one_time: bool = False,
    ):
        if one_time and key in self._fired:
            return
        if key in self._fired and cooldown_minutes <= 0:
            return

        self._fired.add(key)

        alert = {
            "id": str(uuid.uuid4()),
            "message": message,
            "priority": level,
            "timestamp": datetime.now().isoformat(),
        }

        if self._on_alert:
            await self._on_alert(alert)

        print(f"[CORVUS Alerts] [{level.upper()}] {message}")

    def stop(self):
        self._running = False

    @property
    def session_duration(self) -> timedelta:
        return datetime.now() - self._session_start

    @property
    def session_minutes(self) -> float:
        return self.session_duration.total_seconds() / 60


alerts = ProactiveAlerts()

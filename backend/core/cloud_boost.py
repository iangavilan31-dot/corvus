"""
CORVUS Cloud Boost — permission-gated cloud AI access with auto-expiry.

Flow:
  1. CORVUS detects task needs cloud → calls request_boost(reason)
  2. Frontend receives boost_request → shows approval dialog
  3. User approves (voice "yes" or click) → approve() called
  4. CLOUD_MODE activates, 10-min countdown starts
  5. At 9 min → warning sent
  6. At 10 min → auto-revoke, CLOUD_MODE off, CORVUS announces it
"""
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Callable

BOOST_DURATION_SECONDS = 600   # 10 minutes
WARNING_SECONDS = 60           # warn 1 minute before expiry


class CloudBoostManager:
    def __init__(self):
        self._active = False
        self._pending = False
        self._expires_at: Optional[datetime] = None
        self._timer_task: Optional[asyncio.Task] = None
        self._pending_task_cb: Optional[Callable] = None   # runs after approval

        # Callbacks set by websocket handler
        self._on_request: Optional[Callable] = None
        self._on_activate: Optional[Callable] = None
        self._on_warning: Optional[Callable] = None
        self._on_expire: Optional[Callable] = None

    def set_callbacks(
        self,
        on_request: Callable,
        on_activate: Callable,
        on_warning: Callable,
        on_expire: Callable,
    ):
        self._on_request = on_request
        self._on_activate = on_activate
        self._on_warning = on_warning
        self._on_expire = on_expire

    # ── State ─────────────────────────────────────────────────────────────────

    @property
    def active(self) -> bool:
        return self._active

    @property
    def pending(self) -> bool:
        return self._pending

    @property
    def seconds_remaining(self) -> int:
        if not self._active or not self._expires_at:
            return 0
        delta = (self._expires_at - datetime.now()).total_seconds()
        return max(0, int(delta))

    @property
    def minutes_remaining(self) -> float:
        return self.seconds_remaining / 60

    # ── Request ───────────────────────────────────────────────────────────────

    async def request_boost(self, reason: str, on_approved: Optional[Callable] = None) -> bool:
        """
        Ask the user for cloud boost permission.
        Returns True immediately if already active.
        Returns False if pending (request already sent).
        Stores on_approved callback to run when user approves.
        """
        if self._active:
            return True

        if self._pending:
            return False

        self._pending = True
        self._pending_task_cb = on_approved

        print(f"[CORVUS Boost] Requesting cloud boost: {reason}")
        if self._on_request:
            await self._on_request(reason)
        return False

    # ── Approval / Denial ─────────────────────────────────────────────────────

    async def approve(self):
        """Called when user says yes. Activates boost and starts timer."""
        self._pending = False
        self._active = True
        self._expires_at = datetime.now() + timedelta(seconds=BOOST_DURATION_SECONDS)

        from .config import settings
        settings.__dict__['_cloud_mode_override'] = True

        print(f"[CORVUS Boost] Cloud boost ACTIVE — expires {self._expires_at.strftime('%H:%M:%S')}")

        if self._on_activate:
            await self._on_activate(self.seconds_remaining)

        if self._pending_task_cb:
            cb = self._pending_task_cb
            self._pending_task_cb = None
            asyncio.create_task(cb())

        if self._timer_task:
            self._timer_task.cancel()
        self._timer_task = asyncio.create_task(self._countdown())

    async def deny(self):
        """Called when user says no."""
        self._pending = False
        self._pending_task_cb = None
        print("[CORVUS Boost] Cloud boost denied")

    def force_revoke(self):
        """Manually turn off boost."""
        asyncio.create_task(self._expire())

    # ── Timer ─────────────────────────────────────────────────────────────────

    async def _countdown(self):
        warning_sent = False
        try:
            while self._active and self.seconds_remaining > 0:
                remaining = self.seconds_remaining

                if not warning_sent and remaining <= WARNING_SECONDS:
                    warning_sent = True
                    print(f"[CORVUS Boost] Warning — {WARNING_SECONDS}s remaining")
                    if self._on_warning:
                        await self._on_warning(remaining)

                await asyncio.sleep(5)

            if self._active:
                await self._expire()
        except asyncio.CancelledError:
            pass

    async def _expire(self):
        self._active = False
        self._pending = False
        self._expires_at = None
        self._pending_task_cb = None

        from .config import settings
        settings.__dict__.pop('_cloud_mode_override', None)

        print("[CORVUS Boost] Cloud boost EXPIRED — local mode restored")
        if self._on_expire:
            await self._on_expire()

    # ── Router integration ────────────────────────────────────────────────────

    def is_cloud_available(self) -> bool:
        """Used by router to check if cloud is currently permitted."""
        from .config import settings
        return self._active and settings.has_openai

    # ── Complexity detection ──────────────────────────────────────────────────

    def should_request_boost(self, task_type: str, content: str) -> tuple[bool, str]:
        """
        Decide whether to ask for cloud boost based on task type + content.
        Returns (should_request, reason).
        """
        content_lower = content.lower()

        # Code editing — always benefits from Claude
        if task_type in ("code", "build"):
            if task_type == "build":
                return True, "Building a new project from scratch — Claude will produce significantly better code"
            # Complex code edits
            complex_signals = [
                "entire", "whole", "all", "redesign", "refactor",
                "from scratch", "multiple", "everything", "full",
                "authentication", "database", "api", "backend",
            ]
            if any(s in content_lower for s in complex_signals):
                return True, "Complex code modification — Claude will handle this more precisely"
            return False, ""

        # Multi-image pointer (needs cloud for webcam + screen simultaneously)
        if task_type == "pointer_multi":
            return True, "Precise element identification requires analyzing webcam and screen simultaneously"

        # Critique — benefits from Claude's design knowledge
        if task_type == "critique":
            return True, "In-depth UI/UX critique — Claude has stronger design knowledge"

        # Explicit user request for best quality
        quality_signals = ["best", "most accurate", "spare no expense", "use cloud", "use claude", "use gpt"]
        if any(s in content_lower for s in quality_signals):
            return True, "You requested maximum quality"

        return False, ""


boost = CloudBoostManager()

"""
CORVUS Authority System — permission gate for all executable actions.

Every action has a level. CORVUS acts fast on ordinary things and
slows down only when damage is possible. The user sets the threshold.
"""
import asyncio
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Callable, Optional


class AuthorityLevel(IntEnum):
    OBSERVE   = 0   # watch, analyze, summarize — no changes
    SUGGEST   = 1   # recommend only, nothing executed
    DRAFT     = 2   # prepare text/files/emails for review
    ACT       = 3   # click, type, open, organize — reversible
    COMMIT    = 4   # send, submit, create external artifacts
    SENSITIVE = 5   # passwords, payments, destructive ops, irreversible


LEVEL_LABELS = {
    AuthorityLevel.OBSERVE:   'OBSERVE',
    AuthorityLevel.SUGGEST:   'SUGGEST',
    AuthorityLevel.DRAFT:     'DRAFT',
    AuthorityLevel.ACT:       'ACT',
    AuthorityLevel.COMMIT:    'COMMIT',
    AuthorityLevel.SENSITIVE: 'SENSITIVE',
}

LEVEL_COLORS = {
    AuthorityLevel.OBSERVE:   '#00D4FF',   # cyan
    AuthorityLevel.SUGGEST:   '#00FF88',   # green
    AuthorityLevel.DRAFT:     '#00FF88',   # green
    AuthorityLevel.ACT:       '#FF6B00',   # orange
    AuthorityLevel.COMMIT:    '#FF6B00',   # orange
    AuthorityLevel.SENSITIVE: '#FF3355',   # red
}

# Affirmative and negative voice patterns
_AFFIRMATIVES = {
    'yes', 'yeah', 'yep', 'yup', 'sure', 'go ahead', 'proceed',
    'confirm', 'ok', 'okay', 'do it', 'approved', 'send it',
    'execute', 'run it', 'go', 'affirmative', 'correct', 'right',
    'absolutely', 'definitely', 'please do', 'go for it',
}
_NEGATIVES = {
    'no', 'nope', 'nah', 'cancel', 'deny', 'stop', "don't",
    'negative', 'abort', 'hold on', 'wait', 'never mind',
    "don't do it", 'cancel that', 'forget it', 'skip it',
}


@dataclass
class ActionRequest:
    action_type: str              # 'send_email', 'open_app', 'delete_file' etc.
    description: str              # human-readable: "Send email to Alex about the meeting"
    level: AuthorityLevel
    reversible: bool
    data: dict = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    timeout_seconds: float = 30.0

    @property
    def needs_confirmation(self) -> bool:
        return self.level >= AuthorityLevel.COMMIT

    @property
    def is_expired(self) -> bool:
        return time.time() - self.created_at > self.timeout_seconds

    def confirmation_prompt(self) -> str:
        prefix = "SENSITIVE OPERATION — " if self.level == AuthorityLevel.SENSITIVE else ""
        return f"Confirm: {prefix}{self.description}?"

    def to_dict(self) -> dict:
        return {
            'action_type': self.action_type,
            'description': self.description,
            'level': int(self.level),
            'level_label': LEVEL_LABELS[self.level],
            'reversible': self.reversible,
            'needs_confirmation': self.needs_confirmation,
        }


@dataclass
class ActionResult:
    success: bool
    action_type: str
    description: str
    output: str = ''
    error: str = ''
    data: dict = field(default_factory=dict)
    requires_confirmation: bool = False
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            'success': self.success,
            'action_type': self.action_type,
            'description': self.description,
            'output': self.output,
            'error': self.error,
            'data': self.data,
            'requires_confirmation': self.requires_confirmation,
        }


class AuthorityManager:
    """
    Central permission gate. Sits in front of all action execution.
    Auto-executes ACT and below. Requires confirmation for COMMIT+.
    """

    def __init__(self):
        # Default: auto-execute up to ACT (3). COMMIT+ requires confirmation.
        self._auto_threshold = AuthorityLevel.ACT
        self._pending: Optional[ActionRequest] = None
        self._pending_callback: Optional[Callable] = None

        self._on_confirmation_request: Optional[Callable] = None
        self._on_action_executed: Optional[Callable] = None
        self._on_confirmation_timeout: Optional[Callable] = None
        self._timeout_task: Optional[asyncio.Task] = None

    @property
    def pending(self) -> Optional[ActionRequest]:
        return self._pending

    @property
    def auto_threshold(self) -> AuthorityLevel:
        return self._auto_threshold

    def set_auto_threshold(self, level: AuthorityLevel):
        self._auto_threshold = level

    def set_callbacks(
        self,
        on_request: Callable,
        on_executed: Callable,
        on_timeout: Callable,
    ):
        self._on_confirmation_request = on_request
        self._on_action_executed = on_executed
        self._on_confirmation_timeout = on_timeout

    async def request(
        self,
        action: ActionRequest,
        executor: Callable,
    ) -> ActionResult:
        """
        Gate for all actions. Executes immediately if within threshold,
        or queues for confirmation if above threshold.
        """
        # Sensitive always requires explicit confirmation regardless of threshold
        if action.level == AuthorityLevel.SENSITIVE:
            return await self._queue_for_confirmation(action, executor)

        # Within auto-execute threshold — run immediately
        if action.level <= self._auto_threshold:
            return await self._execute(action, executor)

        # Above threshold — need confirmation
        return await self._queue_for_confirmation(action, executor)

    async def _execute(self, action: ActionRequest, executor: Callable) -> ActionResult:
        try:
            result = await executor(action)
            if self._on_action_executed:
                await self._on_action_executed(result)
            return result
        except Exception as e:
            return ActionResult(
                success=False,
                action_type=action.action_type,
                description=action.description,
                error=str(e),
            )

    async def _queue_for_confirmation(
        self, action: ActionRequest, executor: Callable
    ) -> ActionResult:
        # If already pending, reject new one
        if self._pending and not self._pending.is_expired:
            return ActionResult(
                success=False,
                action_type=action.action_type,
                description=action.description,
                error='Another action is already awaiting confirmation.',
                requires_confirmation=True,
            )

        self._pending = action
        self._pending_callback = executor

        if self._on_confirmation_request:
            await self._on_confirmation_request(action)

        # Start timeout
        if self._timeout_task:
            self._timeout_task.cancel()
        self._timeout_task = asyncio.create_task(self._wait_timeout(action.timeout_seconds))

        return ActionResult(
            success=False,
            action_type=action.action_type,
            description=action.description,
            output=action.confirmation_prompt(),
            requires_confirmation=True,
        )

    async def _wait_timeout(self, seconds: float):
        await asyncio.sleep(seconds)
        if self._pending:
            self._pending = None
            self._pending_callback = None
            if self._on_confirmation_timeout:
                await self._on_confirmation_timeout()

    async def confirm(self) -> Optional[ActionResult]:
        """User confirmed — execute the pending action."""
        if not self._pending or self._pending.is_expired:
            self._pending = None
            self._pending_callback = None
            return None

        action = self._pending
        executor = self._pending_callback
        self._pending = None
        self._pending_callback = None
        if self._timeout_task:
            self._timeout_task.cancel()

        if executor:
            return await self._execute(action, executor)
        return None

    def cancel(self):
        """User cancelled — discard pending action."""
        self._pending = None
        self._pending_callback = None
        if self._timeout_task:
            self._timeout_task.cancel()

    def intercept_voice(self, text: str) -> Optional[str]:
        """
        Check if a voice transcript is a confirmation/cancellation response.
        Returns 'confirm', 'cancel', or None.
        """
        if not self._pending:
            return None
        lower = text.lower().strip()
        if any(a in lower for a in _AFFIRMATIVES):
            return 'confirm'
        if any(n in lower for n in _NEGATIVES):
            return 'cancel'
        return None


authority = AuthorityManager()

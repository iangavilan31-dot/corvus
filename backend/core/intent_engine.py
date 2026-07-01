"""
CORVUS Intent Engine — orchestration brain.

Synthesizes signals from every subsystem to infer what cognitive state
the user is in, then determines: what to suppress, what to preload,
what tool chain to activate, and whether interruption is appropriate.

This is what makes CORVUS an extension of executive function rather
than a collection of features.
"""
import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional


class CognitiveState(str, Enum):
    FOCUSED     = "focused"      # deep work: coding, writing
    DEBUGGING   = "debugging"    # errors, terminal, git diff active
    RESEARCHING = "researching"  # browser heavy, docs, reading
    FATIGUED    = "fatigued"     # posture collapse, slow typing, late night
    MEETING     = "meeting"      # meeting assistant is recording
    IDLE        = "idle"         # no activity for > 5 min
    SWITCHING   = "switching"    # rapid context changes — distracted or exploring


class AlertSuppression(str, Enum):
    NONE     = "none"     # all alerts pass through
    SOFT     = "soft"     # only medium+ priority
    HARD     = "hard"     # critical only
    SILENT   = "silent"   # nothing (meeting / deep focus)


@dataclass
class Signal:
    """A single observed fact from any subsystem."""
    source: str        # 'posture', 'screen', 'activity', 'system', 'time'
    key: str
    value: float       # normalized 0-1 or raw numeric
    timestamp: float = field(default_factory=time.time)


@dataclass
class OrchestrationPlan:
    state: CognitiveState
    suppression: AlertSuppression
    preload_hints: list[str]           # what memory/files to surface
    tool_chain: list[str]              # which subsystems to activate
    response_style: str                # 'brief' | 'normal' | 'detailed'
    interrupt_allowed: bool
    why: str                           # explanation for current state inference
    confidence: float                  # 0-1


# ── Signal weights per state ───────────────────────────────────────────────────
# Each state is scored by how strongly current signals match it.

_STATE_RULES: dict[CognitiveState, list[tuple[str, float]]] = {
    CognitiveState.FOCUSED: [
        ('activity.typing_sustained', +0.4),
        ('activity.app_focus_duration', +0.3),
        ('posture.score_high', +0.2),
        ('screen.is_editor', +0.3),
        ('screen.is_terminal', +0.2),
        ('activity.tab_switch_rate_low', +0.2),
        ('time.not_late_night', +0.1),
    ],
    CognitiveState.DEBUGGING: [
        ('screen.is_terminal', +0.4),
        ('screen.has_error', +0.5),
        ('screen.is_editor', +0.2),
        ('screen.is_browser_docs', +0.2),
        ('activity.rapid_typing', +0.2),
        ('activity.command_retries', +0.4),
    ],
    CognitiveState.RESEARCHING: [
        ('screen.is_browser', +0.4),
        ('screen.browser_doc_site', +0.3),
        ('activity.tab_switch_rate_high', +0.3),
        ('activity.reading_pace', +0.2),
        ('activity.typing_low', +0.2),
    ],
    CognitiveState.FATIGUED: [
        ('posture.score_low', +0.5),
        ('posture.blink_low', +0.4),
        ('time.late_night', +0.4),
        ('activity.typing_slowing', +0.3),
        ('activity.inactivity_burst', +0.3),
        ('posture.fatigue_label', +0.4),
    ],
    CognitiveState.MEETING: [
        ('subsystem.meeting_active', +1.0),
    ],
    CognitiveState.IDLE: [
        ('activity.long_inactivity', +0.8),
        ('activity.typing_none', +0.4),
    ],
    CognitiveState.SWITCHING: [
        ('activity.tab_switch_rate_very_high', +0.5),
        ('activity.app_switch_rate_high', +0.4),
        ('activity.typing_erratic', +0.3),
    ],
}

_SUPPRESSION_MAP: dict[CognitiveState, AlertSuppression] = {
    CognitiveState.FOCUSED:     AlertSuppression.SOFT,
    CognitiveState.DEBUGGING:   AlertSuppression.SOFT,
    CognitiveState.RESEARCHING: AlertSuppression.NONE,
    CognitiveState.FATIGUED:    AlertSuppression.NONE,   # let health alerts through
    CognitiveState.MEETING:     AlertSuppression.SILENT,
    CognitiveState.IDLE:        AlertSuppression.NONE,
    CognitiveState.SWITCHING:   AlertSuppression.SOFT,
}

_RESPONSE_STYLE_MAP: dict[CognitiveState, str] = {
    CognitiveState.FOCUSED:     'brief',
    CognitiveState.DEBUGGING:   'brief',
    CognitiveState.RESEARCHING: 'normal',
    CognitiveState.FATIGUED:    'brief',
    CognitiveState.MEETING:     'brief',
    CognitiveState.IDLE:        'normal',
    CognitiveState.SWITCHING:   'brief',
}

_PRELOAD_MAP: dict[CognitiveState, list[str]] = {
    CognitiveState.FOCUSED:     ['recent_files', 'project_memory', 'terminal_history'],
    CognitiveState.DEBUGGING:   ['error_patterns', 'recent_commands', 'git_context'],
    CognitiveState.RESEARCHING: ['browser_context', 'recent_memory', 'related_notes'],
    CognitiveState.FATIGUED:    ['break_suggestions', 'session_summary'],
    CognitiveState.MEETING:     ['meeting_notes', 'attendee_context'],
    CognitiveState.IDLE:        ['session_summary', 'pending_tasks'],
    CognitiveState.SWITCHING:   ['recent_context'],
}


class IntentEngine:
    def __init__(self):
        self._signals: dict[str, Signal] = {}
        self._state = CognitiveState.IDLE
        self._plan = OrchestrationPlan(
            state=CognitiveState.IDLE,
            suppression=AlertSuppression.NONE,
            preload_hints=[],
            tool_chain=[],
            response_style='normal',
            interrupt_allowed=True,
            why='No signals yet — defaulting to idle.',
            confidence=0.5,
        )
        self._state_history: list[tuple[float, CognitiveState]] = []
        self._on_state_change: Optional[Callable] = None
        self._last_update = 0.0

    @property
    def state(self) -> CognitiveState:
        return self._state

    @property
    def plan(self) -> OrchestrationPlan:
        return self._plan

    def set_on_state_change(self, fn: Callable):
        self._on_state_change = fn

    # ── Signal ingestion ───────────────────────────────────────────────────────

    def observe(self, source: str, key: str, value: float):
        """Record a normalized signal from any subsystem."""
        full_key = f'{source}.{key}'
        self._signals[full_key] = Signal(source=source, key=full_key, value=value)

    def observe_posture(self, score: int, blink_rate: float, fatigue_label: str):
        self.observe('posture', 'score_high', 1.0 if score >= 75 else 0.0)
        self.observe('posture', 'score_low', 1.0 if score < 50 else 0.0)
        # Only fire blink_low if we have observed blinks — blink_rate=0 means no data yet (startup)
        self.observe('posture', 'blink_low', 1.0 if (blink_rate > 0 and blink_rate < 10) else 0.0)
        self.observe('posture', 'fatigue_label', 1.0 if fatigue_label == 'FATIGUED' else 0.5 if fatigue_label == 'TIRED' else 0.0)

    def observe_screen(self, screen_ctx: dict):
        active_app = screen_ctx.get('active_app', '').lower()
        url = screen_ctx.get('browser_url', '').lower()
        content = screen_ctx.get('content_summary', '').lower()
        notable = ' '.join(screen_ctx.get('notable_text', [])).lower()

        is_editor = any(e in active_app for e in ('code', 'vim', 'nvim', 'sublime', 'intellij', 'pycharm', 'cursor'))
        is_terminal = any(t in active_app for t in ('terminal', 'cmd', 'powershell', 'bash', 'wt ', 'iterm'))
        is_browser = any(b in active_app for b in ('chrome', 'firefox', 'edge', 'brave', 'safari'))

        doc_domains = ('docs.', 'mdn.', 'stackoverflow.', 'github.com', 'npmjs.', 'pypi.', 'readthedocs.')
        is_browser_docs = is_browser and any(d in url for d in doc_domains)

        has_error = any(e in notable or e in content for e in ('error', 'exception', 'traceback', 'failed', 'undefined', 'cannot'))

        self.observe('screen', 'is_editor', 1.0 if is_editor else 0.0)
        self.observe('screen', 'is_terminal', 1.0 if is_terminal else 0.0)
        self.observe('screen', 'is_browser', 1.0 if is_browser else 0.0)
        self.observe('screen', 'browser_doc_site', 1.0 if is_browser_docs else 0.0)
        self.observe('screen', 'is_browser_docs', 1.0 if is_browser_docs else 0.0)
        self.observe('screen', 'has_error', 1.0 if has_error else 0.0)

    def observe_activity(
        self,
        typing_wpm: float = 0,
        tab_switches_per_min: float = 0,
        inactivity_seconds: float = 0,
        backspace_rate: float = 0,
        command_retries: int = 0,
        app_focus_seconds: float = 0,
    ):
        self.observe('activity', 'typing_sustained', min(typing_wpm / 60.0, 1.0))
        self.observe('activity', 'typing_low', 1.0 if typing_wpm < 10 else 0.0)
        self.observe('activity', 'typing_none', 1.0 if typing_wpm < 2 else 0.0)
        self.observe('activity', 'typing_slowing', 1.0 if 2 < typing_wpm < 20 else 0.0)
        self.observe('activity', 'rapid_typing', 1.0 if typing_wpm > 80 else 0.0)
        self.observe('activity', 'typing_erratic', min(backspace_rate / 30.0, 1.0))
        self.observe('activity', 'tab_switch_rate_low', 1.0 if tab_switches_per_min < 2 else 0.0)
        self.observe('activity', 'tab_switch_rate_high', 1.0 if 5 < tab_switches_per_min < 15 else 0.0)
        self.observe('activity', 'tab_switch_rate_very_high', 1.0 if tab_switches_per_min > 15 else 0.0)
        self.observe('activity', 'app_focus_duration', min(app_focus_seconds / 600.0, 1.0))
        self.observe('activity', 'inactivity_burst', 1.0 if 60 < inactivity_seconds < 300 else 0.0)
        self.observe('activity', 'long_inactivity', 1.0 if inactivity_seconds > 300 else 0.0)
        self.observe('activity', 'command_retries', min(command_retries / 3.0, 1.0))
        self.observe('activity', 'reading_pace', 1.0 if 5 < typing_wpm < 20 else 0.0)

    def observe_time(self):
        hour = time.localtime().tm_hour
        self.observe('time', 'late_night', 1.0 if (0 <= hour < 4 or hour >= 23) else 0.0)
        self.observe('time', 'not_late_night', 0.0 if (0 <= hour < 4 or hour >= 23) else 1.0)

    def observe_subsystem(self, meeting_active: bool = False):
        self.observe('subsystem', 'meeting_active', 1.0 if meeting_active else 0.0)

    # ── Inference ──────────────────────────────────────────────────────────────

    def infer(self) -> OrchestrationPlan:
        """Score all states against current signals and pick the winner."""
        self.observe_time()

        scores: dict[CognitiveState, float] = {}
        for state, rules in _STATE_RULES.items():
            score = 0.0
            for signal_key, weight in rules:
                sig = self._signals.get(signal_key)
                if sig:
                    score += sig.value * weight
            scores[state] = score

        best_state = max(scores, key=lambda s: scores[s])
        best_score = scores[best_state]
        confidence = min(best_score / 1.5, 1.0) if best_score > 0 else 0.3

        # Debounce: don't flip state unless confidence is meaningful or idle
        if best_score < 0.2 and self._state != CognitiveState.IDLE:
            best_state = self._state  # hold current state under low signal

        prev_state = self._state
        self._state = best_state

        why = self._build_why(best_state, scores)

        plan = OrchestrationPlan(
            state=best_state,
            suppression=_SUPPRESSION_MAP[best_state],
            preload_hints=_PRELOAD_MAP[best_state],
            tool_chain=self._build_tool_chain(best_state),
            response_style=_RESPONSE_STYLE_MAP[best_state],
            interrupt_allowed=_SUPPRESSION_MAP[best_state] != AlertSuppression.SILENT,
            why=why,
            confidence=round(confidence, 2),
        )
        self._plan = plan

        if prev_state != best_state:
            self._state_history.append((time.time(), best_state))
            self._state_history = self._state_history[-200:]
            if self._on_state_change:
                asyncio.create_task(self._on_state_change(plan))

        self._last_update = time.time()
        return plan

    def should_interrupt(self, priority: str) -> bool:
        """Decide if an alert of a given priority should fire right now."""
        supp = self._plan.suppression
        if supp == AlertSuppression.NONE:
            return True
        if supp == AlertSuppression.SOFT:
            return priority in ('medium', 'high')
        if supp == AlertSuppression.HARD:
            return priority == 'high'
        return False  # SILENT

    def format_response_hint(self) -> str:
        """Inject into brain system prompt to shape response style."""
        style = self._plan.response_style
        state = self._plan.state.value
        if style == 'brief':
            return f"[CORVUS mode: {state} — keep responses under 2 sentences, no preamble]"
        if style == 'detailed':
            return f"[CORVUS mode: {state} — user is exploring, more depth is welcome]"
        return f"[CORVUS mode: {state}]"

    def _build_tool_chain(self, state: CognitiveState) -> list[str]:
        chains = {
            CognitiveState.FOCUSED:     ['memory', 'workspace'],
            CognitiveState.DEBUGGING:   ['terminal', 'memory', 'screen'],
            CognitiveState.RESEARCHING: ['screen', 'memory', 'browser'],
            CognitiveState.FATIGUED:    ['alerts', 'posture'],
            CognitiveState.MEETING:     ['meeting', 'memory'],
            CognitiveState.IDLE:        ['temporal_memory'],
            CognitiveState.SWITCHING:   ['memory'],
        }
        return chains.get(state, ['memory'])

    def _build_why(self, state: CognitiveState, scores: dict) -> str:
        active_signals = [
            k for k, s in self._signals.items()
            if s.value > 0.5 and s.timestamp > time.time() - 120
        ]
        score_str = f"{scores[state]:.2f}"
        signal_str = ', '.join(active_signals[:5]) or 'no strong signals'
        return f"State: {state.value} (score {score_str}) — driven by: {signal_str}"

    def get_state_summary(self) -> dict:
        p = self._plan
        return {
            'state': p.state.value,
            'suppression': p.suppression.value,
            'response_style': p.response_style,
            'interrupt_allowed': p.interrupt_allowed,
            'preload_hints': p.preload_hints,
            'tool_chain': p.tool_chain,
            'why': p.why,
            'confidence': p.confidence,
        }


intent_engine = IntentEngine()

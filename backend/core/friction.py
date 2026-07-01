"""
CORVUS Friction Detection — practical cognitive load measurement.

Aggregates behavioral micro-signals to detect when the user is struggling,
then tells the rest of CORVUS to adapt: shorter responses, simplified
suggestions, reduced interruptions, stabilization mode.

Not empathy theater. Operational signal processing.
"""
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class FrictionType(str, Enum):
    NONE         = "none"
    STUCK        = "stuck"          # repeated retries, same error
    OVERWHELMED  = "overwhelmed"    # too many context switches
    FATIGUED     = "fatigued"       # posture + blink rate collapse
    FRUSTRATED   = "frustrated"     # aggressive backspacing, short sessions
    DISTRACTED   = "distracted"     # rapid tab switching, low output


@dataclass
class FrictionState:
    level: float             # 0.0 (smooth) to 10.0 (high friction)
    friction_type: FrictionType
    description: str
    adaptations: list[str]   # what CORVUS should do differently
    timestamp: float = field(default_factory=time.time)

    @property
    def is_elevated(self) -> bool:
        return self.level >= 4.0

    @property
    def is_high(self) -> bool:
        return self.level >= 7.0


class FrictionDetector:
    WINDOW = 300  # 5-minute sliding window for most signals

    def __init__(self):
        self._backspace_events: deque = deque(maxlen=200)
        self._command_retries: deque = deque(maxlen=50)
        self._tab_switches: deque = deque(maxlen=100)
        self._app_switches: deque = deque(maxlen=50)
        self._keystroke_times: deque = deque(maxlen=200)
        self._posture_score_history: deque = deque(maxlen=20)
        self._blink_rate_history: deque = deque(maxlen=20)
        self._inactivity_bursts: deque = deque(maxlen=20)
        self._last_state = FrictionState(
            level=0.0,
            friction_type=FrictionType.NONE,
            description='No friction detected.',
            adaptations=[],
        )

    # ── Event recording ────────────────────────────────────────────────────────

    def record_backspace(self):
        self._backspace_events.append(time.time())

    def record_keystrokes(self, count: int):
        now = time.time()
        for _ in range(count):
            self._keystroke_times.append(now)

    def record_command_retry(self, command: str):
        self._command_retries.append((time.time(), command))

    def record_tab_switch(self):
        self._tab_switches.append(time.time())

    def record_app_switch(self):
        self._app_switches.append(time.time())

    def record_posture(self, score: int, blink_rate: float):
        self._posture_score_history.append((time.time(), score))
        self._blink_rate_history.append((time.time(), blink_rate))

    def record_inactivity(self, duration_seconds: float):
        if 30 < duration_seconds < 600:
            self._inactivity_bursts.append(time.time())

    # ── Scoring ────────────────────────────────────────────────────────────────

    def evaluate(self) -> FrictionState:
        now = time.time()
        cutoff = now - self.WINDOW

        score = 0.0
        signals = {}

        # Backspace rate
        recent_backspaces = sum(1 for t in self._backspace_events if t > cutoff)
        recent_keystrokes = sum(1 for t in self._keystroke_times if t > cutoff)
        if recent_keystrokes > 20:
            bs_ratio = recent_backspaces / max(recent_keystrokes, 1)
            if bs_ratio > 0.25:
                score += min(bs_ratio * 10, 3.0)
                signals['backspace_rate'] = round(bs_ratio, 2)

        # Command retries
        recent_retries = [(t, c) for t, c in self._command_retries if t > cutoff]
        if len(recent_retries) >= 2:
            # Check if same command repeated
            cmds = [c[:40] for _, c in recent_retries]
            if len(set(cmds)) < len(cmds):
                score += 2.5
                signals['command_retries'] = len(recent_retries)

        # Tab switching rate
        recent_tabs = sum(1 for t in self._tab_switches if t > cutoff)
        tabs_per_min = recent_tabs / (self.WINDOW / 60)
        if tabs_per_min > 10:
            score += min((tabs_per_min - 10) / 5, 2.5)
            signals['tab_switches_per_min'] = round(tabs_per_min, 1)

        # Posture degradation
        recent_postures = [(t, s) for t, s in self._posture_score_history if t > cutoff]
        if len(recent_postures) >= 3:
            avg_posture = sum(s for _, s in recent_postures) / len(recent_postures)
            if avg_posture < 50:
                score += (50 - avg_posture) / 15
                signals['avg_posture'] = round(avg_posture, 0)

        # Blink rate
        recent_blinks = [(t, b) for t, b in self._blink_rate_history if t > cutoff]
        if len(recent_blinks) >= 3:
            avg_blink = sum(b for _, b in recent_blinks) / len(recent_blinks)
            if avg_blink < 8:
                score += 2.0
                signals['blink_rate'] = round(avg_blink, 1)

        # Inactivity bursts (stuck or distracted)
        recent_inactivity = sum(1 for t in self._inactivity_bursts if t > cutoff)
        if recent_inactivity >= 2:
            score += recent_inactivity * 0.8
            signals['inactivity_bursts'] = recent_inactivity

        score = min(score, 10.0)

        friction_type, description, adaptations = self._classify(score, signals)
        state = FrictionState(
            level=round(score, 1),
            friction_type=friction_type,
            description=description,
            adaptations=adaptations,
        )
        self._last_state = state
        return state

    def _classify(
        self, score: float, signals: dict
    ) -> tuple[FrictionType, str, list[str]]:
        if score < 2.0:
            return FrictionType.NONE, 'Flow state.', []

        if 'command_retries' in signals and score >= 4:
            return (
                FrictionType.STUCK,
                f"Stuck on a problem — {signals['command_retries']} command retries detected.",
                ['proactively_offer_help', 'shorter_responses', 'suggest_docs'],
            )

        if 'tab_switches_per_min' in signals and signals['tab_switches_per_min'] > 15:
            return (
                FrictionType.OVERWHELMED,
                f"Context-switching overload — {signals['tab_switches_per_min']:.0f} tab switches/min.",
                ['reduce_interruptions', 'consolidate_context', 'brief_mode'],
            )

        if 'backspace_rate' in signals and signals['backspace_rate'] > 0.3:
            return (
                FrictionType.FRUSTRATED,
                f"High backspace rate ({signals['backspace_rate']:.0%}) — possible frustration.",
                ['shorter_responses', 'affirming_tone', 'offer_undo'],
            )

        if 'avg_posture' in signals or 'blink_rate' in signals:
            return (
                FrictionType.FATIGUED,
                'Physical fatigue signals detected — posture and eye strain.',
                ['suggest_break', 'reduce_interruptions', 'brief_mode'],
            )

        if 'inactivity_bursts' in signals:
            return (
                FrictionType.DISTRACTED,
                f"Attention fragmentation — {signals['inactivity_bursts']} inactivity bursts.",
                ['reduce_interruptions', 'anchor_to_task', 'brief_mode'],
            )

        return (
            FrictionType.NONE,
            f'Mild friction (score {score:.1f}).',
            ['monitor'],
        )

    @property
    def current(self) -> FrictionState:
        return self._last_state

    def get_brain_hint(self) -> str:
        """Inject into brain context to adjust response behavior."""
        s = self._last_state
        if not s.is_elevated:
            return ''
        adaptations = ', '.join(s.adaptations)
        return (
            f"[FRICTION DETECTED: {s.friction_type.value} level {s.level:.0f}/10 — "
            f"adapt: {adaptations}. Be concise and direct.]"
        )


friction = FrictionDetector()

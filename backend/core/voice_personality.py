"""
CORVUS Adaptive Voice Personality.

Adjusts speech verbosity, pacing, and tone based on:
- Time of day
- User cognitive state (focus / stressed / brainstorming)
- Recent interaction velocity
- Explicit shh/quiet command

This module does NOT change TTS voice actor — it adjusts text length,
preamble style, and whether speech fires at all.

Usage:
  from .voice_personality import voice_personality
  adjusted = voice_personality.filter(reply_text)
  # returns empty string if silenced, shortened text if in focus mode
"""

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class PersonalityState:
    silenced: bool = False          # "shh" / "quiet" mode — no TTS
    verbosity: float = 1.0          # 0.3=terse, 1.0=normal, 1.5=expansive
    mode: str = "normal"            # normal | focus | stress | brainstorm | sleep
    last_interaction: float = field(default_factory=time.time)
    interaction_rate: float = 0.0   # interactions per minute (EMA)
    last_rate_update: float = field(default_factory=time.time)


class VoicePersonality:
    """
    Central personality controller. Call filter() before every TTS call.
    """

    # Mode verbosity multipliers
    MODE_VERBOSITY = {
        "normal":      1.0,
        "focus":       0.5,   # concise during focus sessions
        "stress":      0.6,   # calmer, shorter
        "brainstorm":  1.3,   # more expansive, ideas welcome
        "sleep":       0.3,   # minimal — it's late
        "workflow":    0.4,   # fast execution, minimal commentary
    }

    # Hours considered "late night"
    LATE_NIGHT_HOURS = (23, 5)  # 11pm–5am

    _FILLER_RE = re.compile(
        r'\b(certainly|absolutely|of course|great|sure|indeed|definitely|'
        r'certainly|great question|excellent|that\'s a great|happy to help|'
        r'I\'d be happy to|let me|allow me to|I\'ll|I will)\b[,!.]?\s*',
        re.IGNORECASE,
    )

    def __init__(self):
        self.state = PersonalityState()

    # ── Mode setters ──────────────────────────────────────────────────────────

    def silence(self):
        """User said shh/quiet — suppress voice output until reactivated."""
        self.state.silenced = True
        self.state.mode = "silent"
        print("[VoicePersonality] Silenced")

    def unsilence(self):
        self.state.silenced = False
        if self.state.mode == "silent":
            self.state.mode = "normal"
        print("[VoicePersonality] Voice restored")

    def set_mode(self, mode: str):
        if mode in self.MODE_VERBOSITY:
            self.state.mode = mode
            self.state.verbosity = self.MODE_VERBOSITY[mode]

    # ── Auto-adapt ────────────────────────────────────────────────────────────

    def tick(self):
        """Call periodically (e.g. every 60s) to auto-adapt to time/rate."""
        now = time.time()
        dt_min = (now - self.state.last_rate_update) / 60
        if dt_min > 0:
            # Decay rate EMA
            self.state.interaction_rate *= 0.9
            self.state.last_rate_update = now

        # Time-based adaptation
        hour = datetime.now().hour
        if self._is_late_night(hour):
            if self.state.mode == "normal":
                self.state.mode = "sleep"
                self.state.verbosity = self.MODE_VERBOSITY["sleep"]
        else:
            if self.state.mode == "sleep":
                self.state.mode = "normal"
                self.state.verbosity = self.MODE_VERBOSITY["normal"]

    def record_interaction(self):
        """Call on every user voice command to track rate."""
        now = time.time()
        dt_min = max(0.017, (now - self.state.last_interaction) / 60)
        # EMA update
        self.state.interaction_rate = (
            0.3 * (1.0 / dt_min) + 0.7 * self.state.interaction_rate
        )
        self.state.last_interaction = now

        # High interaction rate → workflow mode verbosity
        if self.state.interaction_rate > 6 and self.state.mode == "normal":
            self.state.mode = "workflow"
            self.state.verbosity = self.MODE_VERBOSITY["workflow"]
        elif self.state.interaction_rate < 2 and self.state.mode == "workflow":
            self.state.mode = "normal"
            self.state.verbosity = self.MODE_VERBOSITY["normal"]

    # ── Text filtering ────────────────────────────────────────────────────────

    def filter(self, text: str) -> str:
        """
        Apply personality rules to reply text before TTS.
        Returns empty string if silenced (caller should skip TTS).
        """
        if not text:
            return text

        if self.state.silenced:
            return ""

        # Strip filler phrases in any non-normal mode
        if self.state.verbosity < 1.0:
            text = self._FILLER_RE.sub("", text).strip()

        # Truncate if verbosity is very low
        if self.state.verbosity <= 0.4:
            text = self._truncate(text, max_sentences=1)
        elif self.state.verbosity <= 0.6:
            text = self._truncate(text, max_sentences=2)

        return text.strip()

    def get_system_hint(self) -> str:
        """Inject into SYSTEM_PROMPT so LLM matches tone."""
        hints = []
        if self.state.mode == "focus":
            hints.append("Voice mode: FOCUS — user is working. Keep all replies under 1 sentence. No preamble.")
        elif self.state.mode == "stress":
            hints.append("Voice mode: STRESS — keep tone calm, replies brief and reassuring.")
        elif self.state.mode == "brainstorm":
            hints.append("Voice mode: BRAINSTORM — be expansive, suggest ideas freely.")
        elif self.state.mode == "sleep":
            hints.append("Voice mode: SLEEP — it's late. Be very brief. No unnecessary elaboration.")
        elif self.state.mode == "workflow":
            hints.append("Voice mode: WORKFLOW — fast task execution. Single-sentence confirmations only.")
        if self.state.silenced:
            hints.append("IMPORTANT: User silenced voice. Your response will only appear as text — skip preambles entirely.")
        return "\n".join(hints)

    # ── Internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _is_late_night(hour: int) -> bool:
        return hour >= 23 or hour < 5

    @staticmethod
    def _truncate(text: str, max_sentences: int) -> str:
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        return " ".join(sentences[:max_sentences])


voice_personality = VoicePersonality()

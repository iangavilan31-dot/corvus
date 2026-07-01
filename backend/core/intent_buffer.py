"""
CORVUS Intent Buffer — short-term situational awareness context.

Tracks the last N seconds of:
  - Voice commands / user utterances
  - Gestures detected
  - Active task / current focus
  - Clipboard content (if pushed from frontend)
  - Recent terminal commands and their results
  - Browser tab titles (if pushed from frontend)
  - Active conversation topics (extracted from NLU)
  - Vision analysis summaries

Purpose: Allows partial / pronoun-heavy commands to resolve correctly.
  "Continue this."  → buffer knows user was editing main.py
  "What was that?"  → buffer knows last gesture was 'point'
  "Run it."         → buffer knows last terminal cmd was 'pytest'
  "Show me more."   → buffer knows last browser action

Wire-in pattern: build_context() returns a compact string for SYSTEM_PROMPT injection.
All methods are synchronous and O(1) amortised — safe to call every frame.
"""

import json
import re
import sqlite3
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

_DB_PATH = Path.home() / "Documents" / "CORVUS" / "intent_buffer.db"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
_PERSIST_THROTTLE_SEC = 30   # write to SQLite at most every 30s


# ── Config ─────────────────────────────────────────────────────────────────────

MAX_VOICE_ENTRIES    = 12    # recent voice fragments
MAX_GESTURE_ENTRIES  = 8
MAX_TERMINAL_ENTRIES = 6
MAX_TAB_ENTRIES      = 8
MAX_VISION_ENTRIES   = 4
TOPIC_DECAY_SEC      = 300   # topics fade after 5 minutes
TASK_DECAY_SEC       = 600   # task hint fades after 10 minutes


# ── Data types ─────────────────────────────────────────────────────────────────

@dataclass
class TimestampedEntry:
    value: str
    ts: float = field(default_factory=time.time)

    @property
    def age_sec(self) -> float:
        return time.time() - self.ts


@dataclass
class TaskHint:
    description: str          # "editing main.py in corvus backend"
    entity: Optional[str]     # "main.py"
    action: Optional[str]     # "editing"
    ts: float = field(default_factory=time.time)

    @property
    def age_sec(self) -> float:
        return time.time() - self.ts


# ── Intent Buffer ──────────────────────────────────────────────────────────────

class IntentBuffer:
    """
    Rolling short-term awareness context.
    All mutators are called by subsystems as side-effects; brain.py reads via build_context().
    """

    def __init__(self):
        self._voice: deque[TimestampedEntry]    = deque(maxlen=MAX_VOICE_ENTRIES)
        self._gestures: deque[TimestampedEntry] = deque(maxlen=MAX_GESTURE_ENTRIES)
        self._terminal_cmds: deque[TimestampedEntry] = deque(maxlen=MAX_TERMINAL_ENTRIES)
        self._terminal_out: deque[TimestampedEntry]  = deque(maxlen=MAX_TERMINAL_ENTRIES)
        self._tabs: deque[TimestampedEntry]     = deque(maxlen=MAX_TAB_ENTRIES)
        self._vision: deque[TimestampedEntry]   = deque(maxlen=MAX_VISION_ENTRIES)
        self._topics: list[TimestampedEntry]    = []
        self._clipboard: Optional[TimestampedEntry] = None
        self._task: Optional[TaskHint]          = None
        self._last_code_file: Optional[str]     = None
        self._last_assistant_reply: Optional[str] = None
        self._db: Optional[sqlite3.Connection]  = None
        self._last_persist: float               = 0.0
        self._init_db()

    # ── SQLite persistence ─────────────────────────────────────────────────────

    def _init_db(self):
        try:
            self._db = sqlite3.connect(str(_DB_PATH), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS state (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at REAL
                )
            """)
            self._db.commit()
            self._load()
        except Exception as e:
            print(f"[IntentBuffer] DB error: {e}")

    def _load(self):
        if not self._db:
            return
        now = time.time()
        try:
            rows = self._db.execute("SELECT key, value FROM state").fetchall()
            data = {k: json.loads(v) for k, v in rows}

            for entry in data.get("voice", []):
                age = now - entry["ts"]
                if age < TOPIC_DECAY_SEC:
                    self._voice.append(TimestampedEntry(entry["value"], entry["ts"]))

            for entry in data.get("terminal_cmds", []):
                age = now - entry["ts"]
                if age < TASK_DECAY_SEC:
                    self._terminal_cmds.append(TimestampedEntry(entry["value"], entry["ts"]))

            for entry in data.get("topics", []):
                age = now - entry["ts"]
                if age < TOPIC_DECAY_SEC:
                    self._topics.append(TimestampedEntry(entry["value"], entry["ts"]))

            task_data = data.get("task")
            if task_data:
                age = now - task_data.get("ts", 0)
                if age < TASK_DECAY_SEC:
                    self._task = TaskHint(
                        description=task_data.get("description", ""),
                        entity=task_data.get("entity"),
                        action=task_data.get("action"),
                        ts=task_data["ts"],
                    )

            self._last_code_file = data.get("last_code_file")
        except Exception as e:
            print(f"[IntentBuffer] Load error: {e}")

    def _maybe_persist(self):
        now = time.time()
        if now - self._last_persist < _PERSIST_THROTTLE_SEC or not self._db:
            return
        self._last_persist = now
        try:
            def _ser(entries):
                return [{"value": e.value, "ts": e.ts} for e in entries]

            rows = [
                ("voice",          json.dumps(_ser(self._voice))),
                ("terminal_cmds",  json.dumps(_ser(self._terminal_cmds))),
                ("topics",         json.dumps(_ser(self._topics))),
                ("task",           json.dumps({
                    "description": self._task.description,
                    "entity": self._task.entity,
                    "action": self._task.action,
                    "ts": self._task.ts,
                } if self._task else None)),
                ("last_code_file", json.dumps(self._last_code_file)),
            ]
            for key, val in rows:
                self._db.execute(
                    "INSERT OR REPLACE INTO state VALUES (?, ?, ?)",
                    (key, val, now)
                )
            self._db.commit()
        except Exception as e:
            print(f"[IntentBuffer] Persist error: {e}")

    # ── Mutators ───────────────────────────────────────────────────────────────

    def push_voice(self, text: str):
        if text and text.strip():
            self._voice.append(TimestampedEntry(text.strip()))
            self._extract_task_from_voice(text)
            self._extract_topics(text)
            self._maybe_persist()

    def push_gesture(self, gesture: str):
        if gesture:
            self._gestures.append(TimestampedEntry(gesture))

    def push_terminal(self, cmd: str, output: str = ""):
        if cmd and cmd.strip():
            self._terminal_cmds.append(TimestampedEntry(cmd.strip()))
        if output and output.strip():
            self._terminal_out.append(TimestampedEntry(output.strip()[:200]))
        self._maybe_persist()

    def push_tab(self, title: str):
        if title and title.strip():
            self._tabs.append(TimestampedEntry(title.strip()))

    def push_clipboard(self, content: str):
        if content:
            self._clipboard = TimestampedEntry(content[:300])

    def push_vision(self, summary: str):
        if summary:
            self._vision.append(TimestampedEntry(summary[:120]))

    def push_code_file(self, path: str):
        if path:
            self._last_code_file = path

    def push_assistant_reply(self, reply: str):
        if reply:
            self._last_assistant_reply = reply[:200]

    def set_task(self, description: str, entity: Optional[str] = None, action: Optional[str] = None):
        self._task = TaskHint(description=description, entity=entity, action=action)
        self._maybe_persist()

    # ── Topic extraction ───────────────────────────────────────────────────────

    _FILE_RE  = re.compile(r'\b([\w/\\.-]+\.\w{1,6})\b')
    _TASK_VERBS = ('edit', 'editing', 'fix', 'fixing', 'write', 'writing', 'build',
                   'building', 'run', 'running', 'test', 'testing', 'deploy',
                   'review', 'debug', 'debugging', 'refactor', 'add', 'adding',
                   'update', 'updating', 'remove', 'removing', 'create')

    def _extract_task_from_voice(self, text: str):
        tl = text.lower()
        # File mention → set as active entity
        files = self._FILE_RE.findall(text)
        file_entity = files[0] if files else None

        # Verb detection
        action = None
        for verb in self._TASK_VERBS:
            if verb in tl:
                action = verb
                break

        if file_entity or action:
            desc = text[:80]
            self._task = TaskHint(description=desc, entity=file_entity or self._last_code_file, action=action)

    def _extract_topics(self, text: str):
        # Simple noun-phrase heuristic: capitalised words or quoted terms
        candidates = re.findall(r'"([^"]+)"|\'([^\']+)\'|([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)', text)
        now = time.time()
        for groups in candidates:
            topic = next((g for g in groups if g), None)
            if topic and len(topic) > 2:
                # Update or append
                for t in self._topics:
                    if t.value.lower() == topic.lower():
                        t.ts = now
                        break
                else:
                    self._topics.append(TimestampedEntry(topic))
        # Purge stale topics
        self._topics = [t for t in self._topics if t.age_sec < TOPIC_DECAY_SEC]
        if len(self._topics) > 10:
            self._topics = sorted(self._topics, key=lambda t: t.ts, reverse=True)[:10]

    # ── Context building ───────────────────────────────────────────────────────

    def build_context(self) -> str:
        """
        Returns a compact context block for injection into SYSTEM_PROMPT.
        Only includes entries that are recent enough to be relevant.
        """
        lines = ["[INTENT BUFFER — short-term awareness]"]

        # Active task
        if self._task and self._task.age_sec < TASK_DECAY_SEC:
            task_parts = []
            if self._task.action:
                task_parts.append(self._task.action)
            if self._task.entity:
                task_parts.append(self._task.entity)
            task_str = ' '.join(task_parts) or self._task.description[:60]
            lines.append(f"Current task: {task_str}")

        # Last code file
        if self._last_code_file and not (self._task and self._task.entity == self._last_code_file):
            lines.append(f"Active file: {self._last_code_file}")

        # Recent voice (last 3, under 60s)
        recent_voice = [e.value for e in list(self._voice)[-3:] if e.age_sec < 60]
        if recent_voice:
            lines.append(f"Recent commands: {' | '.join(recent_voice)}")

        # Last gesture
        if self._gestures:
            last_g = self._gestures[-1]
            if last_g.age_sec < 30:
                lines.append(f"Last gesture: {last_g.value}")

        # Last terminal command
        if self._terminal_cmds:
            last_cmd = self._terminal_cmds[-1]
            if last_cmd.age_sec < 120:
                lines.append(f"Last terminal cmd: {last_cmd.value}")

        # Active browser tabs (last 2, under 120s)
        recent_tabs = [e.value for e in list(self._tabs)[-2:] if e.age_sec < 120]
        if recent_tabs:
            lines.append(f"Active tabs: {' | '.join(recent_tabs)}")

        # Clipboard (under 60s)
        if self._clipboard and self._clipboard.age_sec < 60:
            clip = self._clipboard.value
            lines.append(f"Clipboard: {clip[:80]}{'...' if len(clip) > 80 else ''}")

        # Active topics
        fresh_topics = [t.value for t in self._topics if t.age_sec < TOPIC_DECAY_SEC]
        if fresh_topics:
            lines.append(f"Topics in focus: {', '.join(fresh_topics[:5])}")

        # Last vision summary
        if self._vision:
            last_v = self._vision[-1]
            if last_v.age_sec < 60:
                lines.append(f"Visual context: {last_v.value}")

        if len(lines) == 1:
            return ""  # nothing useful
        return "\n".join(lines)

    def resolve_pronoun(self, text: str) -> Optional[str]:
        """
        Try to resolve 'this', 'it', 'that', 'here' in a command.
        Returns a hint string or None.
        """
        tl = text.lower()
        # "this" / "it" → active task entity or last code file
        if re.search(r'\b(this|it|that)\b', tl):
            if self._task and self._task.entity:
                return self._task.entity
            if self._last_code_file:
                return self._last_code_file
        # "that command" / "run it" → last terminal cmd
        if re.search(r'\b(that command|run it|run that|rerun)\b', tl):
            if self._terminal_cmds:
                return self._terminal_cmds[-1].value
        # "that gesture" → last gesture
        if re.search(r'\bthat gesture\b', tl):
            if self._gestures:
                return self._gestures[-1].value
        return None

    def get_last_voice(self) -> Optional[str]:
        return self._voice[-1].value if self._voice else None

    def get_active_task(self) -> Optional[str]:
        if self._task and self._task.age_sec < TASK_DECAY_SEC:
            return self._task.description
        return None

    def get_last_terminal_cmd(self) -> Optional[str]:
        return self._terminal_cmds[-1].value if self._terminal_cmds else None


intent_buffer = IntentBuffer()

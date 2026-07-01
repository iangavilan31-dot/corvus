"""
CORVUS Temporal Memory — SQLite-backed timeline + pattern detection.

Gives CORVUS the ability to say:
  "You usually commit around this time."
  "Last time this error appeared, you fixed package-lock corruption."
  "Your productivity typically drops after 11:30 PM."
  "You've spent 3 hours on this component across two sessions."

This is the layer that transforms accumulated data into behavioral intelligence.
"""
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DB_PATH = Path.home() / 'Documents' / 'CORVUS' / 'temporal.db'

EVENT_TYPES = {
    'git_commit',
    'terminal_command',
    'code_change',
    'voice_query',
    'session_start',
    'session_end',
    'error_seen',
    'error_fixed',
    'browser_navigate',
    'file_opened',
    'break_taken',
    'meeting_start',
    'meeting_end',
    'workspace_switch',
    'scan',
    'posture_alert',
    'fatigue_alert',
    'cognitive_state_change',
}


@dataclass
class TemporalEvent:
    id: int
    event_type: str
    content: str
    metadata: dict
    hour_of_day: int
    day_of_week: int   # 0=Mon, 6=Sun
    timestamp: float


@dataclass
class Pattern:
    description: str
    confidence: float    # 0-1
    evidence_count: int
    last_seen: float


class TemporalMemory:
    def __init__(self):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        self._init_schema()
        self._session_start = time.time()
        self._project_timers: dict[str, float] = {}  # project -> seconds

    def _init_schema(self):
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type  TEXT NOT NULL,
                content     TEXT NOT NULL DEFAULT '',
                metadata    TEXT NOT NULL DEFAULT '{}',
                hour_of_day INTEGER NOT NULL,
                day_of_week INTEGER NOT NULL,
                timestamp   REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_event_type ON events (event_type);
            CREATE INDEX IF NOT EXISTS idx_timestamp  ON events (timestamp);
            CREATE INDEX IF NOT EXISTS idx_hour       ON events (hour_of_day);

            CREATE TABLE IF NOT EXISTS project_time (
                project     TEXT NOT NULL,
                date        TEXT NOT NULL,
                seconds     REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (project, date)
            );
        """)
        self._db.commit()

    # ── Recording ──────────────────────────────────────────────────────────────

    def record(self, event_type: str, content: str = '', metadata: dict = None):
        """Record a timestamped event."""
        t = time.localtime()
        self._db.execute(
            "INSERT INTO events (event_type, content, metadata, hour_of_day, day_of_week, timestamp) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                event_type,
                content[:500],
                json.dumps(metadata or {}),
                t.tm_hour,
                t.tm_wday,
                time.time(),
            )
        )
        self._db.commit()

    def record_session_start(self, workspace: str = ''):
        self.record('session_start', workspace)
        self._session_start = time.time()

    def record_session_end(self):
        duration = int(time.time() - self._session_start)
        self.record('session_end', f'duration={duration}s')

    def record_error(self, error_text: str, context: str = ''):
        self.record('error_seen', error_text[:300], {'context': context})

    def record_error_fixed(self, error_text: str, fix: str = ''):
        self.record('error_fixed', error_text[:300], {'fix': fix[:300]})

    def record_code_change(self, intent: str, files: list[str]):
        self.record('code_change', intent[:200], {'files': files})

    def record_terminal(self, command: str, success: bool):
        self.record('terminal_command', command[:200], {'success': success})

    def record_cognitive_state(self, state: str, why: str):
        self.record('cognitive_state_change', state, {'why': why[:200]})

    def add_project_time(self, project: str, seconds: float):
        date = time.strftime('%Y-%m-%d')
        self._db.execute("""
            INSERT INTO project_time (project, date, seconds) VALUES (?, ?, ?)
            ON CONFLICT (project, date) DO UPDATE SET seconds = seconds + excluded.seconds
        """, (project, date, seconds))
        self._db.commit()

    # ── Pattern detection ──────────────────────────────────────────────────────

    def detect_patterns(self, context: str = '') -> list[Pattern]:
        """Run all pattern detectors and return relevant insights."""
        patterns = []
        now = time.localtime()
        current_hour = now.tm_hour
        current_dow = now.tm_wday

        p = self._detect_commit_routine(current_hour)
        if p: patterns.append(p)

        p = self._detect_productivity_window(current_hour)
        if p: patterns.append(p)

        p = self._detect_late_night(current_hour)
        if p: patterns.append(p)

        if context:
            p = self._detect_error_pattern(context)
            if p: patterns.append(p)

        p = self._detect_session_length()
        if p: patterns.append(p)

        return [p for p in patterns if p.confidence > 0.4]

    def _detect_commit_routine(self, current_hour: int) -> Optional[Pattern]:
        rows = self._db.execute(
            "SELECT hour_of_day FROM events WHERE event_type='git_commit' "
            "AND timestamp > ? ORDER BY timestamp DESC LIMIT 30",
            (time.time() - 30 * 86400,)
        ).fetchall()
        if len(rows) < 3:
            return None
        hours = [r[0] for r in rows]
        hour_counts = {}
        for h in hours:
            hour_counts[h] = hour_counts.get(h, 0) + 1
        peak_hour, peak_count = max(hour_counts.items(), key=lambda x: x[1])
        if peak_count < 3:
            return None
        confidence = min(peak_count / 10.0, 0.9)
        if abs(peak_hour - current_hour) <= 1:
            return Pattern(
                description=f"You usually commit code around {peak_hour:02d}:00. Now would be a good time.",
                confidence=confidence,
                evidence_count=peak_count,
                last_seen=time.time(),
            )
        return None

    def _detect_productivity_window(self, current_hour: int) -> Optional[Pattern]:
        rows = self._db.execute(
            "SELECT hour_of_day, COUNT(*) as c FROM events "
            "WHERE event_type IN ('code_change', 'terminal_command', 'voice_query') "
            "AND timestamp > ? GROUP BY hour_of_day ORDER BY c DESC LIMIT 3",
            (time.time() - 14 * 86400,)
        ).fetchall()
        if not rows or rows[0][1] < 5:
            return None
        peak_hour = rows[0][0]
        if abs(peak_hour - current_hour) <= 1:
            return Pattern(
                description=f"This is your peak productivity window (historically {peak_hour:02d}:00). Good time for complex tasks.",
                confidence=0.65,
                evidence_count=rows[0][1],
                last_seen=time.time(),
            )
        # Detect productivity drop
        if len(rows) >= 2:
            low_hours = [r[0] for r in rows[-2:]]
            if current_hour in low_hours:
                return Pattern(
                    description=f"Your productivity typically dips at this hour. Consider a break or lighter tasks.",
                    confidence=0.55,
                    evidence_count=rows[-1][1],
                    last_seen=time.time(),
                )
        return None

    def _detect_late_night(self, current_hour: int) -> Optional[Pattern]:
        if not (0 <= current_hour < 4 or current_hour >= 23):
            return None
        rows = self._db.execute(
            "SELECT COUNT(*) FROM events WHERE event_type='fatigue_alert' "
            "AND hour_of_day >= 23 AND timestamp > ?",
            (time.time() - 30 * 86400,)
        ).fetchone()
        count = rows[0] if rows else 0
        return Pattern(
            description=f"You've had {count} fatigue alerts after 11 PM this month. Quality degrades significantly at this hour, sir.",
            confidence=0.85,
            evidence_count=count,
            last_seen=time.time(),
        )

    def _detect_error_pattern(self, error_context: str) -> Optional[Pattern]:
        keywords = [w for w in error_context.lower().split() if len(w) > 5][:5]
        if not keywords:
            return None
        placeholders = ' OR '.join(["content LIKE ?" for _ in keywords])
        like_args = [f'%{kw}%' for kw in keywords]
        rows = self._db.execute(
            f"SELECT content, metadata FROM events WHERE event_type='error_fixed' "
            f"AND ({placeholders}) ORDER BY timestamp DESC LIMIT 3",
            like_args,
        ).fetchall()
        if not rows:
            return None
        content, meta_str = rows[0]
        try:
            meta = json.loads(meta_str)
            fix = meta.get('fix', '')
        except Exception:
            fix = ''
        return Pattern(
            description=f"Similar error seen before. Previous fix: {fix[:120]}" if fix else f"Similar error seen before: {content[:80]}",
            confidence=0.7,
            evidence_count=len(rows),
            last_seen=time.time(),
        )

    def _detect_session_length(self) -> Optional[Pattern]:
        session_minutes = (time.time() - self._session_start) / 60
        if session_minutes < 90:
            return None
        hours = int(session_minutes // 60)
        mins = int(session_minutes % 60)
        return Pattern(
            description=f"Session is {hours}h {mins}m long. Research suggests peak cognition window is 90-120 minutes.",
            confidence=0.8,
            evidence_count=1,
            last_seen=time.time(),
        )

    # ── Queries ────────────────────────────────────────────────────────────────

    def get_project_time(self, project: str, days: int = 7) -> float:
        """How many hours spent on a project in the last N days."""
        cutoff = time.strftime('%Y-%m-%d', time.localtime(time.time() - days * 86400))
        row = self._db.execute(
            "SELECT SUM(seconds) FROM project_time WHERE project=? AND date>=?",
            (project, cutoff)
        ).fetchone()
        return (row[0] or 0) / 3600.0

    def get_recent_commands(self, limit: int = 10) -> list[str]:
        rows = self._db.execute(
            "SELECT content FROM events WHERE event_type='terminal_command' "
            "ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [r[0] for r in rows]

    def get_error_history(self, limit: int = 10) -> list[dict]:
        rows = self._db.execute(
            "SELECT content, metadata, timestamp FROM events "
            "WHERE event_type IN ('error_seen', 'error_fixed') "
            "ORDER BY timestamp DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            {'content': r[0], 'metadata': json.loads(r[1]), 'timestamp': r[2]}
            for r in rows
        ]

    def get_state_history(self, hours: int = 8) -> list[dict]:
        cutoff = time.time() - hours * 3600
        rows = self._db.execute(
            "SELECT content, metadata, timestamp FROM events "
            "WHERE event_type='cognitive_state_change' AND timestamp > ? "
            "ORDER BY timestamp ASC", (cutoff,)
        ).fetchall()
        return [
            {'state': r[0], 'why': json.loads(r[1]).get('why', ''), 'timestamp': r[2]}
            for r in rows
        ]

    _ctx_cache: tuple[float, str] = (0.0, '')  # (expires_at, value)
    _CTX_TTL = 5.0  # seconds — temporal patterns don't change faster than this

    def build_temporal_context(self, current_context: str = '') -> str:
        """Build a string to inject into the brain's conversation context."""
        now = time.time()
        if now < self._ctx_cache[0]:
            return self._ctx_cache[1]
        patterns = self.detect_patterns(current_context)
        if not patterns:
            result = ''
        else:
            lines = ['TEMPORAL INTELLIGENCE:']
            for p in patterns[:3]:
                lines.append(f'  • {p.description}')
            result = '\n'.join(lines)
        self._ctx_cache = (now + self._CTX_TTL, result)
        return result


temporal_memory = TemporalMemory()

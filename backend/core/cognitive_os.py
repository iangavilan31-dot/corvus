"""
CORVUS Cognitive OS — Behavioral Intelligence Layer.

Ten subsystems sharing one local SQLite database:
  DecisionEngine      — outcome tracking, priority learning, regret detection
  RoutineAdapter      — circadian energy mapping, schedule adaptation
  ProcrastinationGuard — distraction detection from screen/focus patterns
  ShadowWorkspace     — interrupted-session context preservation
  IntentRecovery      — focus-stack reconstruction from activity trail
  GoalTracker         — long-term goals with progress milestones
  KnowledgeTracker    — concept mastery via spaced repetition scoring
  SessionRecovery     — full workspace state snapshot and restore
  WorkflowCompressor  — repeated action sequence detection + compression
  BehavioralModel     — pacing, rhythm, cognitive load indicators

All storage: local SQLite at ~/Documents/CORVUS/cognitive_os.db
No cloud. No static models. Everything learned from live CORVUS events.
"""

import json
import math
import re
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

DB_PATH = Path.home() / "Documents" / "CORVUS" / "cognitive_os.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# ── Social media / distraction domains ────────────────────────────────────────
_DISTRACTION_PATTERNS = [
    r"reddit\.com", r"twitter\.com", r"x\.com", r"tiktok\.com",
    r"instagram\.com", r"facebook\.com", r"youtube\.com/shorts",
    r"twitch\.tv", r"discord\.com", r"9gag\.com", r"buzzfeed",
]

_DISTRACTION_RE = [re.compile(p) for p in _DISTRACTION_PATTERNS]


def _now_ts() -> float:
    return time.time()


def _now_str() -> str:
    return datetime.now().isoformat()


def _hour_of_day() -> int:
    return datetime.now().hour


class _DB:
    """Shared connection pool (one writer per process is fine for SQLite WAL)."""

    def __init__(self, path: Path):
        self._path = str(path)
        self._conn: Optional[sqlite3.Connection] = None

    def _get(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self._path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        return self._conn

    def execute(self, sql: str, params=()):
        conn = self._get()
        conn.execute(sql, params)
        conn.commit()

    def executemany(self, sql: str, params_list):
        conn = self._get()
        conn.executemany(sql, params_list)
        conn.commit()

    def query(self, sql: str, params=()) -> list:
        return self._get().execute(sql, params).fetchall()

    def query_one(self, sql: str, params=()):
        return self._get().execute(sql, params).fetchone()


_db = _DB(DB_PATH)


def _init_schema():
    stmts = [
        # DecisionEngine
        """CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            context TEXT, action TEXT, outcome TEXT,
            score REAL DEFAULT 0.0, ts REAL
        )""",
        # RoutineAdapter
        """CREATE TABLE IF NOT EXISTS energy_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hour INTEGER, day_of_week INTEGER,
            energy REAL, focus_quality REAL, ts REAL
        )""",
        # ProcrastinationGuard
        """CREATE TABLE IF NOT EXISTS focus_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT, app_or_url TEXT,
            distraction INTEGER DEFAULT 0, ts REAL
        )""",
        # ShadowWorkspace
        """CREATE TABLE IF NOT EXISTS shadow_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT UNIQUE,
            context_json TEXT, interrupted INTEGER DEFAULT 0,
            created_ts REAL, last_ts REAL
        )""",
        # GoalTracker
        """CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, description TEXT, category TEXT,
            target_date TEXT, progress REAL DEFAULT 0.0,
            status TEXT DEFAULT 'active',
            milestones_json TEXT DEFAULT '[]',
            created_ts REAL, updated_ts REAL
        )""",
        # KnowledgeTracker
        """CREATE TABLE IF NOT EXISTS concepts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            concept TEXT UNIQUE,
            mastery REAL DEFAULT 0.1,
            review_count INTEGER DEFAULT 0,
            next_review_ts REAL,
            last_seen_ts REAL
        )""",
        # SessionRecovery
        """CREATE TABLE IF NOT EXISTS session_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_json TEXT, ts REAL
        )""",
        # WorkflowCompressor
        """CREATE TABLE IF NOT EXISTS action_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT, category TEXT, ts REAL
        )""",
        """CREATE TABLE IF NOT EXISTS compressed_sequences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sequence_json TEXT, name TEXT,
            frequency INTEGER DEFAULT 1,
            last_ts REAL
        )""",
        # BehavioralModel
        """CREATE TABLE IF NOT EXISTS behavior_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT, value REAL, ts REAL
        )""",
    ]
    for s in stmts:
        _db.execute(s)


_init_schema()


# ══════════════════════════════════════════════════════════════════════════════
# DECISION ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class DecisionEngine:
    """
    Tracks what CORVUS suggested → what the user did → what the outcome was.
    Builds a priority model: high-outcome suggestions bubble up.
    """

    def record(self, context: str, action: str, outcome: str, score: float):
        _db.execute(
            "INSERT INTO decisions (context, action, outcome, score, ts) VALUES (?,?,?,?,?)",
            (context[:200], action[:200], outcome[:100], score, _now_ts()),
        )

    def get_best_action(self, context: str, candidates: list[str]) -> Optional[str]:
        """Return the historically highest-scoring action for this context."""
        if not candidates:
            return None
        rows = _db.query(
            "SELECT action, AVG(score) as avg_score FROM decisions "
            "WHERE context LIKE ? GROUP BY action ORDER BY avg_score DESC LIMIT 1",
            (f"%{context[:40]}%",),
        )
        if rows:
            best = rows[0]["action"]
            if best in candidates:
                return best
        return candidates[0]

    def detect_regret(self, window_minutes: int = 30) -> list[str]:
        """
        Regret: action scored < 0.3 followed quickly by a different action.
        Returns list of regret-inducing action patterns.
        """
        cutoff = _now_ts() - window_minutes * 60
        rows = _db.query(
            "SELECT action, score FROM decisions WHERE ts > ? AND score < 0.3 ORDER BY ts",
            (cutoff,),
        )
        return [r["action"] for r in rows]

    def get_brain_hint(self) -> str:
        """Priority context for LLM injection."""
        regrets = self.detect_regret()
        if not regrets:
            return ""
        return f"[Decision: User recently regretted: {', '.join(regrets[:3])}. Avoid repeating these.]"


decision_engine = DecisionEngine()


# ══════════════════════════════════════════════════════════════════════════════
# ROUTINE ADAPTER
# ══════════════════════════════════════════════════════════════════════════════

class RoutineAdapter:
    """
    Learns when the user is most energetic/focused by hour-of-day.
    Adapts CORVUS proactivity and suggestion frequency to energy state.
    """

    def record_energy(self, energy: float, focus_quality: float):
        """energy and focus_quality are 0–1."""
        _db.execute(
            "INSERT INTO energy_log (hour, day_of_week, energy, focus_quality, ts) VALUES (?,?,?,?,?)",
            (_hour_of_day(), datetime.now().weekday(), energy, focus_quality, _now_ts()),
        )

    def get_current_energy_profile(self) -> dict:
        hour = _hour_of_day()
        rows = _db.query(
            "SELECT AVG(energy) as e, AVG(focus_quality) as f, COUNT(*) as n "
            "FROM energy_log WHERE hour=? AND ts > ?",
            (hour, _now_ts() - 30 * 86400),  # last 30 days
        )
        if rows and rows[0]["n"] > 0:
            return {
                "hour": hour,
                "avg_energy": round(rows[0]["e"] or 0.5, 2),
                "avg_focus": round(rows[0]["f"] or 0.5, 2),
                "sample_count": rows[0]["n"],
            }
        return {"hour": hour, "avg_energy": 0.5, "avg_focus": 0.5, "sample_count": 0}

    def get_peak_hours(self) -> list[int]:
        """Return top 3 high-energy hours from learned data."""
        rows = _db.query(
            "SELECT hour, AVG(energy) as avg_e FROM energy_log "
            "GROUP BY hour ORDER BY avg_e DESC LIMIT 3"
        )
        return [r["hour"] for r in rows]

    def get_brain_hint(self) -> str:
        profile = self.get_current_energy_profile()
        if profile["sample_count"] < 5:
            return ""
        energy = profile["avg_energy"]
        if energy < 0.35:
            return "[Routine: User is typically LOW ENERGY at this hour. Keep responses brief, avoid complex tasks.]"
        if energy > 0.70:
            return "[Routine: User is typically HIGH ENERGY at this hour. Good time for complex or creative work.]"
        return ""


routine_adapter = RoutineAdapter()


# ══════════════════════════════════════════════════════════════════════════════
# PROCRASTINATION GUARD
# ══════════════════════════════════════════════════════════════════════════════

class ProcrastinationGuard:
    """
    Detects distraction patterns from browser URLs and app switches.
    Uses a sliding window — not one-off checks.
    """

    def __init__(self):
        self._window: deque[dict] = deque(maxlen=40)  # last 40 events
        self._last_alert_ts: float = 0.0
        self._alert_cooldown: float = 300.0  # 5 minutes between alerts

    def record_focus_event(self, event_type: str, app_or_url: str):
        is_distraction = any(p.search(app_or_url.lower()) for p in _DISTRACTION_RE)
        ts = _now_ts()
        self._window.append({
            "type": event_type, "app": app_or_url,
            "distraction": is_distraction, "ts": ts,
        })
        _db.execute(
            "INSERT INTO focus_events (event_type, app_or_url, distraction, ts) VALUES (?,?,?,?)",
            (event_type, app_or_url[:200], int(is_distraction), ts),
        )

    def get_distraction_score(self, window_seconds: int = 300) -> float:
        """0–1. >0.5 = likely procrastinating."""
        cutoff = _now_ts() - window_seconds
        recent = [e for e in self._window if e["ts"] > cutoff]
        if len(recent) < 3:
            return 0.0
        distracted = sum(1 for e in recent if e["distraction"])
        # Also weight rapid app-switches (tab anxiety)
        if len(recent) > 1:
            intervals = [recent[i]["ts"] - recent[i-1]["ts"] for i in range(1, len(recent))]
            rapid = sum(1 for iv in intervals if iv < 8)  # switching < 8s
            switch_penalty = min(0.3, rapid * 0.04)
        else:
            switch_penalty = 0.0
        return min(1.0, distracted / len(recent) + switch_penalty)

    def should_alert(self) -> Optional[str]:
        """Return an alert string if procrastination threshold met, else None."""
        if _now_ts() - self._last_alert_ts < self._alert_cooldown:
            return None
        score = self.get_distraction_score()
        if score > 0.55:
            self._last_alert_ts = _now_ts()
            distractions = [e["app"] for e in self._window if e["distraction"]][-3:]
            return (
                f"Procrastination detected (score {score:.0%}). "
                f"Recent distractions: {', '.join(set(distractions))}."
            )
        return None

    def get_status(self) -> dict:
        score = self.get_distraction_score()
        return {
            "distraction_score": round(score, 2),
            "level": "high" if score > 0.6 else "medium" if score > 0.35 else "low",
            "recent_events": list(self._window)[-5:],
        }

    def get_brain_hint(self) -> str:
        score = self.get_distraction_score()
        if score > 0.55:
            return f"[Procrastination: High distraction score ({score:.0%}). User may need redirection or a break.]"
        return ""


procrastination_guard = ProcrastinationGuard()


# ══════════════════════════════════════════════════════════════════════════════
# SHADOW WORKSPACE
# ══════════════════════════════════════════════════════════════════════════════

class ShadowWorkspace:
    """
    Captures the context of in-progress work when the user context-switches.
    Resurfaces it when the user returns to a task.
    """

    def save_context(self, session_id: str, context: dict):
        _db.execute(
            """INSERT INTO shadow_sessions (session_id, context_json, created_ts, last_ts)
               VALUES (?,?,?,?)
               ON CONFLICT(session_id) DO UPDATE SET context_json=excluded.context_json, last_ts=excluded.last_ts""",
            (session_id, json.dumps(context), _now_ts(), _now_ts()),
        )

    def mark_interrupted(self, session_id: str):
        _db.execute(
            "UPDATE shadow_sessions SET interrupted=1, last_ts=? WHERE session_id=?",
            (_now_ts(), session_id),
        )

    def get_interrupted_sessions(self, max_age_hours: int = 24) -> list[dict]:
        cutoff = _now_ts() - max_age_hours * 3600
        rows = _db.query(
            "SELECT * FROM shadow_sessions WHERE interrupted=1 AND last_ts > ? ORDER BY last_ts DESC LIMIT 10",
            (cutoff,),
        )
        return [
            {
                "session_id": r["session_id"],
                "context": json.loads(r["context_json"]),
                "last_active": datetime.fromtimestamp(r["last_ts"]).strftime("%H:%M"),
            }
            for r in rows
        ]

    def resume_session(self, session_id: str) -> Optional[dict]:
        row = _db.query_one(
            "SELECT * FROM shadow_sessions WHERE session_id=?", (session_id,)
        )
        if row:
            _db.execute(
                "UPDATE shadow_sessions SET interrupted=0, last_ts=? WHERE session_id=?",
                (_now_ts(), session_id),
            )
            return json.loads(row["context_json"])
        return None

    def get_brain_hint(self) -> str:
        sessions = self.get_interrupted_sessions(max_age_hours=4)
        if not sessions:
            return ""
        top = sessions[0]
        ctx = top["context"]
        summary = ctx.get("summary", ctx.get("task", "unknown task"))
        return f"[Shadow: Unfinished work from {top['last_active']}: '{summary[:60]}'. Consider resurfacing.]"


shadow_workspace = ShadowWorkspace()


# ══════════════════════════════════════════════════════════════════════════════
# INTENT RECOVERY
# ══════════════════════════════════════════════════════════════════════════════

class IntentRecovery:
    """
    Maintains a focus stack: what was the user trying to do?
    Reconstructed from terminal commands, screen reads, and voice.
    """

    def __init__(self):
        self._focus_stack: deque[dict] = deque(maxlen=10)

    def push_intent(self, intent: str, source: str, confidence: float = 0.8):
        self._focus_stack.append({
            "intent": intent, "source": source,
            "confidence": confidence, "ts": _now_ts(),
        })

    def infer_from_terminal(self, command: str) -> Optional[str]:
        """Map common terminal commands to high-level intent."""
        cmd = command.strip().lower()
        if cmd.startswith(("git commit", "git push", "git merge")):
            return "deploying or committing code"
        if cmd.startswith(("pip install", "npm install", "conda install")):
            return "setting up dependencies"
        if cmd.startswith(("python ", "node ", "uvicorn", "npm run")):
            return "running application"
        if cmd.startswith(("pytest", "npm test", "jest")):
            return "running tests"
        if re.search(r"\b(vim|nano|code|nvim)\b", cmd):
            return "editing files"
        if "docker" in cmd:
            return "working with containers"
        return None

    def get_current_focus(self) -> Optional[str]:
        if not self._focus_stack:
            return None
        recent = [f for f in self._focus_stack if _now_ts() - f["ts"] < 900]  # 15 min
        if not recent:
            return None
        best = max(recent, key=lambda f: f["confidence"] * (1 / (1 + _now_ts() - f["ts"]) * 300))
        return best["intent"]

    def get_stack(self) -> list[dict]:
        return list(self._focus_stack)[-5:]

    def get_brain_hint(self) -> str:
        focus = self.get_current_focus()
        if not focus:
            return ""
        return f"[Intent: User appears to be focused on '{focus}'. Answers should stay relevant to this context.]"


intent_recovery = IntentRecovery()


# ══════════════════════════════════════════════════════════════════════════════
# GOAL TRACKER
# ══════════════════════════════════════════════════════════════════════════════

class GoalTracker:
    """Long-term goal CRUD with milestone tracking."""

    def add_goal(self, title: str, description: str = "", category: str = "general",
                 target_date: str = "", milestones: list[str] = None) -> int:
        milestones_json = json.dumps(
            [{"text": m, "done": False} for m in (milestones or [])]
        )
        _db.execute(
            """INSERT INTO goals (title, description, category, target_date, milestones_json, created_ts, updated_ts)
               VALUES (?,?,?,?,?,?,?)""",
            (title, description, category, target_date, milestones_json, _now_ts(), _now_ts()),
        )
        row = _db.query_one("SELECT last_insert_rowid() as id")
        return row["id"] if row else -1

    def list_goals(self, status: str = "active") -> list[dict]:
        rows = _db.query(
            "SELECT * FROM goals WHERE status=? ORDER BY updated_ts DESC", (status,)
        )
        return [self._row_to_dict(r) for r in rows]

    def update_progress(self, goal_id: int, progress: float):
        progress = max(0.0, min(1.0, progress))
        status = "complete" if progress >= 1.0 else "active"
        _db.execute(
            "UPDATE goals SET progress=?, status=?, updated_ts=? WHERE id=?",
            (progress, status, _now_ts(), goal_id),
        )

    def complete_milestone(self, goal_id: int, milestone_index: int):
        row = _db.query_one("SELECT milestones_json, progress FROM goals WHERE id=?", (goal_id,))
        if not row:
            return
        milestones = json.loads(row["milestones_json"])
        if 0 <= milestone_index < len(milestones):
            milestones[milestone_index]["done"] = True
        done = sum(1 for m in milestones if m.get("done"))
        progress = done / len(milestones) if milestones else row["progress"]
        _db.execute(
            "UPDATE goals SET milestones_json=?, progress=?, updated_ts=? WHERE id=?",
            (json.dumps(milestones), progress, _now_ts(), goal_id),
        )

    def _row_to_dict(self, r) -> dict:
        return {
            "id": r["id"],
            "title": r["title"],
            "description": r["description"],
            "category": r["category"],
            "target_date": r["target_date"],
            "progress": round(r["progress"], 2),
            "status": r["status"],
            "milestones": json.loads(r["milestones_json"] or "[]"),
            "created": datetime.fromtimestamp(r["created_ts"]).strftime("%Y-%m-%d"),
        }

    def get_brain_hint(self) -> str:
        goals = self.list_goals()
        if not goals:
            return ""
        near = [g for g in goals if g["target_date"] and
                g["target_date"] <= (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d")]
        if near:
            g = near[0]
            return f"[Goal due soon: '{g['title']}' — {g['progress']:.0%} complete, due {g['target_date']}.]"
        in_progress = [g for g in goals if 0.1 < g["progress"] < 0.9]
        if in_progress:
            g = in_progress[0]
            return f"[Active goal: '{g['title']}' — {g['progress']:.0%} complete.]"
        return ""


goal_tracker = GoalTracker()


# ══════════════════════════════════════════════════════════════════════════════
# KNOWLEDGE TRACKER
# ══════════════════════════════════════════════════════════════════════════════

class KnowledgeTracker:
    """
    Spaced repetition mastery scoring.
    Concepts seen frequently + confirmed correct → mastery rises.
    Mastery decays if not revisited (forgetting curve).
    """

    def observe_concept(self, concept: str, reinforcement: float = 0.1):
        concept = concept.lower().strip()[:80]
        now = _now_ts()
        existing = _db.query_one("SELECT * FROM concepts WHERE concept=?", (concept,))
        if existing:
            # SM-2 inspired: mastery grows with repetition, decays with time
            days_since = (now - existing["last_seen_ts"]) / 86400
            decay = math.exp(-days_since / 14)  # 14-day half-life
            new_mastery = min(1.0, existing["mastery"] * decay + reinforcement)
            next_review = now + max(1, existing["review_count"] ** 1.4) * 86400
            _db.execute(
                "UPDATE concepts SET mastery=?, review_count=review_count+1, "
                "next_review_ts=?, last_seen_ts=? WHERE concept=?",
                (new_mastery, next_review, now, concept),
            )
        else:
            _db.execute(
                "INSERT INTO concepts (concept, mastery, review_count, next_review_ts, last_seen_ts) VALUES (?,?,?,?,?)",
                (concept, reinforcement, 1, now + 86400, now),
            )

    def get_mastery(self, concept: str) -> float:
        row = _db.query_one("SELECT mastery FROM concepts WHERE concept=?", (concept.lower(),))
        return round(row["mastery"], 2) if row else 0.0

    def get_due_for_review(self, limit: int = 5) -> list[dict]:
        rows = _db.query(
            "SELECT concept, mastery, next_review_ts FROM concepts "
            "WHERE next_review_ts <= ? ORDER BY mastery ASC LIMIT ?",
            (_now_ts(), limit),
        )
        return [{"concept": r["concept"], "mastery": round(r["mastery"], 2)} for r in rows]

    def get_expertise_summary(self) -> dict:
        rows = _db.query(
            "SELECT concept, mastery FROM concepts ORDER BY mastery DESC LIMIT 20"
        )
        strong = [r["concept"] for r in rows if r["mastery"] > 0.7]
        learning = [r["concept"] for r in rows if 0.3 < r["mastery"] <= 0.7]
        return {"strong": strong[:5], "learning": learning[:5], "total_tracked": len(rows)}

    def get_brain_hint(self) -> str:
        due = self.get_due_for_review(3)
        if not due:
            return ""
        concepts = ", ".join(d["concept"] for d in due)
        return f"[Knowledge: Concepts due for review: {concepts}. Reinforce if mentioned.]"


knowledge_tracker = KnowledgeTracker()


# ══════════════════════════════════════════════════════════════════════════════
# SESSION RECOVERY
# ══════════════════════════════════════════════════════════════════════════════

class SessionRecovery:
    """
    Snapshots workspace state on shutdown/sleep.
    Restores context (open tasks, last conversation topic, active files) on wake.
    """

    def snapshot(self, state: dict):
        _db.execute(
            "INSERT INTO session_snapshots (snapshot_json, ts) VALUES (?,?)",
            (json.dumps(state), _now_ts()),
        )
        # Keep only last 10 snapshots
        _db.execute(
            "DELETE FROM session_snapshots WHERE id NOT IN "
            "(SELECT id FROM session_snapshots ORDER BY ts DESC LIMIT 10)"
        )

    def get_latest(self) -> Optional[dict]:
        row = _db.query_one("SELECT * FROM session_snapshots ORDER BY ts DESC LIMIT 1")
        if row:
            data = json.loads(row["snapshot_json"])
            data["snapshot_age_minutes"] = int((_now_ts() - row["ts"]) / 60)
            return data
        return None

    def build_snapshot(self, conversation_history: list, active_files: list[str],
                       current_task: str = "") -> dict:
        return {
            "timestamp": _now_str(),
            "current_task": current_task,
            "active_files": active_files[:10],
            "last_messages": [
                {"role": m.get("role"), "content": str(m.get("content", ""))[:200]}
                for m in conversation_history[-5:]
            ],
        }

    def get_resume_hint(self) -> str:
        snap = self.get_latest()
        if not snap:
            return ""
        age = snap.get("snapshot_age_minutes", 999)
        if age > 480:  # older than 8 hours, skip
            return ""
        task = snap.get("current_task", "")
        files = snap.get("active_files", [])
        parts = []
        if task:
            parts.append(f"last task: '{task[:60]}'")
        if files:
            parts.append(f"files: {', '.join(files[:3])}")
        if not parts:
            return ""
        return f"[Session recovery ({age}min ago): {'; '.join(parts)}]"


session_recovery = SessionRecovery()


# ══════════════════════════════════════════════════════════════════════════════
# WORKFLOW COMPRESSOR
# ══════════════════════════════════════════════════════════════════════════════

class WorkflowCompressor:
    """
    Detects repeated action sequences and suggests automating them.
    Uses N-gram frequency analysis over the action log.
    """

    def __init__(self):
        self._recent: deque[str] = deque(maxlen=100)

    def record_action(self, action: str, category: str = "general"):
        normalized = action.strip().lower()[:100]
        self._recent.append(normalized)
        _db.execute(
            "INSERT INTO action_log (action, category, ts) VALUES (?,?,?)",
            (normalized, category, _now_ts()),
        )

    def _get_ngrams(self, seq: list[str], n: int) -> list[tuple]:
        return [tuple(seq[i:i+n]) for i in range(len(seq) - n + 1)]

    def find_repeated_sequences(self, min_length: int = 3, min_freq: int = 2) -> list[dict]:
        recent = list(self._recent)
        if len(recent) < min_length * min_freq:
            return []
        found = []
        for n in range(min_length, min(8, len(recent) // 2)):
            ngrams = self._get_ngrams(recent, n)
            counts: dict[tuple, int] = defaultdict(int)
            for ng in ngrams:
                counts[ng] += 1
            for seq, freq in counts.items():
                if freq >= min_freq:
                    found.append({
                        "sequence": list(seq),
                        "frequency": freq,
                        "length": n,
                    })
        # Deduplicate — prefer longer sequences
        found.sort(key=lambda x: (x["frequency"], x["length"]), reverse=True)
        seen_actions: set = set()
        unique = []
        for f in found:
            key = tuple(f["sequence"])
            if key not in seen_actions:
                seen_actions.add(key)
                unique.append(f)
        return unique[:5]

    def get_compression_suggestions(self) -> list[str]:
        repeated = self.find_repeated_sequences()
        suggestions = []
        for r in repeated:
            seq_str = " → ".join(r["sequence"][:4])
            suggestions.append(
                f"'{seq_str}' (done {r['frequency']}×) — consider automating."
            )
        return suggestions

    def get_brain_hint(self) -> str:
        suggestions = self.get_compression_suggestions()
        if not suggestions:
            return ""
        return f"[Workflow: Repeated pattern detected: {suggestions[0]}]"


workflow_compressor = WorkflowCompressor()


# ══════════════════════════════════════════════════════════════════════════════
# BEHAVIORAL MODEL
# ══════════════════════════════════════════════════════════════════════════════

class BehavioralModel:
    """
    Models cognitive load, pacing, and stress from event frequency patterns.
    Inputs: keystroke rate, voice command rate, app-switch rate, error rate.
    """

    def __init__(self):
        self._events: deque[dict] = deque(maxlen=200)

    def record_event(self, event_type: str, value: float = 1.0):
        ts = _now_ts()
        self._events.append({"type": event_type, "value": value, "ts": ts})
        _db.execute(
            "INSERT INTO behavior_events (event_type, value, ts) VALUES (?,?,?)",
            (event_type, value, ts),
        )

    def _rate(self, event_type: str, window_seconds: int = 120) -> float:
        cutoff = _now_ts() - window_seconds
        events = [e for e in self._events if e["type"] == event_type and e["ts"] > cutoff]
        return len(events) / (window_seconds / 60)  # per minute

    def get_cognitive_load(self) -> float:
        """0–1 estimate of cognitive load from behavioral signals."""
        voice_rate = self._rate("voice_command", 120)
        error_rate = self._rate("error", 120)
        switch_rate = self._rate("app_switch", 120)
        # High voice rate + errors = high load; steady flow = low load
        load = min(1.0,
                   (voice_rate * 0.15) +
                   (error_rate * 0.4) +
                   (switch_rate * 0.05))
        return round(load, 2)

    def get_rhythm(self) -> str:
        """Characterize the user's current work rhythm."""
        voice_rate = self._rate("voice_command", 300)
        if voice_rate < 0.5:
            return "idle"
        if voice_rate < 2:
            return "steady"
        if voice_rate < 5:
            return "active"
        return "intense"

    def get_status(self) -> dict:
        return {
            "cognitive_load": self.get_cognitive_load(),
            "rhythm": self.get_rhythm(),
            "voice_rate_per_min": round(self._rate("voice_command", 120), 1),
            "error_rate_per_min": round(self._rate("error", 120), 1),
        }

    def get_brain_hint(self) -> str:
        load = self.get_cognitive_load()
        rhythm = self.get_rhythm()
        if load > 0.7:
            return "[Behavior: High cognitive load detected. Be concise — user is under pressure.]"
        if rhythm == "idle" and load < 0.1:
            return "[Behavior: User appears idle. Proactive suggestions welcome.]"
        return ""


behavioral_model = BehavioralModel()


# ══════════════════════════════════════════════════════════════════════════════
# COGNITIVE OS — Unified interface
# ══════════════════════════════════════════════════════════════════════════════

class CognitiveOS:
    """
    Aggregate interface used by brain.py and websocket_handler.py.
    Collects hints from all subsystems and injects them into the LLM context.
    """

    def build_brain_context(self) -> str:
        """Collect all subsystem hints and format for LLM system prompt injection."""
        hints = []

        try:
            h = decision_engine.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = routine_adapter.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = procrastination_guard.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = shadow_workspace.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = intent_recovery.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = goal_tracker.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = knowledge_tracker.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = session_recovery.get_resume_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = workflow_compressor.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        try:
            h = behavioral_model.get_brain_hint()
            if h:
                hints.append(h)
        except Exception:
            pass

        return "\n".join(hints)

    def record_voice_command(self, text: str):
        behavioral_model.record_event("voice_command")
        workflow_compressor.record_action(text[:60], "voice")

    def record_terminal_command(self, cmd: str):
        intent = intent_recovery.infer_from_terminal(cmd)
        if intent:
            intent_recovery.push_intent(intent, "terminal", 0.85)
        behavioral_model.record_event("terminal_command")
        workflow_compressor.record_action(cmd[:60], "terminal")

    def record_url_visit(self, url: str):
        procrastination_guard.record_focus_event("url_visit", url)
        behavioral_model.record_event("app_switch")

    def record_error(self, error_text: str):
        behavioral_model.record_event("error")

    def get_dashboard(self) -> dict:
        return {
            "procrastination": procrastination_guard.get_status(),
            "behavior": behavioral_model.get_status(),
            "shadow_sessions": shadow_workspace.get_interrupted_sessions(max_age_hours=8),
            "goals": goal_tracker.list_goals()[:5],
            "knowledge_due": knowledge_tracker.get_due_for_review(3),
            "focus": intent_recovery.get_stack(),
            "workflow_suggestions": workflow_compressor.get_compression_suggestions(),
            "energy": routine_adapter.get_current_energy_profile(),
        }


cognitive_os = CognitiveOS()

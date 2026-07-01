"""
CORVUS Design Memory — tracks accepted/rejected code changes to build a
preference profile that gets injected into every coding request.

This means CORVUS learns: "Ian likes minimal borders, hates gradients on text,
prefers dark backgrounds" — and Claude never has to be told twice.
"""
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

PREFS_PATH = Path.home() / 'Documents' / 'CORVUS' / 'design_prefs.json'
MAX_ENTRIES = 500


@dataclass
class DesignEvent:
    intent: str               # what the user asked for
    change_summary: str       # what CORVUS changed
    accepted: bool            # True = user liked it, False = user rejected/revised
    feedback: str = ''        # optional explicit feedback like "too big", "wrong color"
    category: str = 'general' # color, layout, typography, spacing, component
    timestamp: float = field(default_factory=time.time)


@dataclass
class DesignPrefs:
    events: list[DesignEvent] = field(default_factory=list)
    explicit_rules: list[str] = field(default_factory=list)  # "always use dark bg"
    last_updated: str = ''

    def to_dict(self) -> dict:
        return {
            'events': [
                {
                    'intent': e.intent,
                    'change_summary': e.change_summary,
                    'accepted': e.accepted,
                    'feedback': e.feedback,
                    'category': e.category,
                    'timestamp': e.timestamp,
                }
                for e in self.events[-MAX_ENTRIES:]
            ],
            'explicit_rules': self.explicit_rules,
            'last_updated': self.last_updated,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'DesignPrefs':
        p = cls()
        p.explicit_rules = d.get('explicit_rules', [])
        p.last_updated = d.get('last_updated', '')
        for ev in d.get('events', []):
            try:
                p.events.append(DesignEvent(**ev))
            except Exception:
                pass
        return p


class DesignMemory:
    def __init__(self):
        self._prefs = DesignPrefs()
        self._load()

    @property
    def prefs(self) -> DesignPrefs:
        return self._prefs

    def record_change(self, intent: str, change_summary: str, category: str = 'general'):
        """Call this when CORVUS makes a code change. Starts as 'pending' (not yet accepted)."""
        # We store it as accepted=True optimistically; if user revises, we mark it
        ev = DesignEvent(
            intent=intent,
            change_summary=change_summary,
            accepted=True,
            category=category,
        )
        self._prefs.events.append(ev)
        self._prefs.events = self._prefs.events[-MAX_ENTRIES:]
        self._prefs.last_updated = time.strftime('%Y-%m-%d %H:%M:%S')
        self._save()

    def record_rejection(self, intent: str, feedback: str = ''):
        """Call when user revises or rejects the last change."""
        # Find the most recent matching event and flip it
        for ev in reversed(self._prefs.events):
            if ev.accepted and (not intent or intent.lower() in ev.intent.lower()):
                ev.accepted = False
                ev.feedback = feedback
                break
        else:
            # Create a new rejection entry
            self._prefs.events.append(DesignEvent(
                intent=intent,
                change_summary='(unknown change)',
                accepted=False,
                feedback=feedback,
            ))
        self._save()

    def add_explicit_rule(self, rule: str):
        """User says 'always do X' or 'never do Y' — store as a hard rule."""
        if rule not in self._prefs.explicit_rules:
            self._prefs.explicit_rules.append(rule)
            self._prefs.explicit_rules = self._prefs.explicit_rules[-50:]
            self._save()

    def build_context(self) -> str:
        """Build a string to inject into every coding request."""
        lines = []

        if self._prefs.explicit_rules:
            lines.append("DESIGN RULES (always follow):")
            for rule in self._prefs.explicit_rules:
                lines.append(f"  • {rule}")
            lines.append("")

        # Extract patterns from events
        rejected = [e for e in self._prefs.events if not e.accepted and e.change_summary]
        accepted = [e for e in self._prefs.events if e.accepted]

        if rejected:
            lines.append("THINGS IAN DOESN'T LIKE (avoid these):")
            seen = set()
            for e in rejected[-10:]:
                key = e.change_summary[:60]
                if key not in seen:
                    seen.add(key)
                    fb = f" — {e.feedback}" if e.feedback else ""
                    lines.append(f"  ✗ {e.change_summary[:80]}{fb}")
            lines.append("")

        if accepted:
            lines.append("THINGS IAN LIKES (repeat these patterns):")
            seen = set()
            for e in reversed(accepted[-10:]):
                key = e.change_summary[:60]
                if key not in seen:
                    seen.add(key)
                    lines.append(f"  ✓ {e.change_summary[:80]}")

        if not lines:
            return ''

        return "DESIGN PREFERENCES FROM PAST SESSIONS:\n" + "\n".join(lines)

    def get_stats(self) -> dict:
        events = self._prefs.events
        if not events:
            return {'total': 0, 'accepted': 0, 'rejected': 0, 'rules': 0}
        accepted = sum(1 for e in events if e.accepted)
        return {
            'total': len(events),
            'accepted': accepted,
            'rejected': len(events) - accepted,
            'rules': len(self._prefs.explicit_rules),
            'last_updated': self._prefs.last_updated,
        }

    def _save(self):
        try:
            PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
            PREFS_PATH.write_text(json.dumps(self._prefs.to_dict(), indent=2), encoding='utf-8')
        except Exception:
            pass

    def _load(self):
        try:
            if PREFS_PATH.exists():
                data = json.loads(PREFS_PATH.read_text(encoding='utf-8'))
                self._prefs = DesignPrefs.from_dict(data)
        except Exception:
            self._prefs = DesignPrefs()


design_memory = DesignMemory()

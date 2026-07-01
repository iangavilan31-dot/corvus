"""
Workflow Learning — CORVUS watches the actions you take, and when it sees you
repeat the SAME sequence enough times to be sure (high confidence only, never
a guess), it offers to save it as a named workflow you can later replay by
voice ("run morning setup").

Design principles from the directive:
- No random automation guesses. A sequence must repeat >= MIN_REPEATS times.
- Never annoying / spammy. Each distinct sequence is suggested at most once,
  and only sequences of >= MIN_LEN steps qualify.
- High leverage: replay is exact — the same ordered steps the user did.

This operates ONLY on CORVUS's own action stream (panels opened, apps opened,
searches, sims, etc.) — not OS-level keylogging.
"""
from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path
from typing import Optional

from .config import settings

# ── tuning ───────────────────────────────────────────────────────────────────
MIN_LEN = 2            # a workflow must be at least this many steps
MAX_LEN = 6            # …and at most this many (longer = its own thing)
MIN_REPEATS = 3        # the sequence must have occurred this many times
HISTORY_MAX = 400      # rolling action history kept for pattern detection
RESET_GAP_S = 180      # actions more than this far apart break a sequence


class WorkflowLearner:
    def __init__(self):
        self._data_dir = settings.vault_dir / ".corvus"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._wf_path = self._data_dir / "workflows.json"
        self._hist_path = self._data_dir / "action_history.json"
        self.history: deque = deque(maxlen=HISTORY_MAX)   # list of {key,label,ts,payload}
        self.workflows: dict = {}                          # name → {steps:[...], created}
        self.suggested: set = set()                        # sequence-signatures already offered
        self._last_suggestion: dict | None = None          # the most recent DEDUPED detected unit
        self._last_ts = 0.0
        self._load()

    # ── persistence ──────────────────────────────────────────────────────────
    def _load(self):
        try:
            if self._wf_path.exists():
                self.workflows = json.loads(self._wf_path.read_text("utf-8"))
        except Exception:
            self.workflows = {}
        try:
            if self._hist_path.exists():
                for a in json.loads(self._hist_path.read_text("utf-8"))[-HISTORY_MAX:]:
                    self.history.append(a)
        except Exception:
            pass

    def _save_wf(self):
        try: self._wf_path.write_text(json.dumps(self.workflows, indent=2), "utf-8")
        except Exception: pass

    def _save_hist(self):
        try: self._hist_path.write_text(json.dumps(list(self.history)), "utf-8")
        except Exception: pass

    # ── recording + detection ─────────────────────────────────────────────────
    def record(self, key: str, label: str = "", payload: dict | None = None) -> Optional[dict]:
        """Log an action. Returns a suggestion dict if a repeated sequence is
        detected with high confidence, else None."""
        now = time.time()
        # A long idle gap means a new "session" of actions — mark a break so we
        # don't stitch unrelated things into one workflow.
        if self._last_ts and now - self._last_ts > RESET_GAP_S:
            self.history.append({"key": "__break__", "label": "", "ts": now, "payload": {}})
        self._last_ts = now
        self.history.append({"key": key, "label": label or key, "ts": now, "payload": payload or {}})
        self._save_hist()
        return self._detect()

    def _keys(self) -> list[str]:
        return [a["key"] for a in self.history]

    def _detect(self) -> Optional[dict]:
        """Find the longest recent suffix (MIN_LEN..MAX_LEN) that has occurred
        >= MIN_REPEATS times in history. High-confidence only."""
        keys = self._keys()
        n = len(keys)
        if n < MIN_LEN * MIN_REPEATS:
            return None
        for L in range(min(MAX_LEN, n // MIN_REPEATS), MIN_LEN - 1, -1):
            suffix = keys[n - L:]
            if "__break__" in suffix:
                continue
            # count non-overlapping occurrences of this exact contiguous block
            count = 0
            i = 0
            while i <= n - L:
                if keys[i:i + L] == suffix:
                    count += 1
                    i += L
                else:
                    i += 1
            sig = "|".join(suffix)
            if count >= MIN_REPEATS and sig not in self.suggested and not self._already_saved(suffix):
                self.suggested.add(sig)
                # reconstruct the step labels/payloads from the most recent block
                steps = [
                    {"key": a["key"], "label": a["label"], "payload": a["payload"]}
                    for a in list(self.history)[n - L:]
                ]
                sug = {
                    "signature": sig,
                    "length": L,
                    "repeats": count,
                    "steps": steps,
                    "preview": " → ".join(s["label"] for s in steps),
                }
                self._last_suggestion = sug
                return sug
        return None

    def _already_saved(self, suffix: list[str]) -> bool:
        sig = "|".join(suffix)
        for wf in self.workflows.values():
            if "|".join(s["key"] for s in wf.get("steps", [])) == sig:
                return True
        return False

    # ── named workflows ────────────────────────────────────────────────────────
    def save(self, name: str, steps: list[dict]) -> dict:
        key = name.strip().lower()
        self.workflows[key] = {"name": name.strip(), "steps": steps, "created": time.time()}
        self._save_wf()
        return self.workflows[key]

    def save_last_suggested(self, name: str) -> Optional[dict]:
        """Save the most recently detected (deduped) repeated sequence. Falls
        back to the current tail only if nothing was formally detected yet."""
        sug = self._last_suggestion or self._detect_current()
        if not sug:
            return None
        wf = self.save(name, sug["steps"])
        self._last_suggestion = None   # consume it
        return wf

    def _detect_current(self) -> Optional[dict]:
        """Like _detect but ignores the 'already suggested' guard — for explicit save."""
        keys = self._keys(); n = len(keys)
        for L in range(min(MAX_LEN, max(MIN_LEN, n)), MIN_LEN - 1, -1):
            if L > n: continue
            suffix = keys[n - L:]
            if "__break__" in suffix: continue
            steps = [{"key": a["key"], "label": a["label"], "payload": a["payload"]}
                     for a in list(self.history)[n - L:]]
            return {"steps": steps, "preview": " → ".join(s["label"] for s in steps)}
        return None

    def list(self) -> list[dict]:
        return [{"name": w["name"], "steps": w["steps"], "preview": " → ".join(s["label"] for s in w["steps"])}
                for w in self.workflows.values()]

    def get(self, name: str) -> Optional[dict]:
        return self.workflows.get(name.strip().lower())

    def delete(self, name: str) -> bool:
        key = name.strip().lower()
        if key in self.workflows:
            del self.workflows[key]; self._save_wf(); return True
        return False


workflow_learner = WorkflowLearner()

"""
Project Pulse — CORVUS notices EVERY project Ian works on, automatically.

Watches the whole workspace root (all categories, all projects — not just
corvus) and turns file activity into durable memory:

  - vector memory   → "worked on X on <day>"  (semantic recall: "what was I
                       doing last Tuesday?")
  - temporal memory → project_activity events on the timeline
  - Obsidian vault  → appended to today's session note + a Projects/ rollup
  - live brain hint → NOVA knows what you're working on RIGHT NOW in chat

Zero setup: scans every SCAN_INTERVAL seconds in a worker thread, diffs file
mtimes against the previous scan, and logs a project at most once per
COOLDOWN so a long session reads as one clean entry, not spam.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .config import settings

SCAN_INTERVAL = 15 * 60          # seconds between scans
COOLDOWN = 60 * 60               # re-log a project at most hourly
FIRST_SCAN_WINDOW = 6 * 3600     # first boot: count files changed in last 6h

SKIP_DIRS = {
    'node_modules', '.git', '__pycache__', 'dist', 'build', '.next', 'out',
    '.venv', 'venv', '.logs', 'renders', '.cache', 'coverage', '.turbo',
}
SKIP_CATEGORIES = {'_archive', '_tools', '_scratch', '_demos'}
CODE_EXT = {
    '.py', '.ts', '.tsx', '.js', '.jsx', '.css', '.html', '.json', '.md',
    '.toml', '.yaml', '.yml', '.ps1', '.bat', '.sh', '.sql', '.glsl', '.vue',
    '.svelte', '.rs', '.go', '.c', '.cpp', '.h',
}


class ProjectPulse:
    def __init__(self):
        self.root = Path(getattr(settings, 'projects_root', r'C:\Projects with Code'))
        self._state_path = Path(settings.sqlite_path).parent / 'project_pulse.json'
        self._last_scan: float = 0.0
        self._last_logged: dict[str, float] = {}   # project key -> ts
        self._last_head: dict[str, str] = {}       # project key -> git HEAD sha
        self._today_counts: dict[str, int] = {}    # project key -> files today
        self._current: Optional[str] = None        # most recently active project
        self._current_ts: float = 0.0
        self._broadcast: Optional[Callable] = None
        self._load_state()

    # ── persistence ──────────────────────────────────────────────────────────
    def _load_state(self):
        try:
            d = json.loads(self._state_path.read_text('utf-8'))
            self._last_scan = d.get('last_scan', 0.0)
            self._last_logged = d.get('last_logged', {})
            self._last_head = d.get('last_head', {})
        except Exception:
            pass

    def _save_state(self):
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(json.dumps({
                'last_scan': self._last_scan,
                'last_logged': self._last_logged,
                'last_head': getattr(self, '_last_head', {}),
            }), 'utf-8')
        except Exception:
            pass

    def set_broadcast(self, fn: Callable):
        self._broadcast = fn

    # ── scanning (worker thread — pure os walk, no asyncio) ─────────────────
    def _scan_project(self, proj: Path, since: float) -> int:
        """Count code files modified after `since`. Bounded depth, skips heavy
        dirs, bails early once activity is clearly established."""
        changed = 0
        stack: list[tuple[Path, int]] = [(proj, 0)]
        while stack:
            d, depth = stack.pop()
            if depth > 5:
                continue
            try:
                with __import__('os').scandir(d) as it:
                    for entry in it:
                        name = entry.name
                        if entry.is_dir(follow_symlinks=False):
                            if name in SKIP_DIRS or name.startswith('.'):
                                continue
                            stack.append((Path(entry.path), depth + 1))
                        elif entry.is_file(follow_symlinks=False):
                            if Path(name).suffix.lower() not in CODE_EXT:
                                continue
                            try:
                                if entry.stat().st_mtime > since:
                                    changed += 1
                                    if changed >= 60:   # plenty of signal — stop counting
                                        return changed
                            except OSError:
                                continue
            except OSError:
                continue
        return changed

    def _scan_all(self, since: float) -> dict[str, int]:
        """{ 'category/project': changed_count } for every active project."""
        out: dict[str, int] = {}
        if not self.root.exists():
            return out
        try:
            for cat in self.root.iterdir():
                if not cat.is_dir() or cat.name in SKIP_CATEGORIES or cat.name.startswith(('.', '_')):
                    continue
                for proj in cat.iterdir():
                    if not proj.is_dir() or proj.name.startswith(('.', '_')):
                        continue
                    n = self._scan_project(proj, since)
                    if n > 0:
                        out[f"{cat.name}/{proj.name}"] = n
        except Exception as e:
            print(f"[ProjectPulse] scan error: {e}")
        return out

    # ── git awareness: WHAT changed, not just that work happened ─────────────
    def _git_commits(self, key: str, proj: Path) -> list[str]:
        """New commit subjects since the last scan's HEAD. Cheap: two git
        calls only for repos, only when the project showed file activity."""
        import subprocess
        if not (proj / '.git').exists():
            return []
        try:
            head = subprocess.run(
                ['git', '-C', str(proj), 'rev-parse', 'HEAD'],
                capture_output=True, text=True, timeout=10,
            ).stdout.strip()
            if not head:
                return []
            prev = self._last_head.get(key)
            self._last_head[key] = head
            if not prev or prev == head:
                return []
            r = subprocess.run(
                ['git', '-C', str(proj), 'log', '--format=%s', '-n', '10', f'{prev}..HEAD'],
                capture_output=True, text=True, timeout=10,
            )
            return [s.strip() for s in r.stdout.splitlines() if s.strip()]
        except Exception:
            return []

    # ── memory writes ────────────────────────────────────────────────────────
    async def _log_activity(self, key: str, n_files: int, commits: list[str] | None = None):
        cat, _, name = key.partition('/')
        day = datetime.now().strftime('%A %Y-%m-%d')
        summary = f"Worked on project '{name}' ({cat}) — {n_files}+ files changed. {day}."
        if commits:
            summary += " Commits: " + "; ".join(commits[:6]) + "."
        # 1. vector memory → semantic recall across sessions
        try:
            from .memory import memory
            await memory.store(summary, "project_activity",
                               {"project": name, "category": cat})
        except Exception:
            pass
        # 2. temporal timeline
        try:
            from .temporal_memory import temporal_memory
            temporal_memory.record('project_activity', f"{name} ({n_files}+ files)")
        except Exception:
            pass
        # 3. Obsidian session note (the everlasting record)
        try:
            from .obsidian import vault
            line = f"Working on **{name}** ({cat}) — {n_files}+ files changed"
            if commits:
                line += " · " + "; ".join(commits[:3])
            await vault.log_observation(line, "project")
        except Exception:
            pass
        # 4. live UI
        if self._broadcast:
            try:
                await self._broadcast({"type": "project_pulse", "data": {
                    "project": name, "category": cat, "files": n_files,
                    "timestamp": datetime.now().isoformat(),
                }})
            except Exception:
                pass

    async def _write_rollup(self):
        """Projects/PULSE rollup note — one line per project per day."""
        try:
            from .obsidian import vault
            d = vault.vault / 'Projects'
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"PULSE-{datetime.now().strftime('%Y-%m-%d')}.md"
            lines = [f"# Project activity — {datetime.now().strftime('%Y-%m-%d')}\n"]
            for key, n in sorted(self._today_counts.items(), key=lambda kv: -kv[1]):
                lines.append(f"- **{key.split('/', 1)[1]}** ({key.split('/', 1)[0]}) — {n}+ files")
            p.write_text("\n".join(lines) + "\n", encoding='utf-8')
        except Exception:
            pass

    # ── loop ─────────────────────────────────────────────────────────────────
    async def run(self):
        print(f"[ProjectPulse] watching {self.root} every {SCAN_INTERVAL // 60} min")
        while True:
            try:
                now = time.time()
                since = self._last_scan or (now - FIRST_SCAN_WINDOW)
                active = await asyncio.to_thread(self._scan_all, since)
                self._last_scan = now
                for key, n in active.items():
                    self._today_counts[key] = self._today_counts.get(key, 0) + n
                    self._current = key
                    self._current_ts = now
                    cat, _, pname = key.partition('/')
                    commits = await asyncio.to_thread(
                        self._git_commits, key, self.root / cat / pname)
                    last = self._last_logged.get(key, 0)
                    # New commits always log (they carry the WHY); otherwise
                    # respect the hourly cooldown.
                    if commits or now - last >= COOLDOWN:
                        self._last_logged[key] = now
                        await self._log_activity(key, n, commits)
                if active:
                    await self._write_rollup()
                self._save_state()
            except Exception as e:
                print(f"[ProjectPulse] loop error: {e}")
            await asyncio.sleep(SCAN_INTERVAL)

    # ── live context for the brain ───────────────────────────────────────────
    def get_brain_context(self) -> str:
        """One line NOVA can use in conversation: what Ian is working on now."""
        if self._current and time.time() - self._current_ts < 2 * 3600:
            name = self._current.split('/', 1)[1]
            return f"[{settings.user_name} is currently working on the '{name}' project.]"
        return ""

    def status(self) -> dict:
        return {
            "root": str(self.root),
            "current": self._current,
            "today": self._today_counts,
            "last_scan": self._last_scan,
        }


project_pulse = ProjectPulse()

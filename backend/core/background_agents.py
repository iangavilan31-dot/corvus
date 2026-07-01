"""
CORVUS Background Agents — bounded, visible, scoped autonomous labor.

Each agent has an explicit scope and runs silently until it finds something
worth surfacing. Not autonomous chaos. Invisible labor savers with a leash.
"""
import asyncio
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class AgentFinding:
    agent: str
    title: str
    detail: str
    priority: str = 'low'    # low | medium | high
    timestamp: float = field(default_factory=time.time)
    action_hint: str = ''    # what CORVUS could do about it


class BackgroundAgents:
    def __init__(self):
        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._on_finding: Optional[Callable] = None
        self._llm_fn: Optional[Callable] = None

        # State for each agent
        self._watched_files: dict[str, str] = {}        # path -> last hash
        self._watched_files_mtime: dict[str, float] = {}  # path -> last mtime (skip hash if same)
        self._watched_dirs: dict[str, float] = {}       # path -> last mtime
        self._log_positions: dict[str, int] = {}        # path -> byte offset
        self._error_pattern_cache: set[str] = set()
        self._changelog_buffer: list[str] = []
        self._changelog_flush_time: float = 0

    def set_callbacks(self, on_finding: Callable):
        self._on_finding = on_finding

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def watch_file(self, path: str):
        if os.path.isfile(path):
            self._watched_files[path] = self._hash_file(path)
            self._watched_files_mtime[path] = os.path.getmtime(path)

    def watch_log(self, path: str):
        if os.path.isfile(path):
            self._log_positions[path] = os.path.getsize(path)

    def add_changelog_entry(self, change: str):
        """Called by the coder after each code change."""
        self._changelog_buffer.append(f"- {change}")

    def start(self, workspace: Optional[str] = None):
        if self._running:
            return
        self._running = True
        self._tasks.append(asyncio.create_task(self._file_watcher_loop()))
        self._tasks.append(asyncio.create_task(self._log_watcher_loop()))
        self._tasks.append(asyncio.create_task(self._changelog_agent_loop(workspace)))
        self._tasks.append(asyncio.create_task(self._pattern_monitor_loop()))
        print("[CORVUS BG Agents] Started: file watcher, log watcher, changelog, pattern monitor")

    def stop(self):
        self._running = False
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

    # ── File Watcher ───────────────────────────────────────────────────────────

    async def _file_watcher_loop(self):
        """Detect changes to watched files and surface them."""
        while self._running:
            await asyncio.sleep(15)
            try:
                from .performance_governor import perf_governor
                if not perf_governor.background_agents_allowed:
                    continue
            except Exception:
                pass
            for path, last_hash in list(self._watched_files.items()):
                if not os.path.isfile(path):
                    continue
                try:
                    # mtime gate — skip expensive hash when file hasn't changed
                    new_mtime = await asyncio.to_thread(os.path.getmtime, path)
                    if new_mtime == self._watched_files_mtime.get(path):
                        continue
                    self._watched_files_mtime[path] = new_mtime

                    new_hash = await asyncio.to_thread(self._hash_file, path)
                    if new_hash != last_hash:
                        self._watched_files[path] = new_hash
                        filename = os.path.basename(path)
                        await self._emit(AgentFinding(
                            agent='file_watcher',
                            title=f'{filename} changed',
                            detail=f'Watched file modified: {path}',
                            priority='low',
                            action_hint=f'Read the updated file or diff it.',
                        ))
                except Exception:
                    pass

    # ── Log Watcher ────────────────────────────────────────────────────────────

    async def _log_watcher_loop(self):
        """Tail log files for new errors and surface them."""
        while self._running:
            await asyncio.sleep(5)
            for path, offset in list(self._log_positions.items()):
                if not os.path.isfile(path):
                    continue
                try:
                    size = await asyncio.to_thread(os.path.getsize, path)
                    if size <= offset:
                        continue
                    def _read_tail(p: str, off: int) -> str:
                        with open(p, 'r', errors='replace') as f:
                            f.seek(off)
                            return f.read(8000)
                    new_text = await asyncio.to_thread(_read_tail, path, offset)
                    self._log_positions[path] = size

                    errors = self._extract_errors(new_text)
                    for error in errors[:2]:  # max 2 per cycle
                        key = hashlib.md5(error.encode()).hexdigest()[:8]
                        if key not in self._error_pattern_cache:
                            self._error_pattern_cache.add(key)
                            await self._emit(AgentFinding(
                                agent='log_watcher',
                                title=f'Error in {os.path.basename(path)}',
                                detail=error[:200],
                                priority='medium',
                                action_hint='Say "diagnose this error" for CORVUS to investigate.',
                            ))
                except Exception:
                    pass

    # ── Changelog Agent ────────────────────────────────────────────────────────

    async def _changelog_agent_loop(self, workspace: Optional[str]):
        """Auto-maintain a CHANGELOG.md with AI-summarized change groups."""
        while self._running:
            await asyncio.sleep(60)
            if not self._changelog_buffer:
                continue
            if not workspace or not os.path.isdir(workspace):
                continue

            entries = self._changelog_buffer.copy()
            self._changelog_buffer.clear()

            summary = '\n'.join(entries)
            if self._llm_fn:
                try:
                    prompt = (
                        f"Summarize these code changes into a single CHANGELOG entry "
                        f"(one line, past tense, imperative style):\n{summary}"
                    )
                    summary = await self._llm_fn(prompt)
                    summary = summary.strip()[:200]
                except Exception:
                    pass

            changelog_path = os.path.join(workspace, 'CHANGELOG.md')
            date_str = time.strftime('%Y-%m-%d')
            entry = f"\n## {date_str}\n- {summary}\n"

            try:
                if os.path.isfile(changelog_path):
                    existing = Path(changelog_path).read_text(encoding='utf-8')
                    if date_str in existing:
                        # Append to today's section
                        updated = existing.replace(
                            f'## {date_str}\n',
                            f'## {date_str}\n- {summary}\n'
                        )
                        Path(changelog_path).write_text(updated, encoding='utf-8')
                    else:
                        Path(changelog_path).write_text(entry + existing, encoding='utf-8')
                else:
                    Path(changelog_path).write_text(
                        f"# Changelog\n\n{entry}", encoding='utf-8'
                    )
                await self._emit(AgentFinding(
                    agent='changelog',
                    title='CHANGELOG.md updated',
                    detail=f'Added: {summary[:80]}',
                    priority='low',
                ))
            except Exception:
                pass

    # ── Pattern Monitor ────────────────────────────────────────────────────────

    async def _pattern_monitor_loop(self):
        """Periodically look for recurring patterns worth surfacing."""
        await asyncio.sleep(300)  # first check after 5 min
        while self._running:
            # Suspend pattern analysis during hot/emergency modes
            try:
                from .performance_governor import perf_governor
                if not perf_governor.background_agents_allowed:
                    continue
            except Exception:
                pass

            # These are CPU-bound — run in thread pool to avoid blocking event loop
            try:
                from .temporal_memory import temporal_memory
                from .friction import friction

                patterns = await asyncio.to_thread(temporal_memory.detect_patterns)
                for p in patterns:
                    if p.confidence > 0.7:
                        await self._emit(AgentFinding(
                            agent='pattern_monitor',
                            title='Behavioral pattern detected',
                            detail=p.description,
                            priority='low',
                        ))
                        break  # one per cycle

                fs = await asyncio.to_thread(friction.evaluate)
                if fs.is_high:
                    await self._emit(AgentFinding(
                        agent='pattern_monitor',
                        title=f'High friction detected: {fs.friction_type.value}',
                        detail=fs.description,
                        priority='medium',
                        action_hint=', '.join(fs.adaptations),
                    ))

            except Exception:
                pass

            await asyncio.sleep(600)  # then every 10 min

    # ── Utilities ──────────────────────────────────────────────────────────────

    def _hash_file(self, path: str) -> str:
        try:
            with open(path, 'rb') as f:
                return hashlib.md5(f.read(65536)).hexdigest()
        except Exception:
            return ''

    def _extract_errors(self, text: str) -> list[str]:
        error_patterns = [
            r'(?:ERROR|CRITICAL|FATAL)[:\s]+(.{20,200})',
            r'(?:Traceback \(most recent call last\):.*?)(?=\n\n|\Z)',
            r'(?:Exception|Error):\s+(.{10,200})',
            r'(?:FAILED|FAILURE)\s+(.{10,200})',
        ]
        found = []
        for pattern in error_patterns:
            matches = re.findall(pattern, text, re.IGNORECASE | re.DOTALL)
            for m in matches:
                if isinstance(m, str):
                    found.append(m.strip()[:200])
        return found[:5]

    async def _emit(self, finding: AgentFinding):
        if self._on_finding:
            await self._on_finding(finding)

    def get_active_agents(self) -> list[str]:
        agents = []
        if self._watched_files:
            agents.append(f'file_watcher ({len(self._watched_files)} files)')
        if self._log_positions:
            agents.append(f'log_watcher ({len(self._log_positions)} logs)')
        agents.append('changelog')
        agents.append('pattern_monitor')
        return agents


bg_agents = BackgroundAgents()

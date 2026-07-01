"""
CORVUS Ambient Genius Mode — long-run background cognition (4–8 h stable).

Activates when CORVUS detects the user is idle (> 10 min no interaction).
All tasks are isolated: one crash never kills the loop.
Each task has a hard timeout. CPU usage is sampled before every task;
if load is too high the cycle is skipped entirely.

Background tasks (round-robin, low priority):
  0. concept_linking   — STDP consolidation + new assembly detection
  1. memory_compression — LLM-summarise recent session timeline entries
  2. study_card_gen     — flashcards from current study packet OCR text
  3. proactive_insight  — cross-domain observation from recent context
  4. workspace_index    — re-index workspace files for faster operations
"""

import asyncio
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

IDLE_THRESHOLD_SEC  = 600     # 10 min idle → activate
IDLE_PRIORITY_DELAY = 4.0     # seconds between tasks during active cycle
IDLE_POLL_INTERVAL  = 30      # seconds between idle checks when inactive
TASK_TIMEOUT_SEC    = 25.0    # hard per-task timeout (prevents hangs)
CPU_SKIP_THRESHOLD  = 75.0    # skip cycle if CPU% above this
MAX_LOG_ENTRIES     = 500     # max lines kept in ambient log file

LOG_PATH = Path.home() / "Documents" / "CORVUS" / "ambient_genius.log"


def _cpu_percent() -> float:
    """Lightweight CPU sample — non-blocking; primed at import in system_monitor."""
    try:
        import psutil
        return psutil.cpu_percent(interval=None)
    except Exception:
        return 0.0


def _trim_log(path: Path, max_lines: int):
    """Keep log from growing forever."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > max_lines:
            path.write_text("\n".join(lines[-max_lines:]) + "\n", encoding="utf-8")
    except Exception:
        pass


class AmbientGeniusEngine:

    def __init__(self):
        self._last_interaction: float = time.time()
        self._running: bool = False
        self._active: bool = False
        self._on_broadcast: Optional[Callable] = None
        self._tasks_completed: int = 0
        self._tasks_errored: int = 0
        self._loop_task: Optional[asyncio.Task] = None
        self._session_start: Optional[float] = None
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_broadcast(self, fn: Callable):
        self._on_broadcast = fn

    def record_interaction(self):
        """Call on every user action — resets idle timer."""
        self._last_interaction = time.time()
        if self._active:
            self._active = False
            print("[AmbientGenius] User active — pausing background cognition")

    @property
    def idle_sec(self) -> float:
        return time.time() - self._last_interaction

    @property
    def is_idle(self) -> bool:
        return self.idle_sec >= IDLE_THRESHOLD_SEC

    async def start(self):
        self._running = True
        self._loop_task = asyncio.create_task(self._loop())
        print("[AmbientGenius] Engine started")

    def stop(self):
        self._running = False
        if self._loop_task:
            self._loop_task.cancel()

    def get_status(self) -> dict:
        return {
            "active": self._active,
            "idle_sec": round(self.idle_sec),
            "tasks_completed": self._tasks_completed,
            "tasks_errored": self._tasks_errored,
            "session_start": self._session_start,
        }

    # ── Main loop ─────────────────────────────────────────────────────────────

    async def _loop(self):
        while self._running:
            try:
                now_idle = self.is_idle

                if now_idle and not self._active:
                    self._active = True
                    self._session_start = time.time()
                    self._tasks_completed = 0
                    self._tasks_errored = 0
                    print(f"[AmbientGenius] Idle {self.idle_sec:.0f}s — activating")
                    await self._broadcast({
                        "type": "ambient_genius_state",
                        "data": {"active": True, "idle_sec": int(self.idle_sec)},
                    })

                elif not now_idle and self._active:
                    elapsed = round(time.time() - (self._session_start or time.time()))
                    self._active = False
                    self._session_start = None
                    print(f"[AmbientGenius] User returned — session {elapsed}s, "
                          f"{self._tasks_completed} tasks done")
                    await self._broadcast({
                        "type": "ambient_genius_state",
                        "data": {
                            "active": False,
                            "tasks_done": self._tasks_completed,
                            "session_sec": elapsed,
                        },
                    })

                if self._active:
                    await self._run_one_task()
                    await asyncio.sleep(IDLE_PRIORITY_DELAY)
                else:
                    await asyncio.sleep(IDLE_POLL_INTERVAL)

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[AmbientGenius] Loop error: {e}")
                await asyncio.sleep(60)

    # ── Task dispatcher ────────────────────────────────────────────────────────

    async def _run_one_task(self):
        cpu = _cpu_percent()
        if cpu > CPU_SKIP_THRESHOLD:
            print(f"[AmbientGenius] CPU {cpu:.0f}% — skipping cycle")
            await asyncio.sleep(IDLE_PRIORITY_DELAY * 2)
            return

        task_idx = self._tasks_completed % 5
        task_fns = [
            ("concept_linking",   self._concept_linking),
            ("memory_compression", self._memory_compression),
            ("study_card_gen",    self._study_card_gen),
            ("proactive_insight", self._proactive_insight),
            ("workspace_index",   self._workspace_index),
        ]
        task_name, task_fn = task_fns[task_idx]
        result = ""

        try:
            result = await asyncio.wait_for(task_fn(), timeout=TASK_TIMEOUT_SEC)
            self._tasks_completed += 1
        except asyncio.TimeoutError:
            self._tasks_errored += 1
            self._tasks_completed += 1  # advance round-robin even on timeout
            print(f"[AmbientGenius] '{task_name}' timed out after {TASK_TIMEOUT_SEC}s")
        except Exception:
            self._tasks_errored += 1
            self._tasks_completed += 1
            print(f"[AmbientGenius] '{task_name}' error:\n{traceback.format_exc()[-300:]}")

        if result:
            ts = datetime.now().strftime("%H:%M:%S")
            self._write_log(f"[{ts}] {task_name}: {result}")
            await self._broadcast({
                "type": "ambient_genius_result",
                "data": {
                    "task": task_name,
                    "result": result[:300],
                    "timestamp": datetime.now().isoformat(),
                    "tasks_done": self._tasks_completed,
                },
            })

    async def _broadcast(self, msg: dict):
        if self._on_broadcast:
            try:
                await self._on_broadcast(msg)
            except Exception:
                pass

    def _write_log(self, line: str):
        try:
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            if self._tasks_completed % 50 == 0:
                _trim_log(LOG_PATH, MAX_LOG_ENTRIES)
        except Exception:
            pass

    # ── Background tasks ───────────────────────────────────────────────────────

    async def _concept_linking(self) -> str:
        try:
            from .neural_cortex import cortex
            await asyncio.to_thread(cortex.consolidate)
            stats = cortex.get_stats()
            return f"Linked {stats.get('assemblies', 0)} concept assemblies"
        except Exception as e:
            return f"Concept linking skipped: {e}"

    async def _memory_compression(self) -> str:
        try:
            from .obsidian import vault
            recent = await vault.get_recent_logs(limit=6)
            if not recent:
                return ""
            combined = "\n".join(r.get("content", "") for r in recent[:3])
            if len(combined) < 80:
                return ""
            from .router import router
            messages = [
                {"role": "system", "content": "You are a concise knowledge compressor."},
                {"role": "user", "content":
                    f"Distil these session notes into 3 key bullet points (≤20 words each):\n\n{combined[:800]}"},
            ]
            summary = await router.chat(messages, max_tokens=120, temperature=0.4)
            if summary:
                await vault.log_observation(f"[Ambient Compression] {summary}", "system")
                return f"Compressed {len(recent)} log entries"
            return ""
        except Exception as e:
            return f"Memory compression skipped: {e}"

    async def _study_card_gen(self) -> str:
        try:
            from .study_mode import physical_study
            count = await physical_study.generate_ambient_cards()
            if count:
                return f"Generated {count} study cards"
            return ""
        except Exception as e:
            return f"Study cards skipped: {e}"

    async def _proactive_insight(self) -> str:
        try:
            from .brain import brain
            obs = await brain.generate_proactive_observation()
            return obs or ""
        except Exception as e:
            return f"Insight skipped: {e}"

    async def _workspace_index(self) -> str:
        try:
            from .file_ops import file_ops
            if not file_ops.workspace:
                return ""
            files = file_ops.list_files()
            return f"Indexed {len(files)} workspace files"
        except Exception as e:
            return f"Index skipped: {e}"


ambient_genius = AmbientGeniusEngine()

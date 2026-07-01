"""
CORVUS Ambient Observer — a discreet attentive glance every ~30 seconds.

NOT always-on streaming. NOT a background recorder.

Each cycle is cheap: grab a downscaled screenshot, diff it against the
previous one. Only when something meaningfully CHANGED do we escalate to
the local vision LLM and ask "is this worth remembering?" — and only on
YES do we append a line to the user's Obsidian daily timeline.

This is the seed of the second brain: ambient, idle-cheap, event-driven.
"""
from __future__ import annotations

import asyncio
import base64
import io
import time
from datetime import datetime, time as dtime
from typing import Optional

from core.router import router as ai
from core.obsidian import vault


class AmbientObserver:
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        # PAUSED BY DEFAULT — the vision LLM (llava) competes with the
        # spatial scene for VRAM. Ollama's model swap stalls the GPU for
        # ~1-2s every cycle. User resumes explicitly with voice ("watch me").
        self._paused = True
        self._prev = None                       # previous downscaled frame
        self._last_log_ts = 0.0
        self.interval_s = 90                     # was 30 — less GPU contention
        self.diff_threshold = 0.035             # ~3.5% mean pixel change to trigger
        self.log_cooldown_s = 90                # never log more than 1 per ~90s
        self.quiet_start = dtime(0, 30)         # quiet from 12:30am
        self.quiet_end = dtime(7, 30)           # back at 7:30am
        self.entries_today: list[dict] = []     # in-memory cache for /api/timeline

    def start(self):
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    def pause(self): self._paused = True
    def resume(self): self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def status(self) -> dict:
        return {
            "running": bool(self._task and not self._task.done()),
            "paused": self._paused,
            "quiet_hours": self._in_quiet_hours(),
            "interval_s": self.interval_s,
            "entries_today": len(self.entries_today),
            "last_log_ts": self._last_log_ts,
        }

    def _in_quiet_hours(self) -> bool:
        now = datetime.now().time()
        if self.quiet_start < self.quiet_end:
            return self.quiet_start <= now < self.quiet_end
        return now >= self.quiet_start or now < self.quiet_end

    async def _loop(self):
        print(f"[CORVUS Observer] online — sampling every {self.interval_s}s; "
              f"quiet {self.quiet_start}-{self.quiet_end}")
        while True:
            try:
                await asyncio.sleep(self.interval_s)
                if self._paused or self._in_quiet_hours():
                    continue
                frame = await asyncio.to_thread(self._sample_and_diff)
                if not frame:
                    continue
                if time.time() - self._last_log_ts < self.log_cooldown_s:
                    continue
                await self._observe_and_log(frame)
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[CORVUS Observer] cycle error: {e}")

    # ── Cheap pre-filter: pixel diff on a downscaled grab ────────────────
    def _sample_and_diff(self) -> Optional[str]:
        try:
            import mss
            from PIL import Image
            import numpy as np
        except Exception as e:
            print(f"[CORVUS Observer] missing deps: {e}")
            return None
        try:
            with mss.mss() as sct:
                shot = sct.grab(sct.monitors[1])           # primary monitor
                img = Image.frombytes('RGB', shot.size, shot.bgra, 'raw', 'BGRX')
                small = img.copy()
                small.thumbnail((320, 200), Image.LANCZOS)
                arr = np.asarray(small, dtype=np.float32) / 255.0
                if self._prev is None:
                    self._prev = arr
                    return None
                diff = float(np.mean(np.abs(arr - self._prev)))
                self._prev = arr
                if diff < self.diff_threshold:
                    return None
                # Hi-res JPEG for the vision LLM.
                hi = img
                hi.thumbnail((1024, 640), Image.LANCZOS)
                buf = io.BytesIO()
                hi.save(buf, format='JPEG', quality=72)
                return base64.b64encode(buf.getvalue()).decode('utf-8')
        except Exception as e:
            print(f"[CORVUS Observer] sample error: {e}")
            return None

    # ── Escalation: ask the local vision LLM if this moment is worth logging
    async def _observe_and_log(self, frame_b64: str):
        prompt = (
            "Look at this screenshot of the user's screen. In ONE concise "
            "sentence describe what they're doing (focus, distraction, the "
            "app/site, the topic). Then decide if this is WORTH logging as "
            "a moment in their day's diary. Only log MEANINGFUL or NOTABLE "
            "moments — skip routine identical-as-before scrolling, lock "
            "screens, blank desktops. Reply ONLY as JSON like:\n"
            '{"summary":"<one sentence>","worth":true|false,"tags":["..."]}'
        )
        try:
            raw = await ai.vision(frame_b64, prompt)
            import re
            import json
            m = re.search(r"\{[\s\S]*\}", raw or "")
            data = json.loads(m.group(0)) if m else None
            if not isinstance(data, dict) or not data.get('worth'):
                return
            summary = (data.get('summary') or '').strip()
            if not summary:
                return
            tags = data.get('tags') or []
            tag_str = ' '.join(f"#{t}" for t in tags if isinstance(t, str)) if tags else ''
            line = f"{summary}" + (f"  _{tag_str}_" if tag_str else '')
            await vault.log_observation(line, category='timeline')
            self._last_log_ts = time.time()
            self.entries_today.append({
                "ts": datetime.now().isoformat(timespec='seconds'),
                "summary": summary,
                "tags": tags,
            })
            print(f"[CORVUS Observer] logged: {summary[:80]}")
        except Exception as e:
            print(f"[CORVUS Observer] LLM/log error: {e}")


observer = AmbientObserver()

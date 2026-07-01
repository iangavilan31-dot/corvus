"""
CORVUS Screen Reader — captures all monitors and extracts context.
Answers: what apps are open, what's on screen, what is the user reading/coding.

Uses mss for zero-latency multi-monitor capture.
Sends to vision model (local llava or cloud gpt-4o) only on explicit triggers.
NOT continuous — fires on wake word, user request, or long interval only.
"""
import asyncio
import base64
import io
import json
from datetime import datetime
from typing import Optional

from .config import settings
from .router import router

SCREEN_PROMPT = """Analyze this screenshot from a computer monitor. Return ONLY valid JSON.

Required format:
{
  "active_app": "VS Code",
  "open_apps": ["VS Code", "Chrome", "Slack"],
  "monitors": 1,
  "content_summary": "User is editing Python code in VS Code. File appears to be main.py. A Chrome tab is visible with Stack Overflow.",
  "current_task": "debugging Python code",
  "browser_url": "stackoverflow.com/questions/...",
  "notable_text": ["error message visible", "TODO comment"],
  "timestamp": ""
}

Be specific about what's actually visible on screen."""


class ScreenReader:
    def __init__(self):
        self._mss = None
        self._available = False
        self._last_context: Optional[dict] = None
        self._monitor_count = 0

    def _init(self):
        try:
            import mss
            self._mss = mss.mss()
            self._monitor_count = len(self._mss.monitors) - 1  # index 0 = all combined
            self._available = True
            print(f"[CORVUS Screen] mss online — {self._monitor_count} monitor(s) detected")
        except ImportError:
            print("[CORVUS Screen] mss not installed — screen reading disabled")
            print("                Install: pip install mss")
        except Exception as e:
            print(f"[CORVUS Screen] Init error: {e}")

    def _capture_monitor(self, monitor_index: int = 0) -> Optional[str]:
        """Capture a monitor and return as base64 JPEG. Index 0 = primary."""
        if not self._available or not self._mss:
            return None
        try:
            import mss.tools
            from PIL import Image

            mon = self._mss.monitors[monitor_index + 1]  # +1 because 0 is "all"
            screenshot = self._mss.grab(mon)
            img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")

            # Scale down — vision models don't need full resolution
            max_w = 1920
            if img.width > max_w:
                ratio = max_w / img.width
                img = img.resize((max_w, int(img.height * ratio)), Image.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=70)
            return base64.b64encode(buf.getvalue()).decode("utf-8")
        except Exception as e:
            print(f"[CORVUS Screen] Capture error: {e}")
            return None

    def _capture_all_monitors(self) -> list[str]:
        """Capture all monitors, return list of base64 frames."""
        if not self._available:
            return []
        frames = []
        for i in range(self._monitor_count):
            f = self._capture_monitor(i)
            if f:
                frames.append(f)
        return frames

    async def analyze(self, monitor_index: int = 0) -> Optional[dict]:
        """Analyze a screen and return structured context."""
        if not self._available:
            self._init()
        if not self._available:
            return None

        loop = asyncio.get_event_loop()
        frame = await loop.run_in_executor(None, self._capture_monitor, monitor_index)
        if not frame:
            return None

        print(f"[CORVUS Screen] Analyzing monitor {monitor_index}...")
        raw = await router.vision(frame, SCREEN_PROMPT)

        try:
            clean = raw.strip()
            if "```" in clean:
                parts = clean.split("```")
                for p in parts:
                    p = p.strip()
                    if p.startswith("{"):
                        clean = p
                        break
                    if p.startswith("json"):
                        clean = p[4:].strip()
                        break
            ctx = json.loads(clean)
            ctx["timestamp"] = datetime.now().isoformat()
            ctx["monitors"] = self._monitor_count
            self._last_context = ctx
            return ctx
        except Exception as e:
            print(f"[CORVUS Screen] Parse error: {e} — raw: {raw[:200]}")
            return None

    async def analyze_all(self) -> list[dict]:
        """Analyze all monitors sequentially."""
        results = []
        for i in range(self._monitor_count):
            ctx = await self.analyze(i)
            if ctx:
                results.append({**ctx, "monitor_index": i})
        return results

    def get_frame_b64(self, monitor_index: int = 0) -> Optional[str]:
        """Get a raw frame for sending to frontend."""
        return self._capture_monitor(monitor_index)

    @property
    def available(self) -> bool:
        return self._available

    @property
    def monitor_count(self) -> int:
        return self._monitor_count

    @property
    def last_context(self) -> Optional[dict]:
        return self._last_context


screen = ScreenReader()

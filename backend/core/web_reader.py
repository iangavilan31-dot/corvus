"""
CORVUS Web Reader — reads, summarizes, and extracts structured data
from web pages using browser automation + vision/LLM.
"""
import re
import asyncio
from dataclasses import dataclass, field
from typing import Optional

from .authority import ActionRequest, ActionResult


@dataclass
class PageSummary:
    url: str
    title: str
    summary: str
    key_points: list[str]
    tasks_found: list[dict]   # {title, due_date, priority}
    screenshot_b64: Optional[str] = None


class WebReader:
    def __init__(self):
        self._pilot = None
        self._llm_fn = None

    def set_llm(self, fn):
        self._llm_fn = fn

    async def _get_pilot(self):
        if not self._pilot:
            from .browser_pilot import browser_pilot
            self._pilot = browser_pilot
            if not self._pilot.is_open:
                await self._pilot.start()
        return self._pilot

    async def search(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')
        query = re.sub(r'\b(search (for|google|web for)?|look up|google)\b\s*', '', text, flags=re.I).strip()

        pilot = await self._get_pilot()
        result = await pilot.execute(f'search {query}')

        summary = ''
        if self._llm_fn and result.screenshot_b64:
            try:
                from .router import router
                summary = await router.vision(
                    result.screenshot_b64,
                    f"What are the top 3-5 results for '{query}'? "
                    "List them as: '1. [Title] — [brief description]'"
                )
            except Exception:
                summary = f'Search results loaded for: {query}'

        return ActionResult(
            success=result.success,
            action_type=action.action_type,
            description=action.description,
            output=summary or f'Searched: {query}',
            data={'screenshot': result.screenshot_b64, 'url': result.url, 'query': query},
        )

    async def summarize_current_page(self, action: ActionRequest) -> ActionResult:
        pilot = await self._get_pilot()
        screenshot_result = await pilot.execute('screenshot')

        if not screenshot_result.screenshot_b64:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='No browser page open to summarize.',
            )

        summary = ''
        if self._llm_fn:
            try:
                from .router import router
                summary = await router.vision(
                    screenshot_result.screenshot_b64,
                    "Summarize what this web page is about in 2-3 sentences. "
                    "Then list 3-5 key points if available. "
                    "Format: SUMMARY: [summary]\n\nKEY POINTS:\n- [point 1]\n- [point 2]"
                )
            except Exception:
                summary = 'Could not analyze page content.'

        return ActionResult(
            success=True,
            action_type=action.action_type,
            description=action.description,
            output=summary,
            data={'screenshot': screenshot_result.screenshot_b64, 'url': screenshot_result.url},
        )

    async def describe_screen(self, action: ActionRequest) -> ActionResult:
        """Describe what's currently on screen via vision."""
        try:
            from .screen import screen
            ctx = await screen.analyze(0)
        except Exception:
            ctx = None

        if ctx:
            output = (
                f"Active: {ctx.get('active_app', 'unknown')}\n"
                f"Task: {ctx.get('current_task', 'unclear')}\n"
                f"Summary: {ctx.get('content_summary', '')}"
            )
        else:
            output = 'Screen analysis unavailable — screen reader not initialized.'

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description, output=output,
        )

    async def extract_tasks(self, action: ActionRequest) -> ActionResult:
        """Extract due dates, assignments, and tasks from the current page."""
        pilot = await self._get_pilot()
        screenshot_result = await pilot.execute('screenshot')

        if not screenshot_result.screenshot_b64:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='No browser page open.',
            )

        tasks_text = ''
        if self._llm_fn:
            try:
                from .router import router
                tasks_text = await router.vision(
                    screenshot_result.screenshot_b64,
                    "Extract ALL tasks, assignments, due dates, and deadlines visible on this page. "
                    "For each item include: title, due date (if visible), and priority (if indicated). "
                    "Format as a numbered list. If nothing found, say 'No tasks found.'"
                )
            except Exception:
                tasks_text = 'Could not extract tasks — try zooming in on the task list.'

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=tasks_text or 'No tasks found on this page.',
            data={'screenshot': screenshot_result.screenshot_b64},
        )

    async def read_article(self, url: str) -> Optional[str]:
        """Navigate to URL and return summarized article text."""
        pilot = await self._get_pilot()
        nav_result = await pilot.execute(f'go to {url}')
        if not nav_result.success:
            return None
        await asyncio.sleep(1)
        screenshot = await pilot.execute('screenshot')
        if not screenshot.screenshot_b64 or not self._llm_fn:
            return None
        try:
            from .router import router
            return await router.vision(
                screenshot.screenshot_b64,
                "Summarize this article in 3-5 sentences. Focus on the main argument and key facts."
            )
        except Exception:
            return None


web_reader = WebReader()

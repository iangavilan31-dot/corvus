import asyncio
import base64
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

try:
    from playwright.async_api import async_playwright, Browser, Page, BrowserContext
    _PW_AVAILABLE = True
except ImportError:
    _PW_AVAILABLE = False

MAX_SCREENSHOT_WIDTH = 1280


@dataclass
class BrowserAction:
    intent: str
    action_taken: str
    url: str
    screenshot_b64: Optional[str]
    success: bool
    error: str = ''
    timestamp: float = field(default_factory=time.time)


# Map of voice/text phrases → playwright action patterns
ACTION_PATTERNS = [
    (re.compile(r'\bgo to\b|\bopen\b|\bnavigate to\b|\bvisit\b', re.I), 'navigate'),
    (re.compile(r'\bclick\b|\bpress\b|\btap\b', re.I), 'click'),
    (re.compile(r'\btype\b|\benter\b|\bfill\b|\bwrite\b', re.I), 'type'),
    (re.compile(r'\bscroll down\b', re.I), 'scroll_down'),
    (re.compile(r'\bscroll up\b', re.I), 'scroll_up'),
    (re.compile(r'\bback\b|\bgo back\b', re.I), 'back'),
    (re.compile(r'\bforward\b|\bgo forward\b', re.I), 'forward'),
    (re.compile(r'\brefresh\b|\breload\b', re.I), 'reload'),
    (re.compile(r'\bscreenshot\b|\bwhat do you see\b|\bwhat.s on screen\b', re.I), 'screenshot'),
    (re.compile(r'\bclose tab\b|\bclose browser\b', re.I), 'close'),
    (re.compile(r'\bsearch\b|\blook up\b|\bfind\b', re.I), 'search'),
]

URL_RE = re.compile(
    r'(https?://[^\s]+|www\.[^\s]+|[a-zA-Z0-9-]+\.(com|org|net|io|dev|ai|co)[^\s]*)',
    re.I
)

QUOTED_RE = re.compile(r'["“”]([^""“”]+)["“”]')


class BrowserPilot:
    def __init__(self):
        self._pw = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._on_action: Optional[Callable] = None
        self._running = False

    @property
    def available(self) -> bool:
        return _PW_AVAILABLE

    @property
    def is_open(self) -> bool:
        return self._page is not None

    def set_callbacks(self, on_action: Callable):
        self._on_action = on_action

    async def start(self):
        if not _PW_AVAILABLE:
            return
        if self._running:
            return
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=False,
            args=['--start-maximized'],
        )
        self._context = await self._browser.new_context(
            viewport={'width': 1280, 'height': 800},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        )
        self._page = await self._context.new_page()
        self._running = True
        await self._page.goto('about:blank')

    async def stop(self):
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = None
        self._context = None
        self._page = None
        self._running = False

    async def execute(self, intent: str) -> BrowserAction:
        if not _PW_AVAILABLE:
            return BrowserAction(
                intent=intent, action_taken='unavailable',
                url='', screenshot_b64=None, success=False,
                error='Playwright not installed. Run: pip install playwright && playwright install chromium',
            )

        if not self._running:
            await self.start()

        action_type = self._classify(intent)
        url = self._page.url if self._page else ''

        try:
            action_desc, screenshot = await self._dispatch(action_type, intent)
            result = BrowserAction(
                intent=intent,
                action_taken=action_desc,
                url=self._page.url if self._page else url,
                screenshot_b64=screenshot,
                success=True,
            )
        except Exception as e:
            screenshot = await self._screenshot()
            result = BrowserAction(
                intent=intent, action_taken=action_type,
                url=self._page.url if self._page else url,
                screenshot_b64=screenshot, success=False,
                error=str(e),
            )

        if self._on_action:
            await self._on_action(result)
        return result

    def _classify(self, intent: str) -> str:
        for pattern, action in ACTION_PATTERNS:
            if pattern.search(intent):
                return action
        return 'screenshot'

    async def _dispatch(self, action: str, intent: str) -> tuple[str, Optional[str]]:
        page = self._page

        if action == 'navigate':
            m = URL_RE.search(intent)
            if m:
                url = m.group(0)
                if not url.startswith('http'):
                    url = 'https://' + url
            else:
                words = intent.lower().split()
                for skip in ('go', 'to', 'open', 'navigate', 'visit'):
                    words = [w for w in words if w != skip]
                query = '+'.join(words[:5])
                url = f'https://www.google.com/search?q={query}'
            await page.goto(url, wait_until='domcontentloaded', timeout=15000)
            await asyncio.sleep(0.5)
            return f'Navigated to {page.url}', await self._screenshot()

        if action == 'click':
            quoted = QUOTED_RE.search(intent)
            if quoted:
                text = quoted.group(1)
                elem = page.get_by_text(text, exact=False).first
                await elem.click(timeout=5000)
                return f'Clicked "{text}"', await self._screenshot()
            await page.mouse.click(640, 400)
            return 'Clicked center of page', await self._screenshot()

        if action == 'type':
            quoted = QUOTED_RE.search(intent)
            text_to_type = quoted.group(1) if quoted else re.sub(
                r'\b(type|enter|fill|write)\b\s*', '', intent, flags=re.I
            ).strip()
            await page.keyboard.type(text_to_type)
            return f'Typed: {text_to_type}', await self._screenshot()

        if action == 'scroll_down':
            await page.evaluate('window.scrollBy(0, 600)')
            return 'Scrolled down', await self._screenshot()

        if action == 'scroll_up':
            await page.evaluate('window.scrollBy(0, -600)')
            return 'Scrolled up', await self._screenshot()

        if action == 'back':
            await page.go_back()
            return 'Navigated back', await self._screenshot()

        if action == 'forward':
            await page.go_forward()
            return 'Navigated forward', await self._screenshot()

        if action == 'reload':
            await page.reload()
            return 'Page reloaded', await self._screenshot()

        if action == 'search':
            quoted = QUOTED_RE.search(intent)
            query = quoted.group(1) if quoted else re.sub(
                r'\b(search|look up|find)\b\s*', '', intent, flags=re.I
            ).strip()
            url = f'https://www.google.com/search?q={query.replace(" ", "+")}'
            await page.goto(url, wait_until='domcontentloaded', timeout=15000)
            return f'Searched: {query}', await self._screenshot()

        if action == 'close':
            await self.stop()
            return 'Browser closed', None

        # default: screenshot
        return f'Screenshot of {page.url}', await self._screenshot()

    async def _screenshot(self) -> Optional[str]:
        if not self._page:
            return None
        try:
            png = await self._page.screenshot(
                full_page=False, type='jpeg', quality=70
            )
            return base64.b64encode(png).decode()
        except Exception:
            return None

    def format_for_brain(self, result: BrowserAction) -> str:
        status = 'succeeded' if result.success else f'failed: {result.error}'
        return (
            f"Browser action '{result.intent}' {status}. "
            f"Action taken: {result.action_taken}. Current URL: {result.url}"
        )

    async def move_to_monitor(self, monitor_index: int = 1) -> str:
        """Move the active browser window to a specific monitor using win32."""
        try:
            import win32gui
            import win32con
            import screeninfo

            monitors = screeninfo.get_monitors()
            if monitor_index >= len(monitors):
                return f"Monitor {monitor_index} not found ({len(monitors)} monitors detected)."

            mon = monitors[monitor_index]
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return "No foreground window found."

            win32gui.SetWindowPos(
                hwnd, win32con.HWND_TOP,
                mon.x, mon.y, mon.width, mon.height,
                win32con.SWP_SHOWWINDOW,
            )
            return f"Window moved to monitor {monitor_index} ({mon.width}x{mon.height} at {mon.x},{mon.y})."
        except ImportError as e:
            return f"Window control unavailable: {e}. Install: pip install pywin32 screeninfo"
        except Exception as e:
            return f"Move failed: {e}"


browser_pilot = BrowserPilot()

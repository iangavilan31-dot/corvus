"""
CORVUS Clipboard Intelligence — passively watches the clipboard.

When content is copied:
  - GitHub URL → fetches issue/PR summary
  - Code snippet → offers explanation or critique
  - Math expression → computes it
  - Plain URL → extracts title + summary
  - Color hex → identifies + matches to design profile
  - Phone/email → silently notes contact
  - General text → classifies and offers relevant action

Runs as a background asyncio task. Zero interaction required.
"""

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Callable

try:
    import pyperclip
    CLIPBOARD_AVAILABLE = True
except ImportError:
    CLIPBOARD_AVAILABLE = False


GITHUB_ISSUE_RE = re.compile(r'https?://github\.com/([^/]+)/([^/]+)/(issues|pull)/(\d+)')
GITHUB_REPO_RE  = re.compile(r'https?://github\.com/([^/]+)/([^/]+)/?$')
HEX_COLOR_RE    = re.compile(r'#([0-9a-fA-F]{3,8})\b')
URL_RE          = re.compile(r'https?://[^\s]{10,}')
MATH_RE         = re.compile(r'^[\d\s\+\-\*\/\^\(\)\.\%=]+$')
CODE_HINTS      = ['def ', 'function ', 'import ', 'class ', '#!/', 'const ', 'let ', 'var ', '  return ', '<div', '```']


@dataclass
class ClipboardEvent:
    content: str
    content_type: str       # 'github_issue', 'github_pr', 'url', 'code', 'color', 'math', 'text'
    summary: str = ''
    action_hint: str = ''
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    metadata: dict = field(default_factory=dict)


class ClipboardMonitor:
    POLL_MIN   = 1.2    # fast poll right after a change
    POLL_MAX   = 8.0    # slow poll when nothing has changed for a while
    POLL_STEP  = 0.4    # grow interval by this amount each idle cycle
    MAX_CONTENT_LENGTH = 4000

    def __init__(self):
        self._last_content = ''
        self._last_type = ''
        self._llm_fn: Optional[Callable] = None
        self._vision_fn: Optional[Callable] = None
        self._on_event: Optional[Callable] = None
        self._running = False
        self._cooldown = 0.0     # timestamp of last dispatch
        self._poll_interval = self.POLL_MIN

    @property
    def available(self) -> bool:
        return CLIPBOARD_AVAILABLE

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_vision(self, fn: Callable):
        self._vision_fn = fn

    def set_callback(self, on_event: Callable):
        self._on_event = on_event

    async def run(self):
        if not CLIPBOARD_AVAILABLE:
            print("[Clipboard] pyperclip not installed — clipboard monitoring disabled")
            return
        self._running = True
        print("[Clipboard] Monitor active")
        while self._running:
            try:
                content = pyperclip.paste()
                if content and content != self._last_content and len(content) <= self.MAX_CONTENT_LENGTH:
                    self._last_content = content
                    self._poll_interval = self.POLL_MIN   # reset to fast on change
                    now = time.time()
                    if now - self._cooldown > 2.0:
                        self._cooldown = now
                        asyncio.create_task(self._process(content))
                else:
                    # Backoff when idle
                    self._poll_interval = min(self._poll_interval + self.POLL_STEP, self.POLL_MAX)
            except Exception:
                pass
            await asyncio.sleep(self._poll_interval)

    def stop(self):
        self._running = False

    async def _process(self, content: str):
        event = await self._classify(content)
        if event and self._on_event:
            await self._on_event(event)

    async def _classify(self, content: str) -> Optional[ClipboardEvent]:
        content_stripped = content.strip()

        # GitHub issue/PR
        m = GITHUB_ISSUE_RE.search(content_stripped)
        if m:
            kind = 'github_issue' if m.group(3) == 'issues' else 'github_pr'
            number = m.group(4)
            repo = f"{m.group(1)}/{m.group(2)}"
            summary = await self._fetch_github(m.group(0), repo, number, m.group(3))
            return ClipboardEvent(
                content=content_stripped,
                content_type=kind,
                summary=summary,
                action_hint=f"#{number} in {repo}",
                metadata={'url': m.group(0), 'repo': repo, 'number': number},
            )

        # Hex color
        m = HEX_COLOR_RE.search(content_stripped)
        if m and len(content_stripped) <= 10:
            hex_val = '#' + m.group(1)
            label = self._name_color(hex_val)
            return ClipboardEvent(
                content=hex_val,
                content_type='color',
                summary=label,
                action_hint="Color identified",
                metadata={'hex': hex_val},
            )

        # Math expression
        if MATH_RE.match(content_stripped) and len(content_stripped) <= 80:
            result = self._eval_math(content_stripped)
            if result is not None:
                return ClipboardEvent(
                    content=content_stripped,
                    content_type='math',
                    summary=f"= {result}",
                    action_hint="Calculated",
                    metadata={'result': result},
                )

        # Code
        if any(hint in content for hint in CODE_HINTS) and len(content) > 40:
            lang = self._detect_language(content)
            snippet = content_stripped[:200]
            summary = await self._explain_code(snippet, lang) if self._llm_fn else f"{lang} code snippet"
            return ClipboardEvent(
                content=content_stripped[:500],
                content_type='code',
                summary=summary,
                action_hint="Ask CORVUS to explain or critique",
                metadata={'language': lang},
            )

        # URL (not GitHub)
        if URL_RE.match(content_stripped) and len(content_stripped) < 300:
            title = await self._fetch_url_title(content_stripped) if self._llm_fn else content_stripped[:60]
            return ClipboardEvent(
                content=content_stripped,
                content_type='url',
                summary=title,
                action_hint="Say 'read this' to summarize",
                metadata={'url': content_stripped},
            )

        # Plain text with meaningful length
        if len(content_stripped) > 80 and '\n' not in content_stripped[:20]:
            return ClipboardEvent(
                content=content_stripped[:300],
                content_type='text',
                summary=content_stripped[:80] + ('…' if len(content_stripped) > 80 else ''),
                action_hint="Copied to clipboard",
            )

        return None

    async def _fetch_github(self, url: str, repo: str, number: str, kind: str) -> str:
        if not self._llm_fn:
            return f"GitHub {kind[:-1]} #{number} in {repo}"
        try:
            import httpx
            api_url = f"https://api.github.com/repos/{repo}/{kind}/{number}"
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(api_url, headers={'Accept': 'application/vnd.github.v3+json'})
                if resp.status_code == 200:
                    data = resp.json()
                    title = data.get('title', '')
                    state = data.get('state', '')
                    body = (data.get('body') or '')[:300]
                    return f"[{state.upper()}] {title} — {body[:100]}…"
        except Exception:
            pass
        return f"{repo}#{number}"

    async def _explain_code(self, snippet: str, lang: str) -> str:
        if not self._llm_fn:
            return f"{lang} code"
        prompt = f"One sentence: what does this {lang} code do? No preamble.\n\n{snippet}"
        try:
            return (await self._llm_fn(prompt)).strip()[:120]
        except Exception:
            return f"{lang} code snippet"

    async def _fetch_url_title(self, url: str) -> str:
        if not self._llm_fn:
            return url[:60]
        try:
            import httpx
            async with httpx.AsyncClient(timeout=6.0, follow_redirects=True) as client:
                resp = await client.get(url, headers={'User-Agent': 'Mozilla/5.0'})
                html = resp.text[:2000]
                m = re.search(r'<title[^>]*>([^<]+)</title>', html, re.IGNORECASE)
                if m:
                    return m.group(1).strip()[:80]
        except Exception:
            pass
        return url[:60]

    def _eval_math(self, expr: str) -> Optional[str]:
        try:
            safe = expr.replace('^', '**')
            result = eval(safe, {"__builtins__": {}})
            return str(round(result, 6)) if isinstance(result, float) else str(result)
        except Exception:
            return None

    def _detect_language(self, code: str) -> str:
        if re.search(r'\bdef \w+\(|import \w+|from \w+ import', code):
            return 'Python'
        if re.search(r'\bfunction\b|\bconst\b|\blet\b|\bvar\b|\b=>\b', code):
            return 'JavaScript/TypeScript'
        if re.search(r'<\w+[^>]*>.*</\w+>', code, re.DOTALL):
            return 'HTML'
        if re.search(r'\{[^{}]+:\s*[^{}]+\}', code):
            return 'CSS/JSON'
        if re.search(r'\b(public|private|void|class)\b', code):
            return 'Java/C#'
        return 'code'

    def _name_color(self, hex_val: str) -> str:
        color_names = {
            '#000000': 'Pure black', '#ffffff': 'Pure white',
            '#ff0000': 'Red', '#00ff00': 'Lime green', '#0000ff': 'Blue',
            '#ffff00': 'Yellow', '#ff00ff': 'Magenta', '#00ffff': 'Cyan',
            '#00d4ff': 'CORVUS cyan', '#ff6b00': 'CORVUS orange',
            '#00ff88': 'CORVUS green', '#ff3355': 'CORVUS red',
        }
        normalized = hex_val.lower()
        if normalized in color_names:
            return color_names[normalized]
        return f"Color {hex_val}"


clipboard_monitor = ClipboardMonitor()

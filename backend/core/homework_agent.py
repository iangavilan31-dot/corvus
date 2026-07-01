"""
CORVUS Homework Agent — automated homework completion across multiple platforms.

Scrapes Dwight Englewood portal (de.myschoolapp.com) → follows assignments
to Google Classroom / VHL Central → fills in answers → reports what completed.

Platforms supported:
  - Dwight Englewood portal   (assignment list hub)
  - Google Classroom          (text / short-answer assignments)
  - VHL Central               (Spanish: fill-in, multiple choice, true/false)
"""
import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Callable

try:
    from playwright.async_api import async_playwright, Page, BrowserContext, Browser
    _PW_AVAILABLE = True
except ImportError:
    _PW_AVAILABLE = False

from .router import router as ai
from .config import settings


# ── Data models ───────────────────────────────────────────────────────────────

@dataclass
class AssignmentItem:
    title: str
    subject: str = ''
    due_date: str = ''
    url: str = ''
    platform: str = 'unknown'
    status: str = 'pending'      # pending | completed | failed | skipped
    notes: str = ''
    answer_preview: str = ''     # first 150 chars of what was written


@dataclass
class HomeworkReport:
    completed: list[AssignmentItem] = field(default_factory=list)
    failed: list[AssignmentItem] = field(default_factory=list)
    skipped: list[AssignmentItem] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)
    log: list[str] = field(default_factory=list)

    @property
    def total_attempted(self) -> int:
        return len(self.completed) + len(self.failed)

    def to_dict(self) -> dict:
        return {
            'completed': [vars(a) for a in self.completed],
            'failed': [vars(a) for a in self.failed],
            'skipped': [vars(a) for a in self.skipped],
            'total_attempted': self.total_attempted,
            'log': self.log,
            'timestamp': datetime.fromtimestamp(self.timestamp).isoformat(),
        }

    def summary(self) -> str:
        lines = [
            f"Homework run — {datetime.fromtimestamp(self.timestamp).strftime('%Y-%m-%d %H:%M')}",
            f"Completed: {len(self.completed)}  |  Failed: {len(self.failed)}  |  Skipped: {len(self.skipped)}",
        ]
        for a in self.completed:
            lines.append(f"  [DONE]    {a.title}  ({a.platform})")
        for a in self.failed:
            lines.append(f"  [FAILED]  {a.title}  — {a.notes}")
        for a in self.skipped:
            lines.append(f"  [SKIP]    {a.title}  — {a.notes}")
        return '\n'.join(lines)


# ── Platform detection ────────────────────────────────────────────────────────

def _detect_platform(url: str) -> str:
    u = url.lower()
    if 'classroom.google.com' in u:
        return 'google_classroom'
    if 'vhlcentral.com' in u:
        return 'vhl_central'
    if 'myschoolapp.com' in u:
        return 'de_portal'
    return 'unknown'


# ── Homework Agent ────────────────────────────────────────────────────────────

class HomeworkAgent:
    def __init__(self):
        self._running = False
        self._last_report: Optional[HomeworkReport] = None
        self._on_progress: Optional[Callable] = None
        self._pw = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._google_logged_in = False

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_report(self) -> Optional[HomeworkReport]:
        return self._last_report

    def set_callbacks(self, on_progress: Optional[Callable] = None):
        self._on_progress = on_progress

    async def _log(self, report: HomeworkReport, msg: str):
        print(f"[HomeworkAgent] {msg}")
        report.log.append(msg)
        if self._on_progress:
            try:
                await self._on_progress(msg)
            except Exception:
                pass

    # ── Browser lifecycle ──────────────────────────────────────────────────────

    @property
    def _profile_dir(self) -> str:
        import os
        d = os.path.join(os.path.expanduser("~"), "Documents", "CORVUS", "hw_browser_profile")
        os.makedirs(d, exist_ok=True)
        return d

    async def _start_browser(self):
        self._pw = await async_playwright().start()
        # Persistent context: cookies/sessions are saved to disk.
        # First run = user logs in manually. Every run after = already signed in.
        self._context = await self._pw.chromium.launch_persistent_context(
            self._profile_dir,
            headless=False,
            args=['--start-maximized', '--disable-blink-features=AutomationControlled'],
            viewport={'width': 1280, 'height': 900},
            user_agent=(
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/124.0.0.0 Safari/537.36'
            ),
        )
        self._browser = None  # not used with persistent context
        self._google_logged_in = False

    async def _stop_browser(self):
        if self._context:
            await self._context.close()
        if self._pw:
            await self._pw.stop()
        self._browser = None
        self._context = None
        self._pw = None

    async def _new_page(self) -> 'Page':
        if not self._context:
            raise RuntimeError("Browser not started")
        return await self._context.new_page()

    # ── Main entry point ───────────────────────────────────────────────────────

    async def run(self) -> HomeworkReport:
        report = HomeworkReport()

        if not _PW_AVAILABLE:
            report.failed.append(AssignmentItem(
                title='Setup',
                notes='Playwright not installed. Run: pip install playwright && playwright install chromium',
                status='failed',
            ))
            return report

        if self._running:
            report.failed.append(AssignmentItem(
                title='Already running',
                notes='Homework agent is already running. Wait for it to finish.',
                status='failed',
            ))
            return report

        self._running = True
        self._last_report = report

        try:
            await self._start_browser()
            await self._log(report, "Browser started. Establishing Google session...")

            await self._ensure_google_login(report)

            assignments = await self._scrape_de_portal(report)
            await self._log(report, f"Found {len(assignments)} open assignment(s).")

            if not assignments:
                await self._log(report, "No assignments found. Nothing to do.")
                return report

            for item in assignments:
                await self._log(report, f"Working on: {item.title} [{item.platform}]")
                try:
                    success = await self._process_assignment(item, report)
                    if item.status == 'skipped':
                        report.skipped.append(item)
                    elif success:
                        item.status = 'completed'
                        report.completed.append(item)
                    else:
                        item.status = 'failed'
                        report.failed.append(item)
                except Exception as e:
                    item.status = 'failed'
                    item.notes = str(e)[:200]
                    report.failed.append(item)
                    await self._log(report, f"Error on '{item.title}': {e}")

        except Exception as e:
            await self._log(report, f"Fatal agent error: {e}")
            report.failed.append(AssignmentItem(
                title='Agent error',
                notes=str(e)[:300],
                status='failed',
            ))
        finally:
            await self._stop_browser()
            self._running = False

        await self._log(report, report.summary())
        return report

    # ── DE Portal ─────────────────────────────────────────────────────────────

    async def _scrape_de_portal(self, report: HomeworkReport) -> list[AssignmentItem]:
        page = await self._new_page()
        assignments: list[AssignmentItem] = []

        try:
            await page.goto('https://de.myschoolapp.com', wait_until='domcontentloaded', timeout=20000)
            await asyncio.sleep(2)

            # If redirected to Google OAuth (common for school SSO), handle it
            if 'accounts.google.com' in page.url or 'de.myschoolapp.com' not in page.url:
                await self._de_login(page, report)
                await asyncio.sleep(3)

            await self._log(report, "Navigating to Assignment Center...")
            navigated = False

            # Try clicking the Assignment Center nav link
            for text in ('Assignment Center', 'Assignments', 'Assignment'):
                try:
                    link = page.get_by_text(text, exact=False).first
                    if await link.is_visible(timeout=2000):
                        await link.click()
                        await asyncio.sleep(2)
                        navigated = True
                        break
                except Exception:
                    continue

            if not navigated:
                await page.goto(
                    'https://de.myschoolapp.com/lms-assignment/assignment-center',
                    wait_until='domcontentloaded', timeout=15000,
                )
                await asyncio.sleep(2)

            assignments = await self._extract_assignments(page, report)

        except Exception as e:
            await self._log(report, f"DE Portal error: {e}")
        finally:
            await page.close()

        return assignments

    async def _ensure_google_login(self, report: HomeworkReport):
        """
        Check if Google is already signed in (persistent profile).
        If not, open classroom.google.com and wait up to 90 seconds
        for the user to log in manually in the browser window.
        After the first manual login the session is saved forever.
        """
        page = await self._new_page()
        try:
            await page.goto('https://classroom.google.com', wait_until='domcontentloaded', timeout=20000)
            await asyncio.sleep(2)

            # Already signed in — classroom loads directly
            if 'classroom.google.com' in page.url and 'accounts.google.com' not in page.url:
                await self._log(report, "Google session active. Proceeding.")
                self._google_logged_in = True
                return

            # Not signed in — wait for manual login
            await self._log(
                report,
                "Not signed in yet. Please log into Google in the browser window. "
                "Waiting up to 90 seconds..."
            )
            for _ in range(90):
                await asyncio.sleep(1)
                url = page.url
                if 'classroom.google.com' in url and 'accounts.google.com' not in url:
                    await self._log(report, "Google login detected. Continuing.")
                    self._google_logged_in = True
                    return

            raise RuntimeError(
                "Timed out waiting for Google login. "
                "Please sign in within 90 seconds of starting the agent."
            )
        finally:
            await page.close()

    async def _de_login(self, page: 'Page', report: HomeworkReport):
        """
        DE portal uses Google SSO. Since we have a Google session already,
        we just click through any account-chooser or consent screens.
        """
        await self._log(report, "Clicking through DE portal Google SSO...")

        for _ in range(15):
            await asyncio.sleep(1.5)
            url = page.url

            # Success — back on DE portal
            if 'de.myschoolapp.com' in url and 'accounts.google.com' not in url:
                return

            # Account chooser — click the school account
            try:
                acct = page.get_by_text(settings.google_email or 'igavilan', exact=False).first
                if await acct.is_visible(timeout=1000):
                    await acct.click()
                    continue
            except Exception:
                pass

            # Consent / Allow screen
            try:
                allow_btn = page.get_by_role(
                    'button', name=re.compile(r'Allow|Continue|Accept', re.I)
                ).first
                if await allow_btn.is_visible(timeout=1000):
                    await allow_btn.click()
                    continue
            except Exception:
                pass

    async def _extract_assignments(self, page: 'Page', report: HomeworkReport) -> list[AssignmentItem]:
        """Pull open assignments from the DE Assignment Center page."""
        assignments: list[AssignmentItem] = []

        # Grab all anchor elements on the page
        raw_links = await page.evaluate('''() =>
            Array.from(document.querySelectorAll("a[href]")).map(el => ({
                text: el.textContent.trim().slice(0, 200).replace(/\\s+/g, " "),
                href: el.href || ""
            })).filter(el => el.text.length > 3 && el.href.startsWith("http"))
        ''')

        # Also try to grab structured assignment rows
        structured = await page.evaluate('''() => {
            const rows = document.querySelectorAll(
                "[class*=assignment], [class*=task], [class*=hw], [class*=Activity], tr"
            );
            return Array.from(rows).slice(0, 60).map(r => ({
                text: r.textContent.trim().slice(0, 300).replace(/\\s+/g, " "),
                href: (r.querySelector("a[href]") || {}).href || ""
            })).filter(r => r.text.length > 5);
        }''')

        combined = raw_links + structured
        if not combined:
            await self._log(report, "No link elements found on Assignment Center page.")
            return assignments

        # Ask LLM to identify real assignments
        sample = json.dumps(combined[:50], indent=None)
        prompt = (
            "You are looking at DOM elements scraped from a school assignment center page. "
            "Identify which elements represent actual homework assignments the student must complete. "
            "Return a JSON array only, no other text. Each item must have:\n"
            '  "title": string (assignment name),\n'
            '  "url": string (direct link to the assignment),\n'
            '  "subject": string (class name, guess from title/context if not explicit),\n'
            '  "due_date": string (if visible, else "")\n'
            "Skip navigation links, profile links, calendar items, and UI chrome.\n\n"
            f"Elements:\n{sample}"
        )

        try:
            raw_llm = await ai.complete(prompt, max_tokens=1000)
            json_match = re.search(r'\[[\s\S]*\]', raw_llm)
            if json_match:
                parsed = json.loads(json_match.group(0))
                for item in parsed:
                    url = str(item.get('url', ''))
                    if not url.startswith('http'):
                        continue
                    assignments.append(AssignmentItem(
                        title=str(item.get('title', 'Unknown'))[:200],
                        subject=str(item.get('subject', '')),
                        due_date=str(item.get('due_date', '')),
                        url=url,
                        platform=_detect_platform(url),
                    ))
        except Exception as e:
            await self._log(report, f"LLM assignment parse failed ({e}), using fallback selector.")
            # Fallback: grab links that point to known platforms
            for el in raw_links:
                href = el.get('href', '')
                if any(p in href for p in ('classroom.google.com', 'vhlcentral.com')):
                    assignments.append(AssignmentItem(
                        title=el.get('text', href)[:100],
                        url=href,
                        platform=_detect_platform(href),
                    ))

        return assignments

    # ── Assignment dispatcher ──────────────────────────────────────────────────

    async def _process_assignment(self, item: AssignmentItem, report: HomeworkReport) -> bool:
        page = await self._new_page()
        try:
            if item.platform == 'google_classroom':
                return await self._handle_google_classroom(item, page, report)
            elif item.platform == 'vhl_central':
                return await self._handle_vhl_central(item, page, report)
            else:
                item.status = 'skipped'
                item.notes = f"Platform '{item.platform}' not yet supported"
                return False
        finally:
            await page.close()

    # ── Google Classroom ───────────────────────────────────────────────────────

    async def _handle_google_classroom(
        self, item: AssignmentItem, page: 'Page', report: HomeworkReport
    ) -> bool:
        await page.goto(item.url, wait_until='domcontentloaded', timeout=20000)
        await asyncio.sleep(2)

        # If somehow still hitting a login wall, handle it
        if 'accounts.google.com' in page.url:
            await self._de_login(page, report)
            await asyncio.sleep(2)

        # Wait for assignment content
        await page.wait_for_load_state('networkidle', timeout=10000)

        # Read assignment body text
        assignment_text = await page.evaluate('''() => {
            const candidates = [
                document.querySelector("[data-assignment-description]"),
                document.querySelector("[class*=description]"),
                document.querySelector("[class*=assignment]"),
                document.querySelector("article"),
                document.querySelector("main"),
            ];
            for (const el of candidates) {
                if (el && el.textContent.trim().length > 30) {
                    return el.textContent.trim().slice(0, 3000);
                }
            }
            return document.body.innerText.trim().slice(0, 3000);
        }''')

        if not assignment_text or len(assignment_text) < 15:
            item.notes = 'Could not read assignment content from Google Classroom'
            return False

        # Generate answer
        subject_prefix = f"Subject: {item.subject}. " if item.subject else ""
        answer = await ai.complete(
            f"{subject_prefix}Assignment title: {item.title}\n\n"
            f"Assignment content:\n{assignment_text[:1800]}\n\n"
            "Write a complete, well-structured answer for this assignment. "
            "Be thorough and accurate. Use proper formatting where needed.",
            max_tokens=900,
        )

        if not answer or len(answer) < 5:
            item.notes = 'LLM returned empty answer'
            return False

        item.answer_preview = answer[:150].replace('\n', ' ')

        # Detect assignment type and fill in
        filled = await self._fill_gc_assignment(page, answer, assignment_text)
        if not filled:
            item.notes = 'Could not locate an answer field to fill in'
            return False

        # Attempt to turn in
        turned_in = await self._gc_turn_in(page)
        if not turned_in:
            item.notes = 'Filled answer — turn in manually (submit button not found)'

        return True

    async def _fill_gc_assignment(self, page: 'Page', answer: str, context: str) -> bool:
        """Detect and fill the correct input type in a GC assignment."""
        selectors_priority = [
            'textarea',
            '[contenteditable="true"]',
            '[role="textbox"]',
            'input[type="text"]:not([aria-hidden="true"])',
        ]
        for sel in selectors_priority:
            try:
                el = page.locator(sel).first
                if await el.is_visible(timeout=2000):
                    await el.click()
                    await asyncio.sleep(0.3)
                    # Clear existing content
                    await el.select_all() if hasattr(el, 'select_all') else None
                    await page.keyboard.press('Control+a')
                    await el.fill(answer)
                    await asyncio.sleep(0.5)
                    return True
            except Exception:
                continue

        # Fallback: try clicking any visible text area then typing
        try:
            await page.click('textarea, [contenteditable="true"]', timeout=3000)
            await page.keyboard.press('Control+a')
            await page.keyboard.type(answer, delay=10)
            return True
        except Exception:
            return False

    async def _gc_turn_in(self, page: 'Page') -> bool:
        """Click Turn in and confirm the dialog."""
        for turn_in_text in ('Turn in', 'Submit', 'Hand in'):
            try:
                btn = page.get_by_role('button', name=re.compile(turn_in_text, re.I)).first
                if await btn.is_visible(timeout=2000):
                    await btn.click()
                    await asyncio.sleep(1)
                    # Confirm dialog
                    for confirm_text in ('Turn in', 'Confirm', 'Submit', 'Yes'):
                        try:
                            confirm_btn = page.get_by_role(
                                'button', name=re.compile(confirm_text, re.I)
                            ).first
                            if await confirm_btn.is_visible(timeout=1500):
                                await confirm_btn.click()
                                await asyncio.sleep(1)
                                return True
                        except Exception:
                            continue
                    return True  # Clicked turn in even if confirm not found
            except Exception:
                continue
        return False

    # ── VHL Central ───────────────────────────────────────────────────────────

    async def _handle_vhl_central(
        self, item: AssignmentItem, page: 'Page', report: HomeworkReport
    ) -> bool:
        vhl_email = settings.vhl_email
        vhl_password = settings.vhl_password

        await page.goto(
            item.url or 'https://www.vhlcentral.com',
            wait_until='domcontentloaded', timeout=20000,
        )
        await asyncio.sleep(2)

        # Log in if needed
        if any(p in page.url for p in ('login', 'signin', 'vhlcentral.com/#')):
            if not vhl_email or not vhl_password:
                item.notes = 'VHL credentials not set — add VHL_EMAIL and VHL_PASSWORD to .env'
                item.status = 'skipped'
                return False
            await self._vhl_login(page, vhl_email, vhl_password, report)
            await asyncio.sleep(2)
            # Go back to the specific assignment if we got redirected to dashboard
            if item.url and 'vhlcentral.com' in item.url and page.url != item.url:
                await page.goto(item.url, wait_until='domcontentloaded', timeout=15000)
                await asyncio.sleep(2)

        completed = await self._run_vhl_activity(page, item, report)
        return completed > 0

    async def _vhl_login(
        self, page: 'Page', email: str, password: str, report: HomeworkReport
    ):
        await self._log(report, "Logging into VHL Central...")
        try:
            user_input = page.locator(
                'input[name="username"], input[type="email"], input[id*="user"], input[placeholder*="Username"]'
            ).first
            await user_input.fill(email, timeout=6000)

            pw_input = page.locator('input[type="password"]').first
            await pw_input.fill(password, timeout=6000)

            await page.keyboard.press('Enter')
            await asyncio.sleep(3)
        except Exception as e:
            raise RuntimeError(f"VHL login failed: {e}")

    async def _run_vhl_activity(
        self, page: 'Page', item: AssignmentItem, report: HomeworkReport
    ) -> int:
        """Work through all exercises in a VHL activity. Returns count completed."""
        completed = 0
        max_exercises = 40  # safety cap

        for i in range(max_exercises):
            await asyncio.sleep(0.5)
            page_text = await page.evaluate('() => document.body.innerText.slice(0, 4000)')

            # Detect if we're done
            if await self._vhl_is_done(page):
                await self._log(report, f"VHL activity complete after {completed} exercise(s).")
                break

            ex_type = await self._vhl_exercise_type(page)
            await self._log(report, f"  VHL exercise {i+1}: type={ex_type}")

            if ex_type == 'fill_blank':
                ok = await self._vhl_fill_blanks(page, page_text, item.subject)
            elif ex_type == 'multiple_choice':
                ok = await self._vhl_multiple_choice(page, page_text, item.subject)
            elif ex_type == 'true_false':
                ok = await self._vhl_true_false(page, page_text, item.subject)
            elif ex_type == 'matching':
                ok = await self._vhl_matching(page, page_text, item.subject)
            else:
                ok = False
                item.notes = (item.notes + f' | exercise {i+1} type unknown ({ex_type})').lstrip(' | ')

            if ok:
                completed += 1

            # Advance to next exercise
            advanced = await self._vhl_next(page)
            if not advanced:
                break

        if completed > 0:
            item.notes = f"Completed {completed} VHL exercise(s)" + (
                f" ({item.notes})" if item.notes else ""
            )
        return completed

    async def _vhl_is_done(self, page: 'Page') -> bool:
        try:
            text = await page.evaluate('() => document.body.innerText')
            done_signals = [
                'activity complete', 'all done', 'you have completed',
                'felicitaciones', 'bien hecho', 'activity finished',
            ]
            return any(sig in text.lower() for sig in done_signals)
        except Exception:
            return False

    async def _vhl_exercise_type(self, page: 'Page') -> str:
        try:
            return await page.evaluate('''() => {
                if (document.querySelector('input[type="text"]:not([readonly]):not([disabled])'))
                    return "fill_blank";
                const radios = document.querySelectorAll('input[type="radio"]');
                if (radios.length > 0) {
                    const labels = Array.from(document.querySelectorAll("label")).map(l => l.textContent.toLowerCase());
                    if (labels.some(l => l.includes("verdadero") || l.includes("falso") || l.includes("true") || l.includes("false")))
                        return "true_false";
                    return "multiple_choice";
                }
                if (document.querySelector("select")) return "matching";
                if (document.querySelector('[class*="drag"], [draggable="true"]')) return "matching";
                return "unknown";
            }''')
        except Exception:
            return 'unknown'

    async def _vhl_fill_blanks(self, page: 'Page', page_text: str, subject: str) -> bool:
        inputs = page.locator('input[type="text"]:not([readonly]):not([disabled])')
        count = await inputs.count()
        if count == 0:
            return False

        for i in range(min(count, 15)):
            try:
                inp = inputs.nth(i)
                if not await inp.is_visible(timeout=1000):
                    continue
                placeholder = (await inp.get_attribute('placeholder')) or ''
                answer = await ai.complete(
                    f"Spanish language exercise. Context:\n{page_text[:1000]}\n\n"
                    f"Fill in blank #{i+1} (placeholder hint: '{placeholder}'). "
                    "Reply with ONLY the exact Spanish word or conjugated verb form to enter. "
                    "No punctuation unless the blank requires it. No explanation.",
                    max_tokens=15,
                )
                answer = answer.strip().strip('"\'').split('\n')[0].strip()
                await inp.fill(answer)
                await asyncio.sleep(0.2)
            except Exception:
                continue

        return True

    async def _vhl_multiple_choice(self, page: 'Page', page_text: str, subject: str) -> bool:
        try:
            options_data = await page.evaluate('''() => {
                return Array.from(document.querySelectorAll('input[type="radio"]'))
                    .map((r, i) => {
                        const lbl = document.querySelector(`label[for="${r.id}"]`);
                        return { idx: i, id: r.id, label: lbl ? lbl.textContent.trim() : "" };
                    });
            }''')
            if not options_data:
                return False

            options_str = '\n'.join(f"{o['idx']}: {o['label']}" for o in options_data)
            choice = await ai.complete(
                f"Spanish multiple choice question.\nContext:\n{page_text[:800]}\n\n"
                f"Options:\n{options_str}\n\n"
                "Reply with ONLY the number (0-based index) of the correct answer.",
                max_tokens=5,
            )
            idx_match = re.search(r'\d+', choice)
            if not idx_match:
                return False

            idx = int(idx_match.group(0))
            idx = min(idx, len(options_data) - 1)
            radio_id = options_data[idx]['id']
            await page.locator(f'#{radio_id}').click(timeout=3000)
            return True
        except Exception:
            return False

    async def _vhl_true_false(self, page: 'Page', page_text: str, subject: str) -> bool:
        try:
            answer = await ai.complete(
                f"Spanish exercise — True/False question.\nContext:\n{page_text[:600]}\n\n"
                "Reply with ONLY 'true' or 'false' (or 'verdadero' / 'falso').",
                max_tokens=5,
            )
            answer = answer.strip().lower()
            is_true = answer in ('true', 'verdadero', 'cierto', 'sí', 'si', 'yes')

            # Find the correct radio button
            radios = await page.evaluate('''() =>
                Array.from(document.querySelectorAll("input[type=radio]"))
                    .map((r, i) => {
                        const lbl = document.querySelector(`label[for="${r.id}"]`);
                        return { idx: i, id: r.id, label: (lbl ? lbl.textContent : "").toLowerCase() };
                    })
            ''')
            for r in radios:
                lbl = r['label']
                if is_true and any(w in lbl for w in ('true', 'verdadero', 'cierto')):
                    await page.locator(f"#{r['id']}").click(timeout=3000)
                    return True
                if not is_true and any(w in lbl for w in ('false', 'falso', 'incorrecto')):
                    await page.locator(f"#{r['id']}").click(timeout=3000)
                    return True
        except Exception:
            pass
        return False

    async def _vhl_matching(self, page: 'Page', page_text: str, subject: str) -> bool:
        """Handle dropdown-based matching exercises."""
        try:
            selects = page.locator('select')
            count = await selects.count()
            if count == 0:
                return False

            for i in range(min(count, 10)):
                sel = selects.nth(i)
                options = await sel.evaluate(
                    'el => Array.from(el.options).map((o, i) => ({idx: i, text: o.text, val: o.value}))'
                )
                if len(options) < 2:
                    continue
                answer = await ai.complete(
                    f"Spanish matching exercise.\nPage context:\n{page_text[:600]}\n\n"
                    f"Dropdown #{i+1} options:\n"
                    + '\n'.join(f"{o['idx']}: {o['text']}" for o in options)
                    + "\n\nReply with ONLY the number of the correct option.",
                    max_tokens=5,
                )
                idx_match = re.search(r'\d+', answer)
                if idx_match:
                    idx = min(int(idx_match.group(0)), len(options) - 1)
                    await sel.select_option(index=idx)
                    await asyncio.sleep(0.2)
            return True
        except Exception:
            return False

    async def _vhl_next(self, page: 'Page') -> bool:
        """Click Check/Next/Submit to advance to the next VHL screen."""
        # First try Check (verifies current answers)
        for text in ('Check', 'Verificar', 'Comprobar'):
            try:
                btn = page.get_by_text(text, exact=False).first
                if await btn.is_visible(timeout=800):
                    await btn.click()
                    await asyncio.sleep(1)
                    break
            except Exception:
                continue

        # Then try Next/Continue
        for text in ('Next', 'Continue', 'Siguiente', 'Continuar', '›', '→', '>'):
            try:
                btn = page.get_by_text(text, exact=False).first
                if await btn.is_visible(timeout=800):
                    await btn.click()
                    await asyncio.sleep(1.2)
                    return True
            except Exception:
                continue

        # Try next arrow buttons
        try:
            arrow = page.locator('[class*="next"], [aria-label*="next"], [aria-label*="Next"]').first
            if await arrow.is_visible(timeout=800):
                await arrow.click()
                await asyncio.sleep(1.2)
                return True
        except Exception:
            pass

        return False


homework_agent = HomeworkAgent()

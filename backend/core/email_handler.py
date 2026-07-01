"""
CORVUS Email & Calendar Handler — browser-automated email and calendar
via Gmail/Outlook web. Writes in Ian's voice. Never speaks passwords.
Never sends without explicit command. Never stores credentials.
"""
import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Optional

from .authority import ActionRequest, ActionResult


@dataclass
class EmailDraft:
    to: str = ''
    subject: str = ''
    body: str = ''
    service: str = 'gmail'     # 'gmail' | 'outlook'
    created_at: float = field(default_factory=time.time)

    def preview(self) -> str:
        return (
            f"TO: {self.to or '(not set)'}\n"
            f"SUBJECT: {self.subject or '(not set)'}\n"
            f"---\n{self.body[:400]}"
        )


class EmailHandler:
    def __init__(self):
        self._draft: Optional[EmailDraft] = None
        self._pilot = None
        self._llm_fn = None
        self._style_engine = None

    def set_llm(self, fn):
        self._llm_fn = fn

    def set_style_engine(self, engine):
        self._style_engine = engine

    async def _get_pilot(self):
        if not self._pilot:
            from .browser_pilot import browser_pilot
            self._pilot = browser_pilot
            if not self._pilot.is_open:
                await self._pilot.start()
        return self._pilot

    # ── Read inbox ─────────────────────────────────────────────────────────────

    async def read_inbox(self, action: ActionRequest) -> ActionResult:
        pilot = await self._get_pilot()

        service = self._detect_service(action.data.get('original_text', ''))
        url = 'https://mail.google.com' if service == 'gmail' else 'https://outlook.live.com/mail'

        nav_result = await pilot.execute(f'go to {url}')
        if not nav_result.success:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error=f'Could not open {service}: {nav_result.error}',
                data={'screenshot': nav_result.screenshot_b64},
            )

        await asyncio.sleep(2)
        page_result = await pilot.execute('screenshot')

        summary = ''
        if self._llm_fn and page_result.screenshot_b64:
            try:
                from .router import router
                summary = await router.vision(
                    page_result.screenshot_b64,
                    "List the first 5 visible emails: sender, subject, and one-word status (unread/read). "
                    "Format: '1. [Sender] — [Subject] ([status])'"
                )
            except Exception:
                summary = 'Could not read email list — screen may require login.'

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=summary or 'Opened inbox.',
            data={'screenshot': page_result.screenshot_b64, 'service': service},
        )

    # ── Draft email ────────────────────────────────────────────────────────────

    async def draft(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')
        to = self._extract_recipient(text)
        subject = self._extract_subject(text)
        body = await self._write_body(text, to)

        self._draft = EmailDraft(to=to, subject=subject, body=body)
        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=self._draft.preview(),
            data={'draft': {
                'to': to, 'subject': subject, 'body': body,
            }},
        )

    async def draft_reply(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')
        body = await self._write_body(text, '', reply=True)
        self._draft = EmailDraft(body=body)
        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=f"Reply drafted:\n\n{body[:400]}",
            data={'draft': {'body': body}},
        )

    # ── Send email ─────────────────────────────────────────────────────────────

    async def send(self, action: ActionRequest) -> ActionResult:
        """Send the current draft via Gmail web."""
        text = action.data.get('original_text', '')

        # If no draft exists, create one from the command
        if not self._draft:
            draft_action = ActionRequest(
                action_type='draft_email',
                description='Auto-draft',
                level=action.level,
                reversible=True,
                data=action.data,
            )
            await self.draft(draft_action)

        if not self._draft or not self._draft.to:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='No recipient specified. Draft an email first.',
            )

        pilot = await self._get_pilot()

        # Navigate to Gmail compose
        await pilot.execute('go to https://mail.google.com')
        await asyncio.sleep(2)

        compose_result = await pilot.execute('click compose')
        await asyncio.sleep(1)

        if self._draft.to:
            await pilot.execute(f'click To field')
            await pilot.execute(f'type "{self._draft.to}"')
            await asyncio.sleep(0.5)

        if self._draft.subject:
            await pilot.execute('click subject field')
            await pilot.execute(f'type "{self._draft.subject}"')

        if self._draft.body:
            await pilot.execute('click message body')
            await pilot.execute(f'type "{self._draft.body[:2000]}"')

        final_screenshot = await pilot.execute('screenshot')

        # NOTE: We do NOT click send automatically here.
        # The COMMIT level action was confirmed by the user, but the send
        # button click in the browser is shown to the user for final review.
        # To actually send: user says "click send" as a separate ACT command.

        sent_draft = self._draft
        self._draft = None

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=f"Email composed in Gmail. Review and click Send to deliver. "
                   f"To: {sent_draft.to} — Subject: {sent_draft.subject}",
            data={
                'screenshot': final_screenshot.screenshot_b64,
                'to': sent_draft.to,
                'subject': sent_draft.subject,
            },
        )

    # ── Login assist ───────────────────────────────────────────────────────────

    async def assist_login(self, action: ActionRequest) -> ActionResult:
        """
        Navigate to a login page. User fills credentials themselves.
        CORVUS never enters passwords.
        """
        text = action.data.get('original_text', '')
        url_match = re.search(r'\b(?:https?://)?(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]{2,})', text, re.I)

        if url_match:
            url = url_match.group(0)
            if not url.startswith('http'):
                url = 'https://' + url
        else:
            # Try to infer from service name
            service_map = {
                'gmail': 'https://mail.google.com',
                'google': 'https://accounts.google.com',
                'github': 'https://github.com/login',
                'netflix': 'https://netflix.com/login',
                'twitter': 'https://twitter.com/login',
                'x': 'https://x.com/login',
                'linkedin': 'https://linkedin.com/login',
                'outlook': 'https://outlook.live.com',
                'microsoft': 'https://login.microsoft.com',
            }
            service = next((k for k in service_map if k in text.lower()), None)
            url = service_map.get(service, '') if service else ''

        if not url:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='Could not determine login URL. Please specify the service.',
            )

        pilot = await self._get_pilot()
        result = await pilot.execute(f'go to {url}')

        return ActionResult(
            success=result.success,
            action_type=action.action_type,
            description=action.description,
            output=f"Login page opened: {url}. Please enter your credentials — I will not handle passwords.",
            data={'screenshot': result.screenshot_b64, 'url': url},
        )

    # ── Calendar ───────────────────────────────────────────────────────────────

    async def check_calendar(self, action: ActionRequest) -> ActionResult:
        pilot = await self._get_pilot()
        result = await pilot.execute('go to https://calendar.google.com')
        await asyncio.sleep(2)
        screenshot = await pilot.execute('screenshot')

        summary = ''
        if self._llm_fn and screenshot.screenshot_b64:
            try:
                from .router import router
                summary = await router.vision(
                    screenshot.screenshot_b64,
                    "List all visible calendar events for today and tomorrow. "
                    "Include time and title. Format: '[time] [event title]'"
                )
            except Exception:
                summary = 'Calendar opened. May require login.'

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=summary or 'Calendar opened.',
            data={'screenshot': screenshot.screenshot_b64},
        )

    async def create_event(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')
        title = self._extract_event_title(text)
        time_str = self._extract_time(text)

        pilot = await self._get_pilot()
        await pilot.execute('go to https://calendar.google.com')
        await asyncio.sleep(2)
        await pilot.execute('click create')
        await asyncio.sleep(1)

        if title:
            await pilot.execute(f'type "{title}"')

        screenshot = await pilot.execute('screenshot')

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=f"Creating event: '{title}' — {time_str or 'time not specified'}. "
                   f"Review details and click Save.",
            data={'screenshot': screenshot.screenshot_b64, 'title': title, 'time': time_str},
        )

    # ── Helpers ────────────────────────────────────────────────────────────────

    def get_draft(self) -> Optional[EmailDraft]:
        return self._draft

    def clear_draft(self):
        self._draft = None

    async def _write_body(self, intent: str, recipient: str, reply: bool = False) -> str:
        if not self._llm_fn:
            return f"[Email body for: {intent}]"

        style_ctx = ''
        if self._style_engine and self._style_engine.has_samples:
            style_ctx = self._style_engine._build_style_description()

        email_type = "a reply to an email" if reply else "an email"
        recipient_line = ("Recipient: " + recipient) if recipient else ""
        style_line = ("Writing style:\n" + style_ctx) if style_ctx else "Keep it natural and direct."
        prompt = (
            f"Write {email_type} based on this instruction: {intent}\n"
            f"{recipient_line}\n"
            f"{style_line}\n\n"
            "Rules: no filler phrases, no 'I hope this email finds you well', match Ian's voice. "
            "Output ONLY the email body, no subject line."
        )

        try:
            return await self._llm_fn(prompt)
        except Exception:
            return f"Hi,\n\n[Email about: {intent}]\n\nBest"

    def _extract_recipient(self, text: str) -> str:
        email_match = re.search(r'\b[\w.+-]+@[\w-]+\.\w+\b', text)
        if email_match:
            return email_match.group()
        person_match = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', text)
        if person_match:
            return person_match.group(1)
        return ''

    def _extract_subject(self, text: str) -> str:
        about_match = re.search(r'\babout\s+(.{5,60})(?:\.|,|$)', text, re.I)
        if about_match:
            return about_match.group(1).strip()
        re_match = re.search(r'\bregarding\s+(.{5,60})(?:\.|,|$)', text, re.I)
        if re_match:
            return re_match.group(1).strip()
        return 'Follow-up'

    def _extract_event_title(self, text: str) -> str:
        for prefix in ['schedule', 'create', 'add', 'book', 'set up']:
            m = re.search(rf'\b{prefix}\s+(?:a\s+)?(.{{3,60}})(?:\s+(?:on|at|for|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d))', text, re.I)
            if m:
                return m.group(1).strip()
        return text[:40]

    def _extract_time(self, text: str) -> str:
        time_patterns = [
            r'\b(?:at\s+)?(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b',
            r'\b(tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b',
            r'\b(next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week))\b',
            r'\b(today|tonight)\b',
        ]
        for p in time_patterns:
            m = re.search(p, text, re.I)
            if m:
                return m.group(1)
        return ''

    def _detect_service(self, text: str) -> str:
        if any(w in text.lower() for w in ['outlook', 'microsoft', 'hotmail']):
            return 'outlook'
        return 'gmail'


email_handler = EmailHandler()

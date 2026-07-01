"""
CORVUS Action Executor — classifies user intent into action requests
and routes them through the authority gate to the right handler.

Intent → ActionRequest → AuthorityGate → Handler → Result
"""
import re
from dataclasses import dataclass
from typing import Optional

from .authority import ActionRequest, ActionResult, AuthorityLevel, authority


# ── Action classification patterns ────────────────────────────────────────────

@dataclass
class ActionPattern:
    action_type: str
    patterns: list[str]
    level: AuthorityLevel
    reversible: bool
    description_template: str


_PATTERNS: list[ActionPattern] = [

    # ── OBSERVE (Level 0) ─────────────────────────────────────────────────────
    ActionPattern(
        action_type='read_screen',
        patterns=[r'\bwhat.?s on (my |the )?screen\b', r'\bread (the |my )?screen\b', r'\bwhat do you see\b'],
        level=AuthorityLevel.OBSERVE, reversible=True,
        description_template='Read and summarize current screen',
    ),
    ActionPattern(
        action_type='summarize_page',
        patterns=[r'\bsummariz(e|ing)\b.*\bpage\b', r'\bwhat.?s (this|the) page about\b', r'\bexplain (this|the) page\b'],
        level=AuthorityLevel.OBSERVE, reversible=True,
        description_template='Summarize current web page',
    ),
    ActionPattern(
        action_type='read_email',
        patterns=[r'\bread (my |the )?(email|mail|inbox)\b', r'\bcheck (my )?(email|inbox)\b', r'\bany (new )?emails\b'],
        level=AuthorityLevel.OBSERVE, reversible=True,
        description_template='Read and summarize email inbox',
    ),
    ActionPattern(
        action_type='check_calendar',
        patterns=[r'\bcheck (my )?(calendar|schedule)\b', r'\bwhat.?s (on |my )?(schedule|calendar)\b', r'\bdo i have (any )?(meetings|events)\b'],
        level=AuthorityLevel.OBSERVE, reversible=True,
        description_template='Check calendar and upcoming events',
    ),

    # ── DRAFT (Level 2) ───────────────────────────────────────────────────────
    ActionPattern(
        action_type='draft_email',
        patterns=[r'\bdraft (an?|the) email\b', r'\bwrite (an?|the) email\b', r'\bcompose (an?|the) email\b', r'\bwrite (to|an email to)\b'],
        level=AuthorityLevel.DRAFT, reversible=True,
        description_template='Draft email',
    ),
    ActionPattern(
        action_type='draft_reply',
        patterns=[r'\breply (to|this)\b', r'\bwrite a reply\b', r'\bdraft a reply\b'],
        level=AuthorityLevel.DRAFT, reversible=True,
        description_template='Draft email reply',
    ),

    # ── ACT (Level 3) ─────────────────────────────────────────────────────────
    ActionPattern(
        action_type='open_app',
        patterns=[r'\bopen\b.{0,30}\b(app|application|program|chrome|firefox|vscode|code|word|excel|spotify|slack|discord|notepad|terminal|explorer)\b',
                  r'\blaunch\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Open application',
    ),
    ActionPattern(
        action_type='open_website',
        patterns=[r'\bgo to\b.{0,60}\b\.(com|org|net|io|dev|ai|co|edu)\b',
                  r'\bopen\b.{0,30}\b\.(com|org|net|io|dev)\b',
                  r'\bnavigate to\b', r'\bbrowse to\b', r'\bvisit\b.{0,30}\b\.(com|org)\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Open website',
    ),
    ActionPattern(
        action_type='search_web',
        patterns=[r'\bsearch (for|the web for|google)\b', r'\blook up\b', r'\bgoogle\b.{2,40}'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Search the web',
    ),
    ActionPattern(
        action_type='fill_form',
        patterns=[r'\bfill (in |out )?(the |this )?form\b', r'\bcomplete (the |this )?form\b', r'\bfill (in |out )?the fields\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Fill out form',
    ),
    ActionPattern(
        action_type='click_element',
        patterns=[r'\bclick (the |on )?\b', r'\bpress (the )?\b', r'\btap (the )?\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Click element',
    ),
    ActionPattern(
        action_type='organize_files',
        patterns=[r'\borganize (my |the )?files\b', r'\bclean up (my |the )?(downloads|desktop|folder)\b', r'\bmove .{2,40} to\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Organize files',
    ),
    ActionPattern(
        action_type='read_and_extract',
        patterns=[r'\bextract (due dates?|deadlines?|assignments?|tasks?)\b', r'\bwhat.?s due\b', r'\bfind (the )?(deadline|due date)\b'],
        level=AuthorityLevel.ACT, reversible=True,
        description_template='Extract tasks and due dates from page',
    ),

    # ── COMMIT (Level 4) ──────────────────────────────────────────────────────
    ActionPattern(
        action_type='send_email',
        patterns=[r'\bsend (the |this |that )?(email|message|mail)\b', r'\bsend it\b', r'\bgo ahead and send\b'],
        level=AuthorityLevel.COMMIT, reversible=False,
        description_template='Send email',
    ),
    ActionPattern(
        action_type='create_event',
        patterns=[r'\b(create|add|schedule|book) (a |an )?(meeting|event|appointment|reminder|call)\b',
                  r'\bput (it |that )?on (my |the )?calendar\b',
                  r'\bschedule (it|that|this) for\b'],
        level=AuthorityLevel.COMMIT, reversible=False,
        description_template='Create calendar event',
    ),
    ActionPattern(
        action_type='submit_form',
        patterns=[r'\bsubmit (the |this |that )?form\b', r'\bsubmit it\b', r'\bhit submit\b'],
        level=AuthorityLevel.COMMIT, reversible=False,
        description_template='Submit form',
    ),
    ActionPattern(
        action_type='login',
        patterns=[r'\blog (me )?in\b', r'\bsign (me )?in\b', r'\bopen .{2,40} and log in\b'],
        level=AuthorityLevel.COMMIT, reversible=True,
        description_template='Log into account',
    ),

    # ── SENSITIVE (Level 5) ───────────────────────────────────────────────────
    ActionPattern(
        action_type='delete_files',
        patterns=[r'\bdelete\b.{1,40}\bfiles?\b', r'\bpermanently (delete|remove)\b', r'\bremove .{2,40} forever\b'],
        level=AuthorityLevel.SENSITIVE, reversible=False,
        description_template='Delete files',
    ),
    ActionPattern(
        action_type='change_account_settings',
        patterns=[r'\bchange (my )?(password|account settings|security settings|two.factor|2fa)\b'],
        level=AuthorityLevel.SENSITIVE, reversible=False,
        description_template='Change account security settings',
    ),
]

_COMPILED: list[tuple[ActionPattern, list[re.Pattern]]] = [
    (ap, [re.compile(p, re.IGNORECASE) for p in ap.patterns])
    for ap in _PATTERNS
]


def classify_action(text: str) -> Optional[ActionRequest]:
    """
    Parse user text and return an ActionRequest if it matches an action pattern.
    Returns None if this is a conversational input, not an action.
    """
    for ap, compiled in _COMPILED:
        for pattern in compiled:
            if pattern.search(text):
                # Extract target from text for better description
                description = _build_description(ap, text)
                return ActionRequest(
                    action_type=ap.action_type,
                    description=description,
                    level=ap.level,
                    reversible=ap.reversible,
                    data={'original_text': text},
                )
    return None


def _build_description(ap: ActionPattern, text: str) -> str:
    """Build a human-readable description from the action pattern and input text."""
    base = ap.description_template

    # Try to extract target (email address, app name, website, etc.)
    email_match = re.search(r'\b[\w.+-]+@[\w-]+\.\w+\b', text)
    url_match = re.search(r'\b(?:https?://)?(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]{2,}[^\s]*)', text, re.I)
    quoted_match = re.search(r'"([^"]+)"|\'([^\']+)\'', text)
    person_match = re.search(r'\bto\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b', text)
    app_names = ['chrome', 'firefox', 'vscode', 'code', 'slack', 'discord', 'spotify', 'terminal', 'explorer', 'notepad', 'word', 'excel']
    app_match = next((a for a in app_names if a in text.lower()), None)

    if ap.action_type == 'send_email' and email_match:
        return f"Send email to {email_match.group()}"
    if ap.action_type in ('draft_email', 'send_email') and person_match:
        return f"{base} to {person_match.group(1)}"
    if ap.action_type == 'open_website' and url_match:
        return f"Open {url_match.group(1)}"
    if ap.action_type == 'open_app' and app_match:
        return f"Open {app_match.capitalize()}"
    if ap.action_type == 'search_web':
        query = re.sub(r'\b(search (for|google)?|look up|google)\b\s*', '', text, flags=re.I).strip()
        return f"Search: {query[:60]}"
    if quoted_match:
        target = quoted_match.group(1) or quoted_match.group(2)
        return f"{base}: {target[:60]}"

    return base


# ── Action routing ─────────────────────────────────────────────────────────────

async def route_action(action: ActionRequest) -> ActionResult:
    """Route an approved action to the right handler."""
    from .app_controller import app_controller
    from .email_handler import email_handler
    from .web_reader import web_reader
    from .browser_pilot import browser_pilot

    handler_map = {
        'open_app':          app_controller.open_app,
        'open_website':      app_controller.open_website,
        'search_web':        web_reader.search,
        'summarize_page':    web_reader.summarize_current_page,
        'read_screen':       web_reader.describe_screen,
        'read_and_extract':  web_reader.extract_tasks,
        'read_email':        email_handler.read_inbox,
        'draft_email':       email_handler.draft,
        'draft_reply':       email_handler.draft_reply,
        'send_email':        email_handler.send,
        'check_calendar':    email_handler.check_calendar,
        'create_event':      email_handler.create_event,
        'fill_form':         lambda a: browser_pilot.execute(a.data.get('original_text', '')),
        'click_element':     lambda a: browser_pilot.execute(a.data.get('original_text', '')),
        'submit_form':       lambda a: browser_pilot.execute('submit form'),
        'login':             email_handler.assist_login,
        'organize_files':    app_controller.organize_files,
        'delete_files':      app_controller.delete_files,
        'change_account_settings': lambda a: ActionResult(
            success=False,
            action_type=a.action_type,
            description=a.description,
            error='Account security changes must be done manually, sir. I will not touch security settings.',
        ),
    }

    handler = handler_map.get(action.action_type)
    if handler:
        try:
            result = await handler(action)
            return result if isinstance(result, ActionResult) else ActionResult(
                success=True,
                action_type=action.action_type,
                description=action.description,
                output=str(result),
            )
        except Exception as e:
            return ActionResult(
                success=False,
                action_type=action.action_type,
                description=action.description,
                error=str(e),
            )

    return ActionResult(
        success=False,
        action_type=action.action_type,
        description=action.description,
        error=f"No handler for action type: {action.action_type}",
    )

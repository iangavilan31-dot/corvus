"""
CORVUS App Controller — opens apps, websites, organizes files.
Uses subprocess/os.startfile for local apps, browser_pilot for web.
"""
import asyncio
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

from .authority import ActionRequest, ActionResult

# Map of common app names to Windows executables / commands
_APP_MAP: dict[str, list[str]] = {
    'chrome':      ['chrome.exe', r'C:\Program Files\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'],
    'firefox':     ['firefox.exe', r'C:\Program Files\Mozilla Firefox\firefox.exe'],
    'edge':        ['msedge.exe', r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'],
    'vscode':      ['code.exe', 'code'],
    'code':        ['code.exe', 'code'],
    'cursor':      ['cursor.exe'],
    'notepad':     ['notepad.exe'],
    'explorer':    ['explorer.exe'],
    'terminal':    ['wt.exe', 'cmd.exe'],
    'powershell':  ['pwsh.exe', 'powershell.exe'],
    'cmd':         ['cmd.exe'],
    'word':        ['WINWORD.EXE'],
    'excel':       ['EXCEL.EXE'],
    'powerpoint':  ['POWERPNT.EXE'],
    'outlook':     ['OUTLOOK.EXE'],
    'slack':       ['slack.exe', r'%LOCALAPPDATA%\slack\slack.exe'],
    'discord':     ['discord.exe', r'%LOCALAPPDATA%\Discord\app-*\Discord.exe'],
    'spotify':     ['spotify.exe', r'%APPDATA%\Spotify\Spotify.exe'],
    'obsidian':    ['obsidian.exe', r'%LOCALAPPDATA%\Obsidian\obsidian.exe'],
    'postman':     ['postman.exe'],
    'figma':       ['figma.exe'],
    'steam':       ['steam.exe', r'C:\Program Files (x86)\Steam\steam.exe'],
    'calculator':  ['calc.exe'],
    'paint':       ['mspaint.exe'],
    'vlc':         ['vlc.exe', r'C:\Program Files\VideoLAN\VLC\vlc.exe'],
}

# File extension → category for organize_files
_EXTENSION_MAP = {
    'images':    {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.bmp', '.ico', '.tiff'},
    'videos':    {'.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.webm'},
    'documents': {'.pdf', '.doc', '.docx', '.txt', '.md', '.odt', '.rtf', '.pages'},
    'audio':     {'.mp3', '.wav', '.aac', '.flac', '.ogg', '.m4a'},
    'archives':  {'.zip', '.rar', '.7z', '.tar', '.gz', '.bz2'},
    'code':      {'.py', '.js', '.ts', '.html', '.css', '.json', '.xml', '.yaml', '.toml', '.sh', '.bat'},
    'data':      {'.csv', '.xlsx', '.xls', '.json', '.db', '.sql'},
    'installers': {'.exe', '.msi', '.dmg', '.pkg'},
}


class AppController:
    def __init__(self):
        self._browser_pilot = None  # lazy import

    async def open_app(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '').lower()
        app_name = self._extract_app_name(text)

        if not app_name:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='Could not determine which app to open.',
            )

        candidates = _APP_MAP.get(app_name, [app_name + '.exe'])
        for candidate in candidates:
            candidate = os.path.expandvars(candidate)
            try:
                if os.path.isfile(candidate):
                    subprocess.Popen([candidate])
                    return ActionResult(
                        success=True, action_type=action.action_type,
                        description=action.description,
                        output=f'Opened {app_name.capitalize()}.',
                    )
                # Try launching by name (relies on PATH / app registration)
                subprocess.Popen(candidate, shell=True)
                await asyncio.sleep(0.5)
                return ActionResult(
                    success=True, action_type=action.action_type,
                    description=action.description,
                    output=f'Launched {candidate}.',
                )
            except Exception:
                continue

        # Last resort: use os.startfile or shell open
        try:
            os.startfile(app_name)
            return ActionResult(
                success=True, action_type=action.action_type,
                description=action.description,
                output=f'Opening {app_name}.',
            )
        except Exception as e:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error=f'Could not open {app_name}: {e}',
            )

    async def open_website(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')
        url_match = re.search(
            r'(?:https?://)?(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]{2,}[^\s]*)', text, re.I
        )
        if not url_match:
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='No URL found in command.',
            )
        url = url_match.group(0)
        if not url.startswith('http'):
            url = 'https://' + url

        pilot = await self._get_pilot()
        result = await pilot.execute(f'go to {url}')
        return ActionResult(
            success=result.success,
            action_type=action.action_type,
            description=action.description,
            output=f'Opened {url}',
            error=result.error,
            data={'screenshot': result.screenshot_b64, 'url': result.url},
        )

    async def organize_files(self, action: ActionRequest) -> ActionResult:
        text = action.data.get('original_text', '')

        # Find target directory
        dir_match = re.search(r'\b(downloads?|desktop|documents?|pictures?|videos?|music)\b', text, re.I)
        if dir_match:
            folder_map = {
                'downloads': Path.home() / 'Downloads',
                'download': Path.home() / 'Downloads',
                'desktop': Path.home() / 'Desktop',
                'documents': Path.home() / 'Documents',
                'document': Path.home() / 'Documents',
                'pictures': Path.home() / 'Pictures',
                'picture': Path.home() / 'Pictures',
                'videos': Path.home() / 'Videos',
                'video': Path.home() / 'Videos',
                'music': Path.home() / 'Music',
            }
            target_dir = folder_map.get(dir_match.group(1).lower())
        else:
            target_dir = Path.home() / 'Downloads'

        if not target_dir or not target_dir.is_dir():
            return ActionResult(
                success=False, action_type=action.action_type,
                description=action.description,
                error='Could not find target directory.',
            )

        moved = []
        errors = []

        for item in target_dir.iterdir():
            if item.is_file() and not item.name.startswith('.'):
                ext = item.suffix.lower()
                category = next(
                    (cat for cat, exts in _EXTENSION_MAP.items() if ext in exts), None
                )
                if category:
                    dest_dir = target_dir / category.capitalize()
                    dest_dir.mkdir(exist_ok=True)
                    dest = dest_dir / item.name
                    if not dest.exists():
                        try:
                            shutil.move(str(item), str(dest))
                            moved.append(item.name)
                        except Exception as e:
                            errors.append(f"{item.name}: {e}")

        summary = f"Organized {len(moved)} files in {target_dir.name}."
        if errors:
            summary += f" {len(errors)} errors."

        return ActionResult(
            success=True, action_type=action.action_type,
            description=action.description,
            output=summary,
            data={'moved': moved[:20], 'errors': errors[:5]},
        )

    async def delete_files(self, action: ActionRequest) -> ActionResult:
        # Safety: never silently delete. This should only be called after SENSITIVE confirmation.
        text = action.data.get('original_text', '')
        return ActionResult(
            success=False, action_type=action.action_type,
            description=action.description,
            error="File deletion requires you to select files manually, sir. I will not delete files programmatically.",
        )

    def _extract_app_name(self, text: str) -> Optional[str]:
        for app_name in _APP_MAP:
            if app_name in text:
                return app_name
        # Generic: "open X" → X
        m = re.search(r'\b(?:open|launch|start)\s+([a-zA-Z][\w\s]{0,20})', text, re.I)
        if m:
            return m.group(1).strip().lower().split()[0]
        return None

    async def _get_pilot(self):
        if not self._browser_pilot:
            from .browser_pilot import browser_pilot
            self._browser_pilot = browser_pilot
            if not self._browser_pilot.is_open:
                await self._browser_pilot.start()
        return self._browser_pilot


app_controller = AppController()

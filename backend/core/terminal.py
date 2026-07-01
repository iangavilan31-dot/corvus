import asyncio
import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

TIMEOUT_SECONDS = 30
MAX_OUTPUT_CHARS = 4000

# Commands that require user confirmation
DESTRUCTIVE_PATTERNS = [
    r'\brm\s+(-[^\s]*f|-[^\s]*r)',  # rm with -f or -r flags
    r'\bdel\s+/[fFsSpPqQ]',
    r'\bformat\b',
    r'\brmdir\s+/s',
    r'\bdd\s+if=',
    r'\bmkfs\b',
    r'\bfdisk\b',
    r'\bdiskpart\b',
    r'\bgit\s+reset\s+--hard',
    r'\bgit\s+clean\s+-[^\s]*f',
    r'\bgit\s+push\s+.*--force',
    r'\bdrop\s+table\b',
    r'\btruncate\b',
    r'\bdelete\s+from\b',
    r'\bnpm\s+publish\b',
]

# Patterns that suggest a terminal command in user text
COMMAND_PREFIXES = [
    r'^\s*(git|npm|pip|python|node|yarn|cargo|go|docker|kubectl)\s+\S',
    r'^\s*\.\/',
    r'^\s*[A-Za-z]:\\',
    r'^\s*ls\b',
    r'^\s*cd\s+\S',
    r'^\s*mkdir\b',
    r'^\s*cat\s+\S',
    r'^\s*echo\b',
    r'^\s*pwd\b',
    r'^\s*whoami\b',
    r'^\s*curl\s+\S',
    r'^\s*wget\s+\S',
    r'^\s*chmod\b',
    r'^\s*chown\b',
    r'^\s*mv\s+\S',
    r'^\s*cp\s+\S',
    r'^\s*type\s+\S',  # Windows cat
    r'^\s*dir\b',      # Windows ls
    r'^\s*ipconfig\b',
    r'^\s*ping\s+\S',
]

_CMD_RE = [re.compile(p, re.IGNORECASE) for p in COMMAND_PREFIXES]
_DEST_RE = [re.compile(p, re.IGNORECASE) for p in DESTRUCTIVE_PATTERNS]


@dataclass
class TerminalResult:
    command: str
    stdout: str
    stderr: str
    returncode: int
    duration: float
    working_dir: str
    blocked: bool = False
    requires_confirm: str = ''  # non-empty = destructive, holds message
    timestamp: float = field(default_factory=time.time)

    @property
    def success(self) -> bool:
        return self.returncode == 0 and not self.blocked

    @property
    def combined_output(self) -> str:
        parts = []
        if self.stdout.strip():
            parts.append(self.stdout.strip())
        if self.stderr.strip():
            parts.append(f"[stderr] {self.stderr.strip()}")
        return '\n'.join(parts) or '(no output)'


class VoiceTerminal:
    def __init__(self, workspace_path: Optional[str] = None):
        self._workspace = workspace_path
        self._history: list[TerminalResult] = []
        self._pending_confirm: Optional[str] = None
        self._on_output: Optional[Callable] = None
        self._on_confirm_request: Optional[Callable] = None

    @property
    def cwd(self) -> str:
        return self._workspace or os.getcwd()

    def set_workspace(self, path: str):
        if os.path.isdir(path):
            self._workspace = path

    def set_callbacks(self, on_output: Callable, on_confirm_request: Callable):
        self._on_output = on_output
        self._on_confirm_request = on_confirm_request

    def is_command(self, text: str) -> bool:
        """Detect if user text looks like a CLI command."""
        text = text.strip()
        if not text:
            return False
        for pattern in _CMD_RE:
            if pattern.match(text):
                return True
        return False

    def is_destructive(self, command: str) -> Optional[str]:
        """Return warning message if command is destructive, else None."""
        for pattern in _DEST_RE:
            if pattern.search(command):
                return f"Potentially destructive command detected: `{command.strip()}`"
        return None

    async def run(self, command: str, confirmed: bool = False) -> TerminalResult:
        command = command.strip()

        danger = self.is_destructive(command)
        if danger and not confirmed:
            result = TerminalResult(
                command=command, stdout='', stderr='',
                returncode=-1, duration=0, working_dir=self.cwd,
                requires_confirm=danger,
            )
            self._pending_confirm = command
            if self._on_confirm_request:
                await self._on_confirm_request(danger)
            return result

        self._pending_confirm = None
        start = time.time()

        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.cwd,
                env={**os.environ, 'TERM': 'xterm'},
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(
                    proc.communicate(), timeout=TIMEOUT_SECONDS
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.communicate()
                result = TerminalResult(
                    command=command, stdout='', stderr=f'Command timed out after {TIMEOUT_SECONDS}s',
                    returncode=-1, duration=TIMEOUT_SECONDS, working_dir=self.cwd,
                )
                self._history.append(result)
                return result

            stdout = stdout_b.decode('utf-8', errors='replace')[:MAX_OUTPUT_CHARS]
            stderr = stderr_b.decode('utf-8', errors='replace')[:MAX_OUTPUT_CHARS]
            duration = time.time() - start

            result = TerminalResult(
                command=command, stdout=stdout, stderr=stderr,
                returncode=proc.returncode or 0,
                duration=round(duration, 2),
                working_dir=self.cwd,
            )

        except FileNotFoundError:
            result = TerminalResult(
                command=command, stdout='',
                stderr=f"Command not found: {command.split()[0]}",
                returncode=127, duration=0, working_dir=self.cwd,
            )
        except Exception as e:
            result = TerminalResult(
                command=command, stdout='', stderr=str(e),
                returncode=1, duration=0, working_dir=self.cwd,
            )

        self._history.append(result)
        self._history = self._history[-50:]

        if self._on_output:
            await self._on_output(result)

        return result

    async def confirm_pending(self) -> Optional[TerminalResult]:
        if self._pending_confirm:
            return await self.run(self._pending_confirm, confirmed=True)
        return None

    def cancel_pending(self):
        self._pending_confirm = None

    @property
    def pending_confirm(self) -> Optional[str]:
        return self._pending_confirm

    @property
    def history(self) -> list[TerminalResult]:
        return self._history

    def format_for_brain(self, result: TerminalResult) -> str:
        status = 'succeeded' if result.success else f'failed (exit {result.returncode})'
        return (
            f"Terminal command `{result.command}` {status} in {result.duration}s.\n"
            f"Output:\n{result.combined_output}"
        )

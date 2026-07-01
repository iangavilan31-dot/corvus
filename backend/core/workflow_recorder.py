"""
CORVUS Workflow Recorder — records and replays action sequences.

Voice trigger: "CORVUS, record workflow" → starts recording
  - Captures: terminal commands, browser actions, file edits, voice intents
Voice trigger: "CORVUS, stop recording" / "save as [name]" → saves workflow
Voice trigger: "CORVUS, replay [name]" → runs the workflow

Workflows saved to ~/Documents/CORVUS/workflows/ as JSON.
Can be listed, named, tagged, and replayed with variable substitution.
"""

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable, Literal

WORKFLOWS_DIR = Path.home() / 'Documents' / 'CORVUS' / 'workflows'

ActionType = Literal['terminal', 'browser', 'voice', 'file_edit', 'wait', 'speak']


@dataclass
class WorkflowStep:
    step_type: ActionType
    payload: dict           # type-specific data
    description: str = ''
    timestamp: float = field(default_factory=time.time)
    duration_hint: float = 0.0   # expected execution time in seconds

    def to_dict(self) -> dict:
        return {
            'step_type': self.step_type,
            'payload': self.payload,
            'description': self.description,
            'timestamp': self.timestamp,
            'duration_hint': self.duration_hint,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'WorkflowStep':
        return cls(**d)


@dataclass
class Workflow:
    name: str
    steps: list[WorkflowStep]
    description: str = ''
    tags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    run_count: int = 0
    last_run: str = ''

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'description': self.description,
            'tags': self.tags,
            'steps': [s.to_dict() for s in self.steps],
            'created_at': self.created_at,
            'run_count': self.run_count,
            'last_run': self.last_run,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'Workflow':
        return cls(
            name=d['name'],
            description=d.get('description', ''),
            tags=d.get('tags', []),
            steps=[WorkflowStep.from_dict(s) for s in d.get('steps', [])],
            created_at=d.get('created_at', ''),
            run_count=d.get('run_count', 0),
            last_run=d.get('last_run', ''),
        )


class WorkflowRecorder:
    def __init__(self):
        self._recording = False
        self._current_steps: list[WorkflowStep] = []
        self._record_start: float = 0.0
        self._workflows: dict[str, Workflow] = {}
        self._terminal_fn: Optional[Callable] = None
        self._browser_fn: Optional[Callable] = None
        self._speak_fn: Optional[Callable] = None
        self._on_status: Optional[Callable] = None
        WORKFLOWS_DIR.mkdir(parents=True, exist_ok=True)
        self._load_all()

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def step_count(self) -> int:
        return len(self._current_steps)

    def set_terminal(self, fn: Callable):
        self._terminal_fn = fn

    def set_browser(self, fn: Callable):
        self._browser_fn = fn

    def set_speak(self, fn: Callable):
        self._speak_fn = fn

    def set_callback(self, on_status: Callable):
        self._on_status = on_status

    # ── Recording ──────────────────────────────────────────────────────────────

    def start_recording(self) -> str:
        self._recording = True
        self._current_steps = []
        self._record_start = time.time()
        return "Workflow recording started. I'll capture your next commands. Say 'save as [name]' when done."

    def record_terminal(self, command: str, success: bool = True):
        if not self._recording:
            return
        self._current_steps.append(WorkflowStep(
            step_type='terminal',
            payload={'command': command, 'expect_success': success},
            description=f"Run: {command[:60]}",
        ))

    def record_browser(self, intent: str):
        if not self._recording:
            return
        self._current_steps.append(WorkflowStep(
            step_type='browser',
            payload={'intent': intent},
            description=f"Browser: {intent[:60]}",
        ))

    def record_voice_intent(self, intent: str):
        if not self._recording:
            return
        self._current_steps.append(WorkflowStep(
            step_type='voice',
            payload={'intent': intent},
            description=f"CORVUS: {intent[:60]}",
        ))

    def record_speak(self, message: str):
        if not self._recording:
            return
        self._current_steps.append(WorkflowStep(
            step_type='speak',
            payload={'message': message},
            description=f"Speak: {message[:40]}",
        ))

    def add_wait(self, seconds: float, reason: str = ''):
        if not self._recording:
            return
        self._current_steps.append(WorkflowStep(
            step_type='wait',
            payload={'seconds': seconds, 'reason': reason},
            description=f"Wait {seconds}s — {reason}",
            duration_hint=seconds,
        ))

    def save_workflow(self, name: str, description: str = '', tags: list[str] = None) -> str:
        if not self._current_steps:
            self._recording = False
            return "No steps recorded."

        workflow = Workflow(
            name=name,
            description=description or f"Recorded {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            tags=tags or [],
            steps=self._current_steps[:],
        )
        self._workflows[name.lower()] = workflow
        self._save(workflow)
        step_count = len(self._current_steps)
        self._recording = False
        self._current_steps = []
        return f"Workflow '{name}' saved — {step_count} steps."

    def cancel_recording(self) -> str:
        self._recording = False
        self._current_steps = []
        return "Recording cancelled."

    # ── Replay ────────────────────────────────────────────────────────────────

    async def replay(self, name: str, variables: dict = None) -> dict:
        workflow = self._find(name)
        if not workflow:
            return {'success': False, 'error': f"Workflow '{name}' not found. Available: {', '.join(self._workflows.keys())}"}

        results = []
        errors = []
        workflow.run_count += 1
        workflow.last_run = datetime.now().isoformat()

        for i, step in enumerate(workflow.steps):
            try:
                result = await self._execute_step(step, variables or {})
                results.append({'step': i, 'type': step.step_type, 'success': True, 'result': str(result)[:100]})
            except Exception as e:
                errors.append({'step': i, 'type': step.step_type, 'error': str(e)})

        self._save(workflow)
        return {
            'success': len(errors) == 0,
            'steps_run': len(results),
            'errors': errors,
            'workflow_name': workflow.name,
        }

    async def _execute_step(self, step: WorkflowStep, variables: dict):
        payload = {k: self._substitute(v, variables) for k, v in step.payload.items() if isinstance(v, str)}
        payload.update({k: v for k, v in step.payload.items() if not isinstance(v, str)})

        if step.step_type == 'terminal':
            if self._terminal_fn:
                return await self._terminal_fn(payload.get('command', ''))
        elif step.step_type == 'browser':
            if self._browser_fn:
                return await self._browser_fn(payload.get('intent', ''))
        elif step.step_type == 'wait':
            await asyncio.sleep(payload.get('seconds', 1.0))
        elif step.step_type == 'speak':
            if self._speak_fn:
                return await self._speak_fn(payload.get('message', ''))
        elif step.step_type == 'voice':
            pass    # Voice intents are informational only during replay

    def _substitute(self, text: str, variables: dict) -> str:
        for k, v in variables.items():
            text = text.replace(f'{{{k}}}', str(v))
        return text

    # ── Management ────────────────────────────────────────────────────────────

    def list_workflows(self) -> list[dict]:
        return [
            {
                'name': w.name,
                'description': w.description,
                'step_count': len(w.steps),
                'run_count': w.run_count,
                'tags': w.tags,
                'last_run': w.last_run,
            }
            for w in self._workflows.values()
        ]

    def delete_workflow(self, name: str) -> bool:
        key = name.lower()
        if key in self._workflows:
            del self._workflows[key]
            path = WORKFLOWS_DIR / f"{key}.json"
            if path.exists():
                path.unlink()
            return True
        return False

    def get_steps_preview(self) -> list[str]:
        return [f"{i+1}. [{s.step_type}] {s.description}" for i, s in enumerate(self._current_steps)]

    def _find(self, name: str) -> Optional[Workflow]:
        key = name.lower()
        # Exact match
        if key in self._workflows:
            return self._workflows[key]
        # Fuzzy match
        for k, w in self._workflows.items():
            if key in k or k in key:
                return w
        return None

    # ── Persistence ───────────────────────────────────────────────────────────

    def _save(self, workflow: Workflow):
        path = WORKFLOWS_DIR / f"{workflow.name.lower().replace(' ', '_')}.json"
        try:
            path.write_text(json.dumps(workflow.to_dict(), indent=2), encoding='utf-8')
        except Exception as e:
            print(f"[Workflow] Save error: {e}")

    def _load_all(self):
        for path in WORKFLOWS_DIR.glob('*.json'):
            try:
                w = Workflow.from_dict(json.loads(path.read_text(encoding='utf-8')))
                self._workflows[w.name.lower()] = w
            except Exception as e:
                print(f"[Workflow] Load error {path}: {e}")
        print(f"[Workflow] Loaded {len(self._workflows)} workflows")


workflow_recorder = WorkflowRecorder()

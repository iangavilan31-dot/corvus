import asyncio
import io
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

try:
    import numpy as np
    import sounddevice as sd
    _SD_AVAILABLE = True
except ImportError:
    _SD_AVAILABLE = False

try:
    from faster_whisper import WhisperModel
    _WHISPER_AVAILABLE = True
except ImportError:
    _WHISPER_AVAILABLE = False

SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_SECONDS = 10      # transcribe every 10s of audio
SUMMARY_EVERY = 120     # summarise every 2 min of transcript
MAX_TRANSCRIPT_CHARS = 8000
MEETINGS_DIR = Path.home() / 'Documents' / 'CORVUS' / 'Meetings'


@dataclass
class TranscriptChunk:
    text: str
    speaker: str = 'unknown'
    timestamp: float = field(default_factory=time.time)


@dataclass
class MeetingSummary:
    key_points: list[str]
    action_items: list[str]
    decisions: list[str]
    raw_summary: str
    timestamp: float = field(default_factory=time.time)


@dataclass
class MeetingState:
    active: bool = False
    title: str = ''
    transcript: str = ''
    chunks: list[TranscriptChunk] = field(default_factory=list)
    summaries: list[MeetingSummary] = field(default_factory=list)
    duration_seconds: float = 0
    start_time: float = 0
    obsidian_path: str = ''


class MeetingAssistant:
    def __init__(self, vault_dir: Optional[Path] = None):
        self._vault_dir = vault_dir
        self._meetings_dir = (vault_dir / 'Meetings') if vault_dir else MEETINGS_DIR
        self._meetings_dir.mkdir(parents=True, exist_ok=True)

        self._state = MeetingState()
        self._whisper: Optional['WhisperModel'] = None
        self._audio_buffer: list = []
        self._stream = None
        self._tasks: list[asyncio.Task] = []

        self._on_transcript: Optional[Callable] = None
        self._on_summary: Optional[Callable] = None
        self._on_state: Optional[Callable] = None
        self._llm_fn: Optional[Callable] = None  # async fn(prompt) -> str

        self._last_summary_len = 0

    @property
    def state(self) -> MeetingState:
        return self._state

    @property
    def available(self) -> bool:
        return _SD_AVAILABLE and _WHISPER_AVAILABLE

    def set_callbacks(self, on_transcript: Callable, on_summary: Callable, on_state: Callable):
        self._on_transcript = on_transcript
        self._on_summary = on_summary
        self._on_state = on_state

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def _load_whisper(self):
        if self._whisper is None and _WHISPER_AVAILABLE:
            self._whisper = WhisperModel('base', device='cpu', compute_type='int8')

    async def start(self, title: str = '') -> bool:
        if not _SD_AVAILABLE:
            return False

        self._load_whisper()

        self._state = MeetingState(
            active=True,
            title=title or f'Meeting {time.strftime("%Y-%m-%d %H:%M")}',
            start_time=time.time(),
        )
        self._state.obsidian_path = await self._init_note()
        self._audio_buffer = []

        # Start WASAPI loopback capture (system audio)
        try:
            wasapi_device = self._find_loopback_device()
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype='float32',
                device=wasapi_device,
                callback=self._audio_callback,
                blocksize=SAMPLE_RATE,  # 1s blocks
            )
            self._stream.start()
        except Exception as e:
            # Fallback: try default input device
            try:
                self._stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype='float32',
                    callback=self._audio_callback,
                    blocksize=SAMPLE_RATE,
                )
                self._stream.start()
            except Exception:
                self._state.active = False
                return False

        self._tasks.append(asyncio.create_task(self._transcription_loop()))
        self._tasks.append(asyncio.create_task(self._summary_loop()))
        self._tasks.append(asyncio.create_task(self._duration_loop()))

        if self._on_state:
            await self._on_state(self._state)
        return True

    async def stop(self) -> str:
        self._state.active = False

        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        # Final summary
        if self._state.transcript and self._llm_fn:
            await self._do_summary(final=True)

        note_path = await self._finalize_note()

        if self._on_state:
            await self._on_state(self._state)

        return note_path

    def _find_loopback_device(self) -> Optional[int]:
        """Find WASAPI loopback device for system audio capture."""
        if not _SD_AVAILABLE:
            return None
        try:
            devices = sd.query_devices()
            for i, d in enumerate(devices):
                name = d['name'].lower()
                if 'loopback' in name or ('stereo mix' in name) or ('what u hear' in name):
                    if d['max_input_channels'] > 0:
                        return i
        except Exception:
            pass
        return None

    def _audio_callback(self, indata, frames, time_info, status):
        self._audio_buffer.append(indata.copy().flatten())

    async def _transcription_loop(self):
        while self._state.active:
            await asyncio.sleep(CHUNK_SECONDS)
            if len(self._audio_buffer) >= CHUNK_SECONDS:
                await self._transcribe_buffer()

    async def _transcribe_buffer(self):
        if not self._audio_buffer or not self._whisper:
            return

        audio_data = np.concatenate(self._audio_buffer[:CHUNK_SECONDS * 2])
        self._audio_buffer = self._audio_buffer[CHUNK_SECONDS * 2:]

        # Skip silent chunks
        if np.abs(audio_data).mean() < 0.005:
            return

        try:
            segments, _ = self._whisper.transcribe(
                audio_data,
                language='en',
                beam_size=1,
                vad_filter=True,
            )
            text = ' '.join(s.text.strip() for s in segments).strip()
            if not text:
                return

            chunk = TranscriptChunk(text=text)
            self._state.chunks.append(chunk)
            self._state.transcript = ' '.join(c.text for c in self._state.chunks)
            self._state.transcript = self._state.transcript[-MAX_TRANSCRIPT_CHARS:]

            await self._append_to_note(text)

            if self._on_transcript:
                await self._on_transcript(chunk)
        except Exception:
            pass

    async def _summary_loop(self):
        while self._state.active:
            await asyncio.sleep(SUMMARY_EVERY)
            if len(self._state.transcript) > self._last_summary_len + 500:
                await self._do_summary()

    async def _do_summary(self, final: bool = False):
        if not self._llm_fn or not self._state.transcript:
            return

        label = 'final' if final else 'interim'
        prompt = (
            f"You are summarising a meeting transcript ({label} summary).\n\n"
            f"TRANSCRIPT:\n{self._state.transcript[-3000:]}\n\n"
            "Respond with ONLY valid JSON in this format:\n"
            '{"key_points": ["..."], "action_items": ["..."], "decisions": ["..."], "summary": "..."}'
        )

        try:
            response = await self._llm_fn(prompt)
            import json
            data = json.loads(response)
            summary = MeetingSummary(
                key_points=data.get('key_points', []),
                action_items=data.get('action_items', []),
                decisions=data.get('decisions', []),
                raw_summary=data.get('summary', ''),
            )
            self._state.summaries.append(summary)
            self._last_summary_len = len(self._state.transcript)

            await self._append_summary_to_note(summary)

            if self._on_summary:
                await self._on_summary(summary)
        except Exception:
            pass

    async def _duration_loop(self):
        while self._state.active:
            await asyncio.sleep(1)
            self._state.duration_seconds = time.time() - self._state.start_time

    async def _init_note(self) -> str:
        ts = time.strftime('%Y-%m-%d_%H-%M-%S')
        note_path = self._meetings_dir / f'{ts}_{self._state.title.replace(" ", "_")}.md'
        content = (
            f"# {self._state.title}\n\n"
            f"**Started:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"## Live Transcript\n\n"
        )
        note_path.write_text(content, encoding='utf-8')
        return str(note_path)

    async def _append_to_note(self, text: str):
        if not self._state.obsidian_path:
            return
        try:
            with open(self._state.obsidian_path, 'a', encoding='utf-8') as f:
                ts = time.strftime('%H:%M:%S')
                f.write(f'[{ts}] {text}\n\n')
        except Exception:
            pass

    async def _append_summary_to_note(self, summary: MeetingSummary):
        if not self._state.obsidian_path:
            return
        try:
            with open(self._state.obsidian_path, 'a', encoding='utf-8') as f:
                ts = time.strftime('%H:%M:%S')
                f.write(f'\n## Interim Summary — {ts}\n\n')
                f.write(f'**Summary:** {summary.raw_summary}\n\n')
                if summary.key_points:
                    f.write('**Key Points:**\n' + '\n'.join(f'- {p}' for p in summary.key_points) + '\n\n')
                if summary.action_items:
                    f.write('**Action Items:**\n' + '\n'.join(f'- [ ] {a}' for a in summary.action_items) + '\n\n')
                if summary.decisions:
                    f.write('**Decisions:**\n' + '\n'.join(f'- {d}' for d in summary.decisions) + '\n\n')
        except Exception:
            pass

    async def _finalize_note(self) -> str:
        if not self._state.obsidian_path:
            return ''
        try:
            duration = int(self._state.duration_seconds)
            mins, secs = divmod(duration, 60)
            with open(self._state.obsidian_path, 'a', encoding='utf-8') as f:
                f.write(f'\n---\n**Ended:** {time.strftime("%Y-%m-%d %H:%M:%S")} · Duration: {mins}m {secs}s\n')
        except Exception:
            pass
        return self._state.obsidian_path

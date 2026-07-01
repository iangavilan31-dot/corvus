"""
CORVUS Video Intelligence — detects educational video viewing and captures content.

Workflow:
  1. Screen reader detects YouTube/educational video tab
  2. Extracts video ID + title
  3. Fetches transcript via youtube-transcript-api (no yt-dlp required)
  4. LLM generates structured notes
  5. Saves to Obsidian VideoNotes/

Also supports:
  - Lecture mode: summarize every 10 minutes of watching
  - Concept extraction: pull key terms + formulas
  - Study integration: links to current study packet
"""

import asyncio
import re
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

YOUTUBE_URL_RE = re.compile(r'(?:youtube\.com/watch\?v=|youtu\.be/)([a-zA-Z0-9_-]{11})')
EDUCATIONAL_DOMAINS = ['youtube.com', 'coursera.org', 'khanacademy.org', 'edx.org', 'udemy.com', 'mit.edu', 'ocw.mit.edu']


@dataclass
class VideoNote:
    video_id: str
    title: str
    url: str
    summary: str
    key_concepts: list[str]
    timestamps: list[dict]      # [{time, topic}]
    obsidian_path: str
    duration_watched: float = 0.0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


class VideoIntelligence:
    def __init__(self):
        self._llm_fn: Optional[Callable] = None
        self._vault_dir: Optional[Path] = None
        self._on_note_ready: Optional[Callable] = None
        self._processed: set[str] = set()
        self._current_video: Optional[str] = None

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_vault(self, vault: Path):
        self._vault_dir = vault

    def set_callback(self, on_note_ready: Callable):
        self._on_note_ready = on_note_ready

    async def process_screen_context(self, ctx: dict) -> Optional[dict]:
        """
        Feed this screen context dict from screen.py.
        Returns event dict if a video was detected and processed.
        """
        url = ctx.get('url', '') or ''
        title = ctx.get('title', '') or ctx.get('window_title', '') or ''
        active_app = ctx.get('active_app', '')

        # Detect browser with YouTube
        m = YOUTUBE_URL_RE.search(url)
        if not m:
            # Try extracting from title (some screen readers capture window title)
            youtube_title_hint = 'youtube' in (url + title + active_app).lower()
            if not youtube_title_hint:
                return None
            return None

        video_id = m.group(1)
        if video_id in self._processed:
            return None     # Already captured this video

        self._current_video = video_id
        print(f"[VideoIntel] New video detected: {video_id} — {title}")

        note = await self.capture_video(video_id, title, url)
        if note:
            self._processed.add(video_id)
            if self._on_note_ready:
                await self._on_note_ready(note)
            return {'video_id': video_id, 'title': note.title, 'obsidian_path': note.obsidian_path}
        return None

    async def capture_video(self, video_id: str, title: str = '', url: str = '') -> Optional[VideoNote]:
        """Fetch transcript + generate notes for a YouTube video."""
        transcript_text, timestamps = await self._get_transcript(video_id)

        if not transcript_text:
            if self._llm_fn and title:
                # Fallback: generate notes just from title
                summary = await self._notes_from_title(title)
                transcript_text = ''
                timestamps = []
            else:
                return None

        if transcript_text and self._llm_fn:
            summary, concepts = await self._generate_notes(title, transcript_text)
        else:
            summary = title
            concepts = []

        obsidian_path = await self._save_to_obsidian(video_id, title, url, summary, concepts, timestamps)

        return VideoNote(
            video_id=video_id,
            title=title or video_id,
            url=url or f"https://youtube.com/watch?v={video_id}",
            summary=summary,
            key_concepts=concepts,
            timestamps=timestamps[:10],
            obsidian_path=obsidian_path,
        )

    async def _get_transcript(self, video_id: str) -> tuple[str, list]:
        """Fetch YouTube transcript via youtube-transcript-api."""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            loop = asyncio.get_event_loop()
            raw = await loop.run_in_executor(None, lambda: YouTubeTranscriptApi.get_transcript(video_id))
            # Build full text + timestamps
            full_text = ' '.join(seg['text'] for seg in raw)
            timestamps = []
            chunk_size = max(1, len(raw) // 8)
            for i in range(0, len(raw), chunk_size):
                chunk = raw[i:i+chunk_size]
                topic_hint = ' '.join(seg['text'] for seg in chunk[:3])
                timestamps.append({'time': int(raw[i]['start']), 'snippet': topic_hint[:60]})
            return full_text[:6000], timestamps
        except ImportError:
            print("[VideoIntel] youtube-transcript-api not installed — pip install youtube-transcript-api")
            return '', []
        except Exception as e:
            print(f"[VideoIntel] Transcript error: {e}")
            return '', []

    async def _generate_notes(self, title: str, transcript: str) -> tuple[str, list[str]]:
        if not self._llm_fn:
            return title, []
        prompt = (
            f"Generate structured study notes from this educational video.\n\n"
            f"Title: {title}\n\n"
            f"Transcript (excerpt):\n{transcript[:3000]}\n\n"
            "Return JSON:\n"
            "{\n"
            '  "summary": "2-3 sentence summary",\n'
            '  "key_concepts": ["concept 1", "concept 2", ...],\n'
            '  "main_points": ["point 1", "point 2", ...],\n'
            '  "formulas_or_terms": ["term: definition", ...],\n'
            '  "study_questions": ["question 1", "question 2"]\n'
            "}"
        )
        try:
            raw = await self._llm_fn(prompt)
            clean = raw.strip()
            if '```' in clean:
                for part in clean.split('```'):
                    part = part.strip().lstrip('json').strip()
                    if part.startswith('{'):
                        clean = part
                        break
            data = json.loads(clean)
            summary = data.get('summary', title)
            concepts = data.get('key_concepts', [])[:10]
            return summary, concepts
        except Exception:
            return title, []

    async def _notes_from_title(self, title: str) -> str:
        if not self._llm_fn:
            return title
        prompt = f"Write a 2-sentence description of what a video titled '{title}' likely covers. Be specific."
        try:
            return (await self._llm_fn(prompt)).strip()
        except Exception:
            return title

    async def _save_to_obsidian(self, video_id: str, title: str, url: str,
                                 summary: str, concepts: list, timestamps: list) -> str:
        if not self._vault_dir:
            return ''
        notes_dir = self._vault_dir / 'VideoNotes'
        notes_dir.mkdir(parents=True, exist_ok=True)
        date_str = datetime.now().strftime('%Y-%m-%d')
        safe_title = re.sub(r'[^\w\s-]', '', title)[:50].strip()
        filename = f"{date_str} — {safe_title or video_id}.md"
        filepath = notes_dir / filename

        lines = [
            f"# {title}",
            f"Source: {url}",
            f"Captured: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            "",
            "## Summary",
            summary,
            "",
        ]

        if concepts:
            lines += ["## Key Concepts", ""]
            for c in concepts:
                lines.append(f"- {c}")
            lines.append("")

        if timestamps:
            lines += ["## Timeline", ""]
            for t in timestamps:
                mins = t['time'] // 60
                secs = t['time'] % 60
                lines.append(f"- [{mins:02d}:{secs:02d}] {t['snippet']}")
            lines.append("")

        lines += [f"#video-notes #{datetime.now().strftime('%Y-%W')}"]

        filepath.write_text('\n'.join(lines), encoding='utf-8')
        print(f"[VideoIntel] Saved: {filepath}")
        return str(filepath)

    def get_status(self) -> dict:
        return {
            'available': True,
            'transcript_api': self._check_transcript_api(),
            'current_video': self._current_video,
            'videos_captured': len(self._processed),
        }

    def _check_transcript_api(self) -> bool:
        try:
            import youtube_transcript_api
            return True
        except ImportError:
            return False


video_intel = VideoIntelligence()

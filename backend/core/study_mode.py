"""
CORVUS Physical Study Awareness — detects when the user transitions from
digital work to physical study (binders, worksheets, handwriting) and
enters PHYSICAL STUDY MODE with packet tracking, OCR assistance, and
session logging.
"""
import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable


@dataclass
class StudyPacket:
    name: str                       # e.g. "Biology POGIL Ch. 5"
    subject: str                    # biology, history, chemistry, etc.
    packet_type: str                # pogil, worksheet, notes, homework
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None
    pages_seen: int = 0
    ocr_texts: list[str] = field(default_factory=list)
    completion_pct: float = 0.0
    obsidian_path: str = ''

    @property
    def duration_minutes(self) -> float:
        end = self.end_time or time.time()
        return (end - self.start_time) / 60

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'subject': self.subject,
            'packet_type': self.packet_type,
            'start_time': self.start_time,
            'end_time': self.end_time,
            'pages_seen': self.pages_seen,
            'completion_pct': self.completion_pct,
            'duration_minutes': round(self.duration_minutes, 1),
            'obsidian_path': self.obsidian_path,
        }


@dataclass
class StudySession:
    start_time: float = field(default_factory=time.time)
    packets: list[StudyPacket] = field(default_factory=list)
    total_physical_minutes: float = 0.0
    inactivity_start: Optional[float] = None
    is_active: bool = True

    @property
    def current_packet(self) -> Optional[StudyPacket]:
        if self.packets:
            return self.packets[-1]
        return None


# Physical work signals from vision analysis
_PHYSICAL_INDICATORS = [
    'binder', 'notebook', 'paper', 'worksheet', 'book', 'pen', 'pencil',
    'writing', 'handwriting', 'reading', 'highlighter', 'ruler', 'eraser',
    'textbook', 'notes', 'packet', 'flashcard', 'calculator',
]

_DIGITAL_INDICATORS = [
    'screen', 'monitor', 'keyboard', 'typing', 'mouse', 'computer',
    'phone', 'tablet', 'coding', 'browser', 'laptop',
]

_SUBJECT_PATTERNS = {
    'biology': ['bio', 'cell', 'organism', 'dna', 'enzyme', 'photosynthesis', 'mitosis', 'pogil'],
    'chemistry': ['chem', 'element', 'periodic', 'molecule', 'reaction', 'acid', 'base', 'molar'],
    'history': ['history', 'apush', 'war', 'revolution', 'congress', 'president', 'amendment'],
    'math': ['math', 'calculus', 'algebra', 'geometry', 'trigonometry', 'equation', 'function'],
    'physics': ['physics', 'force', 'velocity', 'acceleration', 'momentum', 'energy', 'wave'],
    'english': ['english', 'essay', 'literature', 'poetry', 'grammar', 'writing', 'novel'],
    'music': ['music', 'theory', 'chord', 'scale', 'rhythm', 'note', 'interval', 'key'],
    'spanish': ['spanish', 'vocab', 'conjugation', 'subjunctive', 'preterite'],
}

_PACKET_TYPE_PATTERNS = {
    'pogil': ['pogil', 'process oriented', 'guided inquiry'],
    'worksheet': ['worksheet', 'practice', 'problems', 'exercises', 'hw'],
    'notes': ['notes', 'outline', 'summary', 'lecture'],
    'homework': ['homework', 'assignment', 'due', 'submit'],
    'review': ['review', 'study guide', 'test prep', 'exam prep'],
}

INACTIVITY_STUDY_THRESHOLD = 180    # 3 min no movement → focused studying
INACTIVITY_DISTRACTION_THRESHOLD = 600  # 10 min → distracted/done


class PhysicalStudyMode:
    def __init__(self):
        self._active = False
        self._session: Optional[StudySession] = None
        self._physical_signal_count = 0
        self._digital_signal_count = 0
        self._transition_threshold = 3      # signals needed to switch modes
        self._vault_dir: Optional[Path] = None
        self._llm_fn: Optional[Callable] = None
        self._on_enter: Optional[Callable] = None
        self._on_exit: Optional[Callable] = None
        self._on_packet_detected: Optional[Callable] = None
        self._on_ocr_assist: Optional[Callable] = None
        self._history: list[dict] = []

    @property
    def active(self) -> bool:
        return self._active

    @property
    def session(self) -> Optional[StudySession]:
        return self._session

    def set_vault(self, vault_dir: Path):
        self._vault_dir = vault_dir

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_callbacks(
        self,
        on_enter: Optional[Callable] = None,
        on_exit: Optional[Callable] = None,
        on_packet_detected: Optional[Callable] = None,
        on_ocr_assist: Optional[Callable] = None,
    ):
        self._on_enter = on_enter
        self._on_exit = on_exit
        self._on_packet_detected = on_packet_detected
        self._on_ocr_assist = on_ocr_assist

    # ── Vision signal processing ───────────────────────────────────────────────

    async def process_vision_analysis(self, analysis: dict) -> Optional[dict]:
        """
        Feed a vision analysis dict from brain.analyze_vision().
        Detects physical vs digital context and manages mode transitions.
        Returns a status dict if mode changed, None otherwise.
        """
        objects = [o.get('name', '').lower() for o in analysis.get('objects', [])]
        activity = analysis.get('user_activity', '').lower()
        context = analysis.get('context', '').lower()
        hands = analysis.get('hands', {})
        full_text = f"{activity} {context} {' '.join(objects)}"

        physical_score = sum(1 for ind in _PHYSICAL_INDICATORS if ind in full_text)
        digital_score = sum(1 for ind in _DIGITAL_INDICATORS if ind in full_text)

        # Writing/reading motions are strong physical signals
        hand_activity = hands.get('activity', '').lower()
        if any(w in hand_activity for w in ('writing', 'drawing', 'pointing at paper')):
            physical_score += 2
        if any(w in hand_activity for w in ('typing', 'clicking', 'scrolling')):
            digital_score += 2

        if physical_score > digital_score:
            self._physical_signal_count += 1
            self._digital_signal_count = max(0, self._digital_signal_count - 1)
        elif digital_score > physical_score:
            self._digital_signal_count += 1
            self._physical_signal_count = max(0, self._physical_signal_count - 1)

        # Mode transitions
        if not self._active and self._physical_signal_count >= self._transition_threshold:
            return await self._enter_physical_mode(analysis)

        if self._active and self._digital_signal_count >= self._transition_threshold:
            return await self._exit_physical_mode()

        # While in physical mode, update inactivity tracking
        if self._active and self._session:
            await self._update_inactivity(hands)

        return None

    async def _enter_physical_mode(self, analysis: dict) -> dict:
        self._active = True
        self._session = StudySession()
        self._digital_signal_count = 0

        result = {
            'event': 'enter_physical_mode',
            'timestamp': datetime.now().isoformat(),
        }

        if self._on_enter:
            await self._on_enter(result)

        return result

    async def _exit_physical_mode(self) -> dict:
        self._active = False
        self._physical_signal_count = 0
        duration = 0.0

        if self._session:
            self._session.is_active = False
            duration = (time.time() - self._session.start_time) / 60
            await self._save_session_log()

        result = {
            'event': 'exit_physical_mode',
            'duration_minutes': round(duration, 1),
            'timestamp': datetime.now().isoformat(),
        }

        if self._on_exit:
            await self._on_exit(result)

        self._session = None
        return result

    async def _update_inactivity(self, hands: dict):
        if not self._session:
            return
        hands_detected = hands.get('detected', False)
        now = time.time()

        if hands_detected:
            # Reset inactivity on hand movement
            self._session.inactivity_start = None
        else:
            if self._session.inactivity_start is None:
                self._session.inactivity_start = now
            else:
                inactivity_secs = now - self._session.inactivity_start
                # Focused studying (3-10 min still) — do nothing, they're reading
                # Over 10 min — could be done/distracted, note it
                if inactivity_secs > INACTIVITY_DISTRACTION_THRESHOLD:
                    self._session.inactivity_start = now  # reset, don't spam

    # ── OCR + packet detection ─────────────────────────────────────────────────

    async def process_scan(self, extracted_text: str, summary: str) -> Optional[dict]:
        """
        Called when DocumentScanner finishes a scan during physical mode.
        Detects packet type, extracts subject, logs OCR text.
        """
        if not self._active or not self._session:
            return None

        subject = self._detect_subject(extracted_text + ' ' + summary)
        packet_type = self._detect_packet_type(extracted_text + ' ' + summary)
        name = self._infer_packet_name(extracted_text, subject, packet_type)

        # Check if we should update current packet or start a new one
        current = self._session.current_packet
        if current and current.subject == subject:
            current.pages_seen += 1
            current.ocr_texts.append(extracted_text[:500])
        else:
            packet = StudyPacket(
                name=name,
                subject=subject,
                packet_type=packet_type,
            )
            packet.ocr_texts.append(extracted_text[:500])
            self._session.packets.append(packet)
            if self._on_packet_detected:
                await self._on_packet_detected(packet.to_dict())

        # Generate AI study assistance if LLM available
        assistance = None
        if self._llm_fn and extracted_text.strip():
            assistance = await self._generate_ocr_assist(extracted_text, subject)
            if assistance and self._on_ocr_assist:
                await self._on_ocr_assist(assistance)

        return {
            'packet_name': name,
            'subject': subject,
            'packet_type': packet_type,
            'pages_seen': self._session.current_packet.pages_seen if self._session.current_packet else 1,
            'assistance': assistance,
        }

    async def _generate_ocr_assist(self, text: str, subject: str) -> Optional[str]:
        if not self._llm_fn:
            return None
        try:
            prompt = (
                f"The user is studying {subject}. They scanned this worksheet/packet text:\n\n"
                f"{text[:800]}\n\n"
                "Identify what topic or concept this is about. If there are questions or problems, "
                "give 1-2 helpful hints or explanations — DO NOT give away complete answers to graded work. "
                "Be brief (2-3 sentences max). If it's practice/non-graded, you may explain more fully."
            )
            return await self._llm_fn(prompt)
        except Exception:
            return None

    async def provide_study_help(self, question: str, context_text: str = '') -> str:
        """Answer a study question in context of current packet."""
        if not self._llm_fn:
            return "LLM not available for study assistance, sir."

        subject = 'unknown'
        if self._session and self._session.current_packet:
            subject = self._session.current_packet.subject

        all_ocr = ''
        if self._session and self._session.current_packet:
            all_ocr = '\n'.join(self._session.current_packet.ocr_texts[-3:])

        ocr_block = ("Worksheet context:\n" + all_ocr[:600]) if all_ocr else ""
        prompt = (
            f"You are a helpful {subject} tutor. "
            f"{ocr_block}\n\n"
            f"Student question: {question}\n\n"
            "Answer helpfully and clearly. For practice problems, guide step-by-step. "
            "For graded homework, give hints and explain the concept rather than the full answer."
        )
        try:
            return await self._llm_fn(prompt)
        except Exception as e:
            return f"Could not get study help, sir: {e}"

    def update_packet_completion(self, pct: float):
        """Called when user reports or CORVUS estimates progress."""
        if self._session and self._session.current_packet:
            self._session.current_packet.completion_pct = min(100.0, max(0.0, pct))

    def manually_set_packet(self, name: str, subject: str = '', packet_type: str = 'worksheet') -> StudyPacket:
        """User explicitly names a packet via voice."""
        if not self._session:
            self._session = StudySession()
            self._active = True

        detected_subject = subject or self._detect_subject(name)
        packet = StudyPacket(
            name=name,
            subject=detected_subject,
            packet_type=packet_type,
        )
        self._session.packets.append(packet)
        return packet

    # ── Session logging ────────────────────────────────────────────────────────

    async def _save_session_log(self):
        if not self._session:
            return

        log = {
            'date': datetime.now().strftime('%Y-%m-%d'),
            'start_time': datetime.fromtimestamp(self._session.start_time).isoformat(),
            'duration_minutes': round((time.time() - self._session.start_time) / 60, 1),
            'packets': [p.to_dict() for p in self._session.packets],
        }
        self._history.append(log)

        # Save to Obsidian if vault available
        if self._vault_dir:
            study_dir = self._vault_dir / 'StudySessions'
            study_dir.mkdir(parents=True, exist_ok=True)
            date_str = datetime.now().strftime('%Y-%m-%d')
            note_path = study_dir / f'{date_str}-study-session.md'
            try:
                with open(note_path, 'a', encoding='utf-8') as f:
                    f.write(f"\n## Session — {datetime.now().strftime('%H:%M')}\n")
                    f.write(f"Duration: {log['duration_minutes']} min\n\n")
                    for p in self._session.packets:
                        f.write(f"### {p.name}\n")
                        f.write(f"- Subject: {p.subject}\n")
                        f.write(f"- Type: {p.packet_type}\n")
                        f.write(f"- Pages seen: {p.pages_seen}\n")
                        f.write(f"- Duration: {p.duration_minutes:.1f} min\n")
                        if p.completion_pct > 0:
                            f.write(f"- Completion: {p.completion_pct:.0f}%\n")
                        f.write('\n')
            except Exception as e:
                print(f"[StudyMode] Could not save session log: {e}")

    # ── Detection helpers ──────────────────────────────────────────────────────

    def _detect_subject(self, text: str) -> str:
        text_lower = text.lower()
        for subject, keywords in _SUBJECT_PATTERNS.items():
            if any(kw in text_lower for kw in keywords):
                return subject
        return 'general'

    def _detect_packet_type(self, text: str) -> str:
        text_lower = text.lower()
        for ptype, keywords in _PACKET_TYPE_PATTERNS.items():
            if any(kw in text_lower for kw in keywords):
                return ptype
        return 'worksheet'

    def _infer_packet_name(self, text: str, subject: str, packet_type: str) -> str:
        text_short = text[:200]
        # Look for chapter/unit references
        ch_match = re.search(r'(chapter|ch\.?|unit|module|lesson)\s*(\d+[\w.]*)', text_short, re.I)
        if ch_match:
            return f"{subject.title()} {ch_match.group(0).strip().title()} {packet_type.title()}"
        # Look for a title-like first line
        first_line = text_short.strip().split('\n')[0].strip()
        if 10 < len(first_line) < 60:
            return first_line
        return f"{subject.title()} {packet_type.title()} — {datetime.now().strftime('%m/%d')}"

    def get_status(self) -> dict:
        status = {
            'active': self._active,
            'physical_signals': self._physical_signal_count,
            'digital_signals': self._digital_signal_count,
        }
        if self._session:
            status['session'] = {
                'duration_minutes': round((time.time() - self._session.start_time) / 60, 1),
                'packet_count': len(self._session.packets),
                'current_packet': self._session.current_packet.to_dict() if self._session.current_packet else None,
            }
        return status

    async def generate_ambient_cards(self) -> int:
        """
        Generate flashcards from the current packet's OCR text during idle.
        Returns count of cards generated, or 0 if no content / no LLM.
        Saves cards as a markdown file in the vault if vault_dir is set.
        """
        if not self._session or not self._session.current_packet:
            return 0
        packet = self._session.current_packet
        if not packet.ocr_texts:
            return 0
        if not self._llm_fn:
            return 0

        combined = "\n".join(packet.ocr_texts[-3:])[:1200]
        prompt = (
            f"Create 5 concise Q&A flashcards from this {packet.subject} study material. "
            f"Format: Q: ... / A: ...\n\n{combined}"
        )
        try:
            from .router import router
            messages = [
                {"role": "system", "content": "You are a study assistant. Output only the flashcards, one per line."},
                {"role": "user", "content": prompt},
            ]
            result = await router.chat(messages, max_tokens=300, temperature=0.5)
            lines = [l.strip() for l in result.splitlines() if l.strip().startswith("Q:")]
            if not lines:
                return 0

            if self._vault_dir:
                cards_dir = self._vault_dir / "StudyCards"
                cards_dir.mkdir(parents=True, exist_ok=True)
                safe_name = re.sub(r'[^\w\s-]', '', packet.name)[:40].strip()
                ts = datetime.now().strftime("%Y%m%d_%H%M")
                card_path = cards_dir / f"{safe_name}_{ts}.md"
                card_content = f"# Flashcards — {packet.name}\n\n"
                for line in lines:
                    card_content += f"{line}\n\n"
                card_path.write_text(card_content, encoding="utf-8")

            return len(lines)
        except Exception as e:
            print(f"[StudyMode] generate_ambient_cards error: {e}")
            return 0


physical_study = PhysicalStudyMode()

"""
CORVUS Music Theory Intelligence — interactive music theory tutoring,
analysis, ear training, and persistent learning profile.

Capabilities:
- Note/chord/interval/scale identification from text, image, or audio
- Roman numeral analysis and harmonic function
- SATB / part-writing checks
- Figured bass, voice leading, cadence identification
- Gap detection + targeted practice generation
- Teacher pattern learning (worksheet styles)
- Persistent theory learning profile (per-concept strength/weakness)
"""
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable


# ── Music knowledge base ───────────────────────────────────────────────────────

NOTE_NAMES = ['C', 'C#', 'Db', 'D', 'D#', 'Eb', 'E', 'F', 'F#', 'Gb', 'G', 'G#', 'Ab', 'A', 'A#', 'Bb', 'B']

INTERVALS = {
    0: 'unison', 1: 'minor 2nd', 2: 'major 2nd', 3: 'minor 3rd', 4: 'major 3rd',
    5: 'perfect 4th', 6: 'tritone', 7: 'perfect 5th', 8: 'minor 6th', 9: 'major 6th',
    10: 'minor 7th', 11: 'major 7th', 12: 'octave',
}

CHORD_QUALITIES = {
    'major':       [0, 4, 7],
    'minor':       [0, 3, 7],
    'diminished':  [0, 3, 6],
    'augmented':   [0, 4, 8],
    'dom7':        [0, 4, 7, 10],
    'maj7':        [0, 4, 7, 11],
    'min7':        [0, 3, 7, 10],
    'dim7':        [0, 3, 6, 9],
    'half-dim7':   [0, 3, 6, 10],
    'sus2':        [0, 2, 7],
    'sus4':        [0, 5, 7],
}

MAJOR_SCALE_INTERVALS = [0, 2, 4, 5, 7, 9, 11]
MINOR_SCALE_INTERVALS = [0, 2, 3, 5, 7, 8, 10]
HARMONIC_MINOR = [0, 2, 3, 5, 7, 8, 11]
MODES = {
    'ionian':     [0, 2, 4, 5, 7, 9, 11],
    'dorian':     [0, 2, 3, 5, 7, 9, 10],
    'phrygian':   [0, 1, 3, 5, 7, 8, 10],
    'lydian':     [0, 2, 4, 6, 7, 9, 11],
    'mixolydian': [0, 2, 4, 5, 7, 9, 10],
    'aeolian':    [0, 2, 3, 5, 7, 8, 10],
    'locrian':    [0, 1, 3, 5, 6, 8, 10],
}

ROMAN_NUMERALS = {
    'I': 0, 'II': 1, 'III': 2, 'IV': 3, 'V': 4, 'VI': 5, 'VII': 6,
    'i': 0, 'ii': 1, 'iii': 2, 'iv': 3, 'v': 4, 'vi': 5, 'vii': 6,
}

CADENCE_PATTERNS = {
    'authentic': ['V', 'I'],
    'perfect authentic': ['V', 'I'],
    'half': ['I', 'V'],
    'plagal': ['IV', 'I'],
    'deceptive': ['V', 'vi'],
    'imperfect authentic': ['V', 'I'],
}

VOICE_LEADING_RULES = [
    "Avoid parallel fifths between any two voices.",
    "Avoid parallel octaves between any two voices.",
    "Avoid direct (hidden) fifths in outer voices.",
    "Resolve the leading tone upward to tonic.",
    "Resolve tendency tones by step.",
    "Avoid voice crossing.",
    "Keep common tones in the same voice when possible.",
    "Approach the dominant by contrary or oblique motion when possible.",
    "Double the root of a major or minor triad in root position.",
    "Avoid augmented intervals in melodic lines.",
]

# Concepts tracked for gap detection
ALL_CONCEPTS = [
    'intervals', 'note_names', 'key_signatures', 'scales', 'modes',
    'chord_quality', 'chord_spelling', 'inversions', 'roman_numerals',
    'figured_bass', 'harmonic_function', 'cadences', 'voice_leading',
    'satb', 'secondary_dominants', 'modulation', 'rhythm', 'meter',
    'non_chord_tones', 'melodic_motion', 'ear_training', 'part_writing',
]

AI_LEVEL_PROMPTS = {
    'beginner': "Explain this simply, like teaching a complete beginner. Use analogies and avoid jargon.",
    'intermediate': "Explain at an intermediate level — the student knows basics but is learning deeper concepts.",
    'ap': "Explain at AP Music Theory level. Use proper terminology, reference the AP exam format when relevant.",
    'college': "Explain at college music theory level with full harmonic analysis terminology.",
    'jazz': "Interpret this through a jazz theory lens — extensions, chord symbols, reharmonization approaches.",
}


@dataclass
class ConceptStrength:
    concept: str
    correct: int = 0
    attempted: int = 0
    last_seen: float = field(default_factory=time.time)

    @property
    def accuracy(self) -> float:
        return self.correct / self.attempted if self.attempted > 0 else 0.5

    @property
    def strength_label(self) -> str:
        if self.attempted < 3:
            return 'untested'
        if self.accuracy >= 0.85:
            return 'strong'
        if self.accuracy >= 0.65:
            return 'developing'
        return 'weak'

    def to_dict(self) -> dict:
        return {
            'concept': self.concept,
            'correct': self.correct,
            'attempted': self.attempted,
            'accuracy': round(self.accuracy, 2),
            'strength': self.strength_label,
        }


@dataclass
class TheoryProfile:
    level: str = 'ap'                   # beginner | intermediate | ap | college | jazz
    instrument: str = 'piano'
    concepts: dict[str, ConceptStrength] = field(default_factory=dict)
    teacher_patterns: list[str] = field(default_factory=list)
    packet_names_seen: list[str] = field(default_factory=list)
    session_count: int = 0

    def __post_init__(self):
        for c in ALL_CONCEPTS:
            if c not in self.concepts:
                self.concepts[c] = ConceptStrength(concept=c)

    @property
    def weak_concepts(self) -> list[str]:
        return [c for c, cs in self.concepts.items() if cs.strength_label == 'weak']

    @property
    def strong_concepts(self) -> list[str]:
        return [c for c, cs in self.concepts.items() if cs.strength_label == 'strong']

    def record(self, concept: str, correct: bool):
        if concept not in self.concepts:
            self.concepts[concept] = ConceptStrength(concept=concept)
        cs = self.concepts[concept]
        cs.attempted += 1
        cs.correct += (1 if correct else 0)
        cs.last_seen = time.time()

    def to_dict(self) -> dict:
        return {
            'level': self.level,
            'instrument': self.instrument,
            'session_count': self.session_count,
            'concepts': {k: v.to_dict() for k, v in self.concepts.items()},
            'weak_concepts': self.weak_concepts,
            'strong_concepts': self.strong_concepts,
            'teacher_patterns': self.teacher_patterns,
            'packet_names_seen': self.packet_names_seen[-20:],
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'TheoryProfile':
        p = cls(
            level=d.get('level', 'ap'),
            instrument=d.get('instrument', 'piano'),
            session_count=d.get('session_count', 0),
            teacher_patterns=d.get('teacher_patterns', []),
            packet_names_seen=d.get('packet_names_seen', []),
        )
        for k, v in d.get('concepts', {}).items():
            p.concepts[k] = ConceptStrength(
                concept=k,
                correct=v.get('correct', 0),
                attempted=v.get('attempted', 0),
            )
        return p


class MusicTheoryEngine:
    SAVE_PATH = Path.home() / 'Documents' / 'CORVUS' / 'music_theory_profile.json'

    def __init__(self):
        self._profile = TheoryProfile()
        self._llm_fn: Optional[Callable] = None
        self._vision_fn: Optional[Callable] = None
        self._vault_dir: Optional[Path] = None
        self._session_qa: list[dict] = []
        self._load()

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_vision(self, fn: Callable):
        self._vision_fn = fn

    def set_vault(self, vault_dir: Path):
        self._vault_dir = vault_dir

    @property
    def profile(self) -> TheoryProfile:
        return self._profile

    # ── Core analysis (local, no LLM needed) ──────────────────────────────────

    def identify_interval(self, note1: str, note2: str) -> dict:
        """Identify the interval between two note names."""
        def note_to_semitone(note: str) -> int:
            note_map = {
                'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3,
                'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8,
                'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11,
            }
            base = note.upper()[:2].rstrip('#b') + note[1:] if len(note) > 1 else note.upper()
            # normalize
            for k in sorted(note_map.keys(), key=len, reverse=True):
                if note.upper().startswith(k):
                    return note_map[k]
            return 0

        st1 = note_to_semitone(note1)
        st2 = note_to_semitone(note2)
        diff = (st2 - st1) % 12
        interval_name = INTERVALS.get(diff, f'{diff} semitones')
        return {
            'note1': note1,
            'note2': note2,
            'semitones': diff,
            'interval': interval_name,
        }

    def spell_chord(self, root: str, quality: str) -> dict:
        """Return the notes in a chord given root and quality."""
        def semitone_to_note(st: int, prefer_sharps: bool = True) -> str:
            sharp_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
            flat_names =  ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']
            names = sharp_names if prefer_sharps else flat_names
            return names[st % 12]

        def note_to_semitone(note: str) -> int:
            note_map = {
                'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3,
                'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8,
                'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11,
            }
            for k in sorted(note_map.keys(), key=len, reverse=True):
                if note.upper().startswith(k):
                    return note_map[k]
            return 0

        quality_lower = quality.lower().replace(' ', '')
        intervals_list = None
        matched_quality = None
        for q, ivs in CHORD_QUALITIES.items():
            if q.replace('-', '').replace(' ', '') == quality_lower or q == quality_lower:
                intervals_list = ivs
                matched_quality = q
                break

        if intervals_list is None:
            return {'error': f"Unknown chord quality: {quality}"}

        root_st = note_to_semitone(root)
        prefer_sharps = '#' in root or root in ['C', 'D', 'E', 'F', 'G', 'A', 'B', 'G#', 'D#', 'A#']
        notes = [semitone_to_note(root_st + i, prefer_sharps) for i in intervals_list]

        return {
            'chord': f"{root} {matched_quality}",
            'root': root,
            'quality': matched_quality,
            'notes': notes,
            'intervals': intervals_list,
        }

    def identify_scale(self, root: str, scale_type: str = 'major') -> dict:
        """Return scale degrees for a given root and scale type."""
        def note_to_semitone(note: str) -> int:
            note_map = {
                'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3,
                'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7, 'G#': 8,
                'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11,
            }
            for k in sorted(note_map.keys(), key=len, reverse=True):
                if note.upper().startswith(k):
                    return note_map[k]
            return 0

        def semitone_to_note(st: int, prefer_sharps: bool = True) -> str:
            sharp_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
            flat_names = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']
            return (sharp_names if prefer_sharps else flat_names)[st % 12]

        scale_lower = scale_type.lower()
        if scale_lower in MODES:
            intervals_list = MODES[scale_lower]
            name = f"{root} {scale_lower}"
        elif scale_lower in ('major', 'ionian'):
            intervals_list = MAJOR_SCALE_INTERVALS
            name = f"{root} major"
        elif scale_lower in ('minor', 'natural minor', 'aeolian'):
            intervals_list = MINOR_SCALE_INTERVALS
            name = f"{root} natural minor"
        elif scale_lower == 'harmonic minor':
            intervals_list = HARMONIC_MINOR
            name = f"{root} harmonic minor"
        else:
            intervals_list = MAJOR_SCALE_INTERVALS
            name = f"{root} major"

        root_st = note_to_semitone(root)
        prefer_sharps = 'b' not in root.lower() or root in ('B',)
        notes = [semitone_to_note(root_st + i, prefer_sharps) for i in intervals_list]

        return {
            'scale': name,
            'root': root,
            'type': scale_type,
            'notes': notes,
            'intervals': intervals_list,
        }

    def check_voice_leading(self, soprano: list, alto: list, tenor: list, bass: list) -> dict:
        """Basic parallel fifths/octaves check (simplified)."""
        issues = []

        def interval_class(a: str, b: str) -> int:
            def n(note: str) -> int:
                note_map = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
                base = note[0].upper()
                mod = note.count('#') - note.count('b')
                return (note_map.get(base, 0) + mod) % 12
            return (n(b) - n(a)) % 12

        voices = [('soprano', soprano), ('alto', alto), ('tenor', tenor), ('bass', bass)]

        for i in range(min(len(soprano), len(alto), len(tenor), len(bass)) - 1):
            for vi, (vname1, v1) in enumerate(voices):
                for vname2, v2 in voices[vi + 1:]:
                    if i < len(v1) - 1 and i < len(v2) - 1:
                        ic1 = interval_class(v1[i], v2[i])
                        ic2 = interval_class(v1[i + 1], v2[i + 1])
                        if ic1 == ic2 == 7:
                            issues.append(f"Parallel fifths: {vname1}-{vname2} between chords {i+1}-{i+2}")
                        if ic1 == ic2 == 0:
                            issues.append(f"Parallel octaves: {vname1}-{vname2} between chords {i+1}-{i+2}")

        return {
            'issues': issues,
            'clean': len(issues) == 0,
            'rule_reference': VOICE_LEADING_RULES[:3] if issues else [],
        }

    # ── LLM-powered analysis ───────────────────────────────────────────────────

    async def analyze(self, question: str, context: str = '', level_override: str = '') -> str:
        """
        Main entry point. Analyzes music theory questions, explains concepts,
        checks work, or generates exercises.
        """
        if not self._llm_fn:
            return self._local_answer(question)

        level = level_override or self._profile.level
        level_instruction = AI_LEVEL_PROMPTS.get(level, AI_LEVEL_PROMPTS['ap'])

        # Build concept context from profile
        weak = self._profile.weak_concepts
        profile_hint = ''
        if weak:
            profile_hint = f"\nNote: The student struggles with: {', '.join(weak[:4])}. Address those gaps if relevant."

        # Teacher pattern context
        teacher_ctx = ''
        if self._profile.teacher_patterns:
            teacher_ctx = f"\nTeacher style observed: {'; '.join(self._profile.teacher_patterns[:3])}"

        prompt = (
            f"You are CORVUS, a music theory tutor. {level_instruction}\n"
            f"{profile_hint}{teacher_ctx}\n\n"
            f"{('Context from worksheet:' + chr(10) + context + chr(10)) if context else ''}"
            f"Question: {question}\n\n"
            "Answer clearly and helpfully. For ear training or recognition tasks, include examples. "
            "For SATB/voice leading, cite specific rules. For exercises, make them concrete."
        )

        try:
            response = await self._llm_fn(prompt)
            # Detect and record which concept was addressed
            concept = self._detect_concept(question)
            if concept:
                self._session_qa.append({'q': question, 'concept': concept, 'a': response[:200]})
            self._profile.session_count += 1
            self._save()
            return response
        except Exception as e:
            return f"Music theory analysis unavailable, sir: {e}"

    async def analyze_from_image(self, image_b64: str, question: str = '') -> str:
        """Analyze sheet music, worksheet, or notation from a camera frame."""
        if not self._vision_fn:
            return "Vision not available — cannot analyze sheet music from image."

        prompt = (
            "You are analyzing a music theory worksheet or sheet music. "
            "Identify: clef, key signature, time signature, notes, rests, chord symbols, "
            "Roman numerals, figured bass, or any theory exercise visible. "
        )
        if question:
            prompt += f"\nSpecifically answer: {question}"
        else:
            prompt += "\nDescribe what you see and provide helpful analysis or hints."

        try:
            return await self._vision_fn(image_b64, prompt)
        except Exception as e:
            return f"Could not analyze image: {e}"

    async def generate_exercise(self, concept: str, difficulty: str = 'medium') -> str:
        """Generate a targeted practice exercise for a weak concept."""
        if not self._llm_fn:
            return self._local_exercise(concept)

        prompt = (
            f"Generate a focused music theory practice exercise for: {concept}.\n"
            f"Difficulty: {difficulty}. Student level: {self._profile.level}.\n"
            f"Format: present 3-5 problems with clear instructions. "
            "Include answers at the bottom separated by '---ANSWERS---'."
        )
        try:
            return await self._llm_fn(prompt)
        except Exception as e:
            return f"Could not generate exercise: {e}"

    async def generate_targeted_exercises(self) -> str:
        """Generate exercises targeting the user's weakest concepts."""
        weak = self._profile.weak_concepts[:3]
        if not weak:
            return "Your theory profile looks strong! Keep practicing all areas."

        focus = ', '.join(weak)
        return await self.generate_exercise(focus, 'medium')

    async def explain_concept(self, concept: str, detail_level: str = '') -> str:
        """Full concept explanation at user's level."""
        level = detail_level or self._profile.level
        prompt = (
            f"Explain '{concept}' in music theory clearly for a {level} student. "
            "Include: definition, why it matters, a musical example, and one memory trick or tip."
        )
        if self._llm_fn:
            try:
                return await self._llm_fn(prompt)
            except Exception:
                pass
        return f"Please ask me about {concept} and I'll explain it in detail."

    async def check_answer(self, question: str, answer: str, concept: str = '') -> dict:
        """Check a student's answer and record for gap tracking."""
        if not self._llm_fn:
            return {'verdict': 'unknown', 'feedback': 'LLM required for answer checking.'}

        prompt = (
            f"Music theory question: {question}\n"
            f"Student's answer: {answer}\n\n"
            "Evaluate the answer. Return JSON:\n"
            '{"correct": true/false, "score": 0-100, "feedback": "explanation", '
            '"correct_answer": "what the correct answer is", "concept": "concept being tested"}'
        )
        try:
            raw = await self._llm_fn(prompt)
            result = json.loads(raw)
            # Record in profile
            detected_concept = result.get('concept') or concept or self._detect_concept(question)
            if detected_concept:
                self._profile.record(detected_concept, result.get('correct', False))
                self._save()
            return result
        except Exception:
            return {
                'correct': None,
                'feedback': 'Could not evaluate answer automatically.',
                'concept': concept,
            }

    def learn_teacher_pattern(self, pattern: str):
        """Record an observed teacher worksheet style or preference."""
        if pattern and pattern not in self._profile.teacher_patterns:
            self._profile.teacher_patterns.append(pattern)
            if len(self._profile.teacher_patterns) > 30:
                self._profile.teacher_patterns = self._profile.teacher_patterns[-30:]
            self._save()

    def record_packet(self, name: str):
        """Track a worksheet/packet the user worked on."""
        if name and name not in self._profile.packet_names_seen:
            self._profile.packet_names_seen.append(name)
            self._save()

    # ── Local fallbacks (no LLM) ───────────────────────────────────────────────

    def _local_answer(self, question: str) -> str:
        q = question.lower()
        if 'parallel fifth' in q:
            return "Parallel fifths occur when two voices move in the same direction by the same interval (a perfect fifth). They are generally avoided in common-practice voice leading because they weaken the independence of the voices."
        if 'leading tone' in q:
            return "The leading tone is the 7th scale degree, a half step below the tonic. It has a strong tendency to resolve upward to the tonic."
        if 'dominant' in q and 'secondary' in q:
            return "A secondary dominant is a dominant-function chord applied to a scale degree other than the tonic. Written as V/x or V7/x, it temporarily tonicizes that chord."
        if 'cadence' in q:
            return f"Common cadence types: {', '.join(CADENCE_PATTERNS.keys())}. Authentic cadence: V→I. Plagal: IV→I. Half: ends on V. Deceptive: V→vi."
        return "LLM not available. Try asking about a specific concept or interval."

    def _local_exercise(self, concept: str) -> str:
        exercises = {
            'intervals': "1. Identify: C up to G = ? | 2. Identify: D up to F = ? | 3. Spell a minor 6th above A. | 4. Spell a tritone above F.",
            'key_signatures': "1. How many sharps in D major? | 2. Name the key with 4 flats. | 3. What is the relative minor of Bb major?",
            'chord_quality': "1. Spell a D diminished triad. | 2. Spell G dominant 7th. | 3. What quality is F-A-C? | 4. Spell B half-diminished 7th.",
        }
        return exercises.get(concept, f"Practice {concept} by identifying examples in your textbook.")

    # ── Concept detection ──────────────────────────────────────────────────────

    def _detect_concept(self, text: str) -> Optional[str]:
        t = text.lower()
        if any(w in t for w in ['interval', 'half step', 'whole step', '3rd', '5th', '4th', '6th', '7th']):
            return 'intervals'
        if any(w in t for w in ['chord', 'triad', 'seventh', 'dominant', 'diminished', 'augmented']):
            return 'chord_quality'
        if any(w in t for w in ['roman numeral', 'i ', 'ii ', 'iii ', 'iv ', 'v ', 'vi ', 'vii ']):
            return 'roman_numerals'
        if any(w in t for w in ['voice leading', 'parallel', 'satb', 'soprano', 'alto', 'tenor', 'bass']):
            return 'voice_leading'
        if any(w in t for w in ['scale', 'mode', 'major', 'minor', 'dorian', 'lydian']):
            return 'scales'
        if any(w in t for w in ['key signature', 'sharps', 'flats', 'key of']):
            return 'key_signatures'
        if any(w in t for w in ['cadence', 'authentic', 'plagal', 'half cadence', 'deceptive']):
            return 'cadences'
        if any(w in t for w in ['figured bass', 'figured', '6/4', '6/5', '4/3', '2']):
            return 'figured_bass'
        if any(w in t for w in ['modulation', 'pivot', 'tonicize', 'secondary dominant']):
            return 'modulation'
        if any(w in t for w in ['rhythm', 'meter', 'time signature', 'beat', 'triplet', 'syncopation']):
            return 'rhythm'
        return None

    # ── Ear training ───────────────────────────────────────────────────────────

    async def ear_training_drill(self, drill_type: str = 'intervals', count: int = 5) -> str:
        """Generate an ear training drill description."""
        if not self._llm_fn:
            return f"Ear training drill: {drill_type}. Listen and identify {count} examples."

        prompt = (
            f"Create a text-based ear training drill for: {drill_type}. "
            f"Generate {count} exercises with descriptions (e.g., 'Play C4 then G4 — what interval is this?'). "
            f"Student level: {self._profile.level}. Include answers at end."
        )
        try:
            return await self._llm_fn(prompt)
        except Exception:
            return "Ear training drill generation unavailable."

    # ── Persistence ────────────────────────────────────────────────────────────

    def _save(self):
        self.SAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(self.SAVE_PATH, 'w') as f:
            json.dump(self._profile.to_dict(), f, indent=2)

    def _load(self):
        if self.SAVE_PATH.exists():
            try:
                with open(self.SAVE_PATH) as f:
                    data = json.load(f)
                self._profile = TheoryProfile.from_dict(data)
                print(f"[MusicTheory] Profile loaded — level: {self._profile.level}, sessions: {self._profile.session_count}")
            except Exception as e:
                print(f"[MusicTheory] Could not load profile: {e}")

    def get_status(self) -> dict:
        return {
            'level': self._profile.level,
            'instrument': self._profile.instrument,
            'session_count': self._profile.session_count,
            'weak_concepts': self._profile.weak_concepts[:5],
            'strong_concepts': self._profile.strong_concepts[:5],
            'llm_available': self._llm_fn is not None,
            'vision_available': self._vision_fn is not None,
        }

    def set_level(self, level: str) -> str:
        if level.lower() in AI_LEVEL_PROMPTS:
            self._profile.level = level.lower()
            self._save()
            return f"Theory level set to {level}, sir."
        return f"Unknown level. Valid: {', '.join(AI_LEVEL_PROMPTS.keys())}"

    def set_instrument(self, instrument: str) -> str:
        self._profile.instrument = instrument.lower()
        self._save()
        return f"Instrument set to {instrument}, sir."


music_theory = MusicTheoryEngine()

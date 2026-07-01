"""
CORVUS Writing Style Engine — learns Ian's voice from transcripts + documents,
then produces style-matched prose that reads naturally human.
"""
import asyncio
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import httpx

PROFILE_PATH = Path.home() / 'Documents' / 'CORVUS' / 'writing_profile.json'
DOCS_DIR = Path.home() / 'Documents' / 'CORVUS' / 'StyleSamples'
MAX_SAMPLES = 200
MIN_SAMPLE_WORDS = 10


@dataclass
class StyleProfile:
    avg_sentence_length: float = 15.0
    vocabulary: list[str] = field(default_factory=list)
    common_phrases: list[str] = field(default_factory=list)
    punctuation_style: dict = field(default_factory=dict)
    tone_descriptors: list[str] = field(default_factory=list)
    sample_count: int = 0
    raw_samples: list[str] = field(default_factory=list)
    last_updated: str = ''

    def to_dict(self) -> dict:
        return {
            'avg_sentence_length': self.avg_sentence_length,
            'vocabulary': self.vocabulary[:100],
            'common_phrases': self.common_phrases[:50],
            'punctuation_style': self.punctuation_style,
            'tone_descriptors': self.tone_descriptors,
            'sample_count': self.sample_count,
            'raw_samples': self.raw_samples[-50:],
            'last_updated': self.last_updated,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'StyleProfile':
        p = cls()
        for k, v in d.items():
            if hasattr(p, k):
                setattr(p, k, v)
        return p


class WritingStyleEngine:
    def __init__(self, vault_dir: Optional[Path] = None):
        self._vault_dir = vault_dir
        self._docs_dir = (vault_dir / 'StyleSamples') if vault_dir else DOCS_DIR
        self._docs_dir.mkdir(parents=True, exist_ok=True)
        self._profile = StyleProfile()
        self._llm_fn: Optional[Callable] = None  # async fn(prompt) -> str
        self._on_update: Optional[Callable] = None
        self._load_profile()

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_callbacks(self, on_update: Callable):
        self._on_update = on_update

    @property
    def profile(self) -> StyleProfile:
        return self._profile

    @property
    def has_samples(self) -> bool:
        return self._profile.sample_count >= 3

    # ── Ingestion ──────────────────────────────────────────────────────────────

    async def ingest_text(self, text: str, source: str = 'manual') -> int:
        """Add raw text as a style sample. Returns word count."""
        sentences = self._split_sentences(text)
        added = 0
        for s in sentences:
            words = s.split()
            if len(words) >= MIN_SAMPLE_WORDS:
                self._profile.raw_samples.append(s.strip())
                added += len(words)

        self._profile.raw_samples = self._profile.raw_samples[-MAX_SAMPLES:]
        self._profile.sample_count += added
        self._rebuild_profile()
        self._save_profile()

        # Save source doc
        ts = time.strftime('%Y%m%d_%H%M%S')
        doc_path = self._docs_dir / f'{source}_{ts}.txt'
        doc_path.write_text(text, encoding='utf-8')

        if self._on_update:
            await self._on_update(self._profile)

        return added

    async def ingest_transcript(self, transcript: str):
        """Feed a voice transcript — converts spoken to written style markers."""
        # Strip filler words for analysis but keep authentic phrasing
        cleaned = re.sub(r'\b(um|uh|like|you know|i mean)\b', '', transcript, flags=re.I)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        if cleaned:
            await self.ingest_text(cleaned, 'transcript')

    async def ingest_google_doc(self, url_or_id: str) -> str:
        """Fetch a public Google Doc as plain text and ingest it."""
        doc_id = self._extract_doc_id(url_or_id)
        if not doc_id:
            return 'Invalid Google Doc URL or ID.'

        export_url = f'https://docs.google.com/document/d/{doc_id}/export?format=txt'
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(export_url, follow_redirects=True)
                if resp.status_code != 200:
                    return f'Could not fetch document (status {resp.status_code}). Make sure it is publicly accessible.'
                text = resp.text.strip()
        except Exception as e:
            return f'Failed to fetch document: {e}'

        if not text:
            return 'Document appears to be empty.'

        word_count = await self.ingest_text(text, 'google_doc')
        return f'Ingested {word_count} words from Google Doc. Style profile updated.'

    # ── Rewriting ──────────────────────────────────────────────────────────────

    async def humanize(self, text: str, context: str = '') -> str:
        """Rewrite text to match Ian's voice and style."""
        if not self._llm_fn:
            return text

        style_desc = self._build_style_description()
        samples = '\n'.join(self._profile.raw_samples[-8:]) if self._profile.raw_samples else 'No samples yet.'

        prompt = (
            "You are a writing style rewriter. Your job is to rewrite the given text to sound "
            "exactly like a specific person based on their writing samples.\n\n"
            f"WRITING STYLE PROFILE:\n{style_desc}\n\n"
            f"AUTHENTIC WRITING SAMPLES:\n{samples}\n\n"
            f"TEXT TO REWRITE:\n{text}\n\n"
            f"{'ADDITIONAL CONTEXT: ' + context if context else ''}\n\n"
            "Rules:\n"
            "1. Match the vocabulary, rhythm, and sentence length from the samples\n"
            "2. Use natural transitions and connectors the person uses\n"
            "3. Vary sentence structure — mix short punchy sentences with longer ones\n"
            "4. Include small imperfections that real writers have (occasional em-dash, etc.)\n"
            "5. DO NOT use AI tell-tales: no 'delve', 'tapestry', 'certainly', 'I'd be happy to', 'crucially'\n"
            "6. Match the tone: casual/formal/enthusiastic as shown in samples\n"
            "7. Output ONLY the rewritten text, nothing else."
        )

        try:
            return await self._llm_fn(prompt)
        except Exception as e:
            return f'[Rewrite failed: {e}]\n\n{text}'

    async def generate_in_style(self, topic: str, length: str = 'medium') -> str:
        """Generate new content on a topic in Ian's voice."""
        if not self._llm_fn:
            return ''

        length_guide = {'short': '2-3 sentences', 'medium': '2-3 paragraphs', 'long': '5-7 paragraphs'}
        style_desc = self._build_style_description()
        samples = '\n'.join(self._profile.raw_samples[-6:]) if self._profile.raw_samples else ''

        sample_block = ("Sample writing for reference:\n" + samples) if samples else ""
        prompt = (
            f"Write {length_guide.get(length, '2-3 paragraphs')} about: {topic}\n\n"
            f"Write in this person's exact style:\n{style_desc}\n\n"
            f"{sample_block}\n\n"
            "Rules:\n"
            "- Match their vocabulary and rhythm exactly\n"
            "- No AI buzzwords (delve, tapestry, multifaceted, crucially, certainly)\n"
            "- Vary sentence length naturally\n"
            "- Sound like a real person wrote this, not a language model\n"
            "Output ONLY the written content."
        )

        try:
            return await self._llm_fn(prompt)
        except Exception as e:
            return f'[Generation failed: {e}]'

    async def analyze_detectability(self, text: str) -> dict:
        """Rough analysis of how 'AI-like' the text reads."""
        if not self._llm_fn:
            return {}

        ai_tells = [
            'delve', 'tapestry', 'certainly', 'i\'d be happy', 'multifaceted',
            'crucially', 'in conclusion', 'in summary', 'it is worth noting',
            'it\'s important to', 'as an ai', 'i cannot', 'tailored', 'leverage',
            'foster', 'realm', 'embark', 'navigate', 'nuanced', 'pivotal',
        ]
        text_lower = text.lower()
        found_tells = [w for w in ai_tells if w in text_lower]

        sentences = self._split_sentences(text)
        avg_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
        sentence_lengths = [len(s.split()) for s in sentences]
        variance = sum((l - avg_len) ** 2 for l in sentence_lengths) / max(len(sentence_lengths), 1)

        # Low variance + high avg length + AI tells = risky
        risk_score = len(found_tells) * 15
        if avg_len > 20:
            risk_score += 20
        if variance < 10:
            risk_score += 20
        risk_score = min(100, risk_score)

        return {
            'risk_score': risk_score,
            'ai_tells_found': found_tells,
            'avg_sentence_length': round(avg_len, 1),
            'sentence_variety': round(variance, 1),
            'assessment': 'HIGH RISK' if risk_score > 60 else 'MEDIUM RISK' if risk_score > 30 else 'LOW RISK',
        }

    # ── Profile management ─────────────────────────────────────────────────────

    def _rebuild_profile(self):
        samples = self._profile.raw_samples
        if not samples:
            return

        all_text = ' '.join(samples)
        sentences = self._split_sentences(all_text)

        lengths = [len(s.split()) for s in sentences if s.split()]
        self._profile.avg_sentence_length = sum(lengths) / max(len(lengths), 1)

        words = re.findall(r'\b[a-z]{4,}\b', all_text.lower())
        word_freq = Counter(words)
        common_stopwords = {'this', 'that', 'with', 'from', 'have', 'been', 'they', 'their',
                            'will', 'when', 'what', 'which', 'then', 'than', 'also', 'more',
                            'some', 'just', 'like', 'very', 'even', 'well', 'much', 'about'}
        self._profile.vocabulary = [
            w for w, _ in word_freq.most_common(200)
            if w not in common_stopwords
        ][:100]

        bigrams = []
        word_list = all_text.lower().split()
        for i in range(len(word_list) - 1):
            bigrams.append(f'{word_list[i]} {word_list[i+1]}')
        bigram_freq = Counter(bigrams)
        self._profile.common_phrases = [p for p, c in bigram_freq.most_common(30) if c > 1]

        exclamation_rate = all_text.count('!') / max(len(sentences), 1)
        question_rate = all_text.count('?') / max(len(sentences), 1)
        self._profile.punctuation_style = {
            'exclamation_rate': round(exclamation_rate, 2),
            'question_rate': round(question_rate, 2),
            'uses_em_dash': '—' in all_text or ' -- ' in all_text,
            'uses_ellipsis': '...' in all_text,
        }

        self._profile.last_updated = time.strftime('%Y-%m-%d %H:%M:%S')

    def _build_style_description(self) -> str:
        p = self._profile
        if p.sample_count == 0:
            return 'No style samples loaded yet.'

        parts = [
            f'Average sentence length: {p.avg_sentence_length:.0f} words',
            f'Characteristic vocabulary: {", ".join(p.vocabulary[:20])}',
        ]

        if p.common_phrases:
            parts.append(f'Frequent phrases: {", ".join(p.common_phrases[:10])}')

        ps = p.punctuation_style
        if ps.get('exclamation_rate', 0) > 0.1:
            parts.append('Uses exclamation marks frequently')
        if ps.get('uses_em_dash'):
            parts.append('Uses em-dashes or double-dashes')
        if ps.get('uses_ellipsis'):
            parts.append('Uses ellipsis for trailing thoughts')
        if p.avg_sentence_length < 12:
            parts.append('Tends toward short, punchy sentences')
        elif p.avg_sentence_length > 20:
            parts.append('Tends toward longer, more detailed sentences')

        parts.append(f'Based on {p.sample_count} words of authentic text.')
        return '\n'.join(f'- {p}' for p in parts)

    def _split_sentences(self, text: str) -> list[str]:
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    @staticmethod
    def _extract_doc_id(url_or_id: str) -> Optional[str]:
        if '/d/' in url_or_id:
            m = re.search(r'/d/([a-zA-Z0-9_-]+)', url_or_id)
            return m.group(1) if m else None
        if re.match(r'^[a-zA-Z0-9_-]{25,}$', url_or_id):
            return url_or_id
        return None

    def _save_profile(self):
        try:
            PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
            PROFILE_PATH.write_text(json.dumps(self._profile.to_dict(), indent=2), encoding='utf-8')
        except Exception:
            pass

    def _load_profile(self):
        try:
            if PROFILE_PATH.exists():
                data = json.loads(PROFILE_PATH.read_text(encoding='utf-8'))
                self._profile = StyleProfile.from_dict(data)
        except Exception:
            self._profile = StyleProfile()

    def status_summary(self) -> str:
        p = self._profile
        if p.sample_count == 0:
            return 'No writing samples loaded. Share Google Docs or paste text to train your style.'
        return (
            f'{p.sample_count} words analysed · '
            f'avg sentence {p.avg_sentence_length:.0f} words · '
            f'last updated {p.last_updated}'
        )


style_engine = WritingStyleEngine()

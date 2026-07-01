"""
CORVUS Design Intelligence — the taste graph and aesthetic memory system.

Learns everything about Ian's visual preferences through:
  - Accepted/rejected code changes (with weighted learning)
  - Vision board ingestion (screenshots, websites, references)
  - Intent mapping (feeling → design parameters)
  - Continuous observation of manual edits
  - Named design profiles (CORVUS_CORE, CINEMATIC_MINIMAL, etc.)
  - Cross-session persistence via DESIGN_MEMORY.md in workspace

The taste graph is the endgame:
  CORVUS generates design that FEELS like Ian before he describes it.
"""

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable


# ── Storage paths ─────────────────────────────────────────────────────────────

INTEL_PATH = Path.home() / 'Documents' / 'CORVUS' / 'design_intelligence.json'
GLOBAL_MEMORY_PATH = Path.home() / '.claude' / 'design-memory.md'


# ── Preference categories ─────────────────────────────────────────────────────

PREFERENCE_CATEGORIES = [
    'color', 'spacing', 'typography', 'layout_density',
    'animation', 'visual_hierarchy', 'emotional_tone',
    'borders', 'shadows', 'interaction', 'component_style',
]

# Maps emotional intent words → concrete design parameter hints
INTENT_MAP: dict[str, dict] = {
    'iron man hud': {
        'palette': 'deep navy/black bg, electric cyan accents, orange energy accents',
        'typography': 'geometric sans-serif, wide letter-spacing, all-caps labels',
        'spacing': 'tight, data-dense, no wasted space',
        'borders': 'hairline 1px, glowing cyan edges',
        'animation': 'scanlines, sweep effects, pulsing dots',
        'shadows': 'outer glow not drop shadow',
        'density': 'information-dense HUD',
    },
    'premium': {
        'palette': 'dark background, gold or platinum accents, deep contrast',
        'typography': 'high-quality serif or geometric sans, generous tracking',
        'spacing': 'generous whitespace, breathing room',
        'borders': 'minimal or none, clean edges',
        'animation': 'slow elegant transitions, no bounce',
        'shadows': 'deep layered shadows, subtle',
        'density': 'focused, curated',
    },
    'cinematic': {
        'palette': 'near-black background, single dominant accent, film grain',
        'typography': 'wide-tracked caps, editorial style',
        'spacing': 'dramatic asymmetry, large breathing room',
        'borders': 'minimal, thin accent lines',
        'animation': 'parallax, slow reveals, cinematic easing',
        'shadows': 'volumetric, dramatic depth',
        'density': 'sparse, impactful',
    },
    'minimal': {
        'palette': 'white or off-white, single accent, lots of negative space',
        'typography': 'clean sans-serif, regular weight, subtle hierarchy',
        'spacing': 'generous padding, open layouts',
        'borders': 'hairline or none',
        'animation': 'instant or imperceptibly fast',
        'shadows': 'none or extremely subtle',
        'density': 'sparse',
    },
    'cybernetic': {
        'palette': 'black bg, electric blue/green neon accents, matrix-like',
        'typography': 'monospace or tech geometric, glitch effects',
        'spacing': 'tight grid, modular',
        'borders': 'glowing, dashed technical lines',
        'animation': 'glitch, digital noise, scan effects',
        'shadows': 'neon glow',
        'density': 'dense, data-heavy',
    },
    'luxury': {
        'palette': 'black + gold, or navy + champagne, or charcoal + rose gold',
        'typography': 'high-end serif, refined tracking, italic accents',
        'spacing': 'editorial proportions, golden ratio',
        'borders': 'gold hairlines, emboss feel',
        'animation': 'silk-smooth, slow elegant',
        'shadows': 'rich depth, velvety',
        'density': 'curated, never cluttered',
    },
    'tactical': {
        'palette': 'dark olive/charcoal, amber/orange accents, utilitarian',
        'typography': 'condensed sans, stencil-adjacent, functional',
        'spacing': 'tight functional grid',
        'borders': 'solid utilitarian, corner brackets',
        'animation': 'snap, no fluff',
        'shadows': 'minimal, functional',
        'density': 'information-rich, structured',
    },
    'academic': {
        'palette': 'cream/off-white or dark parchment, ink black, muted accent',
        'typography': 'serif body, clear hierarchy, generous line-height',
        'spacing': 'book-like margins, structured columns',
        'borders': 'simple rule lines',
        'animation': 'minimal, no distraction',
        'shadows': 'paper-like subtle depth',
        'density': 'comfortable reading density',
    },
    'military precision': {
        'palette': 'black, dark green, amber, high contrast',
        'typography': 'condensed technical, monospace data',
        'spacing': 'exact grid, no ambiguity',
        'borders': 'hard edges, corner tabs',
        'animation': 'snap transitions, status flashes',
        'shadows': 'none, flat',
        'density': 'maximum data density',
    },
    'neural luxury': {
        'palette': 'deep black, violet/indigo glow, silver accents',
        'typography': 'futuristic serif/geometric hybrid, wide tracking',
        'spacing': 'editorial but dense, layered depth',
        'borders': 'subtle gradient borders, aurora-like edges',
        'animation': 'particle effects, slow morphing gradients',
        'shadows': 'volumetric color-tinted shadows',
        'density': 'rich but refined',
    },
}

# Named built-in design language profiles
BUILT_IN_PROFILES: dict[str, dict] = {
    'CORVUS_CORE': {
        'description': 'The default CORVUS aesthetic — Iron Man HUD, electric cyan on deep navy',
        'colors': {'bg': '#000508', 'primary': '#00D4FF', 'accent': '#FF6B00', 'text': '#a0e8f8'},
        'spacing': 'tight',
        'typography': 'Orbitron/Rajdhani/Share Tech Mono, geometric, wide-tracked',
        'borders': 'hairline 1px glowing cyan',
        'animation': 'scanlines, sweep, pulse',
        'density': 'HUD-dense',
        'philosophy': 'Every pixel earns its place. Data over decoration.',
    },
    'CINEMATIC_MINIMAL': {
        'description': 'Film-inspired, dark, single accent, slow reveals',
        'colors': {'bg': '#0a0a0a', 'primary': '#ffffff', 'accent': '#c9a84c', 'text': '#e8e8e8'},
        'spacing': 'generous',
        'typography': 'Playfair Display or DM Serif, wide tracking caps',
        'borders': 'hairline gold or none',
        'animation': 'slow parallax, fade, cinematic easing',
        'density': 'sparse editorial',
        'philosophy': 'Less is not just more — it is everything.',
    },
    'TACTICAL_GLASS': {
        'description': 'Military-grade glassmorphism, amber on charcoal',
        'colors': {'bg': '#0f1014', 'primary': '#FF8C00', 'accent': '#00FF88', 'text': '#cccccc'},
        'spacing': 'tight functional',
        'typography': 'Barlow Condensed, monospace data',
        'borders': 'corner brackets, dashed technical',
        'animation': 'snap, status flash, no bounce',
        'density': 'information-rich',
        'philosophy': 'Function drives form. Clarity under pressure.',
    },
    'INDUSTRIAL_HUD': {
        'description': 'Heavy industrial interface, dark steel, sharp edges',
        'colors': {'bg': '#111214', 'primary': '#FF3355', 'accent': '#ffcc00', 'text': '#b0b0b0'},
        'spacing': 'tight grid',
        'typography': 'Bebas Neue, Impact-adjacent, all-caps',
        'borders': 'heavy 2px, corner rivets',
        'animation': 'mechanical, no easing',
        'density': 'maximum',
        'philosophy': 'Built to last. Brutally functional.',
    },
    'SCHOLAR_DARK': {
        'description': 'Academic excellence in dark mode, readable and dignified',
        'colors': {'bg': '#141414', 'primary': '#d4af37', 'accent': '#7c9cbf', 'text': '#e8e6e0'},
        'spacing': 'book margins, comfortable',
        'typography': 'EB Garamond or Spectral, clear hierarchy',
        'borders': 'subtle rule lines',
        'animation': 'none or minimal',
        'density': 'reading density',
        'philosophy': 'Intellect made visible. Nothing that distracts from thought.',
    },
    'NEURAL_LUXURY': {
        'description': 'Deep indigo-black, violet glow, editorial sophistication meets future tech',
        'colors': {'bg': '#080810', 'primary': '#9f7dff', 'accent': '#ff6bca', 'text': '#d4d0ff'},
        'spacing': 'editorial generous',
        'typography': 'Space Grotesk or Neue Montreal, refined tracking',
        'borders': 'gradient aurora borders',
        'animation': 'morphing gradient, particle, silk transitions',
        'density': 'rich but never cluttered',
        'philosophy': 'Where intelligence becomes art.',
    },
}


# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class TasteNode:
    """A single node in the taste graph — something loved or rejected."""
    node_id: str
    label: str                    # human description
    category: str                 # color/spacing/typography/etc.
    weight: float                 # +1.0 loved → -1.0 hated
    source: str                   # 'change', 'voice', 'vision_board', 'observation'
    evidence: list[str]           # specific examples that shaped this
    created_at: float = field(default_factory=time.time)
    last_reinforced: float = field(default_factory=time.time)
    reinforcement_count: int = 1

    def reinforce(self, delta: float):
        self.weight = max(-1.0, min(1.0, self.weight + delta))
        self.last_reinforced = time.time()
        self.reinforcement_count += 1

    @property
    def strength_label(self) -> str:
        if self.weight >= 0.7:
            return 'STRONG LIKE'
        if self.weight >= 0.3:
            return 'LIKE'
        if self.weight >= -0.2:
            return 'NEUTRAL'
        if self.weight >= -0.6:
            return 'DISLIKE'
        return 'STRONG REJECTION'

    def to_dict(self) -> dict:
        return {
            'node_id': self.node_id,
            'label': self.label,
            'category': self.category,
            'weight': round(self.weight, 3),
            'source': self.source,
            'evidence': self.evidence[-5:],
            'created_at': self.created_at,
            'last_reinforced': self.last_reinforced,
            'reinforcement_count': self.reinforcement_count,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'TasteNode':
        return cls(
            node_id=d['node_id'],
            label=d['label'],
            category=d.get('category', 'general'),
            weight=d.get('weight', 0.5),
            source=d.get('source', 'change'),
            evidence=d.get('evidence', []),
            created_at=d.get('created_at', time.time()),
            last_reinforced=d.get('last_reinforced', time.time()),
            reinforcement_count=d.get('reinforcement_count', 1),
        )


@dataclass
class DesignProfile:
    """Named design language profile."""
    name: str
    description: str
    colors: dict
    spacing: str
    typography: str
    borders: str
    animation: str
    density: str
    philosophy: str
    custom: bool = False
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'description': self.description,
            'colors': self.colors,
            'spacing': self.spacing,
            'typography': self.typography,
            'borders': self.borders,
            'animation': self.animation,
            'density': self.density,
            'philosophy': self.philosophy,
            'custom': self.custom,
            'created_at': self.created_at,
        }

    def to_prompt_string(self) -> str:
        return (
            f"Design Profile: {self.name}\n"
            f"Philosophy: {self.philosophy}\n"
            f"Colors: {self.colors}\n"
            f"Spacing: {self.spacing} | Density: {self.density}\n"
            f"Typography: {self.typography}\n"
            f"Borders: {self.borders} | Animation: {self.animation}"
        )


@dataclass
class IntelligenceState:
    """Full persisted design intelligence state."""
    taste_nodes: list[TasteNode] = field(default_factory=list)
    explicit_rules: list[str] = field(default_factory=list)      # hard rules
    explicit_rejections: list[str] = field(default_factory=list) # hard bans
    custom_profiles: list[DesignProfile] = field(default_factory=list)
    active_profile: Optional[str] = None
    vision_board_extractions: list[dict] = field(default_factory=list)
    preference_trends: list[dict] = field(default_factory=list)   # rolling trend log
    last_updated: str = ''
    session_count: int = 0


class DesignIntelligence:
    """
    The full design intelligence system. Replaces and extends design_memory.py.
    Persists to JSON + exports Markdown for cross-session Claude Code access.
    """
    MAX_NODES = 300
    MAX_VISION_BOARDS = 50

    def __init__(self):
        self._state = IntelligenceState()
        self._llm_fn: Optional[Callable] = None
        self._vision_fn: Optional[Callable] = None
        self._workspace: Optional[Path] = None
        self._profiles: dict[str, DesignProfile] = {}
        self._load()
        self._init_builtin_profiles()

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_vision(self, fn: Callable):
        self._vision_fn = fn

    def set_workspace(self, path: Optional[str]):
        if path:
            self._workspace = Path(path)
            self._export_workspace_memory()

    @property
    def active_profile(self) -> Optional[DesignProfile]:
        name = self._state.active_profile
        if name:
            return self._profiles.get(name)
        return None

    @property
    def strong_rejections(self) -> list[TasteNode]:
        return [n for n in self._state.taste_nodes if n.weight <= -0.4]

    @property
    def strong_likes(self) -> list[TasteNode]:
        return [n for n in self._state.taste_nodes if n.weight >= 0.5]

    # ── Taste graph: recording ─────────────────────────────────────────────────

    def record_acceptance(self, intent: str, change_summary: str, category: str = 'general'):
        """Called when a code change is accepted. Adds positive weight."""
        label = self._extract_pattern_label(change_summary)
        self._upsert_node(label, category, delta=+0.2, source='change', evidence=change_summary[:100])
        self._state.last_updated = datetime.now().isoformat()
        self._save()

    def record_rejection(self, intent: str, feedback: str = '', category: str = 'general'):
        """
        Called when a change is rejected. STRONG negative weight.
        Rejections are twice as powerful as acceptances.
        """
        label = self._extract_pattern_label(feedback or intent)
        self._upsert_node(label, category, delta=-0.4, source='change', evidence=feedback[:100] or intent[:100])

        # Also add to explicit rejections if strong language used
        strong_words = ['never', 'hate', 'terrible', 'awful', 'cheap', 'horrible', 'disgusting', 'avoid']
        if any(w in (feedback + intent).lower() for w in strong_words):
            clean = (feedback or intent).strip()
            if clean not in self._state.explicit_rejections:
                self._state.explicit_rejections.append(clean)
                self._state.explicit_rejections = self._state.explicit_rejections[-30:]

        self._state.last_updated = datetime.now().isoformat()
        self._save()

    def add_explicit_rule(self, rule: str):
        """Hard rule: 'always X' — stored separately from weighted nodes."""
        rule = rule.strip()
        if rule not in self._state.explicit_rules:
            self._state.explicit_rules.append(rule)
            self._state.explicit_rules = self._state.explicit_rules[-50:]
            # Also add as a strong positive node
            self._upsert_node(rule, 'rule', delta=+0.8, source='voice', evidence=rule)
            self._save()
            self._export_workspace_memory()

    def add_explicit_rejection(self, rejection: str):
        """Hard rejection: 'never X' — maximum negative weight."""
        rejection = rejection.strip()
        if rejection not in self._state.explicit_rejections:
            self._state.explicit_rejections.append(rejection)
            self._state.explicit_rejections = self._state.explicit_rejections[-30:]
        # Maximum negative weight
        self._upsert_node(rejection, 'rejection', delta=-0.8, source='voice', evidence=rejection)
        self._save()
        self._export_workspace_memory()

    def _upsert_node(self, label: str, category: str, delta: float, source: str, evidence: str):
        if not label or len(label) < 3:
            return
        # Find existing node (fuzzy match by first 40 chars)
        label_key = label[:40].lower()
        existing = next(
            (n for n in self._state.taste_nodes if n.label[:40].lower() == label_key),
            None
        )
        if existing:
            existing.reinforce(delta)
            if evidence and evidence not in existing.evidence:
                existing.evidence.append(evidence)
                existing.evidence = existing.evidence[-5:]
        else:
            import hashlib
            node_id = hashlib.md5(label.encode()).hexdigest()[:8]
            node = TasteNode(
                node_id=node_id,
                label=label,
                category=category,
                weight=max(-1.0, min(1.0, 0.5 + delta)),
                source=source,
                evidence=[evidence] if evidence else [],
            )
            self._state.taste_nodes.append(node)
            if len(self._state.taste_nodes) > self.MAX_NODES:
                # Remove the weakest/oldest neutral nodes
                self._state.taste_nodes.sort(key=lambda n: (abs(n.weight), n.last_reinforced))
                self._state.taste_nodes = self._state.taste_nodes[-(self.MAX_NODES):]

    # ── Vision board ingestion ────────────────────────────────────────────────

    async def ingest_vision_board(self, image_b64: str, source_label: str = 'screenshot') -> dict:
        """
        Analyze a screenshot/image for aesthetic DNA.
        Extracts color palette, spacing feel, typography tone, emotional register.
        """
        if not self._vision_fn:
            return {'error': 'Vision not available'}

        prompt = (
            "Analyze this image for its DESIGN AESTHETIC DNA. Extract:\n\n"
            "1. COLOR PALETTE: dominant colors, accent colors, background tone, contrast level\n"
            "2. SPACING FEEL: tight/dense/airy/generous/dramatic\n"
            "3. TYPOGRAPHY: style (serif/sans/mono/display), weight, tracking, size hierarchy\n"
            "4. EMOTIONAL TONE: clinical/warm/aggressive/luxurious/playful/focused/cinematic/etc.\n"
            "5. VISUAL DENSITY: minimal/balanced/data-rich/editorial/chaotic\n"
            "6. RECURRING PATTERNS: shapes, textures, motifs, structural elements\n"
            "7. MOTION LANGUAGE (if applicable): fast/slow/snap/fluid/mechanical\n"
            "8. AESTHETIC LABEL: give it a 2-3 word name (e.g. 'Neural Luxury', 'Tactical Minimal')\n\n"
            "Return as JSON with keys: palette, spacing, typography, emotional_tone, density, patterns, motion, label"
        )

        try:
            raw = await self._vision_fn(image_b64, prompt)
            # Extract JSON
            clean = raw.strip()
            if '```' in clean:
                for part in clean.split('```'):
                    part = part.strip().lstrip('json').strip()
                    if part.startswith('{'):
                        clean = part
                        break

            extraction = json.loads(clean)
            extraction['source'] = source_label
            extraction['timestamp'] = datetime.now().isoformat()

            self._state.vision_board_extractions.append(extraction)
            if len(self._state.vision_board_extractions) > self.MAX_VISION_BOARDS:
                self._state.vision_board_extractions = self._state.vision_board_extractions[-self.MAX_VISION_BOARDS:]

            # Feed into taste graph
            label = extraction.get('label', source_label)
            tone = extraction.get('emotional_tone', '')
            palette = extraction.get('palette', '')

            if tone:
                self._upsert_node(f"Aesthetic: {tone}", 'emotional_tone', delta=+0.15, source='vision_board', evidence=f"From {source_label}")
            if palette:
                self._upsert_node(f"Color: {palette[:60]}", 'color', delta=+0.1, source='vision_board', evidence=f"From {source_label}")

            self._save()
            self._export_workspace_memory()
            return extraction

        except Exception as e:
            return {'error': str(e), 'raw': raw[:200] if 'raw' in dir() else ''}

    # ── Intent inference ───────────────────────────────────────────────────────

    def infer_design_parameters(self, intent_phrase: str) -> dict:
        """
        Map an emotional/descriptive intent phrase to concrete design parameters.
        Merges built-in intent map with learned taste graph.
        """
        intent_lower = intent_phrase.lower()

        # Find closest match in intent map
        best_match = None
        best_score = 0
        for key, params in INTENT_MAP.items():
            score = sum(1 for word in key.split() if word in intent_lower)
            if score > best_score:
                best_score = score
                best_match = params

        base_params = best_match or {}

        # Overlay with learned strong likes/dislikes
        strong_likes_text = ', '.join(n.label for n in self.strong_likes[:5])
        strong_rejections_text = ', '.join(n.label for n in self.strong_rejections[:5])

        return {
            'base_aesthetic': best_match,
            'matched_intent': intent_phrase,
            'overlay_likes': strong_likes_text,
            'overlay_rejections': strong_rejections_text,
            'explicit_rules': self._state.explicit_rules[-10:],
            'explicit_rejections': self._state.explicit_rejections[-10:],
        }

    async def infer_and_explain(self, intent_phrase: str) -> str:
        """Generate a natural language design brief from an intent phrase."""
        if not self._llm_fn:
            params = self.infer_design_parameters(intent_phrase)
            return f"Design intent: {intent_phrase}. Parameters: {params}"

        params = self.infer_design_parameters(intent_phrase)
        context = self.build_context()

        prompt = (
            f"Translate this design intent into a concrete design brief:\n"
            f"Intent: '{intent_phrase}'\n\n"
            f"Ian's current taste profile:\n{context[:600]}\n\n"
            f"Base aesthetic parameters: {json.dumps(params.get('base_aesthetic', {}), indent=2)}\n\n"
            "Generate a specific, actionable design brief (colors, spacing, typography, animation, emotional feel). "
            "Reference Ian's past preferences. Be concrete and opinionated. Max 200 words."
        )

        try:
            return await self._llm_fn(prompt)
        except Exception as e:
            return f"Design inference unavailable: {e}"

    # ── Real-time critique ─────────────────────────────────────────────────────

    async def critique_code(self, code_snippet: str, context: str = '') -> Optional[str]:
        """
        Quietly critique a code snippet for design consistency with Ian's taste.
        Returns None if no issues detected or confidence too low.
        """
        if not self._llm_fn:
            return None

        rejections_text = '\n'.join(f"  • {r}" for r in self._state.explicit_rejections[-8:])
        rules_text = '\n'.join(f"  • {r}" for r in self._state.explicit_rules[-8:])

        if not rejections_text and not rules_text:
            return None

        prompt = (
            f"You are reviewing UI code for design consistency with known preferences.\n\n"
            f"HARD REJECTIONS (things Ian explicitly hates — flag these immediately):\n{rejections_text}\n\n"
            f"DESIGN RULES (always follow):\n{rules_text}\n\n"
            f"Code to review:\n```\n{code_snippet[:1000]}\n```\n\n"
            "Only respond if you find a CLEAR violation. If clean, respond with just 'CLEAN'.\n"
            "If issue found: one sentence, specific, actionable. Be terse. No preamble."
        )

        try:
            result = await self._llm_fn(prompt)
            if result.strip().upper() == 'CLEAN' or not result.strip():
                return None
            return result.strip()
        except Exception:
            return None

    async def explain_choices(self, code_summary: str) -> str:
        """Generate an explanation of WHY CORVUS made these design choices."""
        if not self._llm_fn:
            return ""

        context = self.build_context()
        prompt = (
            f"Briefly explain in 1-2 sentences why these design choices were made, "
            f"referencing Ian's taste profile:\n\n"
            f"Changes made: {code_summary}\n\n"
            f"Taste context:\n{context[:500]}\n\n"
            "Example: 'I used tighter spacing because you consistently compress dashboard layouts.' "
            "Be specific. First person (I). Terse."
        )

        try:
            return await self._llm_fn(prompt)
        except Exception:
            return ""

    # ── Trend analysis ────────────────────────────────────────────────────────

    def analyze_trends(self) -> dict:
        """Detect evolving taste trends from the node history."""
        now = time.time()
        recent_cutoff = now - (7 * 24 * 3600)  # last 7 days
        older_cutoff = now - (30 * 24 * 3600)  # 7-30 days ago

        recent_nodes = [n for n in self._state.taste_nodes if n.last_reinforced > recent_cutoff]
        older_nodes = [n for n in self._state.taste_nodes if older_cutoff < n.last_reinforced <= recent_cutoff]

        def avg_weight_by_cat(nodes: list) -> dict:
            by_cat: dict[str, list] = {}
            for n in nodes:
                by_cat.setdefault(n.category, []).append(n.weight)
            return {k: sum(v) / len(v) for k, v in by_cat.items()}

        recent_weights = avg_weight_by_cat(recent_nodes)
        older_weights = avg_weight_by_cat(older_nodes)

        trends = []
        for cat in set(list(recent_weights.keys()) + list(older_weights.keys())):
            r = recent_weights.get(cat, 0)
            o = older_weights.get(cat, 0)
            delta = r - o
            if abs(delta) > 0.15:
                direction = 'warming to' if delta > 0 else 'moving away from'
                trends.append({'category': cat, 'direction': direction, 'delta': round(delta, 2)})

        return {
            'trends': trends,
            'strong_rejections': [n.label for n in self.strong_rejections[:5]],
            'strong_likes': [n.label for n in self.strong_likes[:5]],
            'node_count': len(self._state.taste_nodes),
            'vision_boards_analyzed': len(self._state.vision_board_extractions),
        }

    # ── Profiles ──────────────────────────────────────────────────────────────

    def _init_builtin_profiles(self):
        for name, data in BUILT_IN_PROFILES.items():
            self._profiles[name] = DesignProfile(
                name=name,
                description=data['description'],
                colors=data['colors'],
                spacing=data['spacing'],
                typography=data['typography'],
                borders=data['borders'],
                animation=data['animation'],
                density=data['density'],
                philosophy=data['philosophy'],
                custom=False,
            )
        # Load custom profiles
        for p in self._state.custom_profiles:
            self._profiles[p.name] = p

    def create_profile(self, name: str, description: str, **kwargs) -> DesignProfile:
        """Create a new named design profile from taste graph + explicit params."""
        context = self.build_context()
        profile = DesignProfile(
            name=name.upper(),
            description=description,
            colors=kwargs.get('colors', {}),
            spacing=kwargs.get('spacing', 'balanced'),
            typography=kwargs.get('typography', 'clean sans-serif'),
            borders=kwargs.get('borders', 'minimal'),
            animation=kwargs.get('animation', 'subtle'),
            density=kwargs.get('density', 'balanced'),
            philosophy=kwargs.get('philosophy', f'Custom profile for: {description}'),
            custom=True,
        )
        self._profiles[profile.name] = profile
        self._state.custom_profiles.append(profile)
        self._save()
        return profile

    async def create_profile_from_description(self, name: str, description: str) -> DesignProfile:
        """Use LLM to generate a complete design profile from a natural language description."""
        if not self._llm_fn:
            return self.create_profile(name, description)

        context = self.build_context()
        prompt = (
            f"Create a design profile named '{name}' for: {description}\n\n"
            f"Ian's taste context:\n{context[:400]}\n\n"
            "Return JSON with keys: colors (object with bg/primary/accent/text), "
            "spacing, typography, borders, animation, density, philosophy\n"
            "Make it specific, opinionated, and consistent with Ian's preferences where relevant."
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
            return self.create_profile(name, description, **data)
        except Exception:
            return self.create_profile(name, description)

    def set_active_profile(self, name: str) -> Optional[DesignProfile]:
        name_upper = name.upper()
        if name_upper in self._profiles:
            self._state.active_profile = name_upper
            self._save()
            self._export_workspace_memory()
            return self._profiles[name_upper]
        return None

    def list_profiles(self) -> list[dict]:
        return [
            {
                'name': p.name,
                'description': p.description,
                'custom': p.custom,
                'active': p.name == self._state.active_profile,
            }
            for p in self._profiles.values()
        ]

    # ── Context building ──────────────────────────────────────────────────────

    def build_context(self) -> str:
        """Build the full design intelligence context string for injection into coding requests."""
        lines = []

        # Active profile
        profile = self.active_profile
        if profile:
            lines.append(f"ACTIVE DESIGN PROFILE: {profile.name}")
            lines.append(f"  Philosophy: {profile.philosophy}")
            lines.append(f"  Colors: bg={profile.colors.get('bg','#000')}, primary={profile.colors.get('primary','#fff')}")
            lines.append(f"  Spacing: {profile.spacing} | Density: {profile.density}")
            lines.append(f"  Typography: {profile.typography}")
            lines.append(f"  Borders: {profile.borders} | Animation: {profile.animation}")
            lines.append("")

        # Hard rules (always follow)
        if self._state.explicit_rules:
            lines.append("DESIGN RULES — ALWAYS FOLLOW:")
            for rule in self._state.explicit_rules[-12:]:
                lines.append(f"  ✦ {rule}")
            lines.append("")

        # Hard rejections (never do)
        if self._state.explicit_rejections:
            lines.append("DESIGN BANS — NEVER DO THESE:")
            for r in self._state.explicit_rejections[-12:]:
                lines.append(f"  ✗ {r}")
            lines.append("")

        # Strong dislikes from taste graph (weight < -0.4)
        strong_rejections = self.strong_rejections[:8]
        if strong_rejections:
            lines.append("STRONG DISLIKES (Ian consistently rejects these):")
            for n in strong_rejections:
                lines.append(f"  ✗ {n.label} [{n.strength_label}] (reinforced {n.reinforcement_count}×)")
            lines.append("")

        # Strong likes from taste graph (weight > 0.6)
        strong_likes = [n for n in self._state.taste_nodes if n.weight >= 0.6][:8]
        if strong_likes:
            lines.append("STRONG PREFERENCES (Ian consistently loves these):")
            for n in strong_likes:
                lines.append(f"  ✓ {n.label} [{n.strength_label}] (reinforced {n.reinforcement_count}×)")
            lines.append("")

        # Vision board aesthetic DNA
        if self._state.vision_board_extractions:
            recent_boards = self._state.vision_board_extractions[-3:]
            tones = [b.get('emotional_tone', '') for b in recent_boards if b.get('emotional_tone')]
            labels = [b.get('label', '') for b in recent_boards if b.get('label')]
            if tones or labels:
                lines.append("AESTHETIC INSPIRATION (recent vision boards):")
                if labels:
                    lines.append(f"  Reference aesthetics: {', '.join(labels)}")
                if tones:
                    lines.append(f"  Emotional tones: {', '.join(tones)}")
                lines.append("")

        if not lines:
            return ''

        return "─── CORVUS DESIGN INTELLIGENCE ───\n" + "\n".join(lines) + "\n─────────────────────────────────"

    # ── Cross-session memory export ───────────────────────────────────────────

    def _export_workspace_memory(self):
        """
        Write DESIGN_MEMORY.md to the workspace root so any Claude Code session
        can read Ian's design preferences without CORVUS running.
        """
        content = self._build_markdown_memory()

        # Write to workspace
        if self._workspace and self._workspace.is_dir():
            try:
                (self._workspace / 'DESIGN_MEMORY.md').write_text(content, encoding='utf-8')
            except Exception:
                pass

        # Write to global Claude refs
        try:
            GLOBAL_MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            GLOBAL_MEMORY_PATH.write_text(content, encoding='utf-8')
        except Exception:
            pass

    def _build_markdown_memory(self) -> str:
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        lines = [
            f"# CORVUS Design Intelligence Memory",
            f"*Auto-generated {now}. Injected into every design/coding request.*",
            "",
            "## IMPORTANT: Read this before generating any UI/design code.",
            "These are Ian's learned design preferences. Never violate the BANS.",
            "",
        ]

        if self._state.active_profile:
            profile = self._profiles.get(self._state.active_profile)
            if profile:
                lines += [
                    f"## Active Profile: {profile.name}",
                    f"{profile.philosophy}",
                    f"- **Colors:** bg=`{profile.colors.get('bg','#000')}`, primary=`{profile.colors.get('primary','#fff')}`, accent=`{profile.colors.get('accent','')}`",
                    f"- **Spacing:** {profile.spacing} | **Density:** {profile.density}",
                    f"- **Typography:** {profile.typography}",
                    f"- **Borders:** {profile.borders}",
                    f"- **Animation:** {profile.animation}",
                    "",
                ]

        if self._state.explicit_rules:
            lines.append("## Hard Rules (ALWAYS follow)")
            for r in self._state.explicit_rules:
                lines.append(f"- ✅ {r}")
            lines.append("")

        if self._state.explicit_rejections:
            lines.append("## Hard Bans (NEVER do these)")
            for r in self._state.explicit_rejections:
                lines.append(f"- ❌ {r}")
            lines.append("")

        strong_rejections = self.strong_rejections
        if strong_rejections:
            lines.append("## Strong Dislikes (Ian consistently rejects)")
            for n in strong_rejections[:10]:
                lines.append(f"- ✗ **{n.label}** (rejected {n.reinforcement_count}× — weight: {n.weight:.2f})")
            lines.append("")

        strong_likes = [n for n in self._state.taste_nodes if n.weight >= 0.6]
        if strong_likes:
            lines.append("## Strong Preferences (Ian consistently loves)")
            for n in strong_likes[:10]:
                lines.append(f"- ✓ **{n.label}** (approved {n.reinforcement_count}× — weight: {n.weight:.2f})")
            lines.append("")

        if self._state.vision_board_extractions:
            lines.append("## Aesthetic Reference Points")
            for b in self._state.vision_board_extractions[-5:]:
                label = b.get('label', 'Unnamed')
                tone = b.get('emotional_tone', '')
                palette = b.get('palette', '')
                lines.append(f"- **{label}**: {tone} | {palette}")
            lines.append("")

        trends = self.analyze_trends()
        if trends['trends']:
            lines.append("## Evolving Taste (recent trends)")
            for t in trends['trends']:
                lines.append(f"- Ian is **{t['direction']}** {t['category']} (Δ{t['delta']:+.2f})")
            lines.append("")

        return '\n'.join(lines)

    def export_claude_md_snippet(self) -> str:
        """Returns a snippet to add to CLAUDE.md for automatic loading."""
        return (
            "\n## Design Intelligence\n"
            "Always read `DESIGN_MEMORY.md` in the workspace root before generating any UI code.\n"
            "This file contains Ian's learned design preferences, taste graph, hard rules, and bans.\n"
            "Violating the BANS is a critical error.\n"
        )

    # ── Status ────────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        trends = self.analyze_trends()
        return {
            'node_count': len(self._state.taste_nodes),
            'strong_likes': [n.label for n in self.strong_likes[:5]],
            'strong_rejections': [n.label for n in self.strong_rejections[:5]],
            'explicit_rules': self._state.explicit_rules[-5:],
            'explicit_rejections': self._state.explicit_rejections[-5:],
            'active_profile': self._state.active_profile,
            'profiles': self.list_profiles(),
            'vision_boards': len(self._state.vision_board_extractions),
            'trends': trends['trends'][:3],
            'session_count': self._state.session_count,
            'last_updated': self._state.last_updated,
        }

    # ── Persistence ───────────────────────────────────────────────────────────

    def _save(self):
        INTEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        data = {
            'taste_nodes': [n.to_dict() for n in self._state.taste_nodes],
            'explicit_rules': self._state.explicit_rules,
            'explicit_rejections': self._state.explicit_rejections,
            'custom_profiles': [p.to_dict() for p in self._state.custom_profiles],
            'active_profile': self._state.active_profile,
            'vision_board_extractions': self._state.vision_board_extractions[-self.MAX_VISION_BOARDS:],
            'preference_trends': self._state.preference_trends[-20:],
            'last_updated': self._state.last_updated,
            'session_count': self._state.session_count,
        }
        try:
            INTEL_PATH.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception as e:
            print(f"[DesignIntelligence] Save error: {e}")

    def _load(self):
        if not INTEL_PATH.exists():
            # Try migrating from old design_prefs.json
            old_path = INTEL_PATH.parent / 'design_prefs.json'
            if old_path.exists():
                self._migrate_from_old(old_path)
            return
        try:
            data = json.loads(INTEL_PATH.read_text(encoding='utf-8'))
            self._state = IntelligenceState(
                taste_nodes=[TasteNode.from_dict(n) for n in data.get('taste_nodes', [])],
                explicit_rules=data.get('explicit_rules', []),
                explicit_rejections=data.get('explicit_rejections', []),
                custom_profiles=[],
                active_profile=data.get('active_profile'),
                vision_board_extractions=data.get('vision_board_extractions', []),
                preference_trends=data.get('preference_trends', []),
                last_updated=data.get('last_updated', ''),
                session_count=data.get('session_count', 0),
            )
            # Load custom profiles
            for pd in data.get('custom_profiles', []):
                try:
                    p = DesignProfile(**{k: pd[k] for k in pd if k in DesignProfile.__dataclass_fields__})
                    self._state.custom_profiles.append(p)
                except Exception:
                    pass
            print(f"[DesignIntelligence] Loaded {len(self._state.taste_nodes)} nodes, {len(self._state.explicit_rejections)} bans")
        except Exception as e:
            print(f"[DesignIntelligence] Load error: {e}")

    def _migrate_from_old(self, old_path: Path):
        """Migrate from the original design_memory.py format."""
        try:
            data = json.loads(old_path.read_text(encoding='utf-8'))
            self._state.explicit_rules = data.get('explicit_rules', [])
            for ev in data.get('events', []):
                if ev.get('accepted'):
                    self.record_acceptance(ev['intent'], ev['change_summary'], ev.get('category', 'general'))
                else:
                    self.record_rejection(ev['intent'], ev.get('feedback', ''), ev.get('category', 'general'))
            print(f"[DesignIntelligence] Migrated from design_prefs.json")
        except Exception as e:
            print(f"[DesignIntelligence] Migration error: {e}")

    # ── Convenience aliases for websocket handler ──────────────────────────────

    def set_profile(self, profile_id: str) -> str:
        """Set active profile by name. Returns confirmation string."""
        profile = self.set_active_profile(profile_id)
        if profile:
            return f"Design profile set: {profile.name} — {profile.philosophy}"
        return f"Profile '{profile_id}' not found. Available: {', '.join(self._profiles.keys())}"

    def apply_intent(self, intent_phrase: str) -> dict:
        """Alias for infer_design_parameters — maps feeling to parameters."""
        return self.infer_design_parameters(intent_phrase)

    def get_stats(self) -> dict:
        """Alias for get_status."""
        return self.get_status()

    def explain_last_choices(self) -> str:
        """Synchronous explanation of current taste profile highlights."""
        lines = []
        profile = self.active_profile
        if profile:
            lines.append(f"Active profile: {profile.name} — {profile.philosophy}")
        if self._state.explicit_rules:
            lines.append(f"Following {len(self._state.explicit_rules)} hard rules.")
            lines.append(f"Most recent: {self._state.explicit_rules[-1]}")
        if self.strong_rejections:
            lines.append(f"Avoiding: {self.strong_rejections[0].label} (rejected {self.strong_rejections[0].reinforcement_count}×)")
        if self.strong_likes:
            lines.append(f"Applying: {self.strong_likes[0].label} (approved {self.strong_likes[0].reinforcement_count}×)")
        return ' '.join(lines) if lines else "No design preferences recorded yet."

    async def ingest_url(self, url: str) -> str:
        """Attempt to analyze a URL's design aesthetic (screenshot via vision or description)."""
        if not self._llm_fn:
            return "LLM not available for URL analysis."
        prompt = (
            f"Analyze the likely design aesthetic of this website URL: {url}\n"
            "Based on typical design patterns for this type of site, describe:\n"
            "COLOR PALETTE, SPACING, TYPOGRAPHY STYLE, EMOTIONAL TONE, DENSITY\n"
            "Return as JSON: palette, spacing, typography, emotional_tone, density, label"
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
            extraction = json.loads(clean)
            extraction['source'] = url
            extraction['timestamp'] = datetime.now().isoformat()
            self._state.vision_board_extractions.append(extraction)
            self._save()
            self._export_workspace_memory()
            label = extraction.get('label', url[:40])
            tone = extraction.get('emotional_tone', '')
            return f"Ingested: {label} — {tone}"
        except Exception as e:
            return f"URL analysis error: {e}"

    async def critique_from_image(self, image_b64: str, context: str = '') -> str:
        """Run real-time design critique against current taste profile using a screen capture."""
        if not self._vision_fn:
            return "Vision not available for critique."

        bans_text = '\n'.join(f"NEVER: {r}" for r in self._state.explicit_rejections[-8:])
        rules_text = '\n'.join(f"ALWAYS: {r}" for r in self._state.explicit_rules[-8:])
        likes_text = '\n'.join(f"SHOULD HAVE: {n.label}" for n in self.strong_likes[:5])
        profile_text = self.active_profile.to_prompt_string() if self.active_profile else ''

        prompt = (
            "Critique this UI/design screenshot against these known preferences:\n\n"
            f"{profile_text}\n\n"
            f"{bans_text}\n{rules_text}\n{likes_text}\n\n"
            f"Context: {context}\n\n"
            "List ONLY violations or significant mismatches. Be terse, specific, actionable. "
            "If no issues: respond 'No violations detected.' Max 5 bullet points."
        )
        try:
            return await self._vision_fn(image_b64, prompt)
        except Exception as e:
            return f"Critique error: {e}"

    def _extract_pattern_label(self, text: str) -> str:
        """Extract a concise label from change text for the taste graph."""
        if not text:
            return 'unknown pattern'

        # Strip code snippets, keep descriptions
        clean = re.sub(r'```[^`]*```', '', text)
        clean = re.sub(r'`[^`]*`', '', clean)
        clean = re.sub(r'\s+', ' ', clean).strip()

        # Pattern extraction hints
        patterns = [
            (r'\b(rounded|sharp|square)\s+(corners?|borders?|edges?)', 'border radius style'),
            (r'\b(dark|light|black|white)\s+(background|bg|theme)', 'background theme'),
            (r'\b(tight|compressed|compact|dense)\s+(spacing|padding|margin|layout)', 'tight spacing'),
            (r'\b(generous|large|wide|airy|loose)\s+(spacing|padding|margin)', 'generous spacing'),
            (r'\b(gradient|solid)\s+(border|background|text|button)', 'gradient use'),
            (r'\b(glow|shadow|blur)\s+(effect|on|around)?', 'lighting effect'),
            (r'rounded button', 'rounded buttons'),
            (r'border.?radius', 'border radius'),
        ]

        text_lower = clean.lower()
        for pat, label in patterns:
            if re.search(pat, text_lower):
                return label

        # Fall back to first meaningful fragment
        sentences = clean.split('.')
        first = sentences[0].strip()
        return first[:60] if first else clean[:60]


# Singleton
design_intelligence = DesignIntelligence()

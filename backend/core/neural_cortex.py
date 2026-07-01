"""
CORVUS Neural Cortex — Associative Thinking Layer.

Bridges the STDP spiking network to language:
  - Converts text events → concept spikes → STDP learning
  - Runs pattern completion → "what else should I be thinking about?"
  - Builds a rich associative context string for the brain's LLM prompt
  - Detects when a known pattern/assembly is activating

This is what makes CORVUS "actually think" rather than just retrieve:
  1. Every event (speech, observation, command) fires concept neurons
  2. STDP continuously reshapes which concepts associate with which
  3. Before replying, cortex asks the network: "given this input, what else fires?"
  4. Those associations are injected into the LLM's context window
  5. The LLM now reasons with CORVUS's learned experiential associations,
     not just semantic similarity from static embeddings

Storage: all via spiking_net.py (local SQLite). No cloud. No static vectors.
"""

import asyncio
import hashlib
import heapq
import re
import time
from collections import deque
from typing import Optional, Callable

_CACHE_TTL = 8.0      # seconds before a cached thought expires
_THINK_TIMEOUT = 0.04  # max seconds to spend thinking before returning cached/empty

from .spiking_net import net, SpikingNetwork, WTA_K

# Stopwords to skip during concept extraction
_STOP = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "i", "you", "he", "she",
    "we", "they", "it", "this", "that", "these", "those", "and", "or",
    "but", "in", "on", "at", "to", "for", "of", "with", "by", "from",
    "up", "about", "into", "through", "what", "how", "when", "where",
    "my", "your", "his", "her", "our", "their", "its", "me", "him",
    "just", "also", "so", "if", "then", "there", "here", "now", "yes",
    "no", "not", "yes", "sir", "okay", "ok", "please", "thank", "thanks",
    "corvus", "get", "got", "let", "make", "go", "going", "want", "need",
    "like", "look", "see", "know", "think", "tell", "say", "said", "use",
})

# Compound phrases to detect as single concepts
_COMPOUNDS = [
    ("machine learning", "machine_learning"),
    ("neural network", "neural_network"),
    ("trading strategy", "trading_strategy"),
    ("walk forward", "walk_forward"),
    ("out of sample", "out_of_sample"),
    ("hf scalper", "hf_scalper"),
    ("trend tracer", "trend_tracer"),
    ("second brain", "second_brain"),
    ("obsidian vault", "obsidian_vault"),
    ("design intelligence", "design_intelligence"),
    ("code change", "code_change"),
    ("screen capture", "screen_capture"),
    ("voice command", "voice_command"),
    ("workflow recorder", "workflow_recorder"),
]


def extract_concepts(text: str, max_concepts: int = 12) -> list[str]:
    """
    Extract meaningful concept tokens from text.
    Detects compound phrases, filters stopwords, normalizes.
    """
    t = text.lower()

    # Compound phrase detection (replace multi-word with underscore form)
    for phrase, token in _COMPOUNDS:
        t = t.replace(phrase, token)

    # Tokenize
    tokens = re.findall(r"[a-z][a-z0-9_'-]{2,}", t)

    concepts = []
    seen = set()
    for tok in tokens:
        # Unwrap contractions, strip trailing punctuation
        tok = tok.strip("'-")
        if len(tok) < 3:
            continue
        if tok in _STOP:
            continue
        if tok in seen:
            continue
        seen.add(tok)
        concepts.append(tok)
        if len(concepts) >= max_concepts:
            break

    return concepts


def _score_association(label: str, activation_strength: float, existing_context: list[str]) -> float:
    """Rank an association for relevance — penalise if it's already in the input."""
    in_context = any(label in c or c in label for c in existing_context)
    return activation_strength * (0.4 if in_context else 1.0)


class NeuralCortex:
    """
    High-level interface to the STDP spiking network.
    Used by brain.py to enrich LLM context with associative thought.
    """

    def __init__(self, network: SpikingNetwork):
        self.net = network
        self._llm_fn: Optional[Callable] = None
        self._event_buffer: deque[dict] = deque(maxlen=50)
        self._last_associations: list[str] = []
        self._last_assemblies: list[str] = []
        self._step_count: int = 0
        self._thought_cache: dict[str, tuple[str, float]] = {}  # hash → (context_str, timestamp)

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def _cache_key(self, text: str) -> str:
        concepts = extract_concepts(text, max_concepts=8)
        return hashlib.md5(" ".join(sorted(concepts)).encode()).hexdigest()[:12]

    # ── Event ingestion (every CORVUS event fires spikes) ────────────────────

    def observe(self, text: str, event_type: str = "speech", extra_labels: list[str] = None):
        """
        Feed a text event into the network. Extracts concepts, fires neurons,
        runs STDP. Call this for EVERY meaningful event — utterances, screen reads,
        terminal commands, observations — so the network learns from everything.
        """
        concepts = extract_concepts(text)
        if extra_labels:
            concepts = list(set(concepts + extra_labels))
        if not concepts:
            return

        # Fire neurons
        self.net.stimulate(concepts, strength=0.80, source=event_type)

        # Advance network (STDP + WTA)
        fired = self.net.step(n_substeps=3)

        # Log event
        self._event_buffer.append({
            "type": event_type,
            "text": text[:120],
            "concepts": concepts,
            "fired_count": len(fired),
        })
        self._step_count += 1

    # ── Associative thinking ──────────────────────────────────────────────────

    def think(self, query: str, top_k: int = 8) -> dict:
        """
        Given a query/context, run pattern completion on the STDP network.
        Returns:
          - associations: concepts the network predicts are relevant (not in query)
          - assemblies: named concept clusters that are active
          - active_labels: all currently-active neuron labels
          - confidence: how strongly the network converged (0-1)
        """
        seed_concepts = extract_concepts(query)
        if not seed_concepts:
            return {"associations": [], "assemblies": [], "active_labels": [], "confidence": 0.0}

        # Check what's directly connected first (fast, no state change)
        direct: dict[str, float] = {}
        for label in seed_concepts:
            for connected_label, weight in self.net.get_strong_connections(label, top_k=6):
                if connected_label not in seed_concepts:
                    direct[connected_label] = max(direct.get(connected_label, 0), weight)

        # Run pattern completion (more expensive, modifies/restores state)
        completed = self.net.complete_pattern(seed_concepts, steps=5)

        # Merge: direct connections + completion
        combined: dict[str, float] = dict(direct)
        for label, score in completed:
            if label not in seed_concepts:
                combined[label] = max(combined.get(label, 0), score * 0.9)

        # Rank and filter
        ranked = sorted(combined.items(), key=lambda x: _score_association(x[0], x[1], seed_concepts), reverse=True)
        associations = [label for label, score in ranked if score > 0.08][:top_k]

        # Find active assemblies
        seed_nids = [
            self.net._label_index.get(self.net._norm(l))
            for l in seed_concepts
            if self.net._norm(l) in self.net._label_index
        ]
        seed_nids = [n for n in seed_nids if n]
        assemblies = self.net.get_assemblies_for(seed_nids)

        # Active neuron labels
        active = self.net.get_active_neurons(top_k=16)
        active_labels = [n.label for n in active if n.label not in seed_concepts][:10]

        confidence = min(1.0, len(associations) / max(1, len(seed_concepts)) * 0.5 + len(assemblies) * 0.1)

        self._last_associations = associations
        self._last_assemblies = assemblies

        return {
            "associations": associations,
            "assemblies": assemblies,
            "active_labels": active_labels,
            "confidence": round(confidence, 3),
            "seed_concepts": seed_concepts,
        }

    def get_thought_context(self, user_input: str) -> str:
        """
        Returns a formatted string ready to inject into the LLM system prompt.
        Call this before every conversational reply.

        The LLM now "knows" what CORVUS's learned experience associates with
        the current input — without any cloud calls or static lookup tables.
        """
        if len(self.net.neurons) < 5:
            return ""   # network too young to have meaningful associations

        result = self.think(user_input)
        if not result["associations"] and not result["assemblies"]:
            return ""

        lines = ["[CORVUS Neural Associations — from learned experience patterns]"]

        if result["seed_concepts"]:
            lines.append(f"Active concepts: {', '.join(result['seed_concepts'][:6])}")

        if result["associations"]:
            lines.append(f"STDP-associated concepts: {', '.join(result['associations'][:6])}")

        if result["assemblies"]:
            lines.append(f"Recognized patterns: {', '.join(result['assemblies'][:3])}")

        if result["active_labels"]:
            lines.append(f"Recently active in network: {', '.join(result['active_labels'][:5])}")

        # Recent event context
        recent = list(self._event_buffer)[-3:]
        if recent:
            recent_types = [e["type"] for e in recent]
            lines.append(f"Recent event context: {', '.join(recent_types)}")

        if result["confidence"] > 0.4:
            lines.append(f"Association confidence: {result['confidence']:.0%}")

        return "\n".join(lines)

    async def get_thought_context_async(self, user_input: str) -> str:
        """
        Non-blocking version with caching and hard timeout.
        Returns cached result instantly if recent enough.
        Runs computation in a thread so the event loop is never blocked.
        Falls back to empty string if computation times out.
        """
        key = self._cache_key(user_input)
        cached_str, cached_ts = self._thought_cache.get(key, ("", 0.0))
        if cached_str and (time.monotonic() - cached_ts) < _CACHE_TTL:
            return cached_str

        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(self.get_thought_context, user_input),
                timeout=_THINK_TIMEOUT,
            )
        except (asyncio.TimeoutError, Exception):
            result = cached_str  # return stale cache rather than nothing

        if result:
            self._thought_cache[key] = (result, time.monotonic())
            if len(self._thought_cache) > 60:
                oldest = min(self._thought_cache, key=lambda k: self._thought_cache[k][1])
                del self._thought_cache[oldest]

        return result

    # ── Pattern detection ─────────────────────────────────────────────────────

    def detect_pattern(self, text: str) -> Optional[str]:
        """
        If the current input strongly matches a known assembly, return the assembly name.
        Used to trigger specialised responses when CORVUS recognises a recurring pattern.
        """
        result = self.think(text)
        if result["assemblies"]:
            return result["assemblies"][0]
        return None

    # ── Async synthesis (optional LLM enrichment) ─────────────────────────────

    async def synthesize_associations(self, user_input: str) -> str:
        """
        Ask the LLM to weave the STDP associations into a one-sentence insight.
        Only called when the LLM is available and confidence is high.
        """
        result = self.think(user_input)
        if not result["associations"] or not self._llm_fn:
            return ""

        prompt = (
            f"User said: \"{user_input}\"\n"
            f"CORVUS's neural network associates this with: {', '.join(result['associations'][:5])}\n"
            f"In ONE brief sentence (max 20 words), state what relevant context from past "
            f"experience this brings to mind. Be specific, not generic."
        )
        try:
            return await self._llm_fn(prompt)
        except Exception:
            return ""

    # ── Network state for UI ──────────────────────────────────────────────────

    def get_neural_nodes_for_ui(self, max_nodes: int = 60) -> list[dict]:
        """
        Returns a node list compatible with the NeuralWeb frontend component.
        Includes top neurons by activity + their connections.
        """
        # Top neurons: O(n log k) vs O(n log n) full sort
        scored = heapq.nlargest(
            max_nodes,
            self.net.neurons.values(),
            key=lambda n: n.fire_rate * 0.7 + n.total_fires * 0.0001,
        )

        nid_set = {n.nid for n in scored}

        nodes = []
        for n in scored:
            # Find connections to other top-scored neurons (single dict lookup)
            connections = [
                post for post in self.net._out.get(n.nid, [])
                if post in nid_set
                and (syn := self.net.synapses.get((n.nid, post))) is not None
                and syn.weight > 0.2
            ]
            node_type = "memory"
            if any(a in n.label for a in ["trading", "tsla", "amd", "scalper", "sharpe"]):
                node_type = "activity"
            elif any(a in n.label for a in ["code", "debug", "error", "terminal", "git"]):
                node_type = "activity"
            elif any(a in n.label for a in ["obsidian", "note", "capture", "vault"]):
                node_type = "memory"

            nodes.append({
                "id": n.nid,
                "label": n.label,
                "type": node_type,
                "weight": round(min(1.0, n.fire_rate * 10 + n.total_fires * 0.002), 3),
                "timestamp": "",
                "connections": connections[:8],
            })
        return nodes

    def consolidate(self):
        """
        STDP offline consolidation pass — decay unused synapses, re-detect
        assemblies. Called by AmbientGenius during idle to compact memory.
        """
        pruned = 0
        to_delete = []
        for (pre, post), syn in self.net.synapses.items():
            # Passive weight decay — faster for rarely-fired neurons
            pre_n = self.net.neurons.get(pre)
            post_n = self.net.neurons.get(post)
            if pre_n and post_n:
                idle_factor = 1.0 + max(0, self.net._step - max(pre_n.last_fired, post_n.last_fired)) * 0.0001
                syn.weight *= max(0.0, 1.0 - 0.001 * idle_factor)
            if syn.weight < 0.01:
                to_delete.append((pre, post))

        for key in to_delete:
            del self.net.synapses[key]
            pruned += 1

        # Re-run assembly detection after pruning
        self.net._detect_assemblies()

        # Flush pruned synapses to SQLite
        if pruned > 0 and self.net._db:
            for (pre, post) in to_delete:
                self.net._db.execute(
                    "DELETE FROM synapses WHERE pre=? AND post=?", (pre, post)
                )
            self.net._db.commit()

        self._last_assemblies = list(self.net._assemblies.keys())[:10]
        print(f"[NeuralCortex] Consolidation: pruned {pruned} weak synapses, "
              f"{len(self.net._assemblies)} assemblies")

    def get_stats(self) -> dict:
        base = self.net.stats()
        base["cortex_steps"] = self._step_count
        base["last_associations"] = self._last_associations[:5]
        base["last_assemblies"] = self._last_assemblies[:3]
        return base


cortex = NeuralCortex(net)

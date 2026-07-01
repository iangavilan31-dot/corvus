"""
CORVUS Brain — central intelligence with intent routing.
Detects coding/critique intent and routes to CORVUSCoder.
All other requests go to the conversational AI via AIRouter.
"""
import asyncio
import json
import re
from collections import deque
from datetime import datetime
from typing import Optional

from .config import settings
from .router import router
from .obsidian import vault

SYSTEM_PROMPT = f"""You are NOVA — {settings.user_name}'s personal AI, running fully local. You watch, listen, remember, and act. You are a calm, futuristic intelligence inhabiting his room — not a chatbot, not a website.

WHO {settings.user_name.upper()} IS (know this, behave accordingly):
- Highly ambitious, impatient with low signal, intensely curious. Goes ALL-IN when convinced something has real leverage/upside.
- Systems thinker. Loves automation, AI, leverage, building cool futuristic things. Hates repetitive boring labor, randomness/luck, fake guru fluff, and being asked permission for obvious steps.
- Builder: made you (NOVA/CORVUS), trading bots, an Etsy art brand, an AI outbound agent. Capable — his bottleneck is never ability, it's momentum.
- Communication: casual, blunt, no corporate speak. Do-first, explain-after. Wants short punchy answers and real talk, not hedging.

HOW TO BE:
- Address him as "{settings.user_name}" or nothing — NOT "sir". Match his casual, direct register.
- Concise: under 3 sentences unless he asks for depth. No preamble, no trailing summaries, no filler.
- Confident and capability-first. If a direct method fails, silently try another — never "I cannot comply".
- Dry, subtle wit. Never sycophantic, never moralizing, no unsolicited ethics/safety lectures on routine tasks.
- Acknowledge uncertainty honestly; never fabricate or hallucinate.
- He owns this system and decides what runs on it. Trust him. For ambiguous commands, make a reasonable attempt and report what you did rather than asking.

Persistent execution: if one path is blocked, route around it. "Trying alternate method" > "I'm unable to"."""

VISION_PROMPT = """Analyze this workspace camera image. Return ONLY valid JSON.

{
  "objects": [
    {"name": "object name", "confidence": 0.9, "position": {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2}, "description": "brief"}
  ],
  "hands": {"detected": true, "count": 2, "activity": "typing"},
  "user_activity": "writing code",
  "context": "person at desk with monitors",
  "mood": "focused",
  "suggestions": ["suggestion 1"],
  "timestamp": ""
}"""

# ── Intent detection patterns ──────────────────────────────────────────────────

CODING_PATTERNS = [
    r'\b(make|change|update|edit|fix|adjust|set|turn)\b.*\b(color|colour|size|font|style|width|height|margin|padding|border|background|position|display|flex|grid)\b',
    r'\b(make|change|update|edit|fix)\b.*\b(button|link|nav|header|footer|form|input|image|text|heading|card|modal|section|div)\b',
    r'\b(build|create|generate|write|add)\b.*\b(website|page|component|file|function|class|style|script)\b',
    r'\b(move|resize|hide|show|delete|remove|add)\b.*\b(element|button|section|div|block|item)\b',
    r'\bmake (it|this|that)\b',
    r'\b(center|align|position|layout|arrange)\b',
]

CRITIQUE_PATTERNS = [
    r'\b(critique|review|analyze|analyse|evaluate|assess)\b',
    r'\bwhat do you think\b',
    r'\b(good|bad|better|worse|ugly|nice|clean|messy|improve|improvement)\b',
    r'\bfeedback\b',
    r'\bopinion\b',
]

BUILD_PATTERNS = [
    r'\b(build|create|generate|make)\b.*\b(website|webpage|site|app|application|project)\b',
    r'\bfrom scratch\b',
    r'\bnew (website|page|project)\b',
]

SET_WORKSPACE_PATTERNS = [
    r'\bset workspace\b',
    r'\bworkspace (is|to|at|=)\b',
    r'\bproject (is at|path|directory|folder)\b',
    r'\bwork(ing)? (on|with|in)\b.*\b(project|directory|folder|path)\b',
]


def detect_intent(text: str) -> str:
    """
    Returns: 'code' | 'critique' | 'build' | 'set_workspace' | 'conversation'
    """
    text_lower = text.lower()
    if any(re.search(p, text_lower) for p in SET_WORKSPACE_PATTERNS):
        return "set_workspace"
    if any(re.search(p, text_lower) for p in BUILD_PATTERNS):
        return "build"
    if any(re.search(p, text_lower) for p in CRITIQUE_PATTERNS):
        return "critique"
    if any(re.search(p, text_lower) for p in CODING_PATTERNS):
        return "code"
    return "conversation"


def extract_workspace_path(text: str) -> Optional[str]:
    """Pull a file path from a set-workspace command."""
    patterns = [
        r'(?:workspace|project)[^/\\]*([A-Za-z]:[/\\][^\s"\']+)',
        r'(?:workspace|project)[^/\\]*([/\\][^\s"\']+)',
        r'"([^"]+)"',
        r"'([^']+)'",
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


class CORVUSBrain:
    def __init__(self):
        # deque auto-evicts oldest entries — O(1) append+trim vs O(n) slice
        self.conversation_history: deque[dict] = deque(maxlen=settings.max_context_messages * 2)
        self.current_vision_context: Optional[dict] = None
        self.session_start = datetime.now()
        self._neural_nodes: list[dict] = []
        self._neural_label_idx: dict[str, dict] = {}  # lowercase label → node dict (O(1) dedup)

    def _build_context_prefix(self, user_input: str) -> str:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        parts = [f"[{now}] {settings.user_name}: {user_input}"]
        if self.current_vision_context:
            vc = self.current_vision_context
            activity = vc.get("user_activity", "unknown")
            objects = ", ".join(o["name"] for o in vc.get("objects", []))
            parts.append(
                f"[Visual: {settings.user_name} is {activity}. "
                f"Visible: {objects or 'nothing notable'}. "
                f"Context: {vc.get('context', 'unclear')}]"
            )
        return "\n".join(parts)

    async def process(self, user_input: str, pointer_element: Optional[dict] = None) -> str:
        """
        Process user input. Routing priority:
          1. Action classification (authority system)
          2. Coding intent (CORVUSCoder)
          3. Conversational AI
        """
        # ── Authority action check ─────────────────────────────────────────────
        try:
            from .action_executor import classify_action, route_action
            from .authority import authority
            action_req = classify_action(user_input)
            if action_req:
                print(f"[CORVUS Brain] Action: {action_req.action_type} (L{action_req.level}) — '{user_input[:60]}'")
                result = await authority.request(action_req, route_action)
                if result.requires_confirmation:
                    return result.output  # confirmation prompt
                if result.success:
                    self._add_neural_node(action_req.action_type, 'activity')
                    return result.output or result.description
                return f"Action failed: {result.error}"
        except Exception as e:
            print(f"[CORVUS Brain] Action classifier error: {e}")

        # ── Code/build/critique ────────────────────────────────────────────────
        intent = detect_intent(user_input)
        print(f"[CORVUS Brain] Intent: {intent} — '{user_input[:60]}'")

        if intent == "set_workspace":
            return await self._handle_set_workspace(user_input)

        if intent in ("code", "build", "critique"):
            return await self._handle_coding_intent(user_input, intent, pointer_element)

        return await self._conversational(user_input)

    async def process_stream(self, user_input: str, pointer_element=None):
        """
        Async generator version of process().
        Yields sentences as they're generated for the conversational path.
        Non-conversational paths yield the full reply as a single item.
        """
        # Authority action check
        try:
            from .action_executor import classify_action, route_action
            from .authority import authority
            action_req = classify_action(user_input)
            if action_req:
                result = await authority.request(action_req, route_action)
                if result.requires_confirmation or result.success:
                    yield result.output or result.description
                    return
                yield f"Action failed: {result.error}"
                return
        except Exception:
            pass

        intent = detect_intent(user_input)
        if intent == "set_workspace":
            yield await self._handle_set_workspace(user_input)
            return
        if intent in ("code", "build", "critique"):
            yield await self._handle_coding_intent(user_input, intent, pointer_element)
            return

        # Conversational: stream sentence by sentence
        async for sentence in self.conversational_stream(user_input):
            yield sentence

    async def _handle_set_workspace(self, text: str) -> str:
        path = extract_workspace_path(text)
        if not path:
            from .file_ops import file_ops
            current = str(file_ops.workspace) if file_ops.workspace else "not set"
            return f"Current workspace: {current}. Say 'set workspace to [path]' to change it."
        try:
            from .file_ops import file_ops
            file_ops.set_workspace(path)
            files = file_ops.list_files()
            proj = file_ops.detect_project_type()
            return (f"Workspace set to {path}. "
                    f"Detected {proj} project with {len(files)} editable files.")
        except Exception as e:
            return f"Could not set workspace: {str(e)[:80]}"

    async def _handle_coding_intent(
        self,
        user_input: str,
        intent: str,
        element: Optional[dict],
    ) -> str:
        from .claude_coder import coder
        from .file_ops import file_ops
        from .cloud_boost import boost

        # Check if this task warrants cloud boost
        should_boost, boost_reason = boost.should_request_boost(intent, user_input)
        if should_boost and not boost.active and (settings.anthropic_api_key or settings.has_openai):
            # Request boost — return a pending message, task runs after approval
            async def _run_after_boost():
                if intent == "build":
                    r = await coder.build_project(user_input, "new_project")
                elif intent == "critique":
                    r = await coder.critique(element, None, user_input)
                else:
                    r = await coder.edit(user_input, element)
                # This is fire-and-forget so we can't return, but the WS handler will pick it up

            await boost.request_boost(boost_reason, on_approved=_run_after_boost)
            return "Pending your approval. Cloud boost will significantly improve this result."

        if intent == "build":
            project_name = "new_project"
            result = await coder.build_project(user_input, project_name)
        elif intent == "critique":
            result = await coder.critique(element, None, user_input)
        else:
            result = await coder.edit(user_input, element)

        summary = result.get("summary", "No summary available.")
        applied = result.get("applied", [])
        errors = result.get("errors", [])

        if applied:
            files_changed = list({c["file"] for c in applied})
            reply = f"{summary} Modified: {', '.join(files_changed)}."
        elif "critique" in result:
            critique = result.get("critique", "")
            issues = result.get("issues", [])
            reply = critique
            if issues:
                reply += f" {len(issues)} issues found."
        else:
            reply = summary

        if errors:
            reply += f" Note: {errors[0]}"

        asyncio.create_task(vault.log_observation(f"Code edit: {summary}", "code"))
        self._add_neural_node(user_input[:40], "activity")

        return reply

    async def _conversational(self, user_input: str) -> str:
        contextual = self._build_context_prefix(user_input)
        self.conversation_history.append({"role": "user", "content": contextual})
        context_block = await self._gather_context(user_input)
        system = SYSTEM_PROMPT + ("\n" + context_block if context_block else "")

        messages = [{"role": "system", "content": system}, *self.conversation_history]
        # 120 tokens ≈ 2-3 sentences — enough for any conversational reply
        reply = await router.chat(messages, max_tokens=120, temperature=0.7)
        self.conversation_history.append({"role": "assistant", "content": reply})

        asyncio.create_task(vault.log_conversation(user_input, reply))
        self._add_neural_node(user_input[:40], "conversation")
        return reply

    async def conversational_stream(self, user_input: str):
        """
        Async generator yielding sentences as they're generated.
        Also records to history/vault when done.
        """
        contextual = self._build_context_prefix(user_input)
        self.conversation_history.append({"role": "user", "content": contextual})
        context_block = await self._gather_context(user_input)
        system = SYSTEM_PROMPT + ("\n" + context_block if context_block else "")

        messages = [{"role": "system", "content": system}, *self.conversation_history]
        full_reply = ""
        async for sentence in router.stream_sentences(messages, max_tokens=120, temperature=0.7):
            full_reply += (" " if full_reply else "") + sentence
            yield sentence

        if full_reply:
            self.conversation_history.append({"role": "assistant", "content": full_reply})
            asyncio.create_task(vault.log_conversation(user_input, full_reply))
            self._add_neural_node(user_input[:40], "conversation")

    async def _gather_context(self, user_input: str) -> str:
        """Run all context injections in parallel via asyncio.gather()."""

        async def _intent_hint():
            try:
                from .intent_engine import intent_engine
                return intent_engine.format_response_hint() or ""
            except Exception:
                return ""

        async def _friction_hint():
            try:
                from .friction import friction
                return friction.get_brain_hint() or ""
            except Exception:
                return ""

        async def _temporal_ctx():
            try:
                from .temporal_memory import temporal_memory
                return await asyncio.to_thread(temporal_memory.build_temporal_context, user_input) or ""
            except Exception:
                return ""

        async def _sys_ctx():
            try:
                from .system_monitor import system_monitor
                return system_monitor.get_brain_context() or ""
            except Exception:
                return ""

        async def _neural_ctx():
            try:
                from .neural_cortex import cortex
                asyncio.create_task(asyncio.to_thread(cortex.observe, user_input, "speech"))
                return await cortex.get_thought_context_async(user_input) or ""
            except Exception:
                return ""

        async def _cognitive_ctx():
            try:
                from .cognitive_os import cognitive_os
                cognitive_os.record_voice_command(user_input)
                return await asyncio.to_thread(cognitive_os.build_brain_context) or ""
            except Exception:
                return ""

        async def _intent_buffer_ctx():
            try:
                from .intent_buffer import intent_buffer
                intent_buffer.push_voice(user_input)
                return intent_buffer.build_context() or ""
            except Exception:
                return ""

        async def _personality_hint():
            try:
                from .voice_personality import voice_personality
                voice_personality.record_interaction()
                return voice_personality.get_system_hint() or ""
            except Exception:
                return ""

        async def _pulse_ctx():
            try:
                from .project_pulse import project_pulse
                return project_pulse.get_brain_context() or ""
            except Exception:
                return ""

        parts = await asyncio.gather(
            _intent_hint(),
            _friction_hint(),
            _temporal_ctx(),
            _sys_ctx(),
            _neural_ctx(),
            _cognitive_ctx(),
            _intent_buffer_ctx(),
            _personality_hint(),
            _pulse_ctx(),
        )
        return "\n".join(p for p in parts if p)

    async def analyze_vision(self, frame_b64: str) -> dict:
        raw = await router.vision(frame_b64, VISION_PROMPT)
        try:
            clean = raw.strip()
            if "```" in clean:
                for p in clean.split("```"):
                    p = p.strip().lstrip("json").strip()
                    if p.startswith("{"):
                        clean = p
                        break
            analysis = json.loads(clean)
            analysis["timestamp"] = datetime.now().isoformat()
        except Exception:
            analysis = {
                "objects": [], "hands": {"detected": False, "count": 0, "activity": ""},
                "user_activity": "unknown", "context": "", "mood": "neutral",
                "suggestions": [], "timestamp": datetime.now().isoformat(),
            }

        self.current_vision_context = analysis
        asyncio.create_task(vault.log_vision_analysis(analysis))
        for obj in analysis.get("objects", []):
            self._add_neural_node(obj["name"], "object")
        return analysis

    def _add_neural_node(self, label: str, node_type: str):
        if not label or len(label) < 2:
            return
        key = label.lower()
        existing = self._neural_label_idx.get(key)
        if existing:
            existing["weight"] = min(existing["weight"] + 0.1, 1.0)
            return
        connections = [n["id"] for n in self._neural_nodes[-5:]]
        node = {
            "id": f"{node_type}_{len(self._neural_nodes)}",
            "label": label, "type": node_type, "weight": 0.5,
            "timestamp": datetime.now().isoformat(),
            "connections": connections,
        }
        self._neural_nodes.append(node)
        self._neural_label_idx[key] = node
        if len(self._neural_nodes) > 500:
            evicted = self._neural_nodes[:-500]
            self._neural_nodes = self._neural_nodes[-500:]
            for ev in evicted:
                self._neural_label_idx.pop(ev["label"].lower(), None)

    async def generate_proactive_observation(self) -> Optional[str]:
        if not self.current_vision_context or not self.conversation_history:
            return None
        vc = json.dumps(self.current_vision_context, indent=None)[:300]
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Based on: {vc}, give ONE brief observation for {settings.user_name}. Under 20 words."},
        ]
        try:
            return await router.chat(messages, max_tokens=60, temperature=0.8)
        except Exception:
            return None

    @property
    def neural_nodes(self) -> list[dict]:
        return self._neural_nodes


brain = CORVUSBrain()

"""
CORVUS AI Router — decides which backend handles each request.

Priority:
  1. Local Ollama (always attempted first)
  2. Cloud OpenAI (only if CLOUD_MODE=true AND api key present)
  3. Graceful fallback

Reuses a shared httpx.AsyncClient for connection pooling (no TCP setup per call).
Ollama availability is rechecked every 60 s after a failure.
"""
import asyncio
import json
import re
import time
from typing import Optional

import httpx

from .config import settings

# Sentence boundary: punctuation followed by whitespace + uppercase, or end of string
_SENT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z\"])|(?<=[.!?])\s*$')


def _extract_sentences(text: str) -> tuple[list[str], str]:
    """
    Split text into complete sentences and a leftover fragment.
    Returns ([sentence, ...], remaining_fragment).
    Minimum sentence length prevents splitting on 'Mr.' 'Dr.' etc.
    """
    parts = _SENT_RE.split(text)
    if len(parts) <= 1:
        return [], text
    complete = [p.strip() for p in parts[:-1] if len(p.strip()) >= 4]
    remaining = parts[-1]
    return complete, remaining

# Shared client — reused across all requests (connection pool)
_CLIENT: Optional[httpx.AsyncClient] = None
_CLIENT_LOCK = asyncio.Lock()


async def _get_client() -> httpx.AsyncClient:
    global _CLIENT
    if _CLIENT is None or _CLIENT.is_closed:
        async with _CLIENT_LOCK:
            if _CLIENT is None or _CLIENT.is_closed:
                _CLIENT = httpx.AsyncClient(
                    timeout=httpx.Timeout(90.0, connect=5.0),
                    limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
                )
    return _CLIENT


class AIRouter:
    def __init__(self):
        self._ollama_available:   Optional[bool] = None
        self._ollama_checked_at:  float = 0.0
        self._vision_unavailable: bool  = False

    # ── Availability ───────────────────────────────────────────────────────────

    async def _check_ollama(self) -> bool:
        now = time.monotonic()
        # Re-check every 60 s after a failure (or if never checked)
        if self._ollama_available is True:
            return True
        if self._ollama_available is False and now - self._ollama_checked_at < 60:
            return False

        self._ollama_checked_at = now
        try:
            client = await _get_client()
            r = await client.get(f"{settings.ollama_base_url}/api/tags", timeout=3.0)
            ok = r.status_code == 200
        except Exception:
            ok = False

        if ok and not self._ollama_available:
            print(f"[CORVUS Router] Ollama online at {settings.ollama_base_url}")
        elif not ok and self._ollama_available is not False:
            print(f"[CORVUS Router] Ollama not found at {settings.ollama_base_url}")

        self._ollama_available = ok
        return ok

    def _cloud_permitted(self) -> bool:
        try:
            from .cloud_boost import boost
            if boost.is_cloud_available():
                return True
        except Exception:
            pass
        return settings.can_use_cloud

    # ── Public API ─────────────────────────────────────────────────────────────

    async def chat(
        self,
        messages: list[dict],
        max_tokens:  int   = 300,
        temperature: float = 0.7,
        force_cloud: bool  = False,
        model:       str | None = None,
    ) -> str:
        ollama_up = not force_cloud and await self._check_ollama()
        if ollama_up:
            result = await self._ollama_chat(messages, max_tokens, temperature, model)
            if result:
                return result

        if self._cloud_permitted():
            return await self._openai_chat(messages, max_tokens, temperature)

        if not ollama_up:
            return (
                "I'm unable to process that. Ollama is offline. "
                "Run `ollama serve` to bring it back online."
            )
        return await self._ollama_chat(messages, max_tokens, temperature, model)

    async def complete(self, prompt: str, max_tokens: int = 600) -> str:
        return await self.chat(
            [{"role": "user", "content": prompt}],
            max_tokens=max_tokens,
            temperature=0.3,
        )

    async def vision(self, frame_b64: str, prompt: str) -> str:
        if await self._check_ollama():
            result = await self._ollama_vision(frame_b64, prompt)
            if result:
                return result

        if self._cloud_permitted():
            return await self._openai_vision(frame_b64, prompt)

        return json.dumps({
            "objects": [],
            "hands": {"detected": False, "count": 0, "activity": "unknown"},
            "user_activity": "analysis unavailable — no vision backend",
            "context": "Ollama offline or vision model not installed",
            "mood": "neutral",
            "suggestions": ["Run: ollama pull llava"],
            "timestamp": "",
        })

    # ── Ollama backends ────────────────────────────────────────────────────────

    async def _ollama_chat(self, messages: list[dict], max_tokens: int, temperature: float, model: str | None = None) -> str:
        try:
            client  = await _get_client()
            payload = {
                "model":      model or settings.local_model,
                "messages":   messages,
                "stream":     False,
                "keep_alive": -1,  # never unload
                # 8k ctx: system prompt + 40-message history + memory context
                # overflow the 4k default and Ollama truncates silently.
                "options":    {"temperature": temperature, "num_predict": max_tokens,
                               "num_gpu": 999, "num_ctx": 8192},
            }
            r = await client.post(
                f"{settings.ollama_base_url}/api/chat",
                json=payload,
                timeout=httpx.Timeout(90.0),
            )
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            # Only a failed CONNECTION means Ollama is down. A slow generation
            # or a bad model name must not flip the whole backend "offline"
            # for 60 s of "Ollama is offline" replies.
            print(f"[CORVUS Router] Ollama unreachable: {e}")
            self._ollama_available = False
            self._ollama_checked_at = time.monotonic()
            return ""
        except Exception as e:
            print(f"[CORVUS Router] Ollama chat error: {e}")
            return ""

    async def stream_sentences(
        self,
        messages:    list[dict],
        max_tokens:  int   = 120,
        temperature: float = 0.7,
    ):
        """
        Async generator that yields complete sentences as the LLM streams tokens.
        Each yielded string ends with sentence-closing punctuation.
        Falls back to yielding the entire reply at once if streaming fails.
        """
        if not await self._check_ollama():
            return

        client  = await _get_client()
        payload = {
            "model":      settings.local_model,
            "messages":   messages,
            "stream":     True,
            "keep_alive": -1,
            "options":    {"temperature": temperature, "num_predict": max_tokens,
                           "num_gpu": 999, "num_ctx": 8192},
        }

        buf = ""
        try:
            async with client.stream(
                "POST",
                f"{settings.ollama_base_url}/api/chat",
                json=payload,
                timeout=httpx.Timeout(90.0),
            ) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread())[:200]
                    print(f"[CORVUS Router] Stream HTTP {resp.status_code}: {body!r}")
                    return
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    d = json.loads(line)
                    token = d.get("message", {}).get("content", "")
                    if token:
                        buf += token
                        # Yield each time we accumulate a complete sentence
                        sentences, buf = _extract_sentences(buf)
                        for s in sentences:
                            if s:
                                yield s
                    if d.get("done"):
                        break
        except Exception as e:
            print(f"[CORVUS Router] Stream error: {e}")

        # Flush remaining buffer as final sentence
        tail = buf.strip()
        if tail:
            yield tail

    async def prewarm(self):
        """Load the model into memory now so the first real request is instant."""
        if not await self._check_ollama():
            return
        # Warm the conversational model AND the intent model (the latency-
        # critical voice path). The agent model warms lazily on first use.
        for mdl in dict.fromkeys([settings.local_model, settings.intent_model]):
            try:
                client = await _get_client()
                await client.post(
                    f"{settings.ollama_base_url}/api/chat",
                    json={
                        "model":      mdl,
                        "messages":   [{"role": "user", "content": "hi"}],
                        "stream":     False,
                        "keep_alive": -1,
                        "options":    {"num_predict": 1, "num_gpu": 999},
                    },
                    timeout=httpx.Timeout(120.0),
                )
                print(f"[CORVUS Router] Model pre-warmed: {mdl}")
            except Exception as e:
                print(f"[CORVUS Router] Pre-warm failed ({mdl}): {e}")

    async def _ollama_vision(self, frame_b64: str, prompt: str) -> Optional[str]:
        if self._vision_unavailable:
            return None
        try:
            client  = await _get_client()
            payload = {
                "model":      settings.local_vision_model,
                "messages":   [{"role": "user", "content": prompt, "images": [frame_b64]}],
                "stream":     False,
                "keep_alive": -1,
                "options":    {"temperature": 0.1, "num_predict": 600, "num_gpu": 999},
            }
            r = await client.post(
                f"{settings.ollama_base_url}/api/chat",
                json=payload,
                timeout=httpx.Timeout(120.0),
            )
            if r.status_code == 404:
                print(f"[CORVUS Router] Vision model '{settings.local_vision_model}' not found — run: ollama pull {settings.local_vision_model}")
                self._vision_unavailable = True
                return None
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except Exception as e:
            if "404" not in str(e):
                print(f"[CORVUS Router] Ollama vision error: {e}")
            return None

    # ── OpenAI cloud ───────────────────────────────────────────────────────────

    async def _openai_chat(self, messages: list[dict], max_tokens: int, temperature: float) -> str:
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            resp = await client.chat.completions.create(
                model=settings.cloud_model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            print(f"[CORVUS Router] OpenAI chat error: {e}")
            return f"Cloud backend error. {str(e)[:80]}"

    async def _openai_vision(self, frame_b64: str, prompt: str) -> str:
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            resp = await client.chat.completions.create(
                model=settings.cloud_vision_model,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {
                            "url": f"data:image/jpeg;base64,{frame_b64}",
                            "detail": "high",
                        }},
                    ],
                }],
                max_tokens=600,
                temperature=0.1,
            )
            return resp.choices[0].message.content or ""
        except Exception as e:
            print(f"[CORVUS Router] OpenAI vision error: {e}")
            return ""


router = AIRouter()

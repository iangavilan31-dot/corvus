"""
CORVUS Pointer — maps finger position in webcam to screen element identification.

Approach: send both webcam frame (with finger position) AND screen screenshot
to a vision model simultaneously. The model identifies what the user is pointing at.
No calibration required — the vision model handles the spatial reasoning.

Supports sustained-point detection: finger must hold the point gesture for
POINT_SUSTAIN_SECONDS before triggering an element identification.
"""
import asyncio
import json
import time
from typing import Optional

from .config import settings
from .router import router
from .screen import screen

POINT_SUSTAIN_SECONDS = 1.2   # hold point this long to trigger identification

ELEMENT_ID_PROMPT = """You are analyzing two images simultaneously to determine what a user is pointing at.

Image 1: Webcam feed showing the user. Their index finger tip is at approximately:
  X = {x:.1%} from left edge of webcam frame
  Y = {y:.1%} from top edge of webcam frame

Image 2: The user's computer screen.

Task: Based on the finger direction and position in Image 1, and comparing to Image 2,
identify which screen element the user is most likely pointing at.

Return ONLY valid JSON:
{{
  "element": "Submit button",
  "element_type": "button",
  "description": "A blue rounded button labeled 'Submit' in the center of a form",
  "location": "center of screen, inside the contact form",
  "css_hints": ["button", ".btn", "#submit", "form button"],
  "text_content": "Submit",
  "confidence": 0.85,
  "critique_context": "This button has good contrast but may be too small for mobile"
}}

If you cannot determine what they're pointing at, set confidence to 0.0."""


class PointerSystem:
    def __init__(self):
        self._current_finger_pos: Optional[tuple[float, float]] = None
        self._point_start_time: Optional[float] = None
        self._last_identified: Optional[dict] = None
        self._identifying = False

    def update_finger_position(self, x: float, y: float, is_pointing: bool):
        """Called by gesture engine each frame with current index finger tip position."""
        if is_pointing:
            self._current_finger_pos = (x, y)
            if self._point_start_time is None:
                self._point_start_time = time.time()
        else:
            self._current_finger_pos = None
            self._point_start_time = None

    @property
    def is_sustained_point(self) -> bool:
        if self._point_start_time is None:
            return False
        return (time.time() - self._point_start_time) >= POINT_SUSTAIN_SECONDS

    @property
    def finger_position(self) -> Optional[tuple[float, float]]:
        return self._current_finger_pos

    async def identify_element(
        self,
        webcam_b64: str,
        monitor_index: int = 0,
    ) -> Optional[dict]:
        """
        Identify the screen element the user is pointing at.
        Sends webcam + screen to vision model for analysis.
        """
        if self._identifying or not self._current_finger_pos:
            return self._last_identified

        self._identifying = True
        try:
            x, y = self._current_finger_pos

            loop = asyncio.get_event_loop()
            screen_b64 = await loop.run_in_executor(
                None, screen.get_frame_b64, monitor_index
            )
            if not screen_b64:
                print("[CORVUS Pointer] No screen frame available")
                return None

            prompt = ELEMENT_ID_PROMPT.format(x=x, y=y)

            # For element identification, we need a model that supports multiple images.
            # Send webcam first (with finger), then screen.
            result = await self._identify_with_two_images(
                webcam_b64, screen_b64, prompt
            )

            if result:
                self._last_identified = result
                print(f"[CORVUS Pointer] Element: {result.get('element')} "
                      f"(confidence: {result.get('confidence', 0):.0%})")
            return result

        except Exception as e:
            print(f"[CORVUS Pointer] Identify error: {e}")
            return None
        finally:
            self._identifying = False

    async def _identify_with_two_images(
        self,
        webcam_b64: str,
        screen_b64: str,
        prompt: str,
    ) -> Optional[dict]:
        """Send two images to the vision model for combined analysis."""
        # OpenAI / cloud supports multi-image in one request
        if settings.can_use_cloud:
            return await self._openai_two_images(webcam_b64, screen_b64, prompt)

        # For local Ollama (single-image models like llava):
        # Send screen only + approximate the position description
        return await self._ollama_screen_only(screen_b64, prompt)

    async def _openai_two_images(
        self,
        webcam_b64: str,
        screen_b64: str,
        prompt: str,
    ) -> Optional[dict]:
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
                            "url": f"data:image/jpeg;base64,{webcam_b64}",
                            "detail": "low",
                        }},
                        {"type": "image_url", "image_url": {
                            "url": f"data:image/jpeg;base64,{screen_b64}",
                            "detail": "high",
                        }},
                    ]
                }],
                max_tokens=400,
                temperature=0.1,
            )
            raw = resp.choices[0].message.content or ""
            return self._parse_json(raw)
        except Exception as e:
            print(f"[CORVUS Pointer] OpenAI two-image error: {e}")
            return None

    async def _ollama_screen_only(self, screen_b64: str, prompt: str) -> Optional[dict]:
        """Fallback for single-image local models — use screen only."""
        screen_prompt = (
            "Analyze this computer screen screenshot. "
            "The user is pointing at approximately the center-left area of the screen. "
            "Identify the most prominent interactive element in that region. " +
            prompt.split("Return ONLY valid JSON:")[1] if "Return ONLY valid JSON:" in prompt else prompt
        )
        raw = await router.vision(screen_b64, screen_prompt)
        return self._parse_json(raw)

    def _parse_json(self, raw: str) -> Optional[dict]:
        try:
            clean = raw.strip()
            if "```" in clean:
                for part in clean.split("```"):
                    part = part.strip().lstrip("json").strip()
                    if part.startswith("{"):
                        clean = part
                        break
            return json.loads(clean)
        except Exception as e:
            print(f"[CORVUS Pointer] JSON parse error: {e} — raw: {raw[:100]}")
            return None

    @property
    def last_element(self) -> Optional[dict]:
        return self._last_identified


pointer = PointerSystem()

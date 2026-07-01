"""
CORVUS Gesture Engine — MediaPipe hand landmark detection + gesture classification.
Runs on every webcam frame, CPU-only, zero API cost.

Recognized gestures → CORVUS actions:
  open_palm  → WAKE (activate listening)
  fist       → SLEEP (stop listening)
  point      → SCAN (trigger vision analysis)
  peace      → TOGGLE voice mode
  thumbs_up  → CONFIRM / positive acknowledgment
  pinch      → READ SCREEN (trigger screen analysis)
"""
import asyncio
from dataclasses import dataclass
from typing import Optional, Callable
import numpy as np


@dataclass
class GestureResult:
    gesture: str
    confidence: float
    hand: str              # 'left' | 'right'
    landmarks: list        # 21 x 3 normalized coords


GESTURE_ACTIONS = {
    # open_palm and pinch removed — fire too easily when hands are near camera.
    # Wake is voice-only ("corvus listen"). Screen read is on-demand.
    "fist":      "sleep",
    "point":     "point",
    "peace":     "toggle_voice",
    "thumbs_up": "confirm",
}

# Per-gesture cooldowns — wake/sleep need long cooldowns so holding a hand up
# doesn't spam LLaVA inference every 2 seconds.
GESTURE_COOLDOWNS: dict[str, float] = {
    "open_palm": 20.0,   # wake → triggers LLaVA; holding hand up must not spam
    "fist":      20.0,   # sleep
    "peace":     10.0,   # toggle
    "point":      2.0,
    "thumbs_up":  2.0,
    "pinch":     30.0,  # triggers screen analysis — must not fire every 5s
}
_DEFAULT_COOLDOWN = 2.0


class GestureEngine:
    def __init__(self):
        self._mp_hands = None
        self._hands = None
        self._available = False
        self._init_failed = False
        self._last_gesture: Optional[str] = None
        self._last_trigger_time: dict[str, float] = {}
        self._on_gesture: Optional[Callable] = None

    def set_callback(self, on_gesture: Callable):
        self._on_gesture = on_gesture

    def _init(self) -> bool:
        if self._init_failed:
            return False
        try:
            import mediapipe as mp
            self._mp_hands = mp.solutions.hands
            self._hands = self._mp_hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                min_detection_confidence=0.7,
                min_tracking_confidence=0.6,
            )
            self._available = True
            print("[CORVUS Gesture] MediaPipe Hands online")
            return True
        except ImportError:
            print("[CORVUS Gesture] mediapipe not installed — gesture control disabled")
            self._init_failed = True
            return False
        except Exception as e:
            print(f"[CORVUS Gesture] Init error (will not retry): {e}")
            self._init_failed = True
            return False

    def process_frame(self, frame_bgr: np.ndarray) -> list[GestureResult]:
        """Process a BGR frame and return detected gestures."""
        if self._hands is None:
            if not self._init():
                return []
        if not self._available:
            return []

        import cv2
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        frame_rgb.flags.writeable = False
        results = self._hands.process(frame_rgb)
        frame_rgb.flags.writeable = True

        if not results.multi_hand_landmarks:
            return []

        gestures = []
        for i, hand_landmarks in enumerate(results.multi_hand_landmarks):
            hand_label = "right"
            if results.multi_handedness and i < len(results.multi_handedness):
                hand_label = results.multi_handedness[i].classification[0].label.lower()

            lm = [(lm.x, lm.y, lm.z) for lm in hand_landmarks.landmark]
            gesture, confidence = self._classify(lm, hand_label)

            # Always append — skeleton shows even when no gesture classified
            gestures.append(GestureResult(
                gesture=gesture or "",
                confidence=confidence,
                hand=hand_label,
                landmarks=lm,
            ))

        return gestures

    def _classify(self, lm: list, hand: str) -> tuple[Optional[str], float]:
        """Classify hand landmarks into a gesture name."""
        fingers = self._finger_states(lm, hand)
        thumb_up, index_up, middle_up, ring_up, pinky_up = fingers

        extended = sum(fingers)

        # Pinch: thumb + index close together, other fingers curled
        pinch_dist = self._dist(lm[4], lm[8])
        if pinch_dist < 0.06 and not middle_up and not ring_up:
            return "pinch", 0.9

        # Open palm: all 5 fingers extended
        if extended == 5:
            return "open_palm", 0.92

        # Fist: all 5 curled
        if extended == 0:
            return "fist", 0.92

        # Thumbs up: only thumb extended, rest curled
        if thumb_up and not index_up and not middle_up and not ring_up and not pinky_up:
            return "thumbs_up", 0.88

        # Point: only index extended
        if index_up and not middle_up and not ring_up and not pinky_up:
            return "point", 0.88

        # Peace: index + middle extended only
        if index_up and middle_up and not ring_up and not pinky_up:
            return "peace", 0.85

        return None, 0.0

    def _finger_states(self, lm: list, hand: str) -> tuple[bool, bool, bool, bool, bool]:
        """Return (thumb, index, middle, ring, pinky) extended booleans."""
        # Thumb: compare tip x vs IP joint x (mirrored for left/right)
        if hand == "right":
            thumb = lm[4][0] < lm[3][0]
        else:
            thumb = lm[4][0] > lm[3][0]

        # Other fingers: tip y < pip y means extended (smaller y = higher on screen)
        index  = lm[8][1]  < lm[6][1]
        middle = lm[12][1] < lm[10][1]
        ring   = lm[16][1] < lm[14][1]
        pinky  = lm[20][1] < lm[18][1]

        return thumb, index, middle, ring, pinky

    def _dist(self, a: tuple, b: tuple) -> float:
        return ((a[0]-b[0])**2 + (a[1]-b[1])**2) ** 0.5

    async def trigger_if_stable(self, gesture: str) -> bool:
        """Only fire a gesture action if it hasn't fired recently."""
        import time
        now = time.time()
        last = self._last_trigger_time.get(gesture, 0)
        cooldown = GESTURE_COOLDOWNS.get(gesture, _DEFAULT_COOLDOWN)
        if now - last < cooldown:
            return False
        self._last_trigger_time[gesture] = now

        action = GESTURE_ACTIONS.get(gesture)
        if action and self._on_gesture:
            await self._on_gesture(gesture, action)
            return True
        return False

    def get_index_finger_tip(self, results: list[GestureResult]) -> Optional[tuple[float, float]]:
        """Return normalized (x, y) of index finger tip if pointing gesture active."""
        for r in results:
            if r.gesture == "point" and len(r.landmarks) > 8:
                tip = r.landmarks[8]  # landmark 8 = index finger tip
                return (tip[0], tip[1])
        return None

    def draw_landmarks(self, frame_bgr: np.ndarray, results: list[GestureResult]) -> np.ndarray:
        """Draw hand skeleton + gesture label overlay onto BGR frame."""
        if not results:
            return frame_bgr

        import cv2
        h, w = frame_bgr.shape[:2]
        overlay = frame_bgr.copy()

        # (pairs, BGR color)
        FINGER_SEGS = [
            ([(0,1),(1,2),(2,3),(3,4)],         (0,  107, 255)),  # thumb  orange
            ([(0,5),(5,6),(6,7),(7,8)],          (0,  184, 255)),  # index  gold  (#FFB800 in BGR)
            ([(0,9),(9,10),(10,11),(11,12)],     (0,  255,136)),   # middle green
            ([(0,13),(13,14),(14,15),(15,16)],   (255, 64, 200)),  # ring   purple
            ([(0,17),(17,18),(18,19),(19,20)],   (200,150, 255)),  # pinky  pink
            ([(5,9),(9,13),(13,17)],             (180,180, 180)),  # palm   grey
        ]
        FINGERTIPS = {4, 8, 12, 16, 20}

        for result in results:
            lm = result.landmarks
            pts = [(int(x * w), int(y * h)) for x, y, z in lm]

            # Glow pass on overlay, then sharp line on frame
            for pairs, col in FINGER_SEGS:
                bright = tuple(min(255, int(c * 1.5)) for c in col)
                for a, b in pairs:
                    cv2.line(overlay,     pts[a], pts[b], col,    5, cv2.LINE_AA)
                    cv2.line(frame_bgr,   pts[a], pts[b], bright, 2, cv2.LINE_AA)

            # Joints
            for i, pt in enumerate(pts):
                if i in FINGERTIPS:
                    col = (0, 184, 255)   # gold fingertips (#FFB800 BGR)
                    r = 6
                elif i == 0:
                    col = (255, 255, 255) # white wrist
                    r = 7
                else:
                    col = (200, 200, 200) # grey knuckles
                    r = 4
                cv2.circle(overlay,   pt, r + 2, col, -1, cv2.LINE_AA)
                cv2.circle(frame_bgr, pt, r,     col, -1, cv2.LINE_AA)

            # Gesture label: suppressed — frontend flash badge handles display

        cv2.addWeighted(overlay, 0.4, frame_bgr, 0.6, 0, frame_bgr)
        return frame_bgr


gesture_engine = GestureEngine()

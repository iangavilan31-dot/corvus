"""
CORVUS Gesture Learner — records and recognizes user-defined hand gestures.

Training flow:
  1. User says "CORVUS, learn this gesture"
  2. CORVUS enters recording mode (3-second countdown)
  3. Records 30 frames of hand pose + motion
  4. Extracts feature vector, saves with a linked command
  5. Live recognition compares incoming frames against stored gestures

All gestures stored locally at ~/Documents/CORVUS/gestures.json
"""
import asyncio
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Callable


@dataclass
class GestureFrame:
    landmarks: list[list[float]]   # 21 MediaPipe hand landmarks [x, y, z]
    timestamp: float = field(default_factory=time.time)


@dataclass
class LearnedGesture:
    name: str                          # user-given name / linked command
    command: str                       # action to trigger
    feature_vector: list[float]        # averaged pose descriptor
    motion_signature: list[float]      # motion path descriptor
    sample_count: int = 1
    confidence_threshold: float = 0.82
    created_at: str = ''
    last_triggered: float = 0.0

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'command': self.command,
            'feature_vector': self.feature_vector,
            'motion_signature': self.motion_signature,
            'sample_count': self.sample_count,
            'confidence_threshold': self.confidence_threshold,
            'created_at': self.created_at,
            'last_triggered': self.last_triggered,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'LearnedGesture':
        return cls(
            name=d['name'],
            command=d['command'],
            feature_vector=d['feature_vector'],
            motion_signature=d['motion_signature'],
            sample_count=d.get('sample_count', 1),
            confidence_threshold=d.get('confidence_threshold', 0.82),
            created_at=d.get('created_at', ''),
            last_triggered=d.get('last_triggered', 0.0),
        )


@dataclass
class RecognitionResult:
    matched: bool
    gesture_name: str = ''
    command: str = ''
    confidence: float = 0.0


class GestureLearner:
    RECORD_FRAMES = 30       # frames to capture during training
    COOLDOWN_SECONDS = 2.0   # minimum time between gesture triggers
    SAVE_PATH = Path.home() / 'Documents' / 'CORVUS' / 'gestures.json'

    def __init__(self):
        self._gestures: list[LearnedGesture] = []
        self._training_mode = False
        self._training_command = ''
        self._training_name = ''
        self._training_buffer: list[GestureFrame] = []
        self._recording = False
        self._on_gesture: Optional[Callable] = None
        self._on_training_update: Optional[Callable] = None
        self._available = False
        self._load()
        try:
            import mediapipe as mp  # noqa: F401
            self._available = True
        except ImportError:
            pass

    @property
    def available(self) -> bool:
        return self._available

    @property
    def is_training(self) -> bool:
        return self._training_mode

    @property
    def gesture_count(self) -> int:
        return len(self._gestures)

    @property
    def gestures(self) -> list[dict]:
        return [g.to_dict() for g in self._gestures]

    def set_callbacks(self, on_gesture: Callable, on_training_update: Optional[Callable] = None):
        self._on_gesture = on_gesture
        self._on_training_update = on_training_update

    # ── Training ───────────────────────────────────────────────────────────────

    async def start_training(self, command: str, name: str = '') -> str:
        """Enter training mode for a new gesture."""
        if self._training_mode:
            return 'Already in training mode. Finish or cancel the current gesture first.'
        self._training_mode = True
        self._training_command = command.strip()
        self._training_name = name.strip() or command.strip()
        self._training_buffer = []
        self._recording = False

        if self._on_training_update:
            await self._on_training_update({'phase': 'countdown', 'command': command})

        # Countdown
        for i in (3, 2, 1):
            await asyncio.sleep(1)
            if self._on_training_update:
                await self._on_training_update({'phase': 'countdown', 'count': i, 'command': command})

        self._recording = True
        if self._on_training_update:
            await self._on_training_update({'phase': 'recording', 'command': command, 'frames_needed': self.RECORD_FRAMES})

        return f'Recording gesture for: {command}. Hold your pose now.'

    def feed_training_frame(self, landmarks: list[list[float]]) -> Optional[dict]:
        """
        Feed a frame during recording. Returns status dict when done,
        None while still collecting.
        """
        if not self._recording or not self._training_mode:
            return None

        self._training_buffer.append(GestureFrame(landmarks=landmarks))

        if len(self._training_buffer) >= self.RECORD_FRAMES:
            return self._finalize_training()

        return {
            'phase': 'recording',
            'frames_captured': len(self._training_buffer),
            'frames_needed': self.RECORD_FRAMES,
        }

    def _finalize_training(self) -> dict:
        """Extract features and save the gesture."""
        feature_vector = self._extract_pose_features(self._training_buffer)
        motion_signature = self._extract_motion_signature(self._training_buffer)

        # Check if gesture already exists — update it
        existing = next((g for g in self._gestures if g.command == self._training_command), None)
        if existing:
            # Merge new sample (running average)
            n = existing.sample_count
            existing.feature_vector = [
                (existing.feature_vector[i] * n + feature_vector[i]) / (n + 1)
                for i in range(len(feature_vector))
            ]
            existing.motion_signature = [
                (existing.motion_signature[i] * n + motion_signature[i]) / (n + 1)
                for i in range(len(motion_signature))
            ]
            existing.sample_count += 1
            gesture = existing
        else:
            gesture = LearnedGesture(
                name=self._training_name,
                command=self._training_command,
                feature_vector=feature_vector,
                motion_signature=motion_signature,
                created_at=time.strftime('%Y-%m-%d %H:%M:%S'),
            )
            self._gestures.append(gesture)

        self._training_mode = False
        self._recording = False
        self._training_buffer = []
        self._save()

        return {
            'phase': 'complete',
            'name': gesture.name,
            'command': gesture.command,
            'sample_count': gesture.sample_count,
        }

    def cancel_training(self):
        self._training_mode = False
        self._recording = False
        self._training_buffer = []

    def delete_gesture(self, command: str) -> bool:
        before = len(self._gestures)
        self._gestures = [g for g in self._gestures if g.command != command]
        if len(self._gestures) < before:
            self._save()
            return True
        return False

    # ── Recognition ────────────────────────────────────────────────────────────

    async def recognize(self, landmarks: list[list[float]]) -> RecognitionResult:
        """
        Match incoming hand landmarks against learned gestures.
        Fires the callback if a match exceeds the confidence threshold.
        """
        if not self._gestures or self._training_mode:
            return RecognitionResult(matched=False)

        feature_vector = self._extract_pose_features_single(landmarks)
        best_score = 0.0
        best_gesture: Optional[LearnedGesture] = None

        for gesture in self._gestures:
            if time.time() - gesture.last_triggered < self.COOLDOWN_SECONDS:
                continue
            score = self._cosine_similarity(feature_vector, gesture.feature_vector)
            if score > best_score:
                best_score = score
                best_gesture = gesture

        if best_gesture and best_score >= best_gesture.confidence_threshold:
            best_gesture.last_triggered = time.time()
            result = RecognitionResult(
                matched=True,
                gesture_name=best_gesture.name,
                command=best_gesture.command,
                confidence=best_score,
            )
            if self._on_gesture:
                await self._on_gesture(best_gesture.command, best_score)
            return result

        return RecognitionResult(matched=False)

    # ── Feature extraction ─────────────────────────────────────────────────────

    def _extract_pose_features(self, frames: list[GestureFrame]) -> list[float]:
        """Average pose descriptor across all training frames."""
        all_features = [self._extract_pose_features_single(f.landmarks) for f in frames]
        n = len(all_features)
        if n == 0:
            return [0.0] * 42
        return [sum(all_features[i][j] for i in range(n)) / n for j in range(len(all_features[0]))]

    def _extract_pose_features_single(self, landmarks: list[list[float]]) -> list[float]:
        """
        Compute a wrist-normalized pose descriptor from 21 hand landmarks.
        Output: 42 floats (relative x, y per landmark).
        """
        if not landmarks or len(landmarks) < 21:
            return [0.0] * 42

        wrist = landmarks[0]
        middle_tip = landmarks[12]

        # Scale: distance from wrist to middle fingertip
        scale = math.sqrt(
            (middle_tip[0] - wrist[0]) ** 2 +
            (middle_tip[1] - wrist[1]) ** 2
        ) or 1.0

        features = []
        for lm in landmarks:
            features.append((lm[0] - wrist[0]) / scale)
            features.append((lm[1] - wrist[1]) / scale)

        return features

    def _extract_motion_signature(self, frames: list[GestureFrame]) -> list[float]:
        """
        Capture motion as a sequence of wrist displacement deltas.
        Returns 20 values (10 x-deltas, 10 y-deltas) normalized.
        """
        if len(frames) < 2:
            return [0.0] * 20

        # Sample 11 evenly spaced frames → 10 deltas
        step = max(1, (len(frames) - 1) // 10)
        sampled = frames[::step][:11]

        dx = []
        dy = []
        for i in range(1, len(sampled)):
            prev = sampled[i - 1].landmarks[0]
            curr = sampled[i].landmarks[0]
            dx.append(curr[0] - prev[0])
            dy.append(curr[1] - prev[1])

        # Pad to exactly 10 each
        while len(dx) < 10:
            dx.append(0.0)
        while len(dy) < 10:
            dy.append(0.0)

        sig = dx[:10] + dy[:10]
        # Normalize
        magnitude = math.sqrt(sum(v * v for v in sig)) or 1.0
        return [v / magnitude for v in sig]

    def _cosine_similarity(self, a: list[float], b: list[float]) -> float:
        if len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        mag_a = math.sqrt(sum(x * x for x in a)) or 1.0
        mag_b = math.sqrt(sum(x * x for x in b)) or 1.0
        return dot / (mag_a * mag_b)

    # ── Persistence ────────────────────────────────────────────────────────────

    def _save(self):
        self.SAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(self.SAVE_PATH, 'w') as f:
            json.dump([g.to_dict() for g in self._gestures], f, indent=2)

    def _load(self):
        if self.SAVE_PATH.exists():
            try:
                with open(self.SAVE_PATH) as f:
                    data = json.load(f)
                self._gestures = [LearnedGesture.from_dict(d) for d in data]
                print(f"[GestureLearner] Loaded {len(self._gestures)} learned gestures")
            except Exception as e:
                print(f"[GestureLearner] Could not load gestures: {e}")

    def get_status(self) -> dict:
        return {
            'available': self._available,
            'gesture_count': len(self._gestures),
            'training_mode': self._training_mode,
            'recording': self._recording,
            'gestures': [{'name': g.name, 'command': g.command, 'samples': g.sample_count} for g in self._gestures],
        }


gesture_learner = GestureLearner()

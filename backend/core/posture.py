"""
CORVUS Posture Monitor — hybrid GPU/CPU pipeline.

Body angles  (shoulder tilt, head tilt)  →  ONNX YOLOv8n-pose via DirectML (GPU)
Blink / EAR  (eye aspect ratio, fatigue)  →  MediaPipe FaceMesh (CPU, lightweight)

Splitting the two pipelines cuts CPU usage ~50 % vs running full MediaPipe Pose
+ FaceMesh together.  The ONNX pose path is called by websocket_handler every
30 frames (~2 s at 15 fps) via update_from_pose(); FaceMesh runs every 90 frames
(~6 s) via process_frame().

Posture scoring is unchanged — same thresholds, same alert system.
"""
import math
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

try:
    import mediapipe as mp
    import cv2
    _MP_AVAILABLE = True
except ImportError:
    _MP_AVAILABLE = False

# ── Tuning constants ───────────────────────────────────────────────────────────
POSTURE_INTERVAL     = 5.0   # seconds between posture state updates
EAR_THRESHOLD        = 0.20  # eye aspect ratio below this = eye closed
BLINK_CONSEC         = 2     # consecutive closed frames = one blink
BAD_POSTURE_ANGLE    = 25    # degrees shoulder tilt before penalty
HEAD_TILT_ANGLE      = 20    # degrees head tilt before penalty
ALERT_COOLDOWN       = 7200  # 2 hours between repeat alerts
MIN_TRACKING_SEC     = 300   # 5 min stable tracking before any alert fires
MIN_BLINK_WINDOW_SEC = 120   # 2 min of data before trusting blink rate
MIN_BLINKS_NEEDED    = 5     # need at least 5 blinks before fatigue scoring


@dataclass
class PostureState:
    score:           int   = 100
    shoulder_angle:  float = 0.0
    head_tilt:       float = 0.0
    blink_rate:      float = 0.0         # blinks / minute
    eye_strain_risk: bool  = False
    posture_label:   str   = "GOOD"      # GOOD / FAIR / POOR
    fatigue_label:   str   = "ALERT"     # ALERT / TIRED / FATIGUED
    alerts:          list  = field(default_factory=list)
    timestamp:       float = field(default_factory=time.time)


class PostureMonitor:
    """
    Tracks posture quality and eye fatigue over a session.

    Body angles come from ONNX pose (GPU) via update_from_pose().
    Blink data comes from MediaPipe FaceMesh (CPU) via process_frame().
    """

    def __init__(self):
        self._face_mesh = None
        self._state     = PostureState()

        self._on_update: Optional[Callable] = None
        self._on_alert:  Optional[Callable] = None

        self._blink_counter  = 0
        self._blink_total    = 0
        self._ear_below      = 0

        self._session_start          = time.time()
        self._tracking_start: Optional[float] = None
        self._last_alerts: dict[str, float]   = {}

        # Latest body angles from ONNX pose, updated externally
        self._latest_shoulder_angle = 0.0
        self._latest_head_tilt      = 0.0

        if _MP_AVAILABLE:
            try:
                self._face_mesh = mp.solutions.face_mesh.FaceMesh(
                    static_image_mode=False,
                    max_num_faces=1,
                    refine_landmarks=True,
                    min_detection_confidence=0.5,
                    min_tracking_confidence=0.5,
                )
            except Exception as e:
                print(f"[Posture] FaceMesh unavailable (protobuf compat): {e}")
                self._face_mesh = None

    # ── Properties ─────────────────────────────────────────────────────────────

    @property
    def state(self) -> PostureState:
        return self._state

    @property
    def available(self) -> bool:
        return _MP_AVAILABLE and self._face_mesh is not None

    def set_callbacks(self, on_update: Callable, on_alert: Callable):
        self._on_update = on_update
        self._on_alert  = on_alert

    # ── ONNX pose update (called from websocket_handler every ~2 s) ────────────

    def update_from_pose(self, shoulder_angle: float, head_tilt: float) -> None:
        """
        Receive body angles from the ONNX pose pipeline (GPU).
        Does NOT run face-mesh inference — that happens in process_frame().
        """
        self._latest_shoulder_angle = shoulder_angle
        self._latest_head_tilt      = head_tilt
        # Start the tracking timer when we first see a valid pose
        if self._tracking_start is None and (shoulder_angle > 0 or head_tilt > 0):
            self._tracking_start = time.time()

    # ── Face mesh (blink) update (called from websocket_handler every ~6 s) ────

    def process_frame(self, bgr_frame: np.ndarray) -> PostureState:
        """
        Run MediaPipe FaceMesh on a BGR frame for EAR / blink detection.
        Combines result with latest ONNX pose angles and updates PostureState.
        """
        if not self.available:
            self._update_state(
                self._latest_shoulder_angle,
                self._latest_head_tilt,
                ear=0.30,
            )
            return self._state

        rgb         = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        face_result = self._face_mesh.process(rgb)

        ear = 0.30
        if face_result.multi_face_landmarks:
            lm  = face_result.multi_face_landmarks[0].landmark
            ear = self._calc_ear(lm, bgr_frame.shape)
            self._update_blink(ear)

        self._update_state(
            self._latest_shoulder_angle,
            self._latest_head_tilt,
            ear,
        )
        return self._state

    # ── Internal helpers ────────────────────────────────────────────────────────

    def _calc_ear(self, landmarks, shape) -> float:
        """Eye Aspect Ratio — average of left and right eyes."""
        h, w = shape[:2]

        def _ear_for(pts: list[int]) -> float:
            p = [(landmarks[i].x * w, landmarks[i].y * h) for i in pts]
            v1 = math.dist(p[1], p[5])
            v2 = math.dist(p[2], p[4])
            return (v1 + v2) / (2.0 * math.dist(p[0], p[3]) + 1e-6)

        left  = _ear_for([33,  160, 158, 133, 153, 144])
        right = _ear_for([362, 385, 387, 263, 373, 380])
        return (left + right) / 2.0

    def _update_blink(self, ear: float) -> None:
        if ear < EAR_THRESHOLD:
            self._ear_below += 1
        else:
            if self._ear_below >= BLINK_CONSEC:
                self._blink_total += 1
            self._ear_below = 0

    def _update_state(
        self,
        shoulder_angle: float,
        head_tilt:      float,
        ear:            float,
    ) -> None:
        elapsed_sec = time.time() - self._session_start
        elapsed_min = max(elapsed_sec / 60.0, 0.1)
        blink_rate  = self._blink_total / elapsed_min

        blink_data_ready = (
            elapsed_sec >= MIN_BLINK_WINDOW_SEC
            and self._blink_total >= MIN_BLINKS_NEEDED
        )

        score  = 100
        alerts = []

        if shoulder_angle > BAD_POSTURE_ANGLE:
            score -= int(min(shoulder_angle * 2, 40))
            alerts.append("SHOULDER_TILT")

        if head_tilt > HEAD_TILT_ANGLE:
            score -= int(min(head_tilt * 1.5, 30))
            alerts.append("HEAD_TILT")

        if blink_data_ready:
            if blink_rate < 8:
                alerts.append("LOW_BLINK")
                score -= 15
            elif blink_rate < 12:
                score -= 5

        score = max(0, score)

        posture_label = "GOOD" if score >= 75 else "FAIR" if score >= 50 else "POOR"

        if not blink_data_ready:
            fatigue_label = "ALERT"          # neutral — not enough data yet
        elif blink_rate < 8:
            fatigue_label = "FATIGUED"
        elif blink_rate < 12 or ear < EAR_THRESHOLD * 1.5:
            fatigue_label = "TIRED"
        else:
            fatigue_label = "ALERT"

        self._state = PostureState(
            score           = score,
            shoulder_angle  = round(shoulder_angle, 1),
            head_tilt       = round(head_tilt, 1),
            blink_rate      = round(blink_rate, 1),
            eye_strain_risk = blink_data_ready and blink_rate < 10,
            posture_label   = posture_label,
            fatigue_label   = fatigue_label,
            alerts          = alerts,
        )

    # ── Overlay (lightweight — text only, skeleton from ONNX pipeline) ─────────

    def draw_overlays(self, bgr_frame: np.ndarray) -> np.ndarray:
        if not _MP_AVAILABLE:
            return bgr_frame
        s     = self._state
        color = (0, 255, 136) if s.score >= 75 else (0, 165, 255) if s.score >= 50 else (0, 0, 255)
        cv2.putText(bgr_frame, f"POSTURE {s.score}%",     (10, 90),  cv2.FONT_HERSHEY_SIMPLEX, 0.4, color,         1)
        cv2.putText(bgr_frame, f"EYE {s.blink_rate:.0f}/min", (10, 105), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 184, 255), 1)
        return bgr_frame

    def get_summary(self) -> str:
        s = self._state
        return (
            f"Posture {s.posture_label} ({s.score}%), "
            f"fatigue {s.fatigue_label}, "
            f"blink rate {s.blink_rate:.0f}/min, "
            f"shoulder tilt {s.shoulder_angle:.0f}°"
        )

    def check_alerts(self) -> list[dict]:
        now       = time.time()
        triggered = []
        s         = self._state

        # Never fire until we have at least MIN_TRACKING_SEC of stable pose data
        if self._tracking_start is None or now - self._tracking_start < MIN_TRACKING_SEC:
            return triggered

        checks = [
            ("posture_poor", s.score < 50,
             "Sir, your posture is poor. Please sit up straight."),
            ("low_blink",    s.blink_rate < 8,
             f"Eye strain warning. Blink rate is {s.blink_rate:.0f}/min. Try the 20-20-20 rule."),
            ("fatigue",      s.fatigue_label == "FATIGUED",
             "Fatigue detected. I recommend a short break, sir."),
        ]

        for key, condition, message in checks:
            if condition:
                last = self._last_alerts.get(key, 0)
                if now - last > ALERT_COOLDOWN:
                    self._last_alerts[key] = now
                    triggered.append({"key": key, "message": message})

        return triggered

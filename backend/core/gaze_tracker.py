"""
CORVUS Gaze Tracker — iris position via MediaPipe FaceMesh.

Tracks where on the screen the user is looking using only the webcam.
Used as a confidence boost for three-way targeting:
  pointer (hand gesture) + gaze (this module) + voice command → high-confidence action.

NOT used as a standalone pointer — only to confirm intent when all three converge.

How it works:
  1. FaceMesh with refine_landmarks=True detects 478 landmarks including iris.
  2. Iris landmarks: 468 = left iris center, 473 = right iris center.
  3. Iris position within the eye bounding box → normalised gaze vector [-1, 1] per axis.
  4. A simple affine calibration (4-point) maps gaze vector → screen pixel coordinate.
  5. Gaze region is reported as a screen zone (0-8, 3x3 grid) for command matching.

Calibration:
  User looks at 4 corners of the screen for 2s each.
  Stored in SQLite alongside voice fingerprint DB.

Limitations:
  - Works best in front-facing, well-lit conditions.
  - Head pose is not corrected — works well for typical desk use.
  - Accuracy ~50–100px on a 1080p screen (sufficient for panel-level targeting).
"""

import asyncio
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Callable

import numpy as np

DB_PATH = Path.home() / "Documents" / "CORVUS" / "gaze_calibration.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# MediaPipe FaceMesh landmark indices
_LEFT_IRIS_CENTER  = 468
_RIGHT_IRIS_CENTER = 473
_LEFT_EYE_INNER   = 133   # eye corner landmarks for bounding box
_LEFT_EYE_OUTER   = 33
_RIGHT_EYE_INNER  = 362
_RIGHT_EYE_OUTER  = 263

# 3×3 screen zone names
_ZONE_NAMES = [
    "top-left",    "top-center",    "top-right",
    "mid-left",    "center",         "mid-right",
    "bottom-left", "bottom-center", "bottom-right",
]

GAZE_SMOOTH = 0.35   # EMA smoothing (lower = smoother, slower)


@dataclass
class GazeState:
    active: bool = False
    calibrated: bool = False
    gaze_x: float = 0.5     # normalised screen position [0,1]
    gaze_y: float = 0.5
    zone: int = 4            # 0–8 (3×3 grid), 4 = center
    zone_name: str = "center"
    confidence: float = 0.0  # 0.0–1.0


class GazeTracker:
    """
    Produces screen-space gaze estimates from FaceMesh iris landmarks.
    Call process_frame() from the vision loop with each BGR frame.
    """

    def __init__(self):
        self.state = GazeState()
        self._mp_face_mesh = None
        self._face_mesh = None
        self._init_failed = False
        self._calib_points: list[tuple[float, float]] = []  # (screen_x, screen_y) reference targets
        self._calib_gaze:   list[tuple[float, float]] = []  # raw gaze vectors at calibration points
        self._calib_matrix: Optional[np.ndarray] = None     # 2×3 affine transform
        self._smooth_x: float = 0.5
        self._smooth_y: float = 0.5
        self._on_gaze: Optional[Callable] = None
        self._db: Optional[sqlite3.Connection] = None
        self._init_db()

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def set_callback(self, fn: Callable):
        """Called with GazeState on every processed frame."""
        self._on_gaze = fn

    def start(self):
        if self._init_failed:
            return
        try:
            import mediapipe as mp
            self._mp_face_mesh = mp.solutions.face_mesh
            self._face_mesh = self._mp_face_mesh.FaceMesh(
                static_image_mode=False,
                max_num_faces=1,
                refine_landmarks=True,   # required for iris (lm 468–477)
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.state.active = True
            print("[GazeTracker] FaceMesh iris tracking active")
        except ImportError:
            print("[GazeTracker] mediapipe not installed — gaze tracking disabled")
            self._init_failed = True
        except Exception as e:
            print(f"[GazeTracker] Init error (will not retry): {e}")
            self._init_failed = True

    def stop(self):
        self.state.active = False
        if self._face_mesh:
            self._face_mesh.close()
            self._face_mesh = None

    # ── Frame processing ───────────────────────────────────────────────────────

    def process_frame(self, bgr_frame: np.ndarray, screen_w: int, screen_h: int):
        """
        Process one BGR frame. Updates self.state in-place.
        Call from the vision loop. Not async — runs in executor.
        """
        if not self.state.active or self._face_mesh is None:
            return

        import cv2
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = self._face_mesh.process(rgb)

        if not results.multi_face_landmarks:
            self.state.confidence = max(0.0, self.state.confidence - 0.1)
            return

        lm = results.multi_face_landmarks[0].landmark
        h, w = bgr_frame.shape[:2]

        # ── Extract iris positions ─────────────────────────────────────────────
        try:
            lx = lm[_LEFT_IRIS_CENTER].x * w
            ly = lm[_LEFT_IRIS_CENTER].y * h
            rx = lm[_RIGHT_IRIS_CENTER].x * w
            ry = lm[_RIGHT_IRIS_CENTER].y * h

            # Eye corner bounding boxes for normalisation
            l_inner = np.array([lm[_LEFT_EYE_INNER].x * w, lm[_LEFT_EYE_INNER].y * h])
            l_outer = np.array([lm[_LEFT_EYE_OUTER].x * w, lm[_LEFT_EYE_OUTER].y * h])
            r_inner = np.array([lm[_RIGHT_EYE_INNER].x * w, lm[_RIGHT_EYE_INNER].y * h])
            r_outer = np.array([lm[_RIGHT_EYE_OUTER].x * w, lm[_RIGHT_EYE_OUTER].y * h])

            l_eye_w = max(1.0, abs(l_outer[0] - l_inner[0]))
            r_eye_w = max(1.0, abs(r_outer[0] - r_inner[0]))

            # Normalised gaze: 0 = inner corner, 1 = outer corner
            l_gaze_x = (lx - min(l_inner[0], l_outer[0])) / l_eye_w
            r_gaze_x = (rx - min(r_inner[0], r_outer[0])) / r_eye_w
            l_gaze_y = (ly - l_inner[1]) / max(1.0, l_eye_w * 0.4)
            r_gaze_y = (ry - r_inner[1]) / max(1.0, r_eye_w * 0.4)

            raw_gaze_x = (l_gaze_x + r_gaze_x) * 0.5
            raw_gaze_y = (l_gaze_y + r_gaze_y) * 0.5

        except (IndexError, AttributeError):
            return

        # ── Map to screen space ────────────────────────────────────────────────
        if self._calib_matrix is not None:
            pt = np.array([[raw_gaze_x, raw_gaze_y, 1.0]])
            mapped = pt @ self._calib_matrix.T
            screen_x = float(np.clip(mapped[0, 0] / screen_w, 0.0, 1.0))
            screen_y = float(np.clip(mapped[0, 1] / screen_h, 0.0, 1.0))
        else:
            # Uncalibrated — rough linear map (assumes standard desk setup)
            screen_x = float(np.clip(raw_gaze_x, 0.0, 1.0))
            screen_y = float(np.clip(raw_gaze_y, 0.0, 1.0))

        # ── EMA smoothing ──────────────────────────────────────────────────────
        self._smooth_x = GAZE_SMOOTH * screen_x + (1 - GAZE_SMOOTH) * self._smooth_x
        self._smooth_y = GAZE_SMOOTH * screen_y + (1 - GAZE_SMOOTH) * self._smooth_y

        # ── Zone classification (3×3 grid) ─────────────────────────────────────
        col = min(2, int(self._smooth_x * 3))
        row = min(2, int(self._smooth_y * 3))
        zone = row * 3 + col

        self.state.gaze_x = round(self._smooth_x, 3)
        self.state.gaze_y = round(self._smooth_y, 3)
        self.state.zone = zone
        self.state.zone_name = _ZONE_NAMES[zone]
        self.state.confidence = min(1.0, self.state.confidence + 0.15)
        self.state.calibrated = self._calib_matrix is not None

        if self._on_gaze:
            self._on_gaze(self.state)

    # ── Calibration ────────────────────────────────────────────────────────────

    def start_calibration_point(self, screen_x: float, screen_y: float, gaze_x: float, gaze_y: float):
        """Add one calibration correspondence (call after user fixates ~2s)."""
        self._calib_points.append((screen_x, screen_y))
        self._calib_gaze.append((gaze_x, gaze_y))
        if len(self._calib_points) >= 4:
            self._fit_calibration()

    def _fit_calibration(self):
        """Fit affine transform: gaze_vec → screen_px using collected points."""
        if len(self._calib_points) < 3:
            return
        src = np.array(self._calib_gaze, dtype=np.float64)
        dst = np.array(self._calib_points, dtype=np.float64)
        # Solve: [sx, sy] = src @ A.T  (homogeneous least squares)
        src_h = np.hstack([src, np.ones((len(src), 1))])
        # A shape: (3, 2) → dst = src_h @ A
        A, _, _, _ = np.linalg.lstsq(src_h, dst, rcond=None)
        self._calib_matrix = A.T  # (2, 3)
        self._save_calibration()
        self.state.calibrated = True
        print("[GazeTracker] Calibration fitted")

    def clear_calibration(self):
        self._calib_points = []
        self._calib_gaze = []
        self._calib_matrix = None
        self.state.calibrated = False
        if self._db:
            self._db.execute("DELETE FROM calibration")
            self._db.commit()

    # ── Three-way confidence ───────────────────────────────────────────────────

    def is_looking_at_zone(self, zone: int, tolerance: int = 1) -> bool:
        """
        Returns True if gaze zone is within `tolerance` grid steps of target.
        Used by the triple-confidence check (pointer + gaze + voice).
        """
        if not self.state.active or self.state.confidence < 0.4:
            return False
        target_row, target_col = divmod(zone, 3)
        gaze_row, gaze_col = divmod(self.state.zone, 3)
        return (abs(gaze_row - target_row) <= tolerance and
                abs(gaze_col - target_col) <= tolerance)

    def get_status(self) -> dict:
        return {
            "active": self.state.active,
            "calibrated": self.state.calibrated,
            "gaze_x": self.state.gaze_x,
            "gaze_y": self.state.gaze_y,
            "zone": self.state.zone,
            "zone_name": self.state.zone_name,
            "confidence": round(self.state.confidence, 2),
        }

    # ── SQLite persistence ─────────────────────────────────────────────────────

    def _init_db(self):
        try:
            self._db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS calibration (
                    id INTEGER PRIMARY KEY,
                    matrix BLOB,
                    created_at TEXT
                )
            """)
            self._db.commit()
            self._load_calibration()
        except Exception as e:
            print(f"[GazeTracker] DB error: {e}")

    def _save_calibration(self):
        if self._calib_matrix is None or not self._db:
            return
        from datetime import datetime
        blob = self._calib_matrix.astype(np.float64).tobytes()
        self._db.execute("DELETE FROM calibration")
        self._db.execute(
            "INSERT INTO calibration VALUES (NULL, ?, ?)",
            (blob, datetime.now().isoformat()),
        )
        self._db.commit()

    def _load_calibration(self):
        if not self._db:
            return
        try:
            row = self._db.execute(
                "SELECT matrix FROM calibration ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row:
                self._calib_matrix = np.frombuffer(row[0], dtype=np.float64).reshape(2, 3).copy()
                self.state.calibrated = True
                print("[GazeTracker] Loaded calibration from DB")
        except Exception as e:
            print(f"[GazeTracker] Calibration load error: {e}")


gaze_tracker = GazeTracker()

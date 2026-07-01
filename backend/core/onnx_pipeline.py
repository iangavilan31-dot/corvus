"""
CORVUS ONNX Pipeline — GPU-accelerated inference via DirectML (AMD RX 6600).

Current models:
  yolov8n-pose.onnx  — 17-point COCO body pose (~7 MB VRAM)
                        Used for: posture monitoring (shoulder tilt, head tilt)

Extensibility:
  Any new subsystem adds a model by calling:
    onnx_pipeline.register('my_model', 'models/my_model.onnx', vram_mb=N)
  Then runs inference via:
    session = onnx_pipeline.session('my_model')

All sessions share the same DirectML execution provider managed by gpu_manager.
The pipeline falls back to CPU automatically if DirectML is unavailable.

COCO-17 keypoint indices (used throughout CORVUS):
  0  nose          5  left_shoulder   10  right_wrist
  1  left_eye      6  right_shoulder  11  left_hip
  2  right_eye     7  left_elbow      12  right_hip
  3  left_ear      8  right_elbow     13  left_knee
  4  right_ear     9  left_wrist      14  right_knee
                                      15  left_ankle
                                      16  right_ankle
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import numpy as np

from .gpu_manager import gpu_manager

# ── Model paths ────────────────────────────────────────────────────────────────
_MODELS_DIR  = Path(__file__).parent.parent / "models"
_POSE_MODEL  = _MODELS_DIR / "yolov8n-pose.onnx"

# ── COCO keypoint index constants ──────────────────────────────────────────────
KP_NOSE           = 0
KP_LEFT_EYE       = 1
KP_RIGHT_EYE      = 2
KP_LEFT_EAR       = 3
KP_RIGHT_EAR      = 4
KP_LEFT_SHOULDER  = 5
KP_RIGHT_SHOULDER = 6
KP_LEFT_ELBOW     = 7
KP_RIGHT_ELBOW    = 8
KP_LEFT_WRIST     = 9
KP_RIGHT_WRIST    = 10
KP_LEFT_HIP       = 11
KP_RIGHT_HIP      = 12

# YOLOv8-pose ONNX inference constants
_INPUT_SIZE   = 640   # model input size (square)
_CONF_DEFAULT = 0.40  # minimum person confidence


# ── Result type ────────────────────────────────────────────────────────────────

class PoseResult:
    """
    Decoded output from a single YOLOv8n-pose inference call.

    keypoints : np.ndarray  shape [17, 3]
                column 0 = x  (normalized 0-1, left→right)
                column 1 = y  (normalized 0-1, top→bottom)
                column 2 = visibility confidence (0-1)

    shoulder_angle : float  degrees of shoulder-line tilt from horizontal
    head_tilt      : float  degrees of ear-line tilt from horizontal
    score          : float  YOLOv8 detection confidence
    """

    __slots__ = ("keypoints", "score", "shoulder_angle", "head_tilt")

    def __init__(self, keypoints: np.ndarray, score: float) -> None:
        self.keypoints = keypoints
        self.score     = score

        ls = keypoints[KP_LEFT_SHOULDER]
        rs = keypoints[KP_RIGHT_SHOULDER]
        le = keypoints[KP_LEFT_EAR]
        re = keypoints[KP_RIGHT_EAR]

        # Shoulder tilt — low confidence → treat as level
        if ls[2] > 0.30 and rs[2] > 0.30:
            self.shoulder_angle = abs(math.degrees(
                math.atan2(rs[1] - ls[1], rs[0] - ls[0])
            ))
        else:
            self.shoulder_angle = 0.0

        # Head tilt from ear-line
        if le[2] > 0.30 and re[2] > 0.30:
            self.head_tilt = abs(math.degrees(
                math.atan2(re[1] - le[1], re[0] - le[0])
            ))
        else:
            self.head_tilt = 0.0


# ── Main pipeline class ────────────────────────────────────────────────────────

class ONNXPipeline:
    """
    Thin wrapper around gpu_manager that provides a typed API for each model.

    initialize() is called once at startup (from main.py lifespan).
    All run_*() methods are synchronous and must be called via asyncio.to_thread()
    so they don't block the event loop.
    """

    def __init__(self) -> None:
        self._pose_input_name: Optional[str] = None
        self._pose_ready = False

    # ── Startup ────────────────────────────────────────────────────────────────

    def initialize(self) -> None:
        """Register + warm-up all built-in models. Call once at startup."""
        gpu_manager.initialize()

        if _POSE_MODEL.exists():
            gpu_manager.register_model("yolov8n-pose", str(_POSE_MODEL), vram_mb=80)
            sess = gpu_manager.load_session("yolov8n-pose")
            if sess:
                self._pose_input_name = sess.get_inputs()[0].name
                self._pose_ready = True
                print(f"[CORVUS ONNX] Pose model ready  (input: '{self._pose_input_name}')")
        else:
            print(f"[CORVUS ONNX] Pose model not found at {_POSE_MODEL}")
            print( "              Run:  python scripts/setup_gpu.py  to download it")

    # ── Public API — extensibility hook ────────────────────────────────────────

    def register(self, name: str, model_path: str, vram_mb: int = 100) -> None:
        """
        Register an external ONNX model with the GPU budget.
        Called by future subsystems at import time, e.g.:
            onnx_pipeline.register('depth', 'models/depth_anything.onnx', vram_mb=300)
        """
        gpu_manager.register_model(name, model_path, vram_mb=vram_mb)

    def session(self, name: str):
        """Return a loaded InferenceSession for a registered model (loads on demand)."""
        return gpu_manager.load_session(name)

    @property
    def pose_available(self) -> bool:
        return self._pose_ready

    # ── Pose inference ─────────────────────────────────────────────────────────

    def run_pose(
        self,
        frame_bgr: np.ndarray,
        conf_thres: float = _CONF_DEFAULT,
    ) -> Optional[PoseResult]:
        """
        Run YOLOv8n-pose on a BGR frame.

        Returns the highest-confidence person's 17 keypoints, normalized to
        [0, 1] in original-frame coordinates. Returns None if no person found.

        Designed to be called via:
            result = await asyncio.to_thread(onnx_pipeline.run_pose, frame_bgr)
        """
        sess = gpu_manager.load_session("yolov8n-pose")
        if sess is None:
            return None

        try:
            h, w = frame_bgr.shape[:2]
            tensor, scale, (pad_w, pad_h) = _letterbox(frame_bgr, _INPUT_SIZE)

            input_name = self._pose_input_name or sess.get_inputs()[0].name
            raw = sess.run(None, {input_name: tensor})[0]   # [1, 56, 8400]

            return _decode_pose(raw, w, h, scale, pad_w, pad_h, conf_thres)

        except Exception as exc:
            print(f"[CORVUS ONNX] Pose inference error: {exc}")
            return None


# ── Pre/post-processing helpers ────────────────────────────────────────────────

def _letterbox(
    frame_bgr: np.ndarray,
    size: int,
) -> tuple[np.ndarray, float, tuple[int, int]]:
    """
    Resize frame to a square with letterbox padding (grey fill = 114).
    Returns (tensor [1,3,H,W] float32 [0,1], scale, (pad_w, pad_h)).
    """
    import cv2

    h, w  = frame_bgr.shape[:2]
    scale = min(size / h, size / w)
    nw    = int(round(w * scale))
    nh    = int(round(h * scale))

    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)

    pad_w = (size - nw) // 2
    pad_h = (size - nh) // 2

    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    canvas[pad_h : pad_h + nh, pad_w : pad_w + nw] = resized

    # BGR → RGB, HWC → CHW, [0,255] → [0,1], add batch dim
    rgb    = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    tensor = rgb.transpose(2, 0, 1)[np.newaxis]   # [1, 3, H, W]

    return tensor, scale, (pad_w, pad_h)


def _decode_pose(
    raw:       np.ndarray,
    orig_w:    int,
    orig_h:    int,
    scale:     float,
    pad_w:     int,
    pad_h:     int,
    conf_thres: float,
) -> Optional[PoseResult]:
    """
    Decode YOLOv8-pose output tensor [1, 56, 8400] into a PoseResult.

    Output layout per detection (column in the transposed array):
      [0:4]  cx, cy, w, h  in letterboxed-image pixels
      [4]    person confidence
      [5:]   17 keypoints × 3 (x_px, y_px, visibility)  = 51 values
    """
    pred   = raw[0].T          # [8400, 56]
    scores = pred[:, 4]

    best_idx = int(np.argmax(scores))
    if scores[best_idx] < conf_thres:
        return None

    kps = pred[best_idx, 5:].reshape(17, 3).copy()   # [17, 3]

    # Letterboxed pixels → normalized original-frame coords
    kps[:, 0] = np.clip((kps[:, 0] - pad_w) / scale / orig_w, 0.0, 1.0)
    kps[:, 1] = np.clip((kps[:, 1] - pad_h) / scale / orig_h, 0.0, 1.0)

    return PoseResult(keypoints=kps, score=float(scores[best_idx]))


# Singleton — import from here everywhere
onnx_pipeline = ONNXPipeline()

"""
CORVUS Vision — webcam capture + GPT-4o/LLaVA analysis + gesture detection.

Frame pipeline:
  1. Capture frame (OpenCV)
  2. Run MediaPipe gesture detection (every frame, CPU, free)
  3. Draw gesture overlay on frame
  4. Send annotated frame to frontend
  5. Every vision_interval seconds → send frame to AI for analysis

Analysis only fires on: timed interval, wake word, user message, manual scan.
Never runs continuously.
"""
import asyncio
import base64
import time
from datetime import datetime
from typing import Optional, Callable

import numpy as np

from .config import settings
from .brain import brain
from .gestures import gesture_engine
from .pointer import pointer


class VisionSystem:
    def __init__(self):
        self._cap = None
        self._running = False
        self._last_analysis_time = 0
        self._last_frame_bgr: Optional[np.ndarray] = None
        self._last_frame_b64: Optional[str] = None
        self._on_frame: Optional[Callable] = None
        self._on_analysis: Optional[Callable] = None
        self._on_gesture: Optional[Callable] = None
        self._on_landmarks: Optional[Callable] = None
        self._on_air_mouse: Optional[Callable] = None
        self._on_gaze: Optional[Callable] = None
        self._on_camera_status: Optional[Callable] = None
        self._camera_available = False
        self._gesture_available = False
        self._consecutive_failures = 0
        self._last_reconnect_attempt = 0.0
        self.hand_tracking_hud: bool = False  # off by default — enable with "show hands" or HANDS button
        self._screen_w: int = 1920
        self._screen_h: int = 1080
        # Cached latest gesture detection — used by one-shot "point at this"
        # voice queries. Single field, no lock; readers tolerate stale data.
        self.latest_gestures: list = []
        self.latest_gesture_ts: float = 0.0

    def set_callbacks(
        self,
        on_frame: Callable,
        on_analysis: Callable,
        on_gesture: Optional[Callable] = None,
        on_landmarks: Optional[Callable] = None,
    ):
        self._on_frame = on_frame
        self._on_analysis = on_analysis
        self._on_gesture = on_gesture
        self._on_landmarks = on_landmarks
        if on_gesture:
            gesture_engine.set_callback(on_gesture)

    def set_air_mouse_callback(self, fn: Callable):
        self._on_air_mouse = fn

    def set_gaze_callback(self, fn: Callable):
        self._on_gaze = fn

    def set_camera_status_callback(self, fn: Callable):
        self._on_camera_status = fn

    def set_screen_size(self, w: int, h: int):
        self._screen_w = w
        self._screen_h = h

    def _open_camera(self) -> bool:
        try:
            import cv2
            # Try the configured index first, then auto-detect 0–4
            candidates = list(dict.fromkeys([settings.camera_index] + list(range(5))))
            for idx in candidates:
                try:
                    cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                    if cap.isOpened():
                        ret, _ = cap.read()
                        if ret:
                            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                            cap.set(cv2.CAP_PROP_FPS, 30)
                            self._cap = cap
                            self._camera_available = True
                            print(f"[CORVUS Vision] Camera {idx} online")
                            try:
                                from .gaze_tracker import gaze_tracker
                                gaze_tracker.start()
                            except Exception as e:
                                print(f"[CORVUS Vision] Gaze tracker init skipped: {e}")
                            return True
                    cap.release()
                except Exception:
                    continue
        except Exception as e:
            print(f"[CORVUS Vision] Camera unavailable: {e}")
        return False

    def _capture_and_process(self) -> Optional[tuple[np.ndarray, str]]:
        """Capture frame, run gesture detection, return (bgr_frame, b64_jpeg)."""
        if not self._camera_available or self._cap is None:
            self._consecutive_failures += 1
            return None

        try:
            import cv2
            ret, frame_bgr = self._cap.read()
            if not ret or frame_bgr is None:
                self._consecutive_failures += 1
                return None
            self._consecutive_failures = 0

            # Mirror for natural interaction
            frame_bgr = cv2.flip(frame_bgr, 1)

            # Gesture detection — when hand tracking HUD is ON, run every 2nd
            # frame at 960x540 (responsive air-mouse / fine landmarks). When
            # OFF, run every 8th frame at 640x360 (background gesture watcher).
            self._gesture_frame_counter = getattr(self, '_gesture_frame_counter', 0) + 1
            if self.hand_tracking_hud:
                stride, gw, gh = 2, 960, 540
            else:
                stride, gw, gh = 8, 640, 360
            if self._gesture_frame_counter % stride == 0:
                small = cv2.resize(frame_bgr, (gw, gh), interpolation=cv2.INTER_LINEAR)
                gesture_results = gesture_engine.process_frame(small)
                # Cache for "open this" / pointing queries — only updated on the
                # frames where we actually ran detection so we know they're real.
                if gesture_results:
                    self.latest_gestures = gesture_results
                    self.latest_gesture_ts = time.time()
            else:
                gesture_results = getattr(self, '_last_gesture_results', [])
            self._last_gesture_results = gesture_results

            # Encode to JPEG at 960x540 — sharp enough for display, much less data
            display = cv2.resize(frame_bgr, (960, 540), interpolation=cv2.INTER_LINEAR)
            ok, jpeg_buf = cv2.imencode(
                '.jpg', display,
                [cv2.IMWRITE_JPEG_QUALITY, settings.frame_quality],
            )
            if not ok:
                return None
            b64 = base64.b64encode(jpeg_buf.tobytes()).decode("ascii")

            return frame_bgr, b64, gesture_results

        except Exception as e:
            print(f"[CORVUS Vision] Frame error: {e}")
            return None

    def _build_annotations(self, gesture_results) -> list[dict]:
        """Annotations for the frontend canvas — gesture labels suppressed
        (HandTrackingOverlay handles the skeleton + flash badge via hand_landmarks WS)."""
        return []

    async def run(self):
        """Main vision loop."""
        self._running = True
        loop = asyncio.get_event_loop()
        if not settings.camera_enabled:
            # The spatial UI (browser MediaPipe) owns the webcam — the
            # backend must NOT grab it or getUserMedia fails "Device in use".
            print("[CORVUS Vision] Camera left for the browser "
                  "(set CAMERA_ENABLED=true for backend vision)")
            self._camera_available = False
            return
        # Open camera in executor — cv2.VideoCapture(CAP_DSHOW) blocks event loop
        await loop.run_in_executor(None, self._open_camera)
        # Don't fire AI analysis immediately — let the system settle first
        self._last_analysis_time = time.time()
        print("[CORVUS Vision] Vision system online")

        while self._running:
            try:
                result = await loop.run_in_executor(None, self._capture_and_process)

                # Reconnect if camera lost (10 consecutive failures or never available)
                if not result and (self._consecutive_failures >= 10 or not self._camera_available):
                    now_t = time.time()
                    if now_t - self._last_reconnect_attempt >= 5.0:
                        self._last_reconnect_attempt = now_t
                        if self._cap:
                            try:
                                self._cap.release()
                            except Exception:
                                pass
                            self._cap = None
                        self._camera_available = False
                        self._consecutive_failures = 0
                        print("[CORVUS Vision] Camera lost — attempting reconnect...")
                        if self._on_camera_status:
                            asyncio.create_task(self._on_camera_status(False))
                        opened = await loop.run_in_executor(None, self._open_camera)
                        if opened:
                            print("[CORVUS Vision] Camera reconnected")
                            if self._on_camera_status:
                                asyncio.create_task(self._on_camera_status(True))
                        else:
                            await asyncio.sleep(1.0)
                            continue

                if result:
                    frame_bgr, b64, gesture_results = result
                    self._last_frame_bgr = frame_bgr
                    self._last_frame_b64 = b64

                    annotations = self._build_annotations(gesture_results)

                    if self._on_frame:
                        await self._on_frame(b64, annotations)

                    # Update pointer with finger position
                    finger_tip = gesture_engine.get_index_finger_tip(gesture_results)
                    is_pointing = any(g.gesture == "point" for g in gesture_results)
                    if finger_tip:
                        pointer.update_finger_position(finger_tip[0], finger_tip[1], is_pointing)
                    else:
                        pointer.update_finger_position(0, 0, False)

                    # Build hands payload (used by both HUD and air mouse)
                    hands_payload = []
                    for gr in gesture_results:
                        hands_payload.append({
                            "gesture": gr.gesture,
                            "confidence": round(gr.confidence, 2),
                            "hand": gr.hand,
                            "landmarks": [[round(x, 4), round(y, 4), round(z, 4)] for x, y, z in gr.landmarks],
                        })

                    # Air mouse — process every frame (runs in thread pool, fast)
                    try:
                        from .air_mouse import air_mouse
                        if air_mouse.state.enabled:
                            am_state = await loop.run_in_executor(
                                None, air_mouse.process_frame, hands_payload
                            )
                            if self._on_air_mouse and am_state:
                                asyncio.create_task(self._on_air_mouse(am_state))
                    except Exception:
                        pass

                    # Gaze tracker — every 6th frame (offset from gesture's every-3rd)
                    try:
                        from .gaze_tracker import gaze_tracker
                        if gaze_tracker.state.active and self._gesture_frame_counter % 6 == 0:
                            await loop.run_in_executor(
                                None, gaze_tracker.process_frame,
                                frame_bgr, self._screen_w, self._screen_h,
                            )
                            if self._on_gaze:
                                asyncio.create_task(self._on_gaze(gaze_tracker.state))
                    except Exception:
                        pass

                    # Emit landmark data for HUD renderer
                    if self._on_landmarks and self.hand_tracking_hud:
                        asyncio.create_task(self._on_landmarks(hands_payload))

                    # Handle gesture actions — fire-and-forget so frame pipeline never stalls
                    for gr in gesture_results:
                        asyncio.create_task(gesture_engine.trigger_if_stable(gr.gesture))

                # Timed analysis
                now = time.time()
                interval = settings.vision_interval
                if interval > 0 and now - self._last_analysis_time >= interval:
                    self._last_analysis_time = now
                    if self._last_frame_b64:
                        asyncio.create_task(self._run_analysis(self._last_frame_b64))

                # FPS governed by performance mode
                try:
                    from .performance_governor import perf_governor
                    _fps = perf_governor.vision_fps_cap
                except Exception:
                    _fps = 7.0
                await asyncio.sleep(1.0 / _fps)

            except Exception as e:
                print(f"[CORVUS Vision] Loop error: {e}")
                await asyncio.sleep(1.0)

    async def _run_analysis(self, frame_b64: str):
        print("[CORVUS Vision] Running AI analysis...")
        analysis = await brain.analyze_vision(frame_b64)
        if self._on_analysis:
            await self._on_analysis(analysis)

    async def analyze_now(self) -> Optional[dict]:
        """Force immediate analysis on current frame."""
        if self._last_frame_b64:
            return await brain.analyze_vision(self._last_frame_b64)
        return None

    def get_current_frame(self) -> Optional[str]:
        return self._last_frame_b64

    def stop(self):
        self._running = False
        if self._cap:
            try:
                self._cap.release()
            except Exception:
                pass
        print("[CORVUS Vision] Vision system offline")


vision = VisionSystem()

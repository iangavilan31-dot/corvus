"""
CORVUS Air Mouse — Spatial hand-to-cursor control engine.

Maps normalized MediaPipe landmark coords → screen cursor actions.
Runs inside the vision frame loop, zero network, zero cloud.

Gesture → Action map:
  point (index up)       → cursor move
  pinch (index+thumb)    → click / drag
  peace (index+middle)   → scroll mode
  swipe left/right       → panel switch
  open_palm              → wake HUD
  fist                   → sleep HUD

Safety gates:
  - confidence threshold (0.75 min for clicks)
  - dwell time for clicks (200ms)
  - EMA smoothing on cursor position (α=0.25)
  - velocity cap to ignore shaky/noisy data
  - explicit cancel gesture / voice command

Multi-monitor:
  - Enumerates monitors via ctypes (no deps)
  - Calibration maps hand corners → monitor corners
  - Profile saved to SQLite
"""

import math
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import threading

# ── Constants ─────────────────────────────────────────────────────────────────

SMOOTHING_ALPHA   = 0.40   # EMA weight for new position (lower = smoother)
CLICK_DWELL_MS    = 160    # ms pinch must be held before click registers
DRAG_THRESHOLD_PX = 18     # pixels moved while pinched before drag mode
PINCH_DIST        = 0.055  # normalized distance for pinch detection
SCROLL_DIST       = 0.045  # normalized two-finger gap for scroll trigger
CONFIDENCE_MIN    = 0.72   # min gesture confidence for click actions
VELOCITY_CAP      = 0.35   # normalized units/frame, above = noise
DEAD_ZONE         = 0.015  # normalized, ignore tiny jitter

DB_PATH = Path.home() / "Documents" / "CORVUS" / "air_mouse.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


# ── Monitor detection (ctypes, no pip deps) ───────────────────────────────────

@dataclass
class Monitor:
    index: int
    left: int
    top: int
    width: int
    height: int
    is_primary: bool = False

    @property
    def right(self): return self.left + self.width
    @property
    def bottom(self): return self.top + self.height
    @property
    def center(self): return (self.left + self.width // 2, self.top + self.height // 2)


def get_monitors() -> list[Monitor]:
    """Enumerate monitors using ctypes on Windows. Falls back to single monitor."""
    try:
        import ctypes
        from ctypes import wintypes

        monitors = []
        idx = [0]

        def callback(hmonitor, hdc, lprect, lparam):
            mi = ctypes.create_string_buffer(40)
            ctypes.cast(mi, ctypes.POINTER(ctypes.c_uint32))[0] = 40  # cbSize
            ctypes.windll.user32.GetMonitorInfoW(hmonitor, mi)
            left   = ctypes.cast(mi, ctypes.POINTER(ctypes.c_int32))[1]
            top    = ctypes.cast(mi, ctypes.POINTER(ctypes.c_int32))[2]
            right  = ctypes.cast(mi, ctypes.POINTER(ctypes.c_int32))[3]
            bottom = ctypes.cast(mi, ctypes.POINTER(ctypes.c_int32))[4]
            flags  = ctypes.cast(mi, ctypes.POINTER(ctypes.c_uint32))[9]
            monitors.append(Monitor(
                index=idx[0],
                left=left, top=top,
                width=right - left, height=bottom - top,
                is_primary=bool(flags & 1),
            ))
            idx[0] += 1
            return 1

        MONITORENUMPROC = ctypes.WINFUNCTYPE(
            ctypes.c_bool,
            ctypes.c_ulong, ctypes.c_ulong,
            ctypes.POINTER(wintypes.RECT), ctypes.c_double,
        )
        ctypes.windll.user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0)
        return monitors or [Monitor(0, 0, 0, 1920, 1080, True)]
    except Exception:
        try:
            import ctypes
            w = ctypes.windll.user32.GetSystemMetrics(0)
            h = ctypes.windll.user32.GetSystemMetrics(1)
            return [Monitor(0, 0, 0, w, h, True)]
        except Exception:
            return [Monitor(0, 0, 0, 1920, 1080, True)]


def move_cursor(x: int, y: int):
    """Move the OS cursor. Uses win32 SetCursorPos for speed."""
    try:
        import ctypes
        ctypes.windll.user32.SetCursorPos(int(x), int(y))
    except Exception:
        try:
            import pyautogui
            pyautogui.moveTo(x, y, _pause=False)
        except Exception:
            pass


def click_mouse(button: str = "left", double: bool = False):
    try:
        import ctypes
        MOUSEEVENTF_LEFTDOWN  = 0x0002
        MOUSEEVENTF_LEFTUP    = 0x0004
        MOUSEEVENTF_RIGHTDOWN = 0x0008
        MOUSEEVENTF_RIGHTUP   = 0x0010
        mi = ctypes.c_ulong

        if button == "right":
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTUP,   0, 0, 0, 0)
        else:
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP,   0, 0, 0, 0)
            if double:
                time.sleep(0.05)
                ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP,   0, 0, 0, 0)
    except Exception:
        try:
            import pyautogui
            if button == "right":
                pyautogui.rightClick(_pause=False)
            elif double:
                pyautogui.doubleClick(_pause=False)
            else:
                pyautogui.click(_pause=False)
        except Exception:
            pass


def mouse_down(button: str = "left"):
    try:
        import ctypes
        flag = 0x0002 if button == "left" else 0x0008
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
    except Exception:
        try:
            import pyautogui
            pyautogui.mouseDown(button=button, _pause=False)
        except Exception:
            pass


def mouse_up(button: str = "left"):
    try:
        import ctypes
        flag = 0x0004 if button == "left" else 0x0010
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
    except Exception:
        try:
            import pyautogui
            pyautogui.mouseUp(button=button, _pause=False)
        except Exception:
            pass


def scroll_mouse(dy: int):
    try:
        import ctypes
        MOUSEEVENTF_WHEEL = 0x0800
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, dy * 120, 0)
    except Exception:
        try:
            import pyautogui
            pyautogui.scroll(dy, _pause=False)
        except Exception:
            pass


# ── Calibration ───────────────────────────────────────────────────────────────

@dataclass
class CalibrationPoint:
    hand_x: float   # normalized [0,1]
    hand_y: float
    screen_x: int
    screen_y: int


class MonitorCalibration:
    """
    Maps normalized hand position → absolute screen coordinates.
    Uses a 4-corner bilinear interpolation per monitor.
    Saved to SQLite.
    """

    def __init__(self, monitor: Monitor):
        self.monitor = monitor
        self.corners: list[CalibrationPoint] = []  # TL, TR, BR, BL
        self._calibrated = False
        # Default: assume hand fills [0.1, 0.9] of frame width and [0.1, 0.7] of height
        self._hand_x_min = 0.08
        self._hand_x_max = 0.92
        self._hand_y_min = 0.08
        self._hand_y_max = 0.72

    def hand_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        """Map normalized hand coords to absolute screen coords."""
        # Mirror x (camera feeds are usually mirrored)
        nx = 1.0 - nx

        if self._calibrated and len(self.corners) >= 4:
            return self._bilinear(nx, ny)

        # Default linear mapping
        sx = self.monitor.left + int(
            (nx - self._hand_x_min) / (self._hand_x_max - self._hand_x_min)
            * self.monitor.width
        )
        sy = self.monitor.top + int(
            (ny - self._hand_y_min) / (self._hand_y_max - self._hand_y_min)
            * self.monitor.height
        )
        sx = max(self.monitor.left, min(self.monitor.right  - 1, sx))
        sy = max(self.monitor.top,  min(self.monitor.bottom - 1, sy))
        return sx, sy

    def _bilinear(self, nx: float, ny: float) -> tuple[int, int]:
        """Bilinear interpolation from 4 calibration corners."""
        tl, tr, br, bl = self.corners[:4]
        # Normalize to [0,1] within calibration bounds
        hx_range = max(tr.hand_x, br.hand_x) - min(tl.hand_x, bl.hand_x)
        hy_range = max(bl.hand_y, br.hand_y) - min(tl.hand_y, tr.hand_y)
        if hx_range < 0.01 or hy_range < 0.01:
            return self.monitor.left + self.monitor.width // 2, self.monitor.top + self.monitor.height // 2
        t = (nx - tl.hand_x) / hx_range
        u = (ny - tl.hand_y) / hy_range
        t = max(0.0, min(1.0, t))
        u = max(0.0, min(1.0, u))
        sx = int((1-t)*(1-u)*tl.screen_x + t*(1-u)*tr.screen_x + t*u*br.screen_x + (1-t)*u*bl.screen_x)
        sy = int((1-t)*(1-u)*tl.screen_y + t*(1-u)*tr.screen_y + t*u*br.screen_y + (1-t)*u*bl.screen_y)
        return sx, sy

    def add_corner(self, hand_x: float, hand_y: float, screen_x: int, screen_y: int):
        self.corners.append(CalibrationPoint(hand_x, hand_y, screen_x, screen_y))
        if len(self.corners) >= 4:
            self._calibrated = True


# ── Air mouse state ────────────────────────────────────────────────────────────

@dataclass
class AirMouseState:
    enabled: bool = False
    active_monitor_idx: int = 0
    mode: str = "cursor"          # cursor | scroll | panel_drag
    cursor_x: float = 0.0        # smoothed screen x
    cursor_y: float = 0.0        # smoothed screen y
    is_pinching: bool = False
    pinch_start_time: float = 0.0
    pinch_start_x: float = 0.0
    pinch_start_y: float = 0.0
    is_dragging: bool = False
    drag_target: Optional[str] = None
    is_scrolling: bool = False
    scroll_ref_y: float = 0.0
    gesture: str = ""
    confidence: float = 0.0
    fingertip_x: float = 0.0     # normalized, for UI display
    fingertip_y: float = 0.0
    click_progress: float = 0.0  # 0–1 fill for click ring
    calibrating: bool = False
    calib_step: int = 0          # which corner we're waiting for
    last_action: str = ""
    cancelled: bool = False


# ── Main engine ───────────────────────────────────────────────────────────────

class AirMouseEngine:
    """
    Processes per-frame hand landmark data and drives OS cursor/click actions.
    Call process_frame() from the vision loop.
    """

    CALIB_CORNERS = [
        "top-left", "top-right", "bottom-right", "bottom-left"
    ]

    def __init__(self):
        self.state = AirMouseState()
        self.monitors: list[Monitor] = []
        self.calibrations: list[MonitorCalibration] = []
        self._prev_tip_x: float = 0.5
        self._prev_tip_y: float = 0.5
        self._prev_dist: float = 0.0
        self._lock = threading.Lock()
        self._on_action = None   # callback(action_type, data)
        self._db: Optional[sqlite3.Connection] = None
        # Instance-level sensitivity (overridden by set_sensitivity)
        self._smoothing  = SMOOTHING_ALPHA
        self._dwell_ms   = float(CLICK_DWELL_MS)
        self._dead_zone  = DEAD_ZONE
        self._vel_cap    = VELOCITY_CAP
        self._init_db()
        self._refresh_monitors()

    def _init_db(self):
        try:
            self._db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS calibrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    monitor_idx INTEGER, corner_idx INTEGER,
                    hand_x REAL, hand_y REAL,
                    screen_x INTEGER, screen_y INTEGER
                )
            """)
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY, value TEXT
                )
            """)
            self._db.commit()
            self._load_calibrations()
        except Exception as e:
            print(f"[AirMouse] DB init error: {e}")

    def _refresh_monitors(self):
        self.monitors = get_monitors()
        self.calibrations = [MonitorCalibration(m) for m in self.monitors]
        print(f"[AirMouse] {len(self.monitors)} monitor(s) detected")
        for m in self.monitors:
            print(f"  [{m.index}] {m.width}×{m.height} at ({m.left},{m.top}){' PRIMARY' if m.is_primary else ''}")

    def _load_calibrations(self):
        try:
            if not self._db:
                return
            rows = self._db.execute(
                "SELECT monitor_idx, corner_idx, hand_x, hand_y, screen_x, screen_y "
                "FROM calibrations ORDER BY monitor_idx, corner_idx"
            ).fetchall()
            # Group by monitor
            by_monitor: dict[int, list] = {}
            for r in rows:
                by_monitor.setdefault(r[0], []).append(r)
            for midx, corners in by_monitor.items():
                if midx < len(self.calibrations):
                    for c in sorted(corners, key=lambda x: x[1]):
                        self.calibrations[midx].add_corner(c[2], c[3], c[4], c[5])
            print(f"[AirMouse] Loaded calibration data for {len(by_monitor)} monitor(s)")
        except Exception as e:
            print(f"[AirMouse] Calibration load error: {e}")

    def _save_calibration(self, monitor_idx: int):
        try:
            if not self._db:
                return
            calib = self.calibrations[monitor_idx]
            self._db.execute("DELETE FROM calibrations WHERE monitor_idx=?", (monitor_idx,))
            for i, c in enumerate(calib.corners[:4]):
                self._db.execute(
                    "INSERT INTO calibrations VALUES (NULL,?,?,?,?,?,?)",
                    (monitor_idx, i, c.hand_x, c.hand_y, c.screen_x, c.screen_y),
                )
            self._db.commit()
        except Exception as e:
            print(f"[AirMouse] Calibration save error: {e}")

    def set_action_callback(self, fn):
        self._on_action = fn

    def set_sensitivity(self, smoothing: float = None, dwell_ms: float = None,
                        dead_zone: float = None, velocity_cap: float = None):
        """Runtime sensitivity override — values persist for session."""
        if smoothing is not None:
            self._smoothing = max(0.05, min(0.95, smoothing))
        if dwell_ms is not None:
            self._dwell_ms = max(50.0, min(800.0, dwell_ms))
        if dead_zone is not None:
            self._dead_zone = max(0.002, min(0.1, dead_zone))
        if velocity_cap is not None:
            self._vel_cap = max(0.1, min(1.0, velocity_cap))

    def enable(self, enabled: bool = True):
        with self._lock:
            self.state.enabled = enabled
            if not enabled:
                self._release_if_dragging()
            print(f"[AirMouse] {'Enabled' if enabled else 'Disabled'}")

    def cancel(self):
        """Instant cancel — stop any in-progress drag/click."""
        with self._lock:
            self._release_if_dragging()
            self.state.is_pinching = False
            self.state.click_progress = 0.0
            self.state.cancelled = True
            self.state.last_action = "cancelled"
            print("[AirMouse] Action cancelled")

    def set_active_monitor(self, idx: int):
        if 0 <= idx < len(self.monitors):
            self.state.active_monitor_idx = idx

    def start_calibration(self, monitor_idx: int = 0):
        """Begin 4-corner calibration for a monitor."""
        with self._lock:
            self.state.calibrating = True
            self.state.calib_step = 0
            self.state.active_monitor_idx = monitor_idx
            # Clear existing calibration
            if monitor_idx < len(self.calibrations):
                self.calibrations[monitor_idx].corners.clear()
                self.calibrations[monitor_idx]._calibrated = False
            self.state.last_action = f"calibrate_{self.CALIB_CORNERS[0]}"
            print(f"[AirMouse] Calibration started for monitor {monitor_idx}")
            print(f"  Point at {self.CALIB_CORNERS[0]} corner and hold pinch")

    def register_calibration_point(self, hand_x: float, hand_y: float):
        """Called when user pinches at a calibration corner."""
        with self._lock:
            if not self.state.calibrating:
                return
            step = self.state.calib_step
            midx = self.state.active_monitor_idx
            mon = self.monitors[midx]

            # Which screen corner?
            corners_screen = [
                (mon.left,           mon.top),            # TL
                (mon.left + mon.width - 1, mon.top),      # TR
                (mon.left + mon.width - 1, mon.top + mon.height - 1),  # BR
                (mon.left,           mon.top + mon.height - 1),         # BL
            ]
            sx, sy = corners_screen[step]
            self.calibrations[midx].add_corner(hand_x, hand_y, sx, sy)
            print(f"[AirMouse] Calibration corner {step}: hand({hand_x:.3f},{hand_y:.3f}) → screen({sx},{sy})")

            self.state.calib_step += 1
            if self.state.calib_step >= 4:
                self.state.calibrating = False
                self._save_calibration(midx)
                self.state.last_action = "calibration_complete"
                print(f"[AirMouse] Calibration complete for monitor {midx}")
                if self._on_action:
                    self._on_action("calibration_complete", {"monitor": midx})
            else:
                next_corner = self.CALIB_CORNERS[self.state.calib_step]
                self.state.last_action = f"calibrate_{next_corner}"
                print(f"  Point at {next_corner} corner and pinch")

    def process_frame(self, hands: list[dict]) -> dict:
        """
        Main entry point called every vision frame.
        hands: list of {gesture, confidence, hand, landmarks}
        Returns state dict for WS broadcast.
        """
        with self._lock:
            self.state.cancelled = False

            if not self.state.enabled or not hands:
                if self.state.is_dragging:
                    self._release_if_dragging()
                if self.state.is_scrolling:
                    self.state.is_scrolling = False
                self.state.gesture = ""
                self.state.click_progress = 0.0
                return self._state_dict()

            # Use dominant hand (prefer right, else first)
            hand = next((h for h in hands if h.get("hand") == "right"), hands[0])
            lm = hand.get("landmarks", [])
            if len(lm) < 21:
                return self._state_dict()

            gesture    = hand.get("gesture", "")
            confidence = hand.get("confidence", 0.0)

            self.state.gesture    = gesture
            self.state.confidence = confidence

            # Calibration mode — wait for pinch at corner
            if self.state.calibrating:
                pinch = self._calc_pinch_dist(lm)
                if pinch < PINCH_DIST and confidence >= CONFIDENCE_MIN:
                    tip_x, tip_y = lm[8][0], lm[8][1]
                    self.register_calibration_point(tip_x, tip_y)
                return self._state_dict()

            # Route by gesture
            if gesture in ("point", "pinch"):
                self._handle_cursor(lm, gesture, confidence)
            elif gesture == "peace":
                self._handle_scroll(lm, confidence)
            elif gesture in ("open_palm", "fist"):
                # These are handled by the existing gesture system (wake/sleep)
                # Just release any ongoing action
                self._release_if_dragging()
                self.state.is_scrolling = False
                self.state.is_pinching = False
                self.state.click_progress = 0.0
            else:
                # Unknown gesture — release
                self._release_if_dragging()
                self.state.is_scrolling = False
                self.state.click_progress = 0.0

            return self._state_dict()

    # ── Cursor / click / drag ─────────────────────────────────────────────────

    def _handle_cursor(self, lm: list, gesture: str, confidence: float):
        """Process cursor movement and click/drag from index fingertip."""
        tip_x, tip_y = lm[8][0], lm[8][1]

        # Velocity cap — ignore teleport / noise
        vel = math.hypot(tip_x - self._prev_tip_x, tip_y - self._prev_tip_y)
        if vel > self._vel_cap:
            self._prev_tip_x = tip_x
            self._prev_tip_y = tip_y
            return

        # EMA smoothing
        sx = self._smoothing * tip_x + (1 - self._smoothing) * self._prev_tip_x
        sy = self._smoothing * tip_y + (1 - self._smoothing) * self._prev_tip_y

        # Dead zone — ignore sub-pixel jitter
        if math.hypot(sx - self._prev_tip_x, sy - self._prev_tip_y) > self._dead_zone:
            self._prev_tip_x = sx
            self._prev_tip_y = sy

        self.state.fingertip_x = self._prev_tip_x
        self.state.fingertip_y = self._prev_tip_y

        # Map to screen
        midx = self.state.active_monitor_idx
        if midx < len(self.calibrations):
            screen_x, screen_y = self.calibrations[midx].hand_to_screen(
                self._prev_tip_x, self._prev_tip_y
            )
        else:
            screen_x, screen_y = 960, 540

        self.state.cursor_x = float(screen_x)
        self.state.cursor_y = float(screen_y)
        move_cursor(screen_x, screen_y)

        # Pinch detection
        pinch = self._calc_pinch_dist(lm)
        is_pinching_now = pinch < PINCH_DIST and confidence >= CONFIDENCE_MIN

        if is_pinching_now and not self.state.is_pinching:
            # Pinch start
            self.state.is_pinching = True
            self.state.pinch_start_time = time.time()
            self.state.pinch_start_x = screen_x
            self.state.pinch_start_y = screen_y
            self.state.click_progress = 0.0

        elif is_pinching_now and self.state.is_pinching:
            # Pinch hold
            held_ms = (time.time() - self.state.pinch_start_time) * 1000
            self.state.click_progress = min(1.0, held_ms / self._dwell_ms)

            moved = math.hypot(
                screen_x - self.state.pinch_start_x,
                screen_y - self.state.pinch_start_y,
            )
            if moved > DRAG_THRESHOLD_PX and not self.state.is_dragging:
                # Transition to drag
                self.state.is_dragging = True
                mouse_down("left")
                self.state.last_action = "drag_start"
                if self._on_action:
                    self._on_action("drag_start", {"x": screen_x, "y": screen_y})

        elif not is_pinching_now and self.state.is_pinching:
            # Pinch release
            held_ms = (time.time() - self.state.pinch_start_time) * 1000
            self.state.is_pinching = False
            self.state.click_progress = 0.0

            if self.state.is_dragging:
                # Drop
                mouse_up("left")
                self.state.is_dragging = False
                self.state.last_action = "drop"
                if self._on_action:
                    self._on_action("drop", {"x": screen_x, "y": screen_y})
            elif held_ms >= CLICK_DWELL_MS:
                # Click
                click_mouse("left")
                self.state.last_action = "click"
                if self._on_action:
                    self._on_action("click", {"x": screen_x, "y": screen_y})

    def _handle_scroll(self, lm: list, confidence: float):
        """Two-finger-up (peace) → scroll. Vertical movement = scroll amount."""
        if confidence < CONFIDENCE_MIN:
            self.state.is_scrolling = False
            return

        # Use middle finger tip y as scroll reference
        mid_y = lm[12][1]

        if not self.state.is_scrolling:
            self.state.is_scrolling = True
            self.state.scroll_ref_y = mid_y
            return

        dy = self.state.scroll_ref_y - mid_y  # positive = scroll up
        self.state.scroll_ref_y = mid_y * 0.2 + self.state.scroll_ref_y * 0.8  # lag

        if abs(dy) > 0.008:
            ticks = int(dy * 40)
            if ticks != 0:
                scroll_mouse(ticks)
                self.state.last_action = f"scroll_{ticks:+}"

    def _release_if_dragging(self):
        if self.state.is_dragging:
            mouse_up("left")
            self.state.is_dragging = False
            self.state.last_action = "drag_cancelled"

    @staticmethod
    def _calc_pinch_dist(lm: list) -> float:
        """Normalized distance between index tip (8) and thumb tip (4)."""
        ix, iy = lm[8][0], lm[8][1]
        tx, ty = lm[4][0], lm[4][1]
        return math.hypot(ix - tx, iy - ty)

    def _state_dict(self) -> dict:
        s = self.state
        return {
            "enabled": s.enabled,
            "active_monitor": s.active_monitor_idx,
            "mode": s.mode,
            "cursor_x": round(s.cursor_x),
            "cursor_y": round(s.cursor_y),
            "fingertip_x": round(s.fingertip_x, 3),
            "fingertip_y": round(s.fingertip_y, 3),
            "gesture": s.gesture,
            "confidence": round(s.confidence, 2),
            "is_pinching": s.is_pinching,
            "is_dragging": s.is_dragging,
            "is_scrolling": s.is_scrolling,
            "click_progress": round(s.click_progress, 2),
            "calibrating": s.calibrating,
            "calib_step": s.calib_step,
            "calib_corner": self.CALIB_CORNERS[s.calib_step] if s.calibrating else "",
            "last_action": s.last_action,
            "monitors": [
                {"index": m.index, "width": m.width, "height": m.height,
                 "left": m.left, "top": m.top, "primary": m.is_primary}
                for m in self.monitors
            ],
        }

    def get_monitor_info(self) -> list[dict]:
        return [
            {"index": m.index, "width": m.width, "height": m.height,
             "left": m.left, "top": m.top, "primary": m.is_primary,
             "calibrated": self.calibrations[i]._calibrated if i < len(self.calibrations) else False}
            for i, m in enumerate(self.monitors)
        ]


air_mouse = AirMouseEngine()

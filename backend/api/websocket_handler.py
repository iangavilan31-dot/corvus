"""
CORVUS WebSocket hub — bridges all subsystems to the browser UI.
Handles: vision frames, AI analysis, voice, gestures, screen reading,
         proactive alerts, and vector memory search.
"""
import asyncio
import json
import re
import time
import uuid
from datetime import datetime
from typing import Set, Optional

from fastapi import WebSocket, WebSocketDisconnect

from core.brain import brain, detect_intent
from core.router import router
from core.vision import vision
from core.voice_in import voice_in
from core.voice_out import speak, audio_to_base64
from core.obsidian import vault
from core.memory import memory
from core.screen import screen
from core.alerts import alerts
from core.gestures import GestureResult
from core.pointer import pointer
from core.claude_coder import coder
from core.file_ops import file_ops
from core.cloud_boost import boost
from core.design_memory import design_memory
from core.intent_engine import intent_engine, CognitiveState
from core.temporal_memory import temporal_memory
from core.friction import friction
from core.system_monitor import system_monitor
from core.config import settings
from core.background_agents import bg_agents
from core.performance_governor import perf_governor
from core.posture import PostureMonitor
from core.terminal import VoiceTerminal
from core.browser_pilot import BrowserPilot
from core.scanner import DocumentScanner
from core.meeting import MeetingAssistant
from core.writing_style import style_engine
from core.authority import authority, ActionRequest, ActionResult
from core.action_executor import classify_action, route_action
from core.email_handler import email_handler
from core.web_reader import web_reader
from core.gesture_learner import gesture_learner
from core.study_mode import physical_study
from core.music_theory import music_theory
from core.design_intelligence import design_intelligence
from core.clipboard_monitor import clipboard_monitor
from core.video_intel import video_intel
from core.productivity_analytics import productivity
from core.workflow_recorder import workflow_recorder
from core.second_brain import second_brain
from core.neural_cortex import cortex as neural_cortex
from core.spiking_net import net as spiking_net

posture_monitor = PostureMonitor()
terminal = VoiceTerminal()
browser_pilot = BrowserPilot()
scanner = DocumentScanner(vault_dir=None)  # vault_dir set after vault init
meeting = MeetingAssistant(vault_dir=None)


class ConnectionManager:
    def __init__(self):
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)
        print(f"[CORVUS WS] Client connected ({len(self.active)} total)")

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)

    async def broadcast(self, message: dict):
        if not self.active:
            return
        data = json.dumps(message)
        dead = set()
        for ws in self.active.copy():
            try:
                await ws.send_text(data)
            except Exception:
                dead.add(ws)
        self.active -= dead

    async def send_status(self, state: str, message: str = ""):
        await self.broadcast({"type": "status", "data": {"state": state, "message": message}})


manager = ConnectionManager()
_posture_frame_counter = [0]   # face-mesh cycle  (every 90 frames  ≈ 6 s at 15 fps)
_pose_frame_counter    = [0]   # ONNX pose cycle  (every 30 frames  ≈ 2 s at 15 fps)


_tts_silence_token: int = 0


async def _tts(text: str) -> Optional[bytes]:
    """Speak only when at least one browser tab is connected.

    Silences the mic for the estimated playback duration so the TTS audio
    doesn't feed back through Whisper and re-trigger the just-completed
    action. A monotonic token guards against overlapping calls — only the
    *latest* TTS controls the unsilence timing.
    """
    if not manager.active:
        return None
    audio = await speak(text)
    if audio:
        try:
            from core.voice_in import voice_in
            global _tts_silence_token
            _tts_silence_token += 1
            my_token = _tts_silence_token
            est_sec = max(1.2, min(8.0, len(text) / 13.0 + 0.7))
            voice_in.silence()

            async def _release_after():
                try:
                    await asyncio.sleep(est_sec)
                    # Only release if no newer TTS has come in
                    if my_token == _tts_silence_token:
                        voice_in.unsilence()
                except Exception:
                    voice_in.unsilence()

            asyncio.create_task(_release_after())
        except Exception:
            try:
                from core.voice_in import voice_in
                voice_in.unsilence()
            except Exception:
                pass
    return audio


# ── Vision callbacks ──────────────────────────────────────────────────────────

async def _run_onnx_pose(frame_b64: str):
    """
    GPU path — runs YOLOv8n-pose via DirectML every ~2 s.
    Updates posture_monitor with shoulder / head angles; fast enough to run
    3× more often than the full face-mesh path.
    """
    try:
        from core.onnx_pipeline import onnx_pipeline
        if not onnx_pipeline.pose_available:
            return
        import base64, numpy as np, cv2
        raw   = base64.b64decode(frame_b64)
        nparr = np.frombuffer(raw, np.uint8)
        bgr   = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if bgr is None:
            return
        pose = await asyncio.to_thread(onnx_pipeline.run_pose, bgr)
        if pose:
            posture_monitor.update_from_pose(pose.shoulder_angle, pose.head_tilt)
    except Exception:
        pass


async def _run_posture_analysis(frame_b64: str):
    """
    CPU path — runs MediaPipe FaceMesh every ~6 s for blink / EAR detection.
    Combines face data with the latest ONNX pose angles already stored in
    posture_monitor, then broadcasts the full PostureState.
    """
    try:
        import base64, numpy as np, cv2
        raw   = base64.b64decode(frame_b64)
        nparr = np.frombuffer(raw, np.uint8)
        bgr   = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if bgr is None:
            return
        state = await asyncio.to_thread(posture_monitor.process_frame, bgr)
        await manager.broadcast({
            "type": "posture_update",
            "data": {
                "score":          state.score,
                "posture_label":  state.posture_label,
                "fatigue_label":  state.fatigue_label,
                "shoulder_angle": state.shoulder_angle,
                "head_tilt":      state.head_tilt,
                "blink_rate":     state.blink_rate,
                "eye_strain_risk": state.eye_strain_risk,
            },
        })
        intent_engine.observe_posture(state.score, state.blink_rate, state.fatigue_label)
        friction.record_posture(state.score, state.blink_rate)
        intent_engine.infer()
        await manager.broadcast({"type": "cognitive_state", "data": intent_engine.get_state_summary()})
        for alert in posture_monitor.check_alerts():
            await _handle_alert({
                "id":        f"posture-{alert['key']}-{int(time.time())}",
                "message":   alert["message"],
                "priority":  "medium",
                "timestamp": datetime.now().isoformat(),
            })
    except Exception:
        pass


async def _handle_vision_frame(frame_b64: str, annotations: list):
    await manager.broadcast({
        "type": "frame",
        "data": {"image": frame_b64, "annotations": annotations},
    })

    # ONNX pose (GPU) — every 30 frames ≈ 2 s — fast, GPU-accelerated
    _pose_frame_counter[0] += 1
    if _pose_frame_counter[0] % 30 == 0:
        asyncio.create_task(_run_onnx_pose(frame_b64))

    # Face mesh (CPU) — every 90 frames ≈ 6 s — blink detection only
    _posture_frame_counter[0] += 1
    if posture_monitor.available and _posture_frame_counter[0] % 90 == 0:
        asyncio.create_task(_run_posture_analysis(frame_b64))


async def _handle_vision_analysis(analysis: dict):
    await manager.send_status("analyzing", "Processing environment...")
    await manager.broadcast({"type": "analysis", "data": analysis})
    try:
        from core.intent_buffer import intent_buffer
        activity = analysis.get("user_activity", "")
        context = analysis.get("context", "")
        if activity or context:
            intent_buffer.push_vision(f"{activity}. {context}".strip(". "))
    except Exception:
        pass

    # Feed vision analysis into STDP cortex — background thread, never blocks
    try:
        activity = analysis.get("user_activity", "")
        objects = " ".join(o["name"] for o in analysis.get("objects", []))
        context = analysis.get("context", "")
        vision_text = " ".join(filter(None, [activity, objects, context]))
        if vision_text.strip():
            asyncio.create_task(asyncio.to_thread(neural_cortex.observe, vision_text, "vision"))
    except Exception:
        pass

    # Broadcast STDP neural nodes (replaces static brain.neural_nodes)
    await manager.broadcast({
        "type": "neural_update",
        "data": {"nodes": neural_cortex.get_neural_nodes_for_ui(60)},
    })
    await _log_activity(
        "analysis",
        f"Analyzed: {analysis.get('user_activity', 'activity')} — "
        f"{len(analysis.get('objects', []))} objects",
        analysis,
    )
    asyncio.create_task(memory.store_analysis(analysis))

    study_event = await physical_study.process_vision_analysis(analysis)
    if study_event:
        await manager.broadcast({"type": f"study_mode_{study_event['event'].split('_')[0]}", "data": study_event})

    await manager.send_status("idle")


# ── Landmark broadcast ────────────────────────────────────────────────────────

_landmark_broadcast_t = [0.0]

async def _handle_landmarks(hands: list):
    """Broadcast raw hand landmark data — throttled to 20Hz max."""
    now = time.time()
    if now - _landmark_broadcast_t[0] < 0.05:
        return
    _landmark_broadcast_t[0] = now
    await manager.broadcast({"type": "hand_landmarks", "data": {"hands": hands}})


# ── Air mouse state broadcast ─────────────────────────────────────────────────

_air_mouse_broadcast_throttle = [0.0]

async def _handle_air_mouse_state(state: dict):
    """Throttled broadcast of air mouse state (max 15Hz to frontend)."""
    now = time.time()
    if now - _air_mouse_broadcast_throttle[0] < 0.066:
        return
    _air_mouse_broadcast_throttle[0] = now
    await manager.broadcast({"type": "air_mouse_state", "data": state})


# ── Gesture callback ──────────────────────────────────────────────────────────

async def _handle_gesture(gesture: str, action: str):
    print(f"[CORVUS Gesture] {gesture} → {action}")
    await _log_activity("system", f"Gesture detected: {gesture} → {action}")
    try:
        from core.intent_buffer import intent_buffer
        intent_buffer.push_gesture(gesture)
    except Exception:
        pass

    await manager.broadcast({
        "type": "gesture",
        "data": {"gesture": gesture, "action": action, "timestamp": datetime.now().isoformat()},
    })

    if action == "wake":
        voice_in.wake()
        await _handle_wake()
    elif action == "sleep":
        voice_in.sleep()
        await _handle_sleep()
    elif action == "scan":
        await manager.send_status("analyzing", "Gesture scan triggered...")
        result = await vision.analyze_now()
        if result:
            await _handle_vision_analysis(result)
    elif action == "read_screen":
        await _handle_screen_read()
    elif action == "toggle_voice":
        await manager.broadcast({"type": "status", "data": {"state": "listening", "message": "Voice toggled via gesture"}})
    elif action == "point":
        # Sustained point — identify element user is pointing at
        if pointer.is_sustained_point and vision.get_current_frame():
            asyncio.create_task(_identify_pointed_element())


# ── Voice callbacks ───────────────────────────────────────────────────────────

async def _handle_wake():
    alerts.register_activity()
    await manager.send_status("listening", "Listening...")
    await _log_activity("system", "Wake word detected — CORVUS listening")


_vision_analysis_running = False
_last_auto_vision_analysis = 0.0
_AUTO_VISION_COOLDOWN = 60.0  # never auto-trigger LLaVA more than once per minute


async def _quiet_vision_analysis():
    """Analyze environment on wake — guarded against stacking and spam."""
    global _vision_analysis_running, _last_auto_vision_analysis
    import time
    now = time.time()
    if _vision_analysis_running:
        return
    if now - _last_auto_vision_analysis < _AUTO_VISION_COOLDOWN:
        return
    _vision_analysis_running = True
    _last_auto_vision_analysis = now
    try:
        result = await vision.analyze_now()
        if result:
            await manager.broadcast({"type": "analysis", "data": result})
    finally:
        _vision_analysis_running = False


async def _identify_pointed_element():
    """Identify what the user is pointing at and broadcast to frontend."""
    frame = vision.get_current_frame()
    if not frame:
        return
    element = await pointer.identify_element(frame)
    if element and element.get("confidence", 0) > 0.4:
        await manager.broadcast({
            "type": "pointer_element",
            "data": element,
        })
        await _log_activity(
            "system",
            f"Pointing at: {element.get('element', 'unknown')} ({element.get('confidence', 0):.0%} confidence)",
        )


_HAND_TRACK_ON_RE  = re.compile(r'\b(turn on|enable|show|start)\b.{0,25}\bhand\s*track\w*\b', re.I)
_HAND_TRACK_OFF_RE = re.compile(r'\b(turn off|disable|hide|stop)\b.{0,25}\bhand\s*track\w*\b', re.I)
_AIR_MOUSE_ON_RE   = re.compile(r'\b(enable|activate|start|turn on)\b.{0,30}\b(air\s*mouse|hand\s*control|spatial\s*control|cursor\s*control)\b', re.I)
_AIR_MOUSE_OFF_RE  = re.compile(r'\b(disable|deactivate|stop|turn off)\b.{0,30}\b(air\s*mouse|hand\s*control|spatial\s*control|cursor\s*control)\b', re.I)
_CANCEL_RE         = re.compile(r'\bcorvus\b.{0,10}\bcancel\b|\bcancel\s+that\b|\bstop\s+that\b', re.I)
_CALIBRATE_RE      = re.compile(r'\bcalibrat\w*\b', re.I)

# ── Local dispatch patterns — matched before any LLM call ────────────────────

_NAV_BACK_RE      = re.compile(r'\b(go\s+back|back|previous\s+page|navigate\s+back)\b', re.I)
_NAV_FWD_RE       = re.compile(r'\b(go\s+forward|forward|next\s+page|navigate\s+forward)\b', re.I)
_NAV_REFRESH_RE   = re.compile(r'\b(refresh|reload|f5)\b', re.I)
_NAV_NEW_TAB_RE   = re.compile(r'\b(new\s+tab|open\s+tab)\b', re.I)
_NAV_CLOSE_TAB_RE = re.compile(r'\b(close\s+tab|close\s+this\s+tab)\b', re.I)
_TAB_NEXT_RE      = re.compile(r'\b(next\s+tab|tab\s+right|switch\s+tab)\b', re.I)
_TAB_PREV_RE      = re.compile(r'\b(prev\w*\s+tab|tab\s+left|last\s+tab)\b', re.I)
_TAB_NUM_RE       = re.compile(r'\b(?:go\s+to\s+)?tab\s+(\d)\b', re.I)
_VOL_UP_RE        = re.compile(r'\b(volume\s+up|louder|increase\s+volume|turn\s+(?:it\s+)?up)\b', re.I)
_VOL_DOWN_RE      = re.compile(r'\b(volume\s+down|quieter|decrease\s+volume|turn\s+(?:it\s+)?down)\b', re.I)
_VOL_MUTE_RE      = re.compile(r'\b(mute|unmute|toggle\s+mute)\b', re.I)
_WIN_MIN_RE       = re.compile(r'\b(minimize|minimise)\b', re.I)
_WIN_MAX_RE       = re.compile(r'\b(maximize|maximise|full\s*screen)\b', re.I)
_WIN_RESTORE_RE   = re.compile(r'\b(restore|unmaximize|exit\s+full\s*screen)\b', re.I)
_WIN_CLOSE_RE     = re.compile(r'\b(close\s+(?:the\s+)?(?:window|app|program|this))\b', re.I)
_SCROLL_UP_RE     = re.compile(r'\b(scroll\s+up|page\s+up)\b', re.I)
_SCROLL_DOWN_RE   = re.compile(r'\b(scroll\s+down|page\s+down)\b', re.I)
_COPY_RE          = re.compile(r'\b(copy\s+(?:that|it|this)?|copy)\b', re.I)
_PASTE_RE         = re.compile(r'\b(paste\s+(?:that|it|this)?|paste)\b', re.I)
_UNDO_RE          = re.compile(r'\bundo\b(?!\s+that|\s+last)', re.I)  # avoid "undo that" (design rejection)
_SELECT_ALL_RE    = re.compile(r'\bselect\s+all\b', re.I)
_SAVE_FILE_RE     = re.compile(r'\b(save\s+(?:the\s+)?file|save\s+it)\b', re.I)
_LOCK_SCREEN_RE   = re.compile(r'\b(lock\s+(?:the\s+)?(?:screen|pc|computer)|lock\s+screen)\b', re.I)
_BRAIN_OPEN_RE    = re.compile(r'\b(show|open|display|visualize|launch|activate)\b.{0,20}\b(brain|neural brain|memory graph|obsidian brain|knowledge graph|knowledge)\b', re.I)
_BRAIN_CLOSE_RE   = re.compile(r'\b(close|hide|dismiss|collapse|exit)\b.{0,20}\b(brain|neural brain|memory graph|obsidian brain|knowledge graph)\b', re.I)
_THINKING_ON_RE   = re.compile(r'\b(show|watch|see|let me see|display)\b.{0,30}\b(thinking|think|how you think|your thoughts|memory recall|recall)\b|\bthink\s+out\s+loud\b', re.I)
_THINKING_OFF_RE  = re.compile(r'\b(stop|hide|end)\b.{0,20}\b(thinking|recall|the\s+thinking)\b', re.I)
_SHH_RE           = re.compile(r'\b(shh+|quiet|stop talking|be quiet|shut up|mute yourself)\b', re.I)
_SPEAK_RE         = re.compile(r'\b(speak|talk|voice on|unmute|you can talk|resume voice)\b', re.I)
_YT_SEARCH_RE     = re.compile(r'\b(youtube|you\s*tube)\b.{0,60}\b(search|find|look\s+up|play|watch)\b|\b(search|find|look\s+up|play|watch)\b.{0,60}\b(youtube|you\s*tube)\b', re.I)
_YT_SUMMARIZE_RE  = re.compile(r'\b(youtube|you\s*tube)\b.{0,80}\b(summar\w+|recap|overview|what.*about|tell me about)\b|\b(summar\w+|recap)\b.{0,40}\b(youtube|you\s*tube|video|vid)\b', re.I)
_WEB_OPEN_RE      = re.compile(r'\b(go\s+to|open|navigate\s+to|visit)\s+(https?://\S+|www\.\S+|\w+\.\w{2,})\b', re.I)
_WEB_SEARCH_RE    = re.compile(r'\b(search\s+(?:the\s+)?(?:web|internet|google)\s+for|google)\s+(.+)', re.I)

# App launch (desktop): "open Spotify", "launch VSCode", "start Discord"
_APP_LAUNCH_RE    = re.compile(
    r'\b(?:open|launch|start|run|fire\s+up|boot\s+up)\s+(spotify|discord|slack|chrome|firefox|edge|vscode|code|cursor|notepad|explorer|terminal|powershell|cmd|word|excel|powerpoint|outlook|obsidian|postman|figma|steam|calculator|paint|vlc)\b',
    re.I,
)
# Window/tab focus: "switch to <name>", "focus <name>", "bring up <name>",
# "show me the <name> tab/window", "open that <name> tab"
_FOCUS_WINDOW_RE  = re.compile(
    r'\b(?:switch\s+to|focus|bring\s+up|jump\s+to|go\s+to)\s+(?:the\s+)?([\w\s]{2,30}?)\s*(?:tab|window|app)?\s*$|'
    r'\b(?:show\s+me|pull\s+up)\s+(?:the\s+)?([\w\s]{2,30}?)\s+(?:tab|window|app)\b',
    re.I,
)


def _hotkey(*keys):
    try:
        import pyautogui
        pyautogui.hotkey(*keys)
    except Exception:
        try:
            import keyboard
            keyboard.send("+".join(keys))
        except Exception:
            pass


async def _try_local_dispatch(text: str) -> bool:
    """
    Handle instant OS/browser actions without touching the LLM.
    Returns True if command was handled, False to fall through to brain.process().
    """
    t = text.lower().strip()

    # Browser navigation
    if _NAV_BACK_RE.search(t) and not _WIN_RESTORE_RE.search(t):
        _hotkey("alt", "left")
        await _send_response("[CORVUS]", "Going back, sir.")
        return True
    if _NAV_FWD_RE.search(t):
        _hotkey("alt", "right")
        await _send_response("[CORVUS]", "Going forward, sir.")
        return True
    if _NAV_REFRESH_RE.search(t):
        _hotkey("ctrl", "r")
        await _send_response("[CORVUS]", "Page refreshed, sir.")
        return True
    if _NAV_NEW_TAB_RE.search(t):
        _hotkey("ctrl", "t")
        await _send_response("[CORVUS]", "New tab opened, sir.")
        return True
    if _NAV_CLOSE_TAB_RE.search(t):
        _hotkey("ctrl", "w")
        await _send_response("[CORVUS]", "Tab closed, sir.")
        return True

    # Tab switching
    if _TAB_NEXT_RE.search(t):
        _hotkey("ctrl", "tab")
        await _send_response("[CORVUS]", "Next tab, sir.")
        return True
    if _TAB_PREV_RE.search(t):
        _hotkey("ctrl", "shift", "tab")
        await _send_response("[CORVUS]", "Previous tab, sir.")
        return True
    m = _TAB_NUM_RE.search(t)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 8:
            _hotkey("ctrl", str(n))
        elif n == 9:
            _hotkey("ctrl", "9")
        await _send_response("[CORVUS]", f"Switched to tab {n}, sir.")
        return True

    # Volume
    if _VOL_UP_RE.search(t):
        try:
            import pyautogui
            for _ in range(5):
                pyautogui.press("volumeup")
        except Exception:
            pass
        await _send_response("[CORVUS]", "Volume up, sir.")
        return True
    if _VOL_DOWN_RE.search(t):
        try:
            import pyautogui
            for _ in range(5):
                pyautogui.press("volumedown")
        except Exception:
            pass
        await _send_response("[CORVUS]", "Volume down, sir.")
        return True
    if _VOL_MUTE_RE.search(t):
        try:
            import pyautogui
            pyautogui.press("volumemute")
        except Exception:
            pass
        await _send_response("[CORVUS]", "Mute toggled, sir.")
        return True

    # Window management
    if _WIN_MIN_RE.search(t):
        _hotkey("win", "down")
        await _send_response("[CORVUS]", "Window minimized, sir.")
        return True
    if _WIN_MAX_RE.search(t):
        _hotkey("win", "up")
        await _send_response("[CORVUS]", "Window maximized, sir.")
        return True
    if _WIN_RESTORE_RE.search(t):
        _hotkey("win", "down")
        await _send_response("[CORVUS]", "Window restored, sir.")
        return True
    if _WIN_CLOSE_RE.search(t):
        _hotkey("alt", "f4")
        await _send_response("[CORVUS]", "Window closed, sir.")
        return True

    # Scroll
    if _SCROLL_UP_RE.search(t):
        try:
            import pyautogui
            pyautogui.scroll(10)
        except Exception:
            pass
        await _send_response("[CORVUS]", "Scrolled up, sir.")
        return True
    if _SCROLL_DOWN_RE.search(t):
        try:
            import pyautogui
            pyautogui.scroll(-10)
        except Exception:
            pass
        await _send_response("[CORVUS]", "Scrolled down, sir.")
        return True

    # Clipboard
    if _COPY_RE.search(t):
        _hotkey("ctrl", "c")
        await _send_response("[CORVUS]", "Copied, sir.")
        return True
    if _PASTE_RE.search(t):
        _hotkey("ctrl", "v")
        await _send_response("[CORVUS]", "Pasted, sir.")
        return True
    if _UNDO_RE.search(t):
        _hotkey("ctrl", "z")
        await _send_response("[CORVUS]", "Undone, sir.")
        return True
    if _SELECT_ALL_RE.search(t):
        _hotkey("ctrl", "a")
        await _send_response("[CORVUS]", "All selected, sir.")
        return True
    if _SAVE_FILE_RE.search(t):
        _hotkey("ctrl", "s")
        await _send_response("[CORVUS]", "Saved, sir.")
        return True

    # System
    if _LOCK_SCREEN_RE.search(t):
        _hotkey("win", "l")
        await _send_response("[CORVUS]", "Screen locked, sir.")
        return True

    # YouTube search
    if _YT_SEARCH_RE.search(t):
        query = _extract_search_query(t, default_site='youtube')
        if query:
            yt_url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
            asyncio.create_task(_open_url(yt_url))
            await _send_response("[CORVUS]", f"Searching YouTube for '{query}', sir.")
            return True
        # Fall through to browser_agent if we couldn't extract a clean query

    # YouTube summarize — open + summarize current video
    if _YT_SUMMARIZE_RE.search(t):
        asyncio.create_task(_summarize_youtube(t))
        return True

    # Open URL / website
    m = _WEB_OPEN_RE.search(t)
    if m:
        url = m.group(2)
        if not url.startswith("http"):
            url = "https://" + url
        asyncio.create_task(_open_url(url))
        await _send_response("[CORVUS]", f"Opening {url}, sir.")
        return True

    # Web search
    m = _WEB_SEARCH_RE.search(t)
    if m:
        query = m.group(2).strip()
        asyncio.create_task(_open_url(f"https://www.google.com/search?q={query.replace(' ', '+')}"))
        await _send_response("[CORVUS]", f"Searching for '{query}', sir.")
        return True

    return False


async def _open_url(url: str):
    """Open URL in the system default browser (lightweight, no Playwright overhead)."""
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception as e:
        print(f"[CORVUS] Open URL error: {e}")


# Pointing phrases — "open this tab", "click that one", "switch to this"
_POINTING_RE = re.compile(
    r'\b(?:open|focus|switch\s+to|click|bring\s+up|use|grab)\s+(?:on\s+|the\s+)?(?:this|that)\b(?:\s+(?:tab|window|app|one|thing))?',
    re.I,
)


async def _focus_pointed_window():
    """One-shot: read the latest cached hand landmarks, project the index
    fingertip to a screen pixel via simple camera-to-monitor mapping, and
    focus whatever window sits under that pixel.

    Runs once per voice trigger — no continuous loop, no background load.
    Releases all resources before returning. Safe to call concurrently with
    anything else (it does no blocking I/O outside the win32 call).
    """
    msg_fail = "Hand not visible, sir — point at the window first."
    try:
        from core.vision import vision
        latest = vision.latest_gestures or []
        age = time.time() - (vision.latest_gesture_ts or 0)
        if not latest or age > 1.5:
            await _send_response("[CORVUS]", msg_fail)
            await _tts(msg_fail)
            return

        # Pick the most prominent hand (largest bounding box of landmarks)
        def hand_size(g):
            lm = getattr(g, 'landmarks', [])
            if not lm:
                return 0
            xs = [p[0] for p in lm]
            ys = [p[1] for p in lm]
            return (max(xs) - min(xs)) * (max(ys) - min(ys))

        hand = max(latest, key=hand_size, default=None)
        lm = getattr(hand, 'landmarks', None) if hand else None
        if not lm or len(lm) < 9:
            await _send_response("[CORVUS]", msg_fail)
            await _tts(msg_fail)
            return

        tip = lm[8]  # MediaPipe index fingertip
        # Camera frame is mirrored for natural interaction (see vision.py),
        # so x is already screen-natural. Both x and y are 0..1.
        fx, fy = tip[0], tip[1]

        # Map to primary monitor with a slight gain so users don't need to
        # reach edge-to-edge of the camera frame. Center bias + 1.4× gain.
        gain = 1.4
        sx = 0.5 + (fx - 0.5) * gain
        sy = 0.5 + (fy - 0.5) * gain
        sx = max(0.02, min(0.98, sx))
        sy = max(0.02, min(0.98, sy))

        # Resolve against the primary monitor
        try:
            import win32api  # type: ignore
            import win32gui  # type: ignore
            import win32con  # type: ignore
            screen_w = win32api.GetSystemMetrics(0)
            screen_h = win32api.GetSystemMetrics(1)
            px = int(sx * screen_w)
            py = int(sy * screen_h)
            hwnd = win32gui.WindowFromPoint((px, py))
            if not hwnd:
                await _send_response("[CORVUS]", "Nothing at that location, sir.")
                return
            # Walk up to top-level window
            root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT = 2
            if root:
                hwnd = root
            title = win32gui.GetWindowText(hwnd) or "window"
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                win32gui.BringWindowToTop(hwnd)
            msg = f"Focused {title[:60]}, sir."
            await _send_response("[CORVUS]", msg)
            await _tts(msg)
            return
        except ImportError:
            await _send_response("[CORVUS]", "Pointing requires pywin32, sir.")
            return
    except Exception as e:
        print(f"[CORVUS] Pointing error: {e}")
        await _send_response("[CORVUS]", f"Couldn't resolve pointing: {e}")


async def _focus_window(needle: str):
    """Bring a window to the foreground by fuzzy title match.

    Tries Windows enumerated windows first (any app, any tab in any browser).
    If no native window matches, falls back to switching tab inside the
    Playwright-controlled browser_pilot session.
    """
    needle = needle.lower().strip()
    if not needle:
        return

    matched_title = ""
    try:
        import win32gui  # type: ignore
        import win32con  # type: ignore

        candidates: list[tuple[int, str]] = []

        def _enum(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd) or ""
            if not title:
                return
            if needle in title.lower():
                candidates.append((hwnd, title))

        win32gui.EnumWindows(_enum, None)

        if candidates:
            # Prefer the shortest title match (usually the most specific tab).
            hwnd, matched_title = min(candidates, key=lambda c: len(c[1]))
            try:
                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                # SetForegroundWindow can fail without input focus; try alt path
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
                win32gui.BringWindowToTop(hwnd)
    except ImportError:
        matched_title = ""
    except Exception as e:
        print(f"[CORVUS] Focus error: {e}")

    if matched_title:
        msg = f"Focused {matched_title[:60]}, sir."
        await _send_response("[CORVUS]", msg)
        await _tts(msg)
        return

    # Fallback — try Playwright tabs
    try:
        if browser_pilot.is_open and browser_pilot._context:
            pages = browser_pilot._context.pages
            for p in pages:
                title = (await p.title()).lower()
                if needle in title or needle in p.url.lower():
                    await p.bring_to_front()
                    msg = f"Switched to {title[:60]}, sir."
                    await _send_response("[CORVUS]", msg)
                    await _tts(msg)
                    return
    except Exception:
        pass

    msg = f"No window matching '{needle}' found, sir."
    await _send_response("[CORVUS]", msg)
    await _tts(msg)


async def _summarize_youtube(command: str):
    """Redirect to browser agent for full YouTube search + summarize."""
    await _browser_agent(command)


# ── LLM-driven Playwright browser agent ──────────────────────────────────────

_BROWSER_INTENT_RE = re.compile(
    r'\b(open|go to|navigate|click|type|fill|scroll|read|watch|play|search|find|'
    r'look up|browse|download|log ?in|sign ?in|sign ?up|submit|check|visit|pull up|'
    r'youtube|reddit|google|amazon|twitter|instagram|github|netflix|wikipedia|'
    r'website|webpage|web page|browser|internet|online|tab|url|link)\b',
    re.I,
)

_BROWSER_ACTION_SYSTEM = """You control a web browser for a user. Given their instruction and current page state, output ONE JSON action to take next.

Allowed actions (output ONLY valid JSON, nothing else):
{"action":"navigate","url":"https://..."}
{"action":"click","text":"visible text on page"}
{"action":"type","text":"text to type","submit":false}
{"action":"press","key":"Enter"}
{"action":"scroll","dir":"down"}
{"action":"read_page"}
{"action":"done","result":"brief description of what was accomplished"}

Rules:
- Use "done" when the task is complete or you have information to report
- For YouTube/search: navigate first, then type query, then press Enter
- For "summarize": use read_page to get content first
- Keep "result" under 100 words
- Never output anything except the JSON object"""


# Smart query extraction — pulls out the *actual* thing the user wants
# searched, stripping wake words, fillers, site names, and verbs.
_LEADING_FILLERS  = re.compile(
    r'^(?:up|for|the|a|an|some|me|of|on|to|please|like|you\s+know)\s+',
    re.I,
)
_TRAILING_FILLERS = re.compile(
    r'\s+(?:please|for\s+me|right\s+now|thanks?|man|bro|sir)[.!?,\s]*$',
    re.I,
)
_SEARCH_VERBS_RE = re.compile(
    r'\b(?:search\s+(?:up|for)?|find\s+(?:me\s+)?|look\s+up|play(?:\s+me)?|watch|pull\s+up|show\s+me|google)\b',
    re.I,
)
_SITE_NAMES_RE = re.compile(
    r'\b(?:on\s+)?(?:youtube|you\s*tube|google|amazon|reddit|github|wikipedia|netflix|spotify)\b',
    re.I,
)


def _extract_search_query(text: str, default_site: str = '') -> str:
    """Pull the actual search topic out of a voice instruction.

    Handles all of these and returns just the topic:
      "open youtube and search up cats playing piano"  -> "cats playing piano"
      "search for cats on youtube"                     -> "cats"
      "play me lofi beats on youtube"                  -> "lofi beats"
      "google rust ownership rules"                    -> "rust ownership rules"
    """
    t = text.strip()

    # Strip any leading "open/go to/navigate to <site> and ..."
    t = re.sub(
        r'^\s*(?:hey\s+|ok(?:ay)?\s+)?(?:open|launch|go\s+to|navigate\s+to|pull\s+up|visit|fire\s+up)\s+\S+\s+(?:and\s+)?',
        '',
        t,
        flags=re.I,
    )

    # Take everything after the search verb if present
    m = _SEARCH_VERBS_RE.search(t)
    if m:
        t = t[m.end():]

    # Remove any remaining site name
    t = _SITE_NAMES_RE.sub('', t)
    # Remove leftover connectors
    t = re.sub(r'^\s*(?:and|then|to)\s+', '', t, flags=re.I)
    # Filler trimming
    t = _LEADING_FILLERS.sub('', t)
    t = _TRAILING_FILLERS.sub('', t)
    return t.strip(' ,.?!').strip()


_SITE_SHORTCUTS = {
    "youtube":   "https://www.youtube.com",
    "you tube":  "https://www.youtube.com",
    "google":    "https://www.google.com",
    "gmail":     "https://mail.google.com",
    "reddit":    "https://www.reddit.com",
    "twitter":   "https://twitter.com",
    "x.com":     "https://x.com",
    "github":    "https://github.com",
    "amazon":    "https://www.amazon.com",
    "netflix":   "https://www.netflix.com",
    "wikipedia": "https://www.wikipedia.org",
    "instagram": "https://www.instagram.com",
    "facebook":  "https://www.facebook.com",
    "linkedin":  "https://www.linkedin.com",
    "chatgpt":   "https://chat.openai.com",
    "claude":    "https://claude.ai",
    "spotify":   "https://open.spotify.com",
}


def _quick_parse_browser_intent(instruction: str) -> Optional[dict]:
    """Detect simple, deterministic browser actions without LLM.

    Returns a dict like {"action":"navigate","url":"..."} or
    {"action":"search","engine":"youtube","query":"..."} or None.
    """
    t = instruction.lower().strip()

    # Search on a known site — site can appear anywhere in the phrase
    site_match = _SITE_NAMES_RE.search(t)
    has_verb = bool(_SEARCH_VERBS_RE.search(t))
    if site_match and has_verb:
        site = re.sub(r'^on\s+', '', site_match.group(0)).replace(' ', '')
        query = _extract_search_query(t, default_site=site)
        if query:
            return {"action": "search", "site": site, "query": query}

    # Bare "go to / open / pull up <site>"
    m = re.search(r'\b(?:go\s+to|open|navigate\s+to|visit|pull\s+up|launch)\s+(.+)$', t)
    if m:
        target = m.group(1).strip().rstrip('.!?,').strip()
        for key, url in _SITE_SHORTCUTS.items():
            if key in target:
                return {"action": "navigate", "url": url}
        if re.match(r'https?://', target) or '.' in target.split()[0]:
            url = target.split()[0]
            if not url.startswith("http"):
                url = "https://" + url
            return {"action": "navigate", "url": url}

    # Just a site name with action implied
    for key, url in _SITE_SHORTCUTS.items():
        if re.search(rf'\b{re.escape(key)}\b', t):
            return {"action": "navigate", "url": url}

    return None


async def _browser_agent(instruction: str, max_steps: int = 12):
    """Deterministic-first, LLM-fallback Playwright agent."""
    import json as _json

    await manager.send_status("processing", "Browser agent starting...")

    if not browser_pilot.available:
        reply = "Playwright not installed, sir. Run: pip install playwright && playwright install chromium"
        await _send_response("[CORVUS]", reply)
        await _tts(reply)
        return

    if not browser_pilot.is_open:
        await browser_pilot.start()

    page = browser_pilot._page
    current_url = page.url if page else "about:blank"
    log: list[str] = []
    final_reply = ""

    # Try deterministic fast-path first
    quick = _quick_parse_browser_intent(instruction)
    if quick:
        try:
            if quick["action"] == "navigate":
                await page.goto(quick["url"], wait_until="domcontentloaded", timeout=20000)
                current_url = page.url
                final_reply = f"Opening {quick['url'].replace('https://www.', '').replace('https://', '').rstrip('/')}, sir."
                log.append(f"navigated to {current_url}")
            elif quick["action"] == "search":
                site = quick["site"]
                q = quick["query"]
                if site in ("youtube", "youtube"):
                    url = f"https://www.youtube.com/results?search_query={q.replace(' ', '+')}"
                elif site == "google":
                    url = f"https://www.google.com/search?q={q.replace(' ', '+')}"
                elif site == "amazon":
                    url = f"https://www.amazon.com/s?k={q.replace(' ', '+')}"
                elif site == "reddit":
                    url = f"https://www.reddit.com/search/?q={q.replace(' ', '+')}"
                elif site == "github":
                    url = f"https://github.com/search?q={q.replace(' ', '+')}"
                elif site == "wikipedia":
                    url = f"https://en.wikipedia.org/wiki/Special:Search?search={q.replace(' ', '+')}"
                else:
                    url = f"https://www.google.com/search?q={q.replace(' ', '+')}+site%3A{site}.com"
                await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                current_url = page.url
                final_reply = f"Searching {site} for {q}, sir."
                log.append(f"searched {site} for {q}")

            # Broadcast screenshot
            ss = await browser_pilot._screenshot()
            if ss:
                await manager.broadcast({
                    "type": "browser_action",
                    "data": {"screenshot_b64": ss, "success": True},
                })

            # If user also asked to summarize, fall through to LLM loop
            if not re.search(r'\b(summar\w+|recap|what.*about|read\s+it|tell me about it)\b', instruction, re.I):
                await _send_response("[CORVUS]", final_reply)
                audio = await _tts(final_reply)
                if audio:
                    await manager.broadcast({"type": "audio", "data": audio_to_base64(audio)})
                await manager.send_status("idle")
                return
        except Exception as e:
            print(f"[CORVUS Browser] quick-path error: {e}")
            log.append(f"quick-path failed: {str(e)[:60]}")
            final_reply = ""

    for step in range(max_steps):
        context = (
            f"User instruction: {instruction}\n"
            f"Current URL: {current_url}\n"
            f"Step {step + 1} of max {max_steps}\n"
        )
        if log:
            context += "Done so far: " + "; ".join(log[-4:])

        messages = [
            {"role": "system", "content": _BROWSER_ACTION_SYSTEM},
            {"role": "user", "content": context},
        ]
        raw = await router.chat(messages, max_tokens=80, temperature=0.1)

        # Extract JSON from LLM response
        try:
            m = re.search(r'\{[^}]+\}', raw, re.DOTALL)
            if not m:
                break
            act = _json.loads(m.group(0))
        except Exception:
            break

        action = act.get("action", "done")
        print(f"[CORVUS Browser] step={step+1} action={action} data={act}")

        if action == "done":
            final_reply = act.get("result", "Done, sir.")
            break

        try:
            page = browser_pilot._page

            if action == "navigate":
                url = act.get("url", "")
                if url and not url.startswith("http"):
                    url = "https://" + url
                if url:
                    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                    await asyncio.sleep(0.8)
                    current_url = page.url
                    log.append(f"navigated to {current_url}")

            elif action == "click":
                target = act.get("text", "")
                if target:
                    try:
                        await page.get_by_text(target, exact=False).first.click(timeout=5000)
                    except Exception:
                        try:
                            await page.click(f"text={target}", timeout=3000)
                        except Exception:
                            await page.locator(f"[placeholder*='{target}' i], [aria-label*='{target}' i]").first.click(timeout=3000)
                    await asyncio.sleep(0.5)
                    log.append(f"clicked '{target}'")

            elif action == "type":
                text = act.get("text", "")
                if text:
                    await page.keyboard.type(text, delay=30)
                    if act.get("submit"):
                        await page.keyboard.press("Enter")
                        await asyncio.sleep(1.5)
                        current_url = page.url
                    log.append(f"typed '{text[:40]}'")

            elif action == "press":
                key = act.get("key", "Enter")
                await page.keyboard.press(key)
                await asyncio.sleep(1.5)
                current_url = page.url
                log.append(f"pressed {key}")

            elif action == "scroll":
                direction = act.get("dir", "down")
                delta = 600 if direction == "down" else -600
                await page.evaluate(f"window.scrollBy(0, {delta})")
                await asyncio.sleep(0.3)
                log.append(f"scrolled {direction}")

            elif action == "read_page":
                body_text = await page.inner_text("body")
                body_text = body_text[:4000].strip()
                summary = await router.complete(
                    f"The user asked: '{instruction}'\n\nPage content:\n{body_text}\n\n"
                    f"Answer the user's request based on this page in 3 sentences.",
                    max_tokens=200,
                )
                final_reply = summary
                break

        except Exception as e:
            log.append(f"failed: {str(e)[:60]}")
            print(f"[CORVUS Browser] step={step+1} error: {e}")

        # Broadcast screenshot after each action
        ss = await browser_pilot._screenshot()
        if ss:
            await manager.broadcast({
                "type": "browser_action",
                "data": {"screenshot_b64": ss, "success": True},
            })

    if not final_reply:
        final_reply = f"Browser task complete, sir. Current page: {current_url}"

    await _send_response("[CORVUS]", final_reply)
    audio = await _tts(final_reply)
    if audio:
        await manager.broadcast({"type": "audio", "data": audio_to_base64(audio)})
    await manager.send_status("idle")


async def _handle_transcript(text: str):
    alerts.register_activity()
    await manager.broadcast({"type": "transcript", "data": {"text": text, "final": True}})
    try:
        from core.intent_buffer import intent_buffer
        intent_buffer.push_voice(text)
    except Exception:
        pass
    try:
        from core.ambient_genius import ambient_genius
        ambient_genius.record_interaction()
    except Exception:
        pass

    # Panel open/close voice commands
    _panel_map = {
        'posture': 'stream', 'activity': 'stream', 'stream': 'stream',
        'analysis': 'analysis', 'screen': 'screen', 'terminal': 'terminal',
        'browser': 'browser', 'meeting': 'meeting', 'writing': 'writing',
        'study': 'study', 'gesture': 'gesture', 'design': 'design',
        'workflow': 'workflow', 'brain': 'brain', 'cortex': 'cortex',
        'neural': 'neural3d', 'air mouse': 'airmouse', 'voice id': 'voiceid',
    }
    _tl = text.lower()
    _hide_panel = any(p in _tl for p in ('hide panel', 'close panel', 'hide hud', 'close hud', 'hide all', 'clear panel'))
    _show_panel = next((v for k, v in _panel_map.items() if f'show {k}' in _tl or f'open {k}' in _tl or f'pull up {k}' in _tl), None)
    if _hide_panel:
        await manager.broadcast({"type": "panel_close", "data": {}})
        return
    if _show_panel:
        await manager.broadcast({"type": "panel_open", "data": {"panel": _show_panel}})
        return

    # Voice — cancel any in-progress air mouse action
    if _CANCEL_RE.search(text):
        try:
            from core.air_mouse import air_mouse
            air_mouse.cancel()
            await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})
        except Exception:
            pass
        await _send_response("[CORVUS]", "Action cancelled, sir.")
        return

    # Voice toggle — air mouse
    if _AIR_MOUSE_ON_RE.search(text):
        try:
            from core.air_mouse import air_mouse
            air_mouse.enable(True)
            await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})
        except Exception:
            pass
        await _send_response("[CORVUS]", "Spatial hand control enabled, sir. Raise your hand to begin.")
        return
    if _AIR_MOUSE_OFF_RE.search(text):
        try:
            from core.air_mouse import air_mouse
            air_mouse.enable(False)
            await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})
        except Exception:
            pass
        await _send_response("[CORVUS]", "Spatial hand control disabled, sir.")
        return

    # Shh / quiet / stop talking
    if _SHH_RE.search(text):
        try:
            from core.voice_personality import voice_personality
            voice_personality.silence()
        except Exception:
            pass
        await manager.broadcast({"type": "voice_mode", "data": {"silenced": True}})
        await manager.broadcast({"type": "response", "data": {
            "id": str(uuid.uuid4()), "role": "corvus",
            "content": "[silent mode]", "timestamp": datetime.now().isoformat(),
        }})
        return
    if _SPEAK_RE.search(text):
        try:
            from core.voice_personality import voice_personality
            voice_personality.unsilence()
        except Exception:
            pass
        await manager.broadcast({"type": "voice_mode", "data": {"silenced": False}})
        await _send_response("[CORVUS]", "Voice restored, sir.")
        return

    # Voice toggle — hand tracking HUD
    if _HAND_TRACK_OFF_RE.search(text):
        vision.hand_tracking_hud = False
        await manager.broadcast({"type": "hand_tracking_hud", "data": {"enabled": False}})
        await _send_response("[CORVUS]", "Hand tracking overlay disabled, sir.")
        return
    if _HAND_TRACK_ON_RE.search(text):
        vision.hand_tracking_hud = True
        await manager.broadcast({"type": "hand_tracking_hud", "data": {"enabled": True}})
        await _send_response("[CORVUS]", "Hand tracking overlay enabled, sir.")
        return

    # Voice — Pointing ("open this tab", "focus that window")
    # Must run BEFORE app-launch so "open this tab" doesn't get caught by the
    # generic open route. Fires only one async task — no background load.
    if _POINTING_RE.search(text):
        asyncio.create_task(_focus_pointed_window())
        return

    # Voice — App launch ("open Spotify", "launch VSCode")
    _app_m = _APP_LAUNCH_RE.search(text)
    if _app_m:
        app_key = _app_m.group(1).lower().replace(' ', '')
        try:
            from core.app_controller import app_controller
            from core.authority import ActionRequest
            req = ActionRequest(
                action_type='open_app',
                description=f'Open {app_key}',
                data={'original_text': text.lower()},
            )
            result = await app_controller.open_app(req)
            msg = (result.output if result.success
                   else (result.error or f"Could not open {app_key}, sir."))
            await _send_response("[CORVUS]", msg)
            await _tts(msg)
        except Exception as e:
            await _send_response("[CORVUS]", f"App launch failed, sir: {e}")
        return

    # Voice — Window/tab focus ("switch to Spotify", "show me the YouTube tab")
    _win_m = _FOCUS_WINDOW_RE.search(text)
    if _win_m:
        target = (_win_m.group(1) or _win_m.group(2) or '').strip().lower()
        # Skip obvious panel/voice commands that overlap this regex
        if target and target not in (
            'panel','panels','hud','brain','cortex','wake','sleep',
            'voice','camera','vision','that','this','it','here'
        ):
            asyncio.create_task(_focus_window(target))
            return

    # Voice — Thinking visualization (memory recall pulse)
    if _THINKING_ON_RE.search(text):
        await manager.broadcast({"type": "brain_open", "data": {}})
        await manager.broadcast({"type": "brain_thinking", "data": {"active": True}})
        await _send_response("[CORVUS]", "Showing my thinking, sir.")
        return
    if _THINKING_OFF_RE.search(text):
        await manager.broadcast({"type": "brain_thinking", "data": {"active": False}})
        await _send_response("[CORVUS]", "Thinking visualization off, sir.")
        return

    # Voice — Obsidian Brain open/close
    if _BRAIN_OPEN_RE.search(text):
        await manager.broadcast({"type": "brain_open", "data": {}})
        await _send_response("[CORVUS]", "Initializing neural memory visualization, sir.")
        return
    if _BRAIN_CLOSE_RE.search(text):
        await manager.broadcast({"type": "brain_close", "data": {}})
        await _send_response("[CORVUS]", "Neural brain dismissed, sir.")
        return

    # Silently feed transcript into writing style engine (background, no await chain)
    if len(text.split()) >= 5:
        asyncio.create_task(style_engine.ingest_transcript(text))

    # Authority voice intercept — check for pending action confirmations first
    intercept = authority.intercept_voice(text)
    if intercept == 'confirm':
        result = await authority.confirm()
        if result:
            action_text = result.output or result.description
            await _send_response("[CORVUS]", action_text)
            if result.data.get('screenshot'):
                await manager.broadcast({
                    "type": "browser_action",
                    "data": {"screenshot_b64": result.data['screenshot'], "success": True},
                })
        return
    elif intercept == 'cancel':
        authority.cancel()
        await _send_response("[CORVUS]", "Action cancelled, sir.")
        await manager.broadcast({"type": "action_cancelled", "data": {}})
        return

    # Handle pending boost approval via voice
    if boost.pending:
        text_lower = text.lower().strip()
        affirmatives = {"yes", "yeah", "yep", "sure", "go ahead", "proceed", "confirm", "ok", "okay", "do it", "approved"}
        negatives = {"no", "nope", "cancel", "deny", "stop", "don't", "negative"}
        if any(a in text_lower for a in affirmatives):
            await boost.approve()
            return
        if any(n in text_lower for n in negatives):
            await boost.deny()
            await _log_activity("system", "Cloud boost denied")
            return

    await manager.send_status("processing", "Thinking...")

    # Emergency mode — skip LLM, tell user to wait
    if perf_governor.is_emergency:
        await _send_response(text, "System under heavy load — pausing AI inference. Please wait a moment, sir.")
        return

    # Detect rejection of last design change
    text_lower = text.lower()
    rejection_phrases = [
        'undo that', 'revert that', "that's wrong", "that's not right",
        "change it back", "that's bad", "i don't like", "not what i wanted",
        "that looks bad", "try again", "redo that", "no that",
    ]
    if any(p in text_lower for p in rejection_phrases):
        design_memory.record_rejection(text, feedback=text)
        design_intelligence.record_rejection(text)
        await _log_activity("system", f"Design preference recorded: rejected last change")

    # Detect explicit design rules
    always_patterns = [
        'always ', 'never ', 'i want you to always', 'make sure you never',
        'from now on always', 'from now on never',
    ]
    if any(p in text_lower for p in always_patterns):
        design_memory.add_explicit_rule(text.strip())
        if 'never' in text_lower:
            design_intelligence.add_explicit_rejection(text.strip())
        else:
            design_intelligence.add_explicit_rule(text.strip())
        await _log_activity("system", f"Design rule saved: {text[:80]}")

    # ── Quick Obsidian Capture ────────────────────────────────────────────────
    note_match = re.match(r'^(?:note|capture|remember|save)[:\s]+(.+)', text_lower)
    if note_match:
        note_text = text[note_match.start(1):].strip()
        asyncio.create_task(_quick_obsidian_capture(note_text))
        await _send_response("[CORVUS]", f"Noted, sir. Saved to Obsidian.")
        return

    # ── Color picker ─────────────────────────────────────────────────────────
    if any(p in text_lower for p in ['what color is', 'what colour is', 'pick the color', 'identify this color']):
        frame = vision.get_current_frame()
        if frame:
            asyncio.create_task(_identify_color(frame))
        else:
            await _send_response("[CORVUS]", "No camera frame available, sir.")
        return

    # ── Second Brain search ───────────────────────────────────────────────────
    search_match = re.match(r'^(?:find|search for|look up|what do i know about|recall)\s+(.+)', text_lower)
    if search_match:
        query = text[search_match.start(1):].strip()
        asyncio.create_task(_second_brain_search(query))
        return

    # ── Workflow recorder ─────────────────────────────────────────────────────
    if 'record workflow' in text_lower or 'start recording workflow' in text_lower:
        reply = workflow_recorder.start_recording()
        await manager.broadcast({"type": "workflow_state", "data": {"recording": True, "steps": 0}})
        await _send_response("[CORVUS]", reply)
        return
    save_wf_match = re.match(r'save (?:workflow |this )?(?:as )?["\']?(.+?)["\']?$', text_lower)
    if save_wf_match and workflow_recorder.is_recording:
        name = save_wf_match.group(1).strip()
        reply = workflow_recorder.save_workflow(name)
        await manager.broadcast({"type": "workflow_state", "data": {"recording": False, "steps": 0, "saved": name}})
        await _send_response("[CORVUS]", reply)
        return
    if ('stop recording' in text_lower or 'cancel recording' in text_lower) and workflow_recorder.is_recording:
        reply = workflow_recorder.cancel_recording()
        await manager.broadcast({"type": "workflow_state", "data": {"recording": False}})
        await _send_response("[CORVUS]", reply)
        return
    replay_match = re.match(r'replay (?:workflow )?["\']?(.+?)["\']?$', text_lower)
    if replay_match:
        name = replay_match.group(1).strip()
        asyncio.create_task(_replay_workflow(name))
        return

    # ── Weekly productivity report ────────────────────────────────────────────
    if 'productivity report' in text_lower or 'weekly report' in text_lower:
        asyncio.create_task(_generate_productivity_report())
        return

    # ── Window / monitor control ──────────────────────────────────────────────
    _MOVE_MON_RE = re.compile(
        r'\b(move|send|throw|put|shift)\b.{0,30}\b(second|2nd|monitor\s*2|other|left)\b'
        r'|\b(second|2nd)\s+monitor\b'
        r'|\bmove.*tab.*monitor\b|\bmove.*window.*monitor\b',
        re.I,
    )
    if _MOVE_MON_RE.search(text):
        asyncio.create_task(_move_window_to_monitor(text))
        return

    # ── Local command dispatch — zero LLM calls ───────────────────────────────
    _dispatched = await _try_local_dispatch(text)
    if _dispatched:
        return

    # ── Browser agent — any web/browser intent routes to Playwright ───────────
    if _BROWSER_INTENT_RE.search(text_lower):
        asyncio.create_task(_browser_agent(text))
        return

    # Check if there's a pointed element to include as context
    element = pointer.last_element if pointer.finger_position else None

    # Detect coding intent before routing
    intent = detect_intent(text)
    if intent in ("code", "build", "critique") and element:
        await manager.broadcast({
            "type": "status",
            "data": {"state": "analyzing", "message": f"Coding: {intent}..."},
        })

    # Skip expensive memory search under load — perf_governor gates it
    if perf_governor.is_hot:
        mem_context = ""
    else:
        mem_context = await memory.build_memory_context(text)
    augmented = f"{text}\n\n{mem_context}" if mem_context else text

    await _stream_response(text, augmented, element)

    # If it was a coding operation, broadcast the change details
    if intent in ("code", "build") and file_ops.workspace:
        # Re-run to get structured result for frontend display
        asyncio.create_task(_broadcast_code_changes(text, element))


async def _move_window_to_monitor(text: str):
    """Move the foreground window to the second monitor."""
    await manager.send_status("analyzing", "Moving window...")
    try:
        import win32gui
        import win32con

        # Determine target monitor from text
        text_lower = text.lower()
        if any(w in text_lower for w in ('first', '1st', 'primary', 'main', 'back')):
            mon_idx = 0
        else:
            mon_idx = 1  # default: second monitor

        # Use mss to get monitor geometries
        import mss
        with mss.mss() as sct:
            monitors = sct.monitors  # index 0 = all, 1+ = individual
            if mon_idx + 1 >= len(monitors):
                await _send_response("[CORVUS]", f"Monitor {mon_idx + 1} not found — only {len(monitors) - 1} monitors detected.")
                return
            mon = monitors[mon_idx + 1]

        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd)

        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetWindowPos(
            hwnd, win32con.HWND_TOP,
            mon['left'], mon['top'], mon['width'], mon['height'],
            win32con.SWP_SHOWWINDOW,
        )
        reply = f"Window '{title[:40]}' moved to monitor {mon_idx + 1} ({mon['width']}×{mon['height']})."
    except ImportError:
        reply = "Window control requires pywin32. Run: pip install pywin32"
    except Exception as e:
        reply = f"Move failed: {e}"

    await _send_response("[CORVUS]", reply)
    audio_bytes = await _tts(reply)
    if audio_bytes:
        await manager.broadcast({"type": "audio", "data": audio_to_base64(audio_bytes)})


async def _handle_sleep():
    await manager.send_status("idle")
    await _log_activity("system", "CORVUS standing by")


# ── Screen reading ────────────────────────────────────────────────────────────

_screen_read_running = False
_last_screen_read = 0.0
_SCREEN_READ_COOLDOWN = 30.0  # never stack screen analyses


async def _handle_screen_read(monitor_index: int = 0):
    global _screen_read_running, _last_screen_read
    import time as _time
    now = _time.time()
    if _screen_read_running or now - _last_screen_read < _SCREEN_READ_COOLDOWN:
        return
    _screen_read_running = True
    _last_screen_read = now
    try:
        ctx = await screen.analyze(monitor_index)
        if ctx:
            await manager.broadcast({"type": "screen_context", "data": ctx})
            await _log_activity(
                "analysis",
                f"Screen: {ctx.get('active_app', '?')} — {ctx.get('current_task', '')}",
            )
            intent_engine.observe_screen(ctx)
            intent_engine.infer()
            asyncio.create_task(video_intel.process_screen_context(ctx))
            try:
                screen_text = " ".join(filter(None, [
                    ctx.get("active_app", ""),
                    ctx.get("current_task", ""),
                    ctx.get("content_summary", ""),
                ]))
                if screen_text.strip():
                    asyncio.create_task(asyncio.to_thread(neural_cortex.observe, screen_text, "screen"))
            except Exception:
                pass
            asyncio.create_task(memory.store(
                f"Screen content: {ctx.get('content_summary', '')}",
                "screen",
                {"app": ctx.get("active_app", "")},
            ))
        await manager.send_status("idle")
    finally:
        _screen_read_running = False


# ── Alert callback ────────────────────────────────────────────────────────────

async def _quick_obsidian_capture(text: str):
    """Save a quick note to Obsidian."""
    if not hasattr(vault, 'vault') or not vault.vault:
        return
    quick_dir = vault.vault / 'QuickCapture'
    quick_dir.mkdir(parents=True, exist_ok=True)
    from datetime import datetime
    filename = f"{datetime.now().strftime('%Y-%m-%d %H-%M-%S')} — Quick Note.md"
    content = f"# Quick Note\n{datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n{text}\n\n#quick-capture"
    (quick_dir / filename).write_text(content, encoding='utf-8')
    await _log_activity("system", f"Quick note captured: {text[:60]}")


async def _identify_color(frame_b64: str):
    """Use vision to identify color at center of frame."""
    result = await router.vision(
        frame_b64,
        "What is the dominant color in this image? Give the hex code and a short descriptive name. Be precise."
    )
    await _send_response("[CORVUS Color]", result)
    await manager.broadcast({"type": "color_identified", "data": {"result": result}})


async def _capture_screen_region(ws, monitor_idx: int, x_pct: float, y_pct: float, w_pct: float, h_pct: float):
    """Capture a screen region by percentage coordinates and analyze it with vision."""
    import base64
    import io
    try:
        import mss
        from PIL import Image
    except ImportError:
        await ws.send_json({"type": "region_captured", "data": {
            "image": "", "analysis": "Install mss and Pillow: pip install mss Pillow", "error": True,
        }})
        return

    try:
        with mss.mss() as sct:
            monitors = sct.monitors
            mon = monitors[monitor_idx + 1] if monitor_idx + 1 < len(monitors) else monitors[1]
            x = mon["left"] + int(mon["width"] * x_pct)
            y = mon["top"] + int(mon["height"] * y_pct)
            w = max(50, int(mon["width"] * w_pct))
            h = max(50, int(mon["height"] * h_pct))
            raw = sct.grab({"top": y, "left": x, "width": w, "height": h})
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88)
            b64 = base64.b64encode(buf.getvalue()).decode()

        analysis = ""
        if llm_vision:
            analysis = await llm_vision(
                "Identify this UI element precisely. What is it, what does it say, what's its purpose? "
                "Be specific: 'a blue button labeled Submit', 'a text input placeholder Email address', etc. "
                "One sentence.",
                b64,
            )

        await ws.send_json({"type": "region_captured", "data": {
            "image": b64, "analysis": analysis,
            "coords": {"x_pct": x_pct, "y_pct": y_pct, "w_pct": w_pct, "h_pct": h_pct},
        }})

    except Exception as e:
        print(f"[Targeting] Region capture error: {e}")
        await ws.send_json({"type": "region_captured", "data": {
            "image": "", "analysis": f"Capture failed: {e}", "error": True,
        }})


async def _second_brain_search(query: str):
    """Search across all CORVUS knowledge sources."""
    await manager.send_status("processing", f"Searching: {query[:40]}...")
    result = await second_brain.search_with_synthesis(query)
    await manager.broadcast({"type": "second_brain_result", "data": {"query": query, **result}})
    synthesis = result.get('synthesis', '')
    if synthesis:
        await _send_response("[CORVUS Search]", synthesis)
    await manager.send_status("idle")


async def _replay_workflow(name: str):
    """Replay a saved workflow."""
    await manager.send_status("processing", f"Replaying: {name}...")
    await _send_response("[CORVUS]", f"Replaying workflow '{name}', sir.")
    result = await workflow_recorder.replay(name)
    await manager.broadcast({"type": "workflow_result", "data": result})
    if result['success']:
        await _send_response("[CORVUS]", f"Workflow complete — {result['steps_run']} steps executed.")
    else:
        errors = '; '.join(e['error'] for e in result.get('errors', [])[:2])
        await _send_response("[CORVUS]", f"Workflow partially failed: {errors}")
    await manager.send_status("idle")


async def _generate_productivity_report():
    await manager.send_status("processing", "Generating productivity report...")
    summary = await productivity.generate_weekly_report()
    await manager.broadcast({"type": "productivity_report", "data": {"summary": summary}})
    await _send_response("[CORVUS Analytics]", f"Weekly report generated. {summary[:100]}...")
    await manager.send_status("idle")


async def _broadcast_code_changes(user_input: str, element=None):
    """Run the coder and broadcast structured change result to frontend."""
    result = await coder.edit(user_input, element)
    if result.get("applied") or result.get("new_files"):
        await manager.broadcast({
            "type": "code_change",
            "data": result,
        })


async def _handle_alert(alert: dict):
    await manager.broadcast({"type": "alert", "data": alert})
    reply = alert["message"]
    await _send_response("[CORVUS]", reply)
    asyncio.create_task(vault.log_observation(reply, "alert"))


# ── Response sender ───────────────────────────────────────────────────────────

async def _stream_response(user_input: str, augmented: str, pointer_element=None):
    """
    Stream brain response sentence-by-sentence, speaking each sentence as it
    arrives instead of waiting for the full reply before starting TTS.
    """
    await manager.send_status("processing", "Thinking...")
    msg_id   = str(uuid.uuid4())
    full_reply = ""
    sentences_done = 0

    # TTS playback is sequential — use a queue so sentences don't overlap
    tts_queue: asyncio.Queue = asyncio.Queue()

    async def _tts_worker():
        while True:
            sentence = await tts_queue.get()
            if sentence is None:    # sentinel
                break
            try:
                audio = await _tts(sentence)
                if audio:
                    # Broadcast audio chunk for this sentence
                    await manager.broadcast({
                        "type": "response",
                        "data": {
                            "id":        msg_id,
                            "role":      "corvus",
                            "content":   full_reply,
                            "timestamp": datetime.now().isoformat(),
                            "audioB64":  audio_to_base64(audio),
                        },
                    })
            except Exception as e:
                print(f"[CORVUS WS] TTS sentence error: {e}")
            finally:
                tts_queue.task_done()

    tts_task = asyncio.create_task(_tts_worker())

    # Show the brain "thinking" while CORVUS is actively recalling + composing
    await manager.broadcast({"type": "brain_thinking", "data": {"active": True}})

    try:
        async for sentence in brain.process_stream(augmented, pointer_element=pointer_element):
            if not sentence:
                continue
            full_reply += (" " if full_reply else "") + sentence
            sentences_done += 1

            # Broadcast text update immediately (before TTS)
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id":        msg_id,
                    "role":      "corvus",
                    "content":   full_reply,
                    "timestamp": datetime.now().isoformat(),
                },
            })
            if sentences_done == 1:
                await manager.send_status("speaking")

            # Queue sentence for TTS (non-blocking — TTS worker plays in order)
            await tts_queue.put(sentence)

    except Exception as e:
        print(f"[CORVUS WS] Stream error: {e}")
        if not full_reply:
            full_reply = "Sorry, I encountered an error processing that, sir."
            await manager.broadcast({
                "type": "response",
                "data": {"id": msg_id, "role": "corvus", "content": full_reply,
                         "timestamp": datetime.now().isoformat()},
            })

    # Signal TTS worker to finish and wait for it
    await tts_queue.put(None)
    await tts_task

    # Stop the thinking pulse once the answer is fully composed
    await manager.broadcast({"type": "brain_thinking", "data": {"active": False}})

    if full_reply:
        try:
            from core.intent_buffer import intent_buffer
            intent_buffer.push_assistant_reply(full_reply)
        except Exception:
            pass

    await manager.send_status("idle")


async def _send_response(user_input: str, reply: str):
    await manager.send_status("speaking")
    msg_id = str(uuid.uuid4())

    await manager.broadcast({
        "type": "response",
        "data": {
            "id": msg_id,
            "role": "corvus",
            "content": reply,
            "timestamp": datetime.now().isoformat(),
        },
    })

    try:
        from core.intent_buffer import intent_buffer
        intent_buffer.push_assistant_reply(reply)
    except Exception:
        pass

    try:
        audio_bytes = await _tts(reply)
        if audio_bytes:
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id": msg_id,
                    "role": "corvus",
                    "content": reply,
                    "timestamp": datetime.now().isoformat(),
                    "audioB64": audio_to_base64(audio_bytes),
                },
            })
    except Exception as e:
        print(f"[CORVUS WS] TTS error: {e}")

    await manager.send_status("idle")


async def _log_activity(entry_type: str, content: str, metadata: dict = None):
    await manager.broadcast({
        "type": "activity",
        "data": {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now().isoformat(),
            "type": entry_type,
            "content": content,
            "metadata": metadata or {},
        },
    })


# ── Subsystem startup ─────────────────────────────────────────────────────────

async def _on_boost_request(reason: str):
    """CORVUS asks user for permission to use cloud AI."""
    await manager.broadcast({
        "type": "cloud_boost_request",
        "data": {"reason": reason},
    })
    await _log_activity("system", f"Cloud boost requested: {reason}")
    # CORVUS speaks the request
    try:
        audio_bytes = await _tts(
            f"This task would benefit from cloud boost, sir. {reason}. Shall I proceed?"
        )
        if audio_bytes:
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id": "boost-request",
                    "role": "corvus",
                    "content": f"Cloud boost requested: {reason}. Say 'yes' or click approve to proceed.",
                    "timestamp": datetime.now().isoformat(),
                    "audioB64": audio_to_base64(audio_bytes),
                },
            })
    except Exception:
        pass


async def _on_boost_activate(seconds: int):
    """Boost approved — update HUD and log."""
    minutes = seconds // 60
    await manager.broadcast({
        "type": "cloud_boost_active",
        "data": {"seconds_remaining": seconds, "minutes": minutes},
    })
    await _log_activity("system", f"Cloud boost active — {minutes} minutes remaining")
    try:
        audio_bytes = await _tts(f"Cloud boost active, sir. You have {minutes} minutes.")
        if audio_bytes:
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id": "boost-activate",
                    "role": "corvus",
                    "content": f"Cloud boost active — {minutes} minutes of cloud AI access granted.",
                    "timestamp": datetime.now().isoformat(),
                    "audioB64": audio_to_base64(audio_bytes),
                },
            })
    except Exception:
        pass


async def _on_boost_warning(seconds: int):
    """One minute warning before boost expires."""
    await manager.broadcast({
        "type": "cloud_boost_warning",
        "data": {"seconds_remaining": seconds},
    })
    await _log_activity("system", "Cloud boost expiring in 1 minute")
    try:
        audio_bytes = await _tts("Cloud boost ending in one minute, sir.")
        if audio_bytes:
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id": "boost-warning",
                    "role": "corvus",
                    "content": "Cloud boost ending in one minute, sir.",
                    "timestamp": datetime.now().isoformat(),
                    "audioB64": audio_to_base64(audio_bytes),
                },
            })
    except Exception:
        pass


async def _on_boost_expire():
    """Boost expired — restore local mode."""
    await manager.broadcast({"type": "cloud_boost_expired", "data": {}})
    await _log_activity("system", "Cloud boost expired — local AI restored")
    try:
        audio_bytes = await _tts("Cloud boost session has ended, sir. Returning to local processing.")
        if audio_bytes:
            await manager.broadcast({
                "type": "response",
                "data": {
                    "id": "boost-expired",
                    "role": "corvus",
                    "content": "Cloud boost expired. Back to local AI, sir.",
                    "timestamp": datetime.now().isoformat(),
                    "audioB64": audio_to_base64(audio_bytes),
                },
            })
    except Exception:
        pass


async def _prewarm_llm():
    """Fire a 1-token request at startup so the model is loaded and ready."""
    await asyncio.sleep(3)   # let other subsystems start first
    from core.router import router
    await router.prewarm()


def start_subsystems():
    print("[CORVUS] Starting subsystems...")
    try:
        boost.set_callbacks(
            on_request=_on_boost_request,
            on_activate=_on_boost_activate,
            on_warning=_on_boost_warning,
            on_expire=_on_boost_expire,
        )
        vision.set_callbacks(
            on_frame=_handle_vision_frame,
            on_analysis=_handle_vision_analysis,
            on_gesture=_handle_gesture,
            on_landmarks=_handle_landmarks,
        )
        async def _handle_partial_transcript(text: str):
            await manager.broadcast({"type": "partial_transcript", "data": {"text": text}})

        voice_in.set_callbacks(
            on_wake=_handle_wake,
            on_transcript=_handle_transcript,
            on_sleep=_handle_sleep,
        )
        voice_in.set_partial_transcript_callback(_handle_partial_transcript)
        alerts.set_callback(_handle_alert)
        print("[CORVUS] Callbacks wired")

        asyncio.create_task(vision.run())
        asyncio.create_task(voice_in.run())
        asyncio.create_task(alerts.run())
        asyncio.create_task(_proactive_observation_loop())
        asyncio.create_task(_memory_init())
        print("[CORVUS] Core tasks launched")

        screen._init()
    except Exception as e:
        print(f"[CORVUS] start_subsystems ERROR: {e}")
        import traceback
        traceback.print_exc()

    # Wire meeting + scanner to vault dir if available
    if hasattr(vault, 'vault') and vault.vault:
        meeting._meetings_dir = vault.vault / 'Meetings'
        meeting._meetings_dir.mkdir(parents=True, exist_ok=True)
        scanner._scans_dir = vault.vault / 'Scans'
        scanner._scans_dir.mkdir(parents=True, exist_ok=True)
        style_engine._docs_dir = vault.vault / 'StyleSamples'
        style_engine._docs_dir.mkdir(parents=True, exist_ok=True)

    # Inject LLM into integrations that need it
    async def _llm_call(prompt: str) -> str:
        return await router.complete(prompt)

    async def _vision_call(image_b64: str, prompt: str) -> str:
        return await router.vision(image_b64, prompt)

    meeting.set_llm(_llm_call)
    scanner.set_vision(_vision_call)
    style_engine.set_llm(_llm_call)
    bg_agents.set_llm(_llm_call)
    email_handler.set_llm(_llm_call)
    email_handler.set_style_engine(style_engine)
    web_reader.set_llm(_llm_call)
    music_theory.set_llm(_llm_call)
    music_theory.set_vision(_vision_call)
    if hasattr(vault, 'vault') and vault.vault:
        physical_study.set_vault(vault.vault)
        music_theory.set_vault(vault.vault)
    physical_study.set_llm(_llm_call)
    design_intelligence.set_llm(_llm_call)
    design_intelligence.set_vision(_vision_call)
    if file_ops.workspace:
        design_intelligence.set_workspace(file_ops.workspace)

    # New subsystems
    clipboard_monitor.set_llm(_llm_call)
    video_intel.set_llm(_llm_call)
    productivity.set_llm(_llm_call)
    second_brain.set_memory(memory)
    second_brain.set_llm(_llm_call)
    workflow_recorder.set_speak(speak)

    # STDP Neural Cortex — seed with LLM for synthesis
    neural_cortex.set_llm(_llm_call)

    # Obsidian Brain — background vault indexer
    try:
        from core.obsidian_brain import obsidian_brain as _obsidian_brain
        _obsidian_brain.set_broadcast(manager.broadcast)
        asyncio.create_task(_obsidian_brain.start())
        print("[CORVUS] Obsidian Brain indexer started")
    except Exception as e:
        print(f"[CORVUS] Obsidian Brain start error: {e}")

    # Air mouse — wire callback + action notifications
    try:
        from core.air_mouse import air_mouse as _air_mouse
        vision.set_air_mouse_callback(_handle_air_mouse_state)

        def _on_air_action(action_type: str, data: dict):
            asyncio.create_task(manager.broadcast({
                "type": "air_mouse_action",
                "data": {"action": action_type, **data},
            }))

        _air_mouse.set_action_callback(_on_air_action)
        print("[CORVUS] Air mouse wired")
    except Exception as e:
        print(f"[CORVUS] Air mouse wire error: {e}")

    # Gaze tracker — wire callback
    try:
        _gaze_broadcast_t = [0.0]

        async def _handle_gaze_state(state):
            now = time.time()
            if now - _gaze_broadcast_t[0] < 0.2:  # max 5Hz to frontend
                return
            _gaze_broadcast_t[0] = now
            await manager.broadcast({
                "type": "gaze_state",
                "data": {
                    "active": state.active,
                    "calibrated": state.calibrated,
                    "gaze_x": round(state.gaze_x, 3),
                    "gaze_y": round(state.gaze_y, 3),
                    "zone": state.zone,
                    "zone_name": state.zone_name,
                    "confidence": round(state.confidence, 2),
                },
            })

        vision.set_gaze_callback(_handle_gaze_state)
        print("[CORVUS] Gaze tracker wired")
    except Exception as e:
        print(f"[CORVUS] Gaze tracker wire error: {e}")

    async def _handle_camera_status(available: bool):
        await manager.broadcast({
            "type": "camera_status",
            "data": {"available": available},
        })

    vision.set_camera_status_callback(_handle_camera_status)

    # Periodic neural broadcast (every 30s — keeps NeuralWeb live)
    async def _neural_broadcast_loop():
        while True:
            await asyncio.sleep(30)
            try:
                nodes = neural_cortex.get_neural_nodes_for_ui(60)
                if nodes:
                    await manager.broadcast({"type": "neural_update", "data": {"nodes": nodes}})
            except Exception:
                pass

    asyncio.create_task(_neural_broadcast_loop())

    if hasattr(vault, 'vault') and vault.vault:
        video_intel.set_vault(vault.vault)
        productivity.set_vault(vault.vault)

    if file_ops.workspace:
        second_brain.set_workspace(file_ops.workspace)

    # Intent engine — broadcast state changes
    async def _on_cognitive_state_change(plan):
        await manager.broadcast({
            "type": "cognitive_state",
            "data": intent_engine.get_state_summary(),
        })
        temporal_memory.record_cognitive_state(plan.state.value, plan.why)
        # Adapt meeting interruption suppression
        if plan.state == CognitiveState.MEETING:
            intent_engine.observe_subsystem(meeting_active=True)

    intent_engine.set_on_state_change(_on_cognitive_state_change)

    # Background agents
    async def _on_bg_finding(finding):
        # Only surface if alert suppression allows it
        if not intent_engine.plan.interrupt_allowed and finding.priority == 'low':
            return
        await manager.broadcast({
            "type": "alert",
            "data": {
                "id": f"bg-{finding.agent}-{int(time.time())}",
                "message": f"[{finding.agent.upper()}] {finding.title}: {finding.detail}",
                "priority": finding.priority,
                "timestamp": datetime.now().isoformat(),
            },
        })

    bg_agents.set_callbacks(on_finding=_on_bg_finding)
    bg_agents.start(workspace=file_ops.workspace)

    # System monitor alerts
    async def _on_sys_alert(msg: str):
        await _handle_alert({
            "id": f"sys-{int(time.time())}",
            "message": msg,
            "priority": "medium",
            "timestamp": datetime.now().isoformat(),
        })

    async def _on_sys_stats(snap):
        await manager.broadcast({"type": "system_stats", "data": {
            "cpu":        snap.cpu_percent,
            "ram":        snap.ram_percent,
            "gpu":        snap.gpu_percent,
            "gpu_mem":    snap.gpu_memory_percent,
            "gpu_mem_gb": snap.gpu_memory_used_gb,
            "gpu_temp":   snap.gpu_temp_c,
            "gpu_name":   snap.gpu_name,
            "summary":    snap.summary(),
            "perf_mode":  str(perf_governor.mode),
            "llm_model":  settings.local_model,
        }})

    system_monitor.set_callbacks(on_update=_on_sys_stats, on_alert=_on_sys_alert)
    asyncio.create_task(system_monitor.run())

    # Performance governor — runs alongside system monitor, adjusts operational mode
    async def _on_perf_mode_change(mode_str: str):
        await manager.broadcast({"type": "perf_mode", "data": {"mode": mode_str}})
        await _log_activity("system", f"Performance mode: {mode_str}")

    perf_governor.set_mode_change_callback(_on_perf_mode_change)
    asyncio.create_task(perf_governor.run())

    # Pre-warm LLM so first response has no cold-start delay
    asyncio.create_task(_prewarm_llm())

    # Authority system callbacks
    async def _on_action_request(action: ActionRequest):
        await manager.broadcast({
            "type": "action_request",
            "data": action.to_dict(),
        })
        # Speak the confirmation prompt
        try:
            audio_bytes = await _tts(action.confirmation_prompt())
            if audio_bytes:
                await manager.broadcast({
                    "type": "response",
                    "data": {
                        "id": f"auth-{int(time.time())}",
                        "role": "corvus",
                        "content": action.confirmation_prompt(),
                        "timestamp": datetime.now().isoformat(),
                        "audioB64": audio_to_base64(audio_bytes),
                    },
                })
        except Exception:
            pass

    async def _on_action_executed(result: ActionResult):
        await manager.broadcast({"type": "action_result", "data": result.to_dict()})
        await _log_activity("system", f"Action executed: {result.description}")
        if result.data.get('screenshot'):
            await manager.broadcast({
                "type": "browser_action",
                "data": {"screenshot_b64": result.data['screenshot'], "success": result.success},
            })

    async def _on_action_timeout():
        await manager.broadcast({"type": "action_timeout", "data": {}})
        await _log_activity("system", "Action confirmation timed out — cancelled")
        try:
            audio_bytes = await _tts("Action timed out, sir. Cancelled.")
            if audio_bytes:
                await manager.broadcast({
                    "type": "response",
                    "data": {
                        "id": f"auth-timeout-{int(time.time())}",
                        "role": "corvus",
                        "content": "Action confirmation timed out. Cancelled.",
                        "timestamp": datetime.now().isoformat(),
                        "audioB64": audio_to_base64(audio_bytes),
                    },
                })
        except Exception:
            pass

    authority.set_callbacks(
        on_request=_on_action_request,
        on_executed=_on_action_executed,
        on_timeout=_on_action_timeout,
    )

    # Gesture learner callbacks
    async def _on_learned_gesture(command: str, confidence: float):
        await manager.broadcast({
            "type": "gesture",
            "data": {"gesture": "custom", "action": command, "confidence": confidence, "timestamp": datetime.now().isoformat()},
        })
        await _log_activity("system", f"Custom gesture triggered: {command} ({confidence:.0%})")
        # Route the command through the brain
        reply = await brain.process(command)
        await _send_response(f"[gesture: {command}]", reply)

    async def _on_training_update(update: dict):
        await manager.broadcast({"type": "gesture_training_state", "data": update})

    gesture_learner.set_callbacks(
        on_gesture=_on_learned_gesture,
        on_training_update=_on_training_update,
    )

    # Physical study mode callbacks
    async def _on_enter_physical(data: dict):
        await manager.broadcast({"type": "study_mode_enter", "data": data})
        await _log_activity("system", "CORVUS: Physical study mode activated")
        try:
            audio_bytes = await _tts("Physical study mode active, sir. I'll assist quietly.")
            if audio_bytes:
                await manager.broadcast({
                    "type": "response",
                    "data": {
                        "id": f"study-enter-{int(time.time())}",
                        "role": "corvus",
                        "content": "Physical study mode active, sir.",
                        "timestamp": datetime.now().isoformat(),
                        "audioB64": audio_to_base64(audio_bytes),
                    },
                })
        except Exception:
            pass

    async def _on_exit_physical(data: dict):
        await manager.broadcast({"type": "study_mode_exit", "data": data})
        await _log_activity("system", f"Physical study ended — {data.get('duration_minutes', 0):.1f} min")

    async def _on_packet_detected(packet: dict):
        await manager.broadcast({"type": "study_packet", "data": packet})
        music_theory.record_packet(packet.get('name', ''))
        await _log_activity("system", f"Study packet detected: {packet.get('name', 'unknown')}")

    async def _on_ocr_assist(text: str):
        await manager.broadcast({
            "type": "study_assist",
            "data": {"text": text, "timestamp": datetime.now().isoformat()},
        })

    physical_study.set_callbacks(
        on_enter=_on_enter_physical,
        on_exit=_on_exit_physical,
        on_packet_detected=_on_packet_detected,
        on_ocr_assist=_on_ocr_assist,
    )

    # Clipboard monitor callback
    async def _on_clipboard_event(event):
        await manager.broadcast({
            "type": "clipboard_event",
            "data": {
                "content_type": event.content_type,
                "summary": event.summary,
                "action_hint": event.action_hint,
                "content": event.content[:200],
                "metadata": event.metadata,
            },
        })
        if event.content_type in ('github_issue', 'github_pr'):
            await _log_activity("system", f"Clipboard: GitHub {event.content_type} — {event.summary[:60]}")
        elif event.content_type == 'code':
            await _log_activity("analysis", f"Clipboard: {event.summary[:80]}")

    clipboard_monitor.set_callback(_on_clipboard_event)
    asyncio.create_task(clipboard_monitor.run())

    # Video intelligence callback
    async def _on_video_note(note):
        await manager.broadcast({
            "type": "video_note_ready",
            "data": {
                "video_id": note.video_id,
                "title": note.title,
                "summary": note.summary,
                "key_concepts": note.key_concepts[:5],
                "obsidian_path": note.obsidian_path,
            },
        })
        await _log_activity("analysis", f"Video notes captured: {note.title[:60]}")
        try:
            audio_bytes = await _tts(f"I've captured notes from '{note.title[:40]}', sir.")
            if audio_bytes:
                await manager.broadcast({
                    "type": "response",
                    "data": {
                        "id": f"video-{int(time.time())}",
                        "role": "corvus",
                        "content": f"Video notes saved: {note.title}",
                        "timestamp": datetime.now().isoformat(),
                        "audioB64": audio_to_base64(audio_bytes),
                    },
                })
        except Exception:
            pass

    video_intel.set_callback(_on_video_note)

    # Feed productivity analytics from existing events
    # (cognitive state changes and posture already emitted — hook them here)
    _orig_cognitive_change = None

    # Record session start
    temporal_memory.record_session_start(file_ops.workspace or '')

    # Terminal workspace follows file_ops workspace
    if file_ops.workspace:
        terminal.set_workspace(file_ops.workspace)

    # Ambient Genius — background cognition during idle
    try:
        from core.ambient_genius import ambient_genius
        ambient_genius.set_broadcast(manager.broadcast)
        asyncio.create_task(ambient_genius.start())
        print("[CORVUS] Ambient Genius online")
    except Exception as e:
        print(f"[CORVUS] Ambient Genius error: {e}")

    # Gaze tracker — FaceMesh iris (optional, graceful if mediapipe missing)
    try:
        from core.gaze_tracker import gaze_tracker
        gaze_tracker.start()
    except Exception as e:
        print(f"[CORVUS] Gaze tracker init: {e}")

    # Watchdog — health monitor + adaptive throttling
    try:
        from core.watchdog import watchdog
        watchdog.set_broadcast(manager.broadcast)
        def _apply_vision_interval(interval: int):
            # No-op: timed vision analysis is disabled (vision_interval=0).
            # The frame pipeline must NEVER be stopped by the watchdog.
            pass
        watchdog.set_vision_interval_fn(_apply_vision_interval)
        asyncio.create_task(watchdog.start())
        print("[CORVUS] Watchdog online")
    except Exception as e:
        print(f"[CORVUS] Watchdog error: {e}")

    # Voice personality — periodic tick for time-of-day adaptation
    try:
        from core.voice_personality import voice_personality
        async def _personality_tick():
            while True:
                await asyncio.sleep(60)
                voice_personality.tick()
        asyncio.create_task(_personality_tick())
    except Exception:
        pass

    print("[CORVUS] All subsystems online")


async def _memory_init():
    """Pre-warm the vector memory store."""
    await asyncio.sleep(2)
    memory._init()
    if memory._ready:
        await _log_activity("system", f"Vector memory online — {memory.count} entries")


async def _proactive_observation_loop():
    """Every 5 minutes, CORVUS may offer an unsolicited observation."""
    await asyncio.sleep(300)
    while True:
        try:
            obs = await brain.generate_proactive_observation()
            if obs:
                await _send_response("[proactive]", obs)
        except Exception as e:
            print(f"[CORVUS] Proactive observation error: {e}")
        await asyncio.sleep(300)


# ── WebSocket handler ─────────────────────────────────────────────────────────

async def handle_websocket(ws: WebSocket):
    await manager.connect(ws)
    await vault.log_system_event("CORVUS UI connected")
    await manager.send_status("idle", "CORVUS online")
    await manager.broadcast({"type": "neural_update", "data": {"nodes": brain.neural_nodes}})

    await _log_activity("system", "CORVUS systems online")

    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")
            data = msg.get("data", {})
            alerts.register_activity()

            if msg_type == "user_input":
                text = data.get("text", "").strip()
                if not text:
                    continue

                mem_context = await memory.build_memory_context(text)
                augmented = f"{text}\n\n{mem_context}" if mem_context else text
                await _stream_response(text, augmented)
                await _log_activity("conversation", f"You: {text[:80]}")

            elif msg_type == "trigger_analysis":
                await manager.send_status("analyzing", "Scanning environment...")
                result = await vision.analyze_now()
                if result:
                    await _handle_vision_analysis(result)

            elif msg_type == "read_screen":
                monitor = data.get("monitor", 0)
                await _handle_screen_read(monitor)

            elif msg_type == "cloud_boost_approve":
                await boost.approve()

            elif msg_type == "cloud_boost_deny":
                await boost.deny()
                await _log_activity("system", "Cloud boost denied by user")

            elif msg_type == "cloud_boost_revoke":
                boost.force_revoke()
                await _log_activity("system", "Cloud boost manually revoked")

            elif msg_type == "set_workspace":
                path = data.get("path", "")
                try:
                    file_ops.set_workspace(path)
                    design_intelligence.set_workspace(path)
                    second_brain.set_workspace(path)
                    files = file_ops.list_files()
                    proj = file_ops.detect_project_type()
                    await manager.broadcast({
                        "type": "workspace",
                        "data": {
                            "path": path,
                            "project_type": proj,
                            "file_count": len(files),
                            "files": files[:50],
                        },
                    })
                    await _log_activity("system", f"Workspace set: {path} ({proj}, {len(files)} files)")
                except Exception as e:
                    await manager.broadcast({
                        "type": "activity",
                        "data": {
                            "id": str(uuid.uuid4()),
                            "timestamp": datetime.now().isoformat(),
                            "type": "system",
                            "content": f"Workspace error: {str(e)}",
                        },
                    })

            elif msg_type == "code_request":
                # Explicit coding request from UI
                intent_text = data.get("intent", "")
                if intent_text:
                    element = pointer.last_element
                    await manager.send_status("processing", "Coding...")
                    result = await coder.edit(intent_text, element)
                    await manager.broadcast({"type": "code_change", "data": result})
                    reply = result.get("summary", "Done.")
                    await _send_response(intent_text, reply)

            elif msg_type == "identify_element":
                # Manual trigger: identify what user is pointing at
                frame = vision.get_current_frame()
                if frame and pointer.finger_position:
                    await _identify_pointed_element()
                else:
                    await manager.broadcast({
                        "type": "activity",
                        "data": {
                            "id": str(uuid.uuid4()),
                            "timestamp": datetime.now().isoformat(),
                            "type": "system",
                            "content": "No pointing gesture detected — hold index finger toward screen",
                        },
                    })

            elif msg_type == "memory_search":
                query = data.get("query", "")
                if query:
                    results = await memory.search(query, n=5)
                    await manager.broadcast({
                        "type": "memory_result",
                        "data": {"query": query, "results": results},
                    })

            elif msg_type == "wake":
                voice_in.wake()
                await _handle_wake()

            elif msg_type == "sleep":
                voice_in.sleep()
                await _handle_sleep()

            # ── Terminal ──────────────────────────────────────────────────────
            elif msg_type == "terminal_run":
                cmd = data.get("command", "").strip()
                confirmed = data.get("confirmed", False)
                if cmd:
                    result = await terminal.run(cmd, confirmed=confirmed)
                    await manager.broadcast({
                        "type": "terminal_result",
                        "data": {
                            "command": result.command,
                            "stdout": result.stdout,
                            "stderr": result.stderr,
                            "returncode": result.returncode,
                            "duration": result.duration,
                            "success": result.success,
                            "requires_confirm": result.requires_confirm,
                            "working_dir": result.working_dir,
                        },
                    })
                    if result.success:
                        await _log_activity("system", f"Terminal: {cmd[:60]} — exit {result.returncode}")
                    temporal_memory.record_terminal(cmd, result.success)
                    friction.record_command_retry(cmd)
                    bg_agents.add_changelog_entry(f"Terminal: {cmd[:60]}")
                    second_brain.feed_terminal(cmd, result.stdout[:200] if result.success else result.stderr[:100])
                    productivity.record_command()
                    # Feed terminal commands into STDP cortex + Cognitive OS
                    try:
                        asyncio.create_task(asyncio.to_thread(neural_cortex.observe, cmd, "terminal"))
                        from core.cognitive_os import cognitive_os
                        cognitive_os.record_terminal_command(cmd)
                        if not result.success:
                            cognitive_os.record_error(result.stderr[:100])
                    except Exception:
                        pass
                    try:
                        from core.intent_buffer import intent_buffer
                        intent_buffer.push_terminal(cmd, result.stdout[:150] if result.success else result.stderr[:100])
                    except Exception:
                        pass
                    if workflow_recorder.is_recording:
                        workflow_recorder.record_terminal(cmd, result.success)
                    # Feed git commits to temporal memory
                    if cmd.startswith('git commit'):
                        temporal_memory.record('git_commit', cmd[:100])

            elif msg_type == "terminal_cancel":
                terminal.cancel_pending()

            # ── Browser Pilot ─────────────────────────────────────────────────
            elif msg_type == "browser_execute":
                intent = data.get("intent", "").strip()
                if intent:
                    await manager.send_status("processing", "Browser pilot...")
                    result = await browser_pilot.execute(intent)
                    await manager.broadcast({
                        "type": "browser_action",
                        "data": {
                            "intent": result.intent,
                            "action_taken": result.action_taken,
                            "url": result.url,
                            "screenshot_b64": result.screenshot_b64,
                            "success": result.success,
                            "error": result.error,
                        },
                    })
                    await _log_activity("system", f"Browser: {result.action_taken}")
                    if workflow_recorder.is_recording:
                        workflow_recorder.record_browser(intent)
                    await manager.send_status("idle")

            elif msg_type == "browser_close":
                await browser_pilot.stop()
                await _log_activity("system", "Browser pilot closed")

            # ── Document Scanner ──────────────────────────────────────────────
            elif msg_type == "scan_document":
                frame = vision.get_current_frame()
                if frame:
                    import base64
                    import numpy as np
                    import cv2
                    raw = base64.b64decode(frame)
                    nparr = np.frombuffer(raw, np.uint8)
                    bgr = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                    if bgr is not None:
                        await manager.send_status("analyzing", "Scanning document...")
                        result = await scanner.scan_frame(bgr)
                        await manager.broadcast({
                            "type": "scan_result",
                            "data": {
                                "warped_image_b64": result.warped_image_b64,
                                "extracted_text": result.extracted_text,
                                "summary": result.summary,
                                "obsidian_path": result.obsidian_path,
                                "success": result.success,
                                "error": result.error,
                            },
                        })
                        if result.success:
                            await _log_activity("analysis", f"Document scanned: {result.summary[:80]}")
                            # Feed scan into study mode for packet detection
                            study_info = await physical_study.process_scan(result.extracted_text, result.summary)
                            if study_info:
                                await manager.broadcast({"type": "study_scan_assist", "data": study_info})
                            # If music theory content detected, route to music engine
                            text_lower = (result.extracted_text + result.summary).lower()
                            if any(w in text_lower for w in ['chord', 'scale', 'interval', 'roman numeral', 'staff', 'treble', 'bass clef', 'key signature']):
                                theory_hint = await music_theory.analyze_from_image(
                                    result.warped_image_b64 or frame,
                                    "What music theory concepts are on this worksheet? Give brief hints."
                                )
                                if theory_hint:
                                    await manager.broadcast({
                                        "type": "music_theory_result",
                                        "data": {"question": "Worksheet analysis", "answer": theory_hint},
                                    })
                        await manager.send_status("idle")
                else:
                    await _log_activity("system", "No camera frame available for document scan")

            # ── Meeting Assistant ─────────────────────────────────────────────
            elif msg_type == "meeting_start":
                title = data.get("title", "")
                ok = await meeting.start(title)
                if ok:
                    await manager.broadcast({
                        "type": "meeting_state",
                        "data": {
                            "active": True,
                            "title": meeting.state.title,
                            "obsidian_path": meeting.state.obsidian_path,
                        },
                    })
                    await _log_activity("system", f"Meeting started: {meeting.state.title}")
                    reply = f"Meeting recording started, sir. I'll transcribe and summarise every two minutes."
                    await _send_response("meeting start", reply)
                else:
                    await _log_activity("system", "Meeting assistant unavailable — sounddevice/whisper not installed")

            elif msg_type == "meeting_stop":
                note_path = await meeting.stop()
                await manager.broadcast({
                    "type": "meeting_state",
                    "data": {"active": False, "obsidian_path": note_path},
                })
                await _log_activity("system", "Meeting ended — notes saved")
                reply = f"Meeting ended. Notes saved to Obsidian, sir."
                await _send_response("meeting stop", reply)

            # ── Writing Style ─────────────────────────────────────────────────
            elif msg_type == "style_ingest_text":
                text = data.get("text", "")
                if text:
                    words = await style_engine.ingest_text(text, 'manual')
                    await manager.broadcast({
                        "type": "style_update",
                        "data": {
                            "sample_count": style_engine.profile.sample_count,
                            "status": style_engine.status_summary(),
                        },
                    })
                    await _log_activity("system", f"Style: ingested {words} words")

            elif msg_type == "style_ingest_doc":
                url = data.get("url", "")
                if url:
                    await manager.send_status("analyzing", "Fetching document...")
                    result = await style_engine.ingest_google_doc(url)
                    await manager.broadcast({
                        "type": "style_update",
                        "data": {
                            "sample_count": style_engine.profile.sample_count,
                            "status": result,
                        },
                    })
                    await _log_activity("system", f"Style: {result[:80]}")
                    await manager.send_status("idle")

            elif msg_type == "style_humanize":
                text = data.get("text", "")
                context = data.get("context", "")
                if text:
                    await manager.send_status("processing", "Rewriting...")
                    rewritten = await style_engine.humanize(text, context)
                    analysis = await style_engine.analyze_detectability(rewritten)
                    await manager.broadcast({
                        "type": "style_result",
                        "data": {
                            "original": text,
                            "rewritten": rewritten,
                            "analysis": analysis,
                        },
                    })
                    await manager.send_status("idle")

            elif msg_type == "style_generate":
                topic = data.get("topic", "")
                length = data.get("length", "medium")
                if topic:
                    await manager.send_status("processing", "Writing...")
                    generated = await style_engine.generate_in_style(topic, length)
                    analysis = await style_engine.analyze_detectability(generated)
                    await manager.broadcast({
                        "type": "style_result",
                        "data": {
                            "original": f"[Generated on: {topic}]",
                            "rewritten": generated,
                            "analysis": analysis,
                        },
                    })
                    await manager.send_status("idle")

            elif msg_type == "style_status":
                await manager.broadcast({
                    "type": "style_update",
                    "data": {
                        "sample_count": style_engine.profile.sample_count,
                        "status": style_engine.status_summary(),
                    },
                })

            elif msg_type == "design_memory_add_rule":
                rule = data.get("rule", "")
                if rule:
                    design_memory.add_explicit_rule(rule)
                    design_intelligence.add_explicit_rule(rule)
                    await _log_activity("system", f"Design rule added: {rule[:80]}")

            elif msg_type == "design_memory_status":
                stats = design_memory.get_stats()
                await manager.broadcast({
                    "type": "design_memory_stats",
                    "data": stats,
                })

            # ── Design Intelligence ────────────────────────────────────────────
            elif msg_type == "design_profile_set":
                profile_id = data.get("profile", "")
                if profile_id:
                    msg_out = design_intelligence.set_profile(profile_id)
                    await _log_activity("system", msg_out)
                    await manager.broadcast({
                        "type": "design_intelligence_stats",
                        "data": design_intelligence.get_stats(),
                    })

            elif msg_type == "design_ingest_vision_board":
                url = data.get("url", "")
                description = data.get("description", "")
                frame = data.get("frame_b64", "") or vision.get_current_frame()
                if frame:
                    await manager.send_status("analyzing", "Ingesting vision board...")
                    result = await design_intelligence.ingest_vision_board(frame, description)
                    await manager.broadcast({
                        "type": "design_intelligence_result",
                        "data": {"source": "vision_board", "result": result},
                    })
                    await _log_activity("system", f"Vision board ingested: {result[:80]}")
                    await manager.send_status("idle")
                elif url:
                    await manager.send_status("analyzing", "Reading vision board URL...")
                    result = await design_intelligence.ingest_url(url)
                    await manager.broadcast({
                        "type": "design_intelligence_result",
                        "data": {"source": "url", "result": result},
                    })
                    await _log_activity("system", f"URL ingested: {result[:80]}")
                    await manager.send_status("idle")

            elif msg_type == "design_apply_intent":
                intent = data.get("intent", "")
                if intent:
                    params = design_intelligence.apply_intent(intent)
                    await manager.broadcast({
                        "type": "design_intelligence_result",
                        "data": {"source": "intent", "intent": intent, "parameters": params},
                    })
                    await _log_activity("system", f"Design intent applied: {intent}")

            elif msg_type == "design_critique_request":
                frame = vision.get_current_frame()
                context = data.get("context", "")
                if frame:
                    await manager.send_status("analyzing", "Critiquing design...")
                    critique = await design_intelligence.critique_from_image(frame, context)
                    await manager.broadcast({
                        "type": "design_intelligence_result",
                        "data": {"source": "critique", "result": critique},
                    })
                    await manager.send_status("idle")

            elif msg_type == "design_explain":
                await manager.send_status("processing", "Building explanation...")
                explanation = design_intelligence.explain_last_choices()
                await manager.broadcast({
                    "type": "design_intelligence_result",
                    "data": {"source": "explanation", "result": explanation},
                })
                await manager.send_status("idle")

            elif msg_type == "design_intelligence_status":
                await manager.broadcast({
                    "type": "design_intelligence_stats",
                    "data": design_intelligence.get_stats(),
                })

            # ── Authority confirmation ─────────────────────────────────────────
            elif msg_type == "action_confirm":
                result = await authority.confirm()
                if result:
                    await _send_response("[CORVUS]", result.output or result.description)
                    await manager.broadcast({"type": "action_result", "data": result.to_dict()})
                    if result.data.get('screenshot'):
                        await manager.broadcast({
                            "type": "browser_action",
                            "data": {"screenshot_b64": result.data['screenshot'], "success": True},
                        })

            elif msg_type == "action_cancel":
                authority.cancel()
                await _send_response("[CORVUS]", "Action cancelled, sir.")
                await manager.broadcast({"type": "action_cancelled", "data": {}})

            # ── Gesture Learner ────────────────────────────────────────────────
            elif msg_type == "gesture_train_start":
                command = data.get("command", "")
                name = data.get("name", "")
                if command:
                    reply = await gesture_learner.start_training(command, name)
                    await _send_response("[CORVUS]", reply)
                    await manager.broadcast({
                        "type": "gesture_training_state",
                        "data": {"phase": "countdown", "command": command},
                    })

            elif msg_type == "gesture_train_cancel":
                gesture_learner.cancel_training()
                await _log_activity("system", "Gesture training cancelled")
                await manager.broadcast({"type": "gesture_training_state", "data": {"phase": "cancelled"}})

            elif msg_type == "gesture_delete":
                command = data.get("command", "")
                if command and gesture_learner.delete_gesture(command):
                    await _log_activity("system", f"Gesture deleted: {command}")

            elif msg_type == "gesture_status":
                await manager.broadcast({
                    "type": "gesture_status",
                    "data": gesture_learner.get_status(),
                })

            # ── Physical Study Mode ────────────────────────────────────────────
            elif msg_type == "study_set_packet":
                name = data.get("name", "")
                subject = data.get("subject", "")
                if name:
                    packet = physical_study.manually_set_packet(name, subject)
                    music_theory.record_packet(name)
                    await manager.broadcast({
                        "type": "study_packet",
                        "data": packet.to_dict(),
                    })
                    await _log_activity("system", f"Study packet: {name} ({packet.subject})")

            elif msg_type == "study_update_completion":
                pct = data.get("percent", 0)
                physical_study.update_packet_completion(pct)

            elif msg_type == "study_ask":
                question = data.get("question", "")
                if question:
                    await manager.send_status("processing", "Looking that up...")
                    # Route to music theory engine if music-related
                    q_lower = question.lower()
                    if any(w in q_lower for w in ['chord', 'scale', 'interval', 'note', 'key', 'rhythm', 'cadence', 'music', 'theory']):
                        answer = await music_theory.analyze(question)
                    else:
                        answer = await physical_study.provide_study_help(question)
                    await _send_response("[CORVUS Study]", answer)
                    await manager.send_status("idle")

            elif msg_type == "study_status":
                await manager.broadcast({
                    "type": "study_status",
                    "data": physical_study.get_status(),
                })

            # ── Music Theory ───────────────────────────────────────────────────
            elif msg_type == "music_theory_ask":
                question = data.get("question", "")
                context = data.get("context", "")
                level = data.get("level", "")
                if question:
                    await manager.send_status("processing", "Analyzing...")
                    answer = await music_theory.analyze(question, context, level)
                    await manager.broadcast({
                        "type": "music_theory_result",
                        "data": {"question": question, "answer": answer},
                    })
                    await _send_response("[Music Theory]", answer)
                    await manager.send_status("idle")

            elif msg_type == "music_theory_image":
                question = data.get("question", "")
                frame = vision.get_current_frame()
                if frame:
                    await manager.send_status("analyzing", "Reading sheet music...")
                    answer = await music_theory.analyze_from_image(frame, question)
                    await manager.broadcast({
                        "type": "music_theory_result",
                        "data": {"question": question or "Sheet music analysis", "answer": answer},
                    })
                    await _send_response("[Music Theory]", answer)
                    await manager.send_status("idle")
                else:
                    await _log_activity("system", "No camera frame for sheet music analysis")

            elif msg_type == "music_theory_exercise":
                concept = data.get("concept", "")
                if concept:
                    await manager.send_status("processing", "Generating exercise...")
                    exercise = await music_theory.generate_exercise(concept)
                    await manager.broadcast({
                        "type": "music_theory_result",
                        "data": {"question": f"Exercise: {concept}", "answer": exercise},
                    })
                    await manager.send_status("idle")
                else:
                    # Generate for weakest concepts
                    await manager.send_status("processing", "Generating targeted practice...")
                    exercise = await music_theory.generate_targeted_exercises()
                    await manager.broadcast({
                        "type": "music_theory_result",
                        "data": {"question": "Targeted practice", "answer": exercise},
                    })
                    await manager.send_status("idle")

            elif msg_type == "music_theory_check_answer":
                question = data.get("question", "")
                answer = data.get("answer", "")
                concept = data.get("concept", "")
                if question and answer:
                    result = await music_theory.check_answer(question, answer, concept)
                    await manager.broadcast({
                        "type": "music_theory_check_result",
                        "data": result,
                    })

            elif msg_type == "music_theory_set_level":
                level = data.get("level", "")
                if level:
                    msg = music_theory.set_level(level)
                    await _log_activity("system", msg)
                    await manager.broadcast({
                        "type": "music_theory_status",
                        "data": music_theory.get_status(),
                    })

            elif msg_type == "music_theory_status":
                await manager.broadcast({
                    "type": "music_theory_status",
                    "data": music_theory.get_status(),
                })

            elif msg_type == "music_theory_ear_training":
                drill_type = data.get("type", "intervals")
                count = data.get("count", 5)
                await manager.send_status("processing", "Generating drill...")
                drill = await music_theory.ear_training_drill(drill_type, count)
                await manager.broadcast({
                    "type": "music_theory_result",
                    "data": {"question": f"Ear training: {drill_type}", "answer": drill},
                })
                await manager.send_status("idle")

            # ── Second Brain Search ────────────────────────────────────────────
            elif msg_type == "second_brain_search":
                query = data.get("query", "")
                if query:
                    await manager.send_status("processing", f"Searching: {query[:30]}...")
                    result = await second_brain.search_with_synthesis(query)
                    await manager.broadcast({
                        "type": "second_brain_result",
                        "data": {"query": query, **result},
                    })
                    await manager.send_status("idle")

            elif msg_type == "second_brain_status":
                await manager.broadcast({
                    "type": "second_brain_status",
                    "data": second_brain.get_status(),
                })

            # ── Workflow Recorder ──────────────────────────────────────────────
            elif msg_type == "workflow_start":
                reply = workflow_recorder.start_recording()
                await manager.broadcast({"type": "workflow_state", "data": {"recording": True, "steps": 0}})
                await _send_response("[CORVUS]", reply)

            elif msg_type == "workflow_save":
                name = data.get("name", "unnamed")
                description = data.get("description", "")
                reply = workflow_recorder.save_workflow(name, description)
                await manager.broadcast({
                    "type": "workflow_state",
                    "data": {"recording": False, "steps": 0, "saved": name},
                })
                await _send_response("[CORVUS]", reply)

            elif msg_type == "workflow_cancel":
                reply = workflow_recorder.cancel_recording()
                await manager.broadcast({"type": "workflow_state", "data": {"recording": False}})

            elif msg_type == "workflow_replay":
                name = data.get("name", "")
                if name:
                    asyncio.create_task(_replay_workflow(name))

            elif msg_type == "workflow_list":
                await manager.broadcast({
                    "type": "workflow_list",
                    "data": {"workflows": workflow_recorder.list_workflows()},
                })

            elif msg_type == "workflow_delete":
                name = data.get("name", "")
                if name:
                    workflow_recorder.delete_workflow(name)
                    await manager.broadcast({
                        "type": "workflow_list",
                        "data": {"workflows": workflow_recorder.list_workflows()},
                    })

            # ── Productivity Analytics ─────────────────────────────────────────
            elif msg_type == "productivity_today":
                await manager.broadcast({
                    "type": "productivity_summary",
                    "data": productivity.get_today_summary(),
                })

            elif msg_type == "productivity_week":
                await manager.broadcast({
                    "type": "productivity_week",
                    "data": productivity.get_week_summary(),
                })

            elif msg_type == "productivity_report":
                asyncio.create_task(_generate_productivity_report())

            # ── Video Intelligence ─────────────────────────────────────────────
            elif msg_type == "video_capture":
                url = data.get("url", "")
                title = data.get("title", "")
                if url:
                    await manager.send_status("analyzing", "Capturing video notes...")
                    note = await video_intel.capture_video(url.split('v=')[-1][:11], title, url)
                    if note:
                        await manager.broadcast({
                            "type": "video_note_ready",
                            "data": {
                                "video_id": note.video_id,
                                "title": note.title,
                                "summary": note.summary,
                                "key_concepts": note.key_concepts,
                                "obsidian_path": note.obsidian_path,
                            },
                        })
                    await manager.send_status("idle")

            # ── Clipboard ─────────────────────────────────────────────────────
            elif msg_type == "clipboard_status":
                await manager.broadcast({
                    "type": "clipboard_status",
                    "data": {"available": clipboard_monitor.available},
                })

            elif msg_type == "clipboard_push":
                content = data.get("content", "")
                if content:
                    try:
                        from core.intent_buffer import intent_buffer
                        intent_buffer.push_clipboard(content)
                    except Exception:
                        pass

            elif msg_type == "tab_push":
                title = data.get("title", "")
                if title:
                    try:
                        from core.intent_buffer import intent_buffer
                        intent_buffer.push_tab(title)
                    except Exception:
                        pass

            elif msg_type == "intent_context":
                try:
                    from core.intent_buffer import intent_buffer
                    await manager.broadcast({
                        "type": "intent_context",
                        "data": {
                            "context": intent_buffer.build_context(),
                            "task": intent_buffer.get_active_task(),
                            "last_cmd": intent_buffer.get_last_terminal_cmd(),
                            "last_voice": intent_buffer.get_last_voice(),
                        },
                    })
                except Exception:
                    pass

            elif msg_type == "air_mouse_sensitivity":
                try:
                    from core.air_mouse import air_mouse
                    air_mouse.set_sensitivity(
                        smoothing=data.get("smoothing"),
                        dwell_ms=data.get("dwellMs"),
                        dead_zone=data.get("deadZone"),
                        velocity_cap=data.get("velocityCap"),
                    )
                    await manager.broadcast({"type": "air_mouse_sensitivity_applied", "data": data})
                except Exception as e:
                    print(f"[AirMouse] Sensitivity update error: {e}")

            # ── Voice Fingerprint ──────────────────────────────────────────────
            elif msg_type == "voice_fingerprint_status":
                try:
                    from core.voice_fingerprint import voice_fingerprint
                    await manager.broadcast({
                        "type": "voice_fingerprint_status",
                        "data": voice_fingerprint.get_status(),
                    })
                except Exception as e:
                    print(f"[VoiceFingerprint] Status error: {e}")

            elif msg_type == "voice_fingerprint_enroll":
                # audio_b64: base64-encoded raw PCM bytes (16kHz, 16-bit, mono)
                import base64
                raw = data.get("audio_b64", "")
                if raw:
                    try:
                        from core.voice_fingerprint import voice_fingerprint
                        pcm = base64.b64decode(raw)
                        ok = await voice_fingerprint.enroll(pcm)
                        await manager.broadcast({
                            "type": "voice_fingerprint_enrolled",
                            "data": {"ok": ok, **voice_fingerprint.get_status()},
                        })
                    except Exception as e:
                        print(f"[VoiceFingerprint] Enroll error: {e}")
                        await manager.broadcast({
                            "type": "voice_fingerprint_enrolled",
                            "data": {"ok": False, "error": str(e)},
                        })

            elif msg_type == "voice_fingerprint_clear":
                try:
                    from core.voice_fingerprint import voice_fingerprint
                    voice_fingerprint.clear()
                    await manager.broadcast({
                        "type": "voice_fingerprint_status",
                        "data": voice_fingerprint.get_status(),
                    })
                except Exception as e:
                    print(f"[VoiceFingerprint] Clear error: {e}")

            elif msg_type == "voice_fingerprint_threshold":
                t = data.get("threshold")
                if t is not None:
                    try:
                        from core.voice_fingerprint import voice_fingerprint
                        voice_fingerprint.set_threshold(float(t))
                        await manager.broadcast({
                            "type": "voice_fingerprint_status",
                            "data": voice_fingerprint.get_status(),
                        })
                    except Exception as e:
                        print(f"[VoiceFingerprint] Threshold error: {e}")

            elif msg_type == "watchdog_status_request":
                try:
                    from core.watchdog import watchdog
                    await manager.broadcast({
                        "type": "watchdog_status",
                        "data": watchdog.get_status(),
                    })
                except Exception:
                    pass

            # ── STDP Neural Cortex ─────────────────────────────────────────────
            elif msg_type == "cortex_think":
                query = data.get("query", "")
                if query:
                    asyncio.create_task(asyncio.to_thread(neural_cortex.observe, query, "query"))
                    result = await asyncio.to_thread(neural_cortex.think, query)
                    nodes = await asyncio.to_thread(neural_cortex.get_neural_nodes_for_ui, 60)
                    await manager.broadcast({
                        "type": "cortex_thought",
                        "data": {
                            "query": query,
                            "associations": result["associations"],
                            "assemblies": result["assemblies"],
                            "active_labels": result["active_labels"],
                            "confidence": result["confidence"],
                            "seed_concepts": result["seed_concepts"],
                        },
                    })
                    await manager.broadcast({"type": "neural_update", "data": {"nodes": nodes}})

            elif msg_type == "cortex_stats":
                await manager.broadcast({
                    "type": "cortex_stats",
                    "data": neural_cortex.get_stats(),
                })

            elif msg_type == "cortex_observe":
                text = data.get("text", "")
                etype = data.get("event_type", "manual")
                if text:
                    neural_cortex.observe(text, event_type=etype)
                    await manager.broadcast({
                        "type": "cortex_stats",
                        "data": neural_cortex.get_stats(),
                    })

            elif msg_type == "cortex_save":
                spiking_net.save()
                await manager.broadcast({
                    "type": "activity",
                    "data": {
                        "id": str(uuid.uuid4()),
                        "timestamp": datetime.now().isoformat(),
                        "type": "system",
                        "content": f"Neural network saved — {len(spiking_net.neurons)} neurons, {len(spiking_net.synapses)} synapses",
                    },
                })

            # ── Targeting Overlay ──────────────────────────────────────────────
            elif msg_type == "screen_region_capture":
                monitor_idx = data.get("monitor", 0)
                x_pct = float(data.get("x_pct", 0.0))
                y_pct = float(data.get("y_pct", 0.0))
                w_pct = float(data.get("w_pct", 0.3))
                h_pct = float(data.get("h_pct", 0.25))
                await _capture_screen_region(ws, monitor_idx, x_pct, y_pct, w_pct, h_pct)

            elif msg_type == "targeting_code_request":
                intent_text = data.get("intent", "")
                element_ctx = data.get("element_context", "")
                if intent_text:
                    full_intent = f"{intent_text}\n\nContext: {element_ctx}" if element_ctx else intent_text
                    await manager.send_status("processing", "Applying fix...")
                    result = await coder.edit(full_intent, None)
                    await manager.broadcast({"type": "code_change", "data": result})
                    await _send_response(intent_text, result.get("summary", "Done."))
                    await manager.send_status("idle")

            # ── Cognitive OS ───────────────────────────────────────────────────
            elif msg_type == "hand_tracking_toggle":
                enabled = data.get("enabled", not vision.hand_tracking_hud)
                vision.hand_tracking_hud = bool(enabled)
                await manager.broadcast({"type": "hand_tracking_hud", "data": {"enabled": vision.hand_tracking_hud}})

            # ── Air Mouse ──────────────────────────────────────────────────────
            elif msg_type == "air_mouse_enable":
                from core.air_mouse import air_mouse
                air_mouse.enable(bool(data.get("enabled", True)))
                await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})

            elif msg_type == "air_mouse_monitor":
                from core.air_mouse import air_mouse
                air_mouse.set_active_monitor(int(data.get("index", 0)))
                await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})

            elif msg_type == "air_mouse_calibrate_start":
                from core.air_mouse import air_mouse
                monitor_idx = int(data.get("monitor", 0))
                air_mouse.start_calibration(monitor_idx)
                await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})
                await _send_response("[CORVUS]", f"Calibration started for monitor {monitor_idx}. Point at the top-left corner and pinch, sir.")

            elif msg_type == "air_mouse_cancel":
                from core.air_mouse import air_mouse
                air_mouse.cancel()
                await manager.broadcast({"type": "air_mouse_state", "data": air_mouse._state_dict()})

            elif msg_type == "air_mouse_monitors":
                from core.air_mouse import air_mouse
                await ws.send_json({"type": "air_mouse_monitors", "data": {"monitors": air_mouse.get_monitor_info()}})

            elif msg_type == "cognitive_dashboard":
                from core.cognitive_os import cognitive_os
                dashboard = await asyncio.to_thread(cognitive_os.get_dashboard)
                await ws.send_json({"type": "cognitive_dashboard", "data": dashboard})

            elif msg_type == "goal_add":
                from core.cognitive_os import goal_tracker
                title = data.get("title", "")
                if title:
                    gid = await asyncio.to_thread(
                        goal_tracker.add_goal,
                        title,
                        data.get("description", ""),
                        data.get("category", "general"),
                        data.get("target_date", ""),
                        data.get("milestones", []),
                    )
                    goals = await asyncio.to_thread(goal_tracker.list_goals)
                    await ws.send_json({"type": "goals_update", "data": {"goals": goals, "added_id": gid}})

            elif msg_type == "goal_list":
                from core.cognitive_os import goal_tracker
                goals = await asyncio.to_thread(goal_tracker.list_goals, data.get("status", "active"))
                await ws.send_json({"type": "goals_update", "data": {"goals": goals}})

            elif msg_type == "goal_progress":
                from core.cognitive_os import goal_tracker
                gid = data.get("id")
                progress = data.get("progress", 0.0)
                if gid is not None:
                    await asyncio.to_thread(goal_tracker.update_progress, int(gid), float(progress))
                    goals = await asyncio.to_thread(goal_tracker.list_goals)
                    await ws.send_json({"type": "goals_update", "data": {"goals": goals}})

            elif msg_type == "goal_milestone":
                from core.cognitive_os import goal_tracker
                gid = data.get("id")
                idx = data.get("milestone_index", 0)
                if gid is not None:
                    await asyncio.to_thread(goal_tracker.complete_milestone, int(gid), int(idx))
                    goals = await asyncio.to_thread(goal_tracker.list_goals)
                    await ws.send_json({"type": "goals_update", "data": {"goals": goals}})

            elif msg_type == "shadow_sessions":
                from core.cognitive_os import shadow_workspace
                sessions = await asyncio.to_thread(shadow_workspace.get_interrupted_sessions, 24)
                await ws.send_json({"type": "shadow_sessions", "data": {"sessions": sessions}})

            elif msg_type == "shadow_resume":
                from core.cognitive_os import shadow_workspace
                sid = data.get("session_id", "")
                ctx = await asyncio.to_thread(shadow_workspace.resume_session, sid)
                if ctx:
                    summary = ctx.get("summary", ctx.get("task", "previous session"))
                    await _send_response("[CORVUS Shadow]", f"Resuming: {summary}")
                await ws.send_json({"type": "shadow_resumed", "data": {"session_id": sid, "context": ctx}})

            elif msg_type == "procrastination_status":
                from core.cognitive_os import procrastination_guard
                status = await asyncio.to_thread(procrastination_guard.get_status)
                await ws.send_json({"type": "procrastination_status", "data": status})

            elif msg_type == "intent_stack":
                from core.cognitive_os import intent_recovery
                stack = intent_recovery.get_stack()
                focus = intent_recovery.get_current_focus()
                await ws.send_json({"type": "intent_stack", "data": {"stack": stack, "current_focus": focus}})

            elif msg_type == "knowledge_status":
                from core.cognitive_os import knowledge_tracker
                summary = await asyncio.to_thread(knowledge_tracker.get_expertise_summary)
                due = await asyncio.to_thread(knowledge_tracker.get_due_for_review, 5)
                await ws.send_json({"type": "knowledge_status", "data": {"summary": summary, "due": due}})

            elif msg_type == "session_snapshot":
                from core.cognitive_os import session_recovery
                snap = session_recovery.build_snapshot(
                    brain.conversation_history,
                    data.get("active_files", []),
                    data.get("task", ""),
                )
                await asyncio.to_thread(session_recovery.snapshot, snap)
                await ws.send_json({"type": "session_snapped", "data": {"ok": True}})

            elif msg_type == "session_restore":
                from core.cognitive_os import session_recovery
                snap = await asyncio.to_thread(session_recovery.get_latest)
                await ws.send_json({"type": "session_restored", "data": snap or {}})

            elif msg_type == "routine_status":
                from core.cognitive_os import routine_adapter
                profile = await asyncio.to_thread(routine_adapter.get_current_energy_profile)
                peaks = await asyncio.to_thread(routine_adapter.get_peak_hours)
                await ws.send_json({"type": "routine_status", "data": {"profile": profile, "peak_hours": peaks}})

            # ── Obsidian Brain ─────────────────────────────────────────────────
            elif msg_type == "brain_graph_request":
                try:
                    from core.obsidian_brain import obsidian_brain as _ob
                    view          = data.get("view", "global")
                    filter_cluster = data.get("cluster", "")
                    filter_type   = data.get("node_type", "")
                    max_nodes     = int(data.get("max_nodes", 300))
                    graph = await asyncio.to_thread(
                        _ob.serve_graph, view, filter_cluster, filter_type, max_nodes
                    )
                    await ws.send_json({"type": "brain_graph", "data": graph})
                except Exception as e:
                    print(f"[Brain] graph_request error: {e}")
                    await ws.send_json({"type": "brain_graph", "data": {"nodes": [], "edges": [], "clusters": []}})

            elif msg_type == "brain_node_detail":
                node_id = data.get("id", "")
                if node_id:
                    try:
                        from core.obsidian_brain import obsidian_brain as _ob
                        detail = await asyncio.to_thread(_ob.get_node_detail, node_id)
                        await ws.send_json({"type": "brain_node_detail", "data": detail or {}})
                    except Exception as e:
                        print(f"[Brain] node_detail error: {e}")

            elif msg_type == "brain_reindex":
                try:
                    from core.obsidian_brain import obsidian_brain as _ob
                    asyncio.create_task(asyncio.to_thread(_ob._full_index))
                    await ws.send_json({"type": "brain_reindex_started", "data": {}})
                except Exception as e:
                    print(f"[Brain] reindex error: {e}")

            elif msg_type == "brain_clusters":
                try:
                    from core.obsidian_brain import obsidian_brain as _ob
                    clusters = await asyncio.to_thread(_ob.get_clusters)
                    await ws.send_json({"type": "brain_clusters", "data": {"clusters": clusters}})
                except Exception as e:
                    print(f"[Brain] clusters error: {e}")

    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception as e:
        print(f"[CORVUS WS] Error: {e}")
        manager.disconnect(ws)

"""
CORVUS Mobile Capture API — receives data from iOS Shortcuts / Android Tasker.

Endpoints:
  POST /api/capture/note      → text note → Obsidian QuickCapture + memory
  POST /api/capture/voice     → audio file → transcribe → Obsidian + memory
  POST /api/capture/photo     → image → vision analysis → Obsidian + memory
  GET  /api/capture/status    → health check (use in iOS Shortcut to verify connection)

Authentication: simple shared token in header X-CORVUS-TOKEN
Set CORVUS_MOBILE_TOKEN env var, or leave blank to skip auth (LAN only).
"""

import base64
import io
import os
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Header, UploadFile, File
from pydantic import BaseModel

from core.memory import memory
from core.obsidian import vault
from core.voice_out import speak

mobile_router = APIRouter(prefix="/api/capture", tags=["mobile"])

MOBILE_TOKEN = os.environ.get("CORVUS_MOBILE_TOKEN", "")


def _check_auth(token: Optional[str]):
    if MOBILE_TOKEN and token != MOBILE_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid token")


class NotePayload(BaseModel):
    text: str
    title: Optional[str] = None
    tags: list[str] = []
    source: str = "mobile"    # 'ios_shortcut', 'android', 'siri', etc.


class CaptureResponse(BaseModel):
    success: bool
    obsidian_path: Optional[str] = None
    memory_stored: bool = False
    message: str = ""


@mobile_router.get("/status")
async def status():
    return {
        "status": "online",
        "corvus": "CORVUS Mobile Capture API",
        "vault_connected": vault.vault.exists(),
        "timestamp": datetime.now().isoformat(),
    }


@mobile_router.post("/note", response_model=CaptureResponse)
async def capture_note(
    payload: NotePayload,
    x_corvus_token: Optional[str] = Header(None),
):
    _check_auth(x_corvus_token)

    title = payload.title or f"Mobile Note {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    tags_str = ", ".join(payload.tags) if payload.tags else ""
    timestamp = datetime.now().isoformat()

    md = (
        f"# {title}\n\n"
        f"*Captured via {payload.source} at {timestamp}*\n\n"
        f"{payload.text}\n"
    )
    if tags_str:
        md += f"\n**Tags:** {tags_str}\n"

    obsidian_path = None
    try:
        capture_dir = vault.vault / "QuickCapture"
        capture_dir.mkdir(exist_ok=True)
        safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in title)[:60]
        fname = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_title}.md"
        (capture_dir / fname).write_text(md, encoding="utf-8")
        obsidian_path = str(capture_dir / fname)
    except Exception as e:
        print(f"[CORVUS Mobile] vault write failed: {e}")

    stored = False
    try:
        await memory.store(
            f"[Mobile {payload.source}] {title}: {payload.text}",
            "mobile_note",
            metadata={"source": payload.source},
        )
        stored = memory._ready
    except Exception as e:
        print(f"[CORVUS Mobile] memory store failed: {e}")

    return CaptureResponse(
        success=True,
        obsidian_path=obsidian_path,
        memory_stored=stored,
        message=f"Note saved: {title}",
    )


@mobile_router.post("/voice", response_model=CaptureResponse)
async def capture_voice(
    file: UploadFile = File(...),
    title: Optional[str] = None,
    x_corvus_token: Optional[str] = Header(None),
):
    """
    Accepts an audio file (m4a, mp3, wav, ogg).
    Transcribes with faster-whisper and saves as a note.
    """
    _check_auth(x_corvus_token)

    audio_bytes = await file.read()
    tmp_path = Path(tempfile.gettempdir()) / f"corvus_mobile_{uuid.uuid4().hex}.audio"
    tmp_path.write_bytes(audio_bytes)

    transcript = ""
    try:
        # Reuse the always-loaded live STT model instead of a cold load per request
        from core.voice_in import voice_in
        model = voice_in._whisper_model
        if model is None:
            from faster_whisper import WhisperModel
            model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(tmp_path), language="en")
        transcript = " ".join(seg.text for seg in segments).strip()
    except Exception as e:
        transcript = f"[Transcription failed: {e}]"
    finally:
        tmp_path.unlink(missing_ok=True)

    note_title = title or f"Voice Memo {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    payload = NotePayload(text=transcript, title=note_title, source="voice_memo")
    return await capture_note(payload, None)


@mobile_router.post("/photo", response_model=CaptureResponse)
async def capture_photo(
    file: UploadFile = File(...),
    context: str = "",
    x_corvus_token: Optional[str] = Header(None),
):
    """
    Accepts an image file. Uses llava vision to describe it, saves the description.
    """
    _check_auth(x_corvus_token)

    img_bytes = await file.read()
    b64 = base64.b64encode(img_bytes).decode()

    description = context or "Photo captured from mobile"
    try:
        from core.router import router
        prompt = (
            f"Describe this photo in detail for a personal knowledge base. "
            f"Context: {context}. What's in it? Any text? Key observations?" if context
            else "Describe this photo in detail for a personal knowledge base. What's in it? Any text? Key observations?"
        )
        result = await router.vision(b64, prompt)
        if result:
            description = result
    except Exception as e:
        print(f"[CORVUS Mobile] photo vision failed: {e}")

    title = f"Photo {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    if context:
        title = f"Photo — {context[:40]}"

    note_content = f"{description}\n\n*Original context: {context}*" if context else description
    payload = NotePayload(text=note_content, title=title, source="mobile_photo")
    return await capture_note(payload, None)

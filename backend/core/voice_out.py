"""
CORVUS Voice Output — local-first TTS with optional OpenAI cloud TTS.

Engine priority:
  piper   → local, fast, offline (default — must be on PATH)
  kokoro  → local, high quality (pip install kokoro-onnx)
  openai  → cloud, requires API key + CLOUD_MODE=true
  edge    → Microsoft Edge neural TTS fallback (free, needs internet)
"""
import asyncio
import base64
import io
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Optional

from .config import settings

_playback_lock = threading.Lock()
_kokoro_instance = None
_kokoro_lock = threading.Lock()

# Edge TTS voice to use when falling back
_EDGE_VOICE = "en-US-GuyNeural"


async def speak(text: str) -> bytes:
    """
    Synthesize text to speech.
    Plays locally and returns raw audio bytes for the frontend.
    """
    try:
        from .voice_personality import voice_personality
        text = voice_personality.filter(text)
        if not text:
            return b""
    except Exception:
        pass

    engine = settings.tts_engine.lower()

    if engine == "openai" and settings.can_use_cloud:
        print("[CORVUS TTS] Using cloud boost mode (OpenAI TTS)")
        audio_bytes = await _openai_tts(text)
    elif engine == "kokoro":
        print("[CORVUS TTS] Using local engine: Kokoro")
        audio_bytes = await _kokoro_tts(text)
    else:
        print("[CORVUS TTS] Using local engine: Piper")
        audio_bytes = await _piper_tts(text)

    if audio_bytes:
        asyncio.create_task(_play_async(audio_bytes))
    return audio_bytes or b""


# ── Piper ──────────────────────────────────────────────────────────────────────

async def _piper_tts(text: str) -> Optional[bytes]:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _piper_blocking, text)


def _piper_blocking(text: str) -> Optional[bytes]:
    try:
        result = subprocess.run(
            ["piper", "--model", settings.piper_model, "--output-raw"],
            input=text.encode(),
            capture_output=True,
            timeout=15,
        )
        if result.returncode == 0 and result.stdout:
            return result.stdout
    except FileNotFoundError:
        print("[CORVUS TTS] Piper not found — using Edge TTS")
    except Exception as e:
        print(f"[CORVUS TTS] Piper error: {e}")
    # Run edge-tts synchronously via a fresh event loop in this thread
    return _run_async_in_thread(_edge_tts(text))


def _run_async_in_thread(coro):
    """Run an async coroutine from a sync thread."""
    import asyncio as _asyncio
    loop = _asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ── Edge TTS (fallback, free, requires internet) ───────────────────────────────

async def _edge_tts(text: str) -> Optional[bytes]:
    """Microsoft Edge neural TTS — returns MP3 bytes."""
    try:
        import edge_tts
        buf = io.BytesIO()
        communicate = edge_tts.Communicate(text, _EDGE_VOICE)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        data = buf.getvalue()
        if data:
            return data
    except Exception as e:
        print(f"[CORVUS TTS] Edge TTS error: {e}")
    return _system_tts_bytes(text)


def _system_tts_bytes(text: str) -> Optional[bytes]:
    """Last-resort: Windows SAPI via PowerShell — writes WAV, returns bytes."""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp = f.name
        safe = text.replace("'", "").replace('"', "")
        ps_cmd = (
            f"Add-Type -AssemblyName System.Speech; "
            f"$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.SetOutputToWaveFile('{tmp}'); "
            f"$s.Speak('{safe}'); "
            f"$s.SetOutputToDefaultAudioDevice();"
        )
        subprocess.run(["powershell", "-Command", ps_cmd], capture_output=True, timeout=20)
        if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            with open(tmp, "rb") as f:
                return f.read()
    except Exception as e:
        print(f"[CORVUS TTS] System TTS error: {e}")
    finally:
        try:
            if 'tmp' in dir() and os.path.exists(tmp):
                os.unlink(tmp)
        except Exception:
            pass
    return None


# ── Kokoro ─────────────────────────────────────────────────────────────────────

async def _kokoro_tts(text: str) -> Optional[bytes]:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _kokoro_blocking, text)


def _kokoro_blocking(text: str) -> Optional[bytes]:
    global _kokoro_instance
    try:
        from kokoro_onnx import Kokoro
        import soundfile as sf
        with _kokoro_lock:
            if _kokoro_instance is None:
                _kokoro_instance = Kokoro("kokoro-v0_19.onnx", "voices.bin")
                print("[CORVUS TTS] Kokoro model loaded")
            kokoro = _kokoro_instance
        samples, sr = kokoro.create(text, voice="af_bella", speed=1.0, lang="en-us")
        buf = io.BytesIO()
        sf.write(buf, samples, sr, format="WAV")
        return buf.getvalue()
    except ImportError:
        print("[CORVUS TTS] kokoro-onnx not installed — falling back to Piper")
        return _piper_blocking(text)
    except Exception as e:
        print(f"[CORVUS TTS] Kokoro error: {e}")
        return _piper_blocking(text)


# ── OpenAI cloud ───────────────────────────────────────────────────────────────

async def _openai_tts(text: str) -> Optional[bytes]:
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.audio.speech.create(
            model="tts-1-hd",
            voice=settings.tts_voice,
            input=text,
            speed=settings.tts_speed,
        )
        return response.content
    except Exception as e:
        print(f"[CORVUS TTS] OpenAI TTS error: {e} — falling back to local")
        return await _piper_tts(text)


# ── Playback ───────────────────────────────────────────────────────────────────

async def _play_async(audio_bytes: bytes):
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _play_blocking, audio_bytes)


def _play_blocking(audio_bytes: bytes):
    with _playback_lock:
        if not audio_bytes:
            return

        # Detect format — WAV starts with RIFF, MP3 starts with ID3 or 0xFF 0xFB
        is_wav = audio_bytes[:4] == b"RIFF"

        if is_wav:
            # WAV: sounddevice + soundfile (best quality, synchronous)
            try:
                import sounddevice as sd
                import soundfile as sf
                buf = io.BytesIO(audio_bytes)
                data, sr = sf.read(buf)
                sd.play(data, sr)
                sd.wait()
                return
            except Exception:
                pass

        # MP3 or WAV fallback: Windows MCI (built-in, handles both formats)
        _play_via_mci(audio_bytes, ".wav" if is_wav else ".mp3")


def _play_via_mci(audio_bytes: bytes, suffix: str):
    """Play audio using Windows MCI — supports WAV and MP3 natively, no extra libs."""
    tmp = None
    try:
        import ctypes
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(audio_bytes)
            tmp = f.name
        tmp_win = tmp.replace("/", "\\")
        winmm = ctypes.windll.winmm
        alias = "corvus_audio"
        winmm.mciSendStringW(f"open \"{tmp_win}\" alias {alias}", None, 0, None)
        winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
        winmm.mciSendStringW(f"close {alias}", None, 0, None)
    except Exception as e:
        print(f"[CORVUS TTS] MCI playback error: {e}")
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except Exception:
                pass


def audio_to_base64(audio_bytes: bytes) -> str:
    return base64.b64encode(audio_bytes).decode("utf-8")

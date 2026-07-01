"""
CORVUS Voice Input — local-first STT.

Engine priority:
  faster-whisper → local, GPU-accelerated (default)
  openai         → cloud Whisper (only if CLOUD_MODE=true)

Wake word detection uses energy pre-filter + fast beam_size=1 whisper pass.
Command transcription uses beam_size=5 for accuracy.
"""
import asyncio
import re
import io
import struct
import time
import wave
from typing import Callable, Optional

from .config import settings

SAMPLE_RATE        = 16000
CHUNK_SIZE         = 1024
SILENCE_THRESHOLD  = 650   # above ambient (~587 max), below steady speech (~700+)
SILENCE_DURATION   = 1.2   # short-pause aware; longer than typical word gaps but still snappy
MAX_RECORDING_SECS = 60    # still supports long instructions if the user keeps speaking
WAKE_CHUNK_SECS    = 1.4   # tighter window = faster auto-wake
WAKE_ENERGY_MIN    = 700   # per-window RMS gate (ambient ~400-650; speech windows 700+)
SPEECH_THRESHOLD   = 700   # per-chunk RMS must exceed this once before silence can end recording


PARTIAL_INTERVAL = 1.2  # seconds between partial transcriptions while recording

class VoiceInput:
    def __init__(self):
        self._running = False
        self._awake   = False
        self._silenced = False
        self._on_wake:             Optional[Callable] = None
        self._on_transcript:       Optional[Callable] = None
        self._on_sleep:            Optional[Callable] = None
        self._on_partial_transcript: Optional[Callable] = None
        self._pa     = None
        self._stream = None
        self._whisper_model = None
        self._onnx          = None     # Whisper-ONNX DirectML (GPU partials)
        self._stt_engine    = "none"
        self._stt_backend   = "none"   # 'onnx' | 'faster-whisper' | 'none'
        self._partial_busy  = False  # guard: only one partial job at a time

    def set_callbacks(self, on_wake: Callable, on_transcript: Callable, on_sleep: Callable):
        self._on_wake       = on_wake
        self._on_transcript = on_transcript
        self._on_sleep      = on_sleep

    def set_partial_transcript_callback(self, fn: Callable):
        self._on_partial_transcript = fn

    # ── Model loading ──────────────────────────────────────────────────────────

    def _load_whisper(self) -> str:
        engine = settings.stt_engine.lower()
        # Whisper-ONNX on DirectML (GPU) — used for the latency-critical
        # partial-transcript pass (tiny.en @ ~0.2s vs base.en CPU @ ~0.75s,
        # measured). Final commands stay on base.en for accuracy unless
        # STT_ENGINE=whisper-onnx forces GPU everywhere.
        try:
            from .whisper_onnx import whisper_onnx
            if whisper_onnx.load():
                self._onnx = whisper_onnx
                print(f"[CORVUS STT] Whisper-ONNX online ({whisper_onnx.provider}) — GPU partials")
        except Exception as e:
            print(f"[CORVUS STT] Whisper-ONNX unavailable: {e}")
        if engine == "whisper-onnx" and getattr(self, "_onnx", None):
            self._whisper_model = self._onnx
            self._stt_backend = "onnx"
            print("[CORVUS STT] Whisper-ONNX is the PRIMARY engine (forced)")
            return "whisper-onnx"
        if engine in ("faster-whisper", "whisper-onnx"):
            try:
                from faster_whisper import WhisperModel
                device  = "cuda" if self._has_cuda() else "cpu"
                compute = "float16" if device == "cuda" else "int8"
                print(f"[CORVUS STT] Loading faster-whisper on {device} ({compute})")
                self._whisper_model = WhisperModel(
                    "base.en", device=device, compute_type=compute,
                    num_workers=1,
                    download_root=None,
                )
                self._stt_backend = "faster-whisper"
                print("[CORVUS STT] faster-whisper loaded (CPU)")
                return "faster-whisper"
            except ImportError:
                print("[CORVUS STT] faster-whisper not installed")
            except Exception as e:
                print(f"[CORVUS STT] faster-whisper error: {e}")
        # ONNX as full fallback if faster-whisper failed entirely
        if getattr(self, "_onnx", None):
            self._whisper_model = self._onnx
            self._stt_backend = "onnx"
            return "whisper-onnx"
        return "openai"

    def _has_cuda(self) -> bool:
        try:
            import torch
            return torch.cuda.is_available()
        except ImportError:
            return False

    # ── Audio utilities ────────────────────────────────────────────────────────

    def _rms(self, data: bytes) -> float:
        """Root-mean-square energy of a PCM chunk."""
        if len(data) < 2:
            return 0.0
        shorts = struct.unpack(f"{len(data) // 2}h", data)
        return (sum(s * s for s in shorts) / len(shorts)) ** 0.5

    def _is_silent(self, data: bytes) -> bool:
        return self._rms(data) < SILENCE_THRESHOLD

    def _has_speech_energy(self, audio_bytes: bytes) -> bool:
        """Any 64ms window with RMS >= WAKE_ENERGY_MIN → speech present."""
        try:
            n = len(audio_bytes) // 2
            shorts = struct.unpack(f"{n}h", audio_bytes)
            for i in range(0, n, CHUNK_SIZE):
                window = shorts[i:i + CHUNK_SIZE]
                if not window:
                    continue
                rms = (sum(s * s for s in window) / len(window)) ** 0.5
                if rms >= WAKE_ENERGY_MIN:
                    return True
            return False
        except Exception:
            return True

    # ── Transcription ──────────────────────────────────────────────────────────

    async def _transcribe(self, audio_bytes: bytes, beam_size: int = 5) -> str:
        loop = asyncio.get_event_loop()
        try:
            if self._whisper_model is not None:
                return await asyncio.wait_for(
                    loop.run_in_executor(None, self._transcribe_local, audio_bytes, beam_size),
                    timeout=15.0,
                )
            if settings.can_use_cloud:
                return await self._transcribe_cloud(audio_bytes)
            return await asyncio.wait_for(
                loop.run_in_executor(None, self._transcribe_local, audio_bytes, beam_size),
                timeout=15.0,
            )
        except asyncio.TimeoutError:
            print("[CORVUS STT] Transcription timeout — GPU may need restart")
            return ""

    def _transcribe_local(self, audio_bytes: bytes, beam_size: int = 5) -> str:
        if self._whisper_model is None:
            return ""
        try:
            # HYBRID ROUTE: partials (beam_size=1, latency-critical, feed the
            # live captions) go to the GPU ONNX engine when it's loaded —
            # ~3.6× faster and frees the CPU while recording. Wake + final
            # commands stay on base.en for accuracy.
            onnx = getattr(self, '_onnx', None)
            if beam_size <= 1 and onnx is not None and onnx.available \
                    and self._stt_backend != "onnx":
                segments, _ = onnx.transcribe(audio_bytes, language="en")
                return " ".join(s.text for s in segments).strip()

            # ONNX backend — takes raw PCM bytes directly
            backend = getattr(self, '_stt_backend', 'faster-whisper')
            if backend == "onnx":
                segments, _ = self._whisper_model.transcribe(
                    audio_bytes,
                    language="en",
                    beam_size=beam_size,
                )
                return " ".join(s.text for s in segments).strip()

            # faster-whisper — needs a WAV buffer
            buf = io.BytesIO()
            with wave.open(buf, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(audio_bytes)
            buf.seek(0)
            segments, _ = self._whisper_model.transcribe(
                buf,
                language="en",
                beam_size=beam_size,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300},
                condition_on_previous_text=False,
            )
            return " ".join(s.text for s in segments).strip()
        except Exception as e:
            print(f"[CORVUS STT] Transcription error: {e}")
            return ""

    async def _transcribe_cloud(self, audio_bytes: bytes) -> str:
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            buf = io.BytesIO()
            with wave.open(buf, 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SAMPLE_RATE)
                wf.writeframes(audio_bytes)
            buf.seek(0)
            buf.name = "audio.wav"
            t = await client.audio.transcriptions.create(
                model="whisper-1", file=buf, language="en"
            )
            return t.text.strip()
        except Exception as e:
            print(f"[CORVUS STT] Cloud transcription error: {e}")
            return ""

    # ── Wake word ──────────────────────────────────────────────────────────────

    # Whisper mishearings of "corvus" across tiny/base models
    _CORVUS_VARIANTS = frozenset({
        "corvus", "corbus", "gorbus", "corpus", "marcus", "service",
        "nervous", "cortez", "corvis", "cobus", "korvus", "kervous",
        "chorus", "corvis", "covas", "cove",
    })

    def _contains_wake_word(self, text: str) -> bool:
        t = text.lower().replace(",", "").replace(".", "").replace("!", "")
        # Exact wake word match
        if any(w in t for w in settings.wake_word_list):
            return True
        # Fuzzy: any word in transcript close to "corvus"
        words = set(t.split())
        return bool(words & self._CORVUS_VARIANTS)

    def _strip_wake_word(self, text: str) -> str:
        t = text.lower().replace(",", "").replace(".", "")
        # Strip exact wake words
        for w in settings.wake_word_list:
            if t.startswith(w):
                text = text[len(w):].strip().lstrip(",").strip()
                return text
        # Strip fuzzy variants at start: "Hey Gorbus, ..." → "..."
        words = t.split()
        skip = 0
        for i, word in enumerate(words[:3]):
            if word in self._CORVUS_VARIANTS or word in ("hey", "so", "ok", "okay"):
                skip = i + 1
            else:
                break
        if skip:
            text = " ".join(text.split()[skip:]).strip()
        return text

    # ── Main loop ──────────────────────────────────────────────────────────────

    async def run(self):
        self._running = True
        self._stt_engine = self._load_whisper()
        loop = asyncio.get_event_loop()

        while self._running:
            if not await self._open_mic(loop):
                await asyncio.sleep(5)  # retry mic every 5s
                continue

            try:
                await self._run_loop(loop)
            except Exception as e:
                print(f"[CORVUS Voice] Loop error: {e}")
                await asyncio.sleep(1)
            finally:
                self._close_mic()

    async def _open_mic(self, loop) -> bool:
        try:
            import pyaudio
            self._pa     = pyaudio.PyAudio()
            self._stream = self._pa.open(
                format=pyaudio.paInt16, channels=1,
                rate=SAMPLE_RATE, input=True,
                frames_per_buffer=CHUNK_SIZE,
            )
            print(f"[CORVUS Voice] Microphone online — STT: {self._stt_engine} — listening for wake word")
            return True
        except Exception as e:
            print(f"[CORVUS Voice] Microphone unavailable: {e}")
            return False

    def _close_mic(self):
        try:
            if self._stream:
                self._stream.stop_stream()
                self._stream.close()
        except Exception:
            pass
        try:
            if self._pa:
                self._pa.terminate()
        except Exception:
            pass
        self._stream = None
        self._pa     = None

    async def _run_loop(self, loop):
        while self._running:
            try:
                if not self._awake:
                    await self._monitor_for_wake(loop)
                else:
                    await self._record_and_process(loop)
            except OSError as e:
                print(f"[CORVUS Voice] Mic disconnected: {e} — will reconnect")
                return  # exit inner loop → outer loop retries open_mic
            except Exception as e:
                print(f"[CORVUS Voice] Error: {e}")
                await asyncio.sleep(0.5)

    async def _monitor_for_wake(self, loop):
        """Accumulate WAKE_CHUNK_SECS of audio; energy-gate before Whisper."""
        frames      = []
        chunk_start = time.time()

        while not self._awake and self._running:
            try:
                data = await loop.run_in_executor(
                    None, self._stream.read, CHUNK_SIZE, False
                )
            except OSError:
                raise  # bubble up for reconnect

            frames.append(data)

            if time.time() - chunk_start >= WAKE_CHUNK_SECS:
                audio = b"".join(frames)
                frames      = []
                chunk_start = time.time()

                # Energy gate — skip Whisper on silence
                if not self._has_speech_energy(audio):
                    continue

                # beam_size=3 — better accuracy for wake word ("corvus" misheard as "go" at beam=1)
                text = await self._transcribe(audio, beam_size=3)
                if text:
                    print(f"[CORVUS Voice] Monitoring heard: '{text}'")
                    words = [w for w in re.findall(r"[a-zA-Z']+", text) if len(w) >= 2]
                    is_wake     = self._contains_wake_word(text)
                    is_speech   = len(words) >= 2  # any coherent sentence wakes CORVUS
                    if is_wake or is_speech:
                        reason = "wake word" if is_wake else "auto-wake on speech"
                        print(f"[CORVUS Voice] Waking ({reason})")
                        self._awake = True
                        if self._on_wake:
                            await self._on_wake()
                        # Auto-wake: hand the heard text straight to the dispatcher
                        # so we don't lose the command the user already spoke.
                        if not is_wake and self._on_transcript and not self._silenced:
                            clean = self._strip_wake_word(text)
                            if clean:
                                await self._on_transcript(clean)

    async def _emit_partial(self, audio_bytes: bytes):
        """Transcribe accumulated audio and broadcast a partial caption."""
        if self._partial_busy or not self._on_partial_transcript:
            return
        self._partial_busy = True
        try:
            text = await self._transcribe(audio_bytes, beam_size=1)
            if text:
                await self._on_partial_transcript(text)
        except Exception:
            pass
        finally:
            self._partial_busy = False

    async def _record_and_process(self, loop):
        """Record until silence, then transcribe and dispatch."""
        frames         = []
        silence_start  = None
        speech_seen    = False   # don't end on silence until voice has been heard
        start          = time.time()
        last_partial   = time.time()

        while self._running:
            try:
                data = await loop.run_in_executor(
                    None, self._stream.read, CHUNK_SIZE, False
                )
            except OSError:
                raise

            frames.append(data)
            rms = self._rms(data)

            if rms >= SPEECH_THRESHOLD:
                speech_seen = True
                silence_start = None
            elif speech_seen and self._is_silent(data):
                if silence_start is None:
                    silence_start = time.time()
                elif time.time() - silence_start > SILENCE_DURATION:
                    break
            elif speech_seen:
                silence_start = None

            if time.time() - start > MAX_RECORDING_SECS:
                break

            # Fire partial transcription every PARTIAL_INTERVAL seconds
            now = time.time()
            if now - last_partial >= PARTIAL_INTERVAL and len(frames) >= 20:
                last_partial = now
                partial_audio = b"".join(frames)
                if self._has_speech_energy(partial_audio):
                    asyncio.create_task(self._emit_partial(partial_audio))

        audio = b"".join(frames)

        # Speaker verification gate
        try:
            from .voice_fingerprint import voice_fingerprint
            score = await voice_fingerprint.verify(audio)
            if score < voice_fingerprint.threshold:
                print(f"[CORVUS Voice] Speaker mismatch (score={score:.2f})")
                self._awake = False
                return
        except Exception:
            pass

        # beam_size=3 — good balance for tiny.en
        text = await self._transcribe(audio, beam_size=3)

        if text:
            clean = self._strip_wake_word(text)
            print(f"[CORVUS Voice] Heard: '{clean}'")
            if any(cmd in clean.lower() for cmd in ["sleep", "shut up", "quiet", "stop listening"]):
                self._awake = False
                if self._on_sleep:
                    await self._on_sleep()
                return
            if clean and self._on_transcript and not self._silenced:
                await self._on_transcript(clean)

        # Short cooldown only — TTS echo is suppressed by `silence()` in the TTS
        # path. Long cooldown here is what made CORVUS feel "frozen" after the
        # first command, so keep it tight.
        await asyncio.sleep(0.35)

    # ── External control ───────────────────────────────────────────────────────

    def wake(self):
        self._awake = True

    def sleep(self):
        self._awake = False

    def silence(self):
        self._silenced = True

    def unsilence(self):
        self._silenced = False

    def stop(self):
        self._running = False
        self._close_mic()
        print("[CORVUS Voice] Voice input offline")


voice_in = VoiceInput()

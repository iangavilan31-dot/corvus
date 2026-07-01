"""
CORVUS Voice Fingerprint — speaker verification to gate transcripts.

Purpose: Prevent false wake-word triggers from YouTube, meetings, TV,
or other people speaking near the microphone.

How it works:
  1. User speaks for ~3s during enrollment
  2. A speaker embedding vector is extracted and stored in SQLite
  3. On every subsequent voice command, the audio is compared to the
     enrolled embedding using cosine similarity
  4. If similarity < threshold → transcript is silently rejected
  5. If no enrollment → pass-through (disabled, all audio accepted)

Embedding engine priority (graceful fallback):
  1. resemblyzer  — pretrained GE2E speaker encoder, ~10MB, best accuracy
  2. scipy MFCC   — librosa-style MFCC delta features, no extra models
  3. numpy energy — spectral centroid + ZCR + energy, minimal features

Threshold guidance:
  0.80 — strict (same mic + room only, rejects slight position changes)
  0.72 — default (good balance, rejects most background voices)
  0.60 — permissive (rejects obviously different voices only)
"""

import io
import sqlite3
import struct
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import asyncio

import numpy as np

DB_PATH = Path.home() / "Documents" / "CORVUS" / "voice_fingerprint.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SAMPLE_RATE  = 16000
VERIFY_THRESHOLD_DEFAULT = 0.72   # cosine similarity minimum
MIN_AUDIO_SEC = 0.5               # skip verification on very short clips


# ── Embedding backends ─────────────────────────────────────────────────────────

def _embed_resemblyzer(pcm_bytes: bytes) -> Optional[np.ndarray]:
    """GE2E speaker embedding via resemblyzer. pip install resemblyzer"""
    try:
        from resemblyzer import VoiceEncoder, preprocess_wav
        import soundfile as sf

        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm_bytes)
        buf.seek(0)

        wav, sr = sf.read(buf, dtype='float32')
        wav = preprocess_wav(wav, source_sr=sr)
        encoder = VoiceEncoder()
        embed = encoder.embed_utterance(wav)
        return embed.astype(np.float32)
    except ImportError:
        return None
    except Exception as e:
        print(f"[VoiceFingerprint] resemblyzer error: {e}")
        return None


def _embed_mfcc(pcm_bytes: bytes) -> Optional[np.ndarray]:
    """MFCC delta features via scipy. Decent accuracy, no model download."""
    try:
        from scipy.fft import fft
        from scipy.signal import get_window

        # PCM bytes → float array
        n = len(pcm_bytes) // 2
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) < SAMPLE_RATE * MIN_AUDIO_SEC:
            return None

        # Short-time magnitude spectrum (40ms frames, 50% overlap)
        frame_len = int(0.04 * SAMPLE_RATE)
        hop       = frame_len // 2
        window    = get_window('hann', frame_len)
        n_frames  = max(1, (len(samples) - frame_len) // hop)
        frames    = np.stack([
            samples[i*hop : i*hop + frame_len] * window
            for i in range(n_frames)
            if i*hop + frame_len <= len(samples)
        ])
        mag_spec = np.abs(fft(frames, axis=1))[:, :frame_len // 2]

        # Mel filterbank (40 filters)
        n_mels = 40
        fmin, fmax = 80.0, 8000.0
        mel_min = 2595 * np.log10(1 + fmin / 700)
        mel_max = 2595 * np.log10(1 + fmax / 700)
        mel_pts = np.linspace(mel_min, mel_max, n_mels + 2)
        hz_pts  = 700 * (10 ** (mel_pts / 2595) - 1)
        bins    = np.floor((frame_len + 1) * hz_pts / SAMPLE_RATE).astype(int)
        fbank   = np.zeros((n_mels, frame_len // 2))
        for m in range(1, n_mels + 1):
            l, c, r = bins[m-1], bins[m], bins[m+1]
            for k in range(l, c):
                fbank[m-1, k] = (k - l) / (c - l + 1e-8)
            for k in range(c, r):
                fbank[m-1, k] = (r - k) / (r - c + 1e-8)

        log_mel  = np.log(mag_spec @ fbank.T + 1e-8)       # (n_frames, 40)
        mu       = log_mel.mean(axis=0)                      # mean per filter
        sigma    = log_mel.std(axis=0) + 1e-8               # std per filter
        embed    = np.concatenate([mu, sigma])               # 80-dim
        return embed.astype(np.float32)
    except Exception as e:
        print(f"[VoiceFingerprint] MFCC error: {e}")
        return None


def _embed_energy(pcm_bytes: bytes) -> Optional[np.ndarray]:
    """Minimal numpy spectral features. Low accuracy but zero deps."""
    try:
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) < SAMPLE_RATE * MIN_AUDIO_SEC:
            return None
        # 8 energy bands + ZCR + RMS
        bands = np.array_split(samples, 8)
        energy  = np.array([np.mean(b ** 2) for b in bands])
        zcr     = np.mean(np.abs(np.diff(np.sign(samples)))) / 2
        rms     = np.sqrt(np.mean(samples ** 2))
        embed   = np.concatenate([energy, [zcr, rms]])
        return embed.astype(np.float32)
    except Exception as e:
        print(f"[VoiceFingerprint] Energy embed error: {e}")
        return None


def _extract_embedding(pcm_bytes: bytes) -> Optional[np.ndarray]:
    """Cascaded embedding extraction — best available engine."""
    embed = _embed_resemblyzer(pcm_bytes)
    if embed is not None:
        return embed
    embed = _embed_mfcc(pcm_bytes)
    if embed is not None:
        return embed
    return _embed_energy(pcm_bytes)


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if a.shape != b.shape:
        return 0.0
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a < 1e-8 or norm_b < 1e-8:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


# ── Main class ─────────────────────────────────────────────────────────────────

@dataclass
class FingerprintState:
    enrolled: bool = False
    threshold: float = VERIFY_THRESHOLD_DEFAULT
    last_score: float = 1.0
    last_reject: bool = False
    engine: str = "none"


class VoiceFingerprintEngine:
    """
    Speaker verification gate for voice transcripts.

    Usage:
      # Enrollment (call once, user speaks)
      await fingerprint.enroll(pcm_bytes)

      # Verification (call on every transcript audio)
      score = await fingerprint.verify(pcm_bytes)
      if score < fingerprint.threshold:
          return  # not the user — skip transcript
    """

    def __init__(self):
        self.state = FingerprintState()
        self._enrolled_embedding: Optional[np.ndarray] = None
        self._db: Optional[sqlite3.Connection] = None
        self._init_db()

    def _init_db(self):
        try:
            self._db = sqlite3.connect(str(DB_PATH), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS fingerprint (
                    id INTEGER PRIMARY KEY,
                    embedding BLOB,
                    engine TEXT,
                    threshold REAL,
                    created_at TEXT
                )
            """)
            self._db.commit()
            self._load()
        except Exception as e:
            print(f"[VoiceFingerprint] DB error: {e}")

    def _load(self):
        try:
            row = self._db.execute(
                "SELECT embedding, engine, threshold FROM fingerprint ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row:
                blob, engine, threshold = row
                self._enrolled_embedding = np.frombuffer(blob, dtype=np.float32).copy()
                self.state.enrolled = True
                self.state.engine = engine
                self.state.threshold = threshold
                print(f"[VoiceFingerprint] Loaded enrollment ({engine}, threshold={threshold:.2f})")
        except Exception as e:
            print(f"[VoiceFingerprint] Load error: {e}")

    def _save(self, embedding: np.ndarray, engine: str):
        try:
            from datetime import datetime
            blob = embedding.astype(np.float32).tobytes()
            self._db.execute("DELETE FROM fingerprint")
            self._db.execute(
                "INSERT INTO fingerprint VALUES (NULL, ?, ?, ?, ?)",
                (blob, engine, self.state.threshold, datetime.now().isoformat()),
            )
            self._db.commit()
        except Exception as e:
            print(f"[VoiceFingerprint] Save error: {e}")

    @property
    def enabled(self) -> bool:
        return self.state.enrolled

    @property
    def threshold(self) -> float:
        return self.state.threshold

    def set_threshold(self, t: float):
        self.state.threshold = max(0.4, min(0.95, t))

    async def enroll(self, pcm_bytes: bytes) -> bool:
        """
        Extract speaker embedding from enrollment audio.
        Returns True if successful.
        """
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, self._enroll_sync, pcm_bytes)
        return result

    def _enroll_sync(self, pcm_bytes: bytes) -> bool:
        embed = _extract_embedding(pcm_bytes)
        if embed is None:
            print("[VoiceFingerprint] Enrollment failed — no embedding extracted")
            return False
        self._enrolled_embedding = embed
        self.state.enrolled = True

        # Detect which engine we used
        if _embed_resemblyzer(pcm_bytes) is not None:
            engine = "resemblyzer"
        elif _embed_mfcc(pcm_bytes) is not None:
            engine = "mfcc"
        else:
            engine = "energy"
        self.state.engine = engine
        self._save(embed, engine)
        print(f"[VoiceFingerprint] Enrolled — engine={engine}, dim={embed.shape[0]}, threshold={self.state.threshold:.2f}")
        return True

    async def verify(self, pcm_bytes: bytes) -> float:
        """
        Returns cosine similarity [0, 1] against enrolled voice.
        Returns 1.0 if not enrolled (pass-through).
        """
        if not self.enabled or self._enrolled_embedding is None:
            return 1.0

        # Skip very short audio (< MIN_AUDIO_SEC)
        num_samples = len(pcm_bytes) // 2
        if num_samples < SAMPLE_RATE * MIN_AUDIO_SEC:
            return 1.0

        loop = asyncio.get_event_loop()
        score = await loop.run_in_executor(None, self._verify_sync, pcm_bytes)
        self.state.last_score = score
        self.state.last_reject = score < self.state.threshold
        if self.state.last_reject:
            print(f"[VoiceFingerprint] Rejected (score={score:.3f} < {self.state.threshold:.2f})")
        return score

    def _verify_sync(self, pcm_bytes: bytes) -> float:
        embed = _extract_embedding(pcm_bytes)
        if embed is None:
            return 1.0
        return _cosine_similarity(self._enrolled_embedding, embed)

    def clear(self):
        """Remove enrollment."""
        self._enrolled_embedding = None
        self.state.enrolled = False
        self.state.engine = "none"
        try:
            if self._db:
                self._db.execute("DELETE FROM fingerprint")
                self._db.commit()
        except Exception:
            pass
        print("[VoiceFingerprint] Enrollment cleared")

    def get_status(self) -> dict:
        return {
            "enrolled": self.state.enrolled,
            "engine": self.state.engine,
            "threshold": self.state.threshold,
            "last_score": round(self.state.last_score, 3),
            "last_reject": self.state.last_reject,
        }


voice_fingerprint = VoiceFingerprintEngine()

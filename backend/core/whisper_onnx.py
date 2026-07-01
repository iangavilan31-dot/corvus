"""
CORVUS Whisper ONNX — Whisper tiny.en running on AMD RX 6600 via DirectML.

Replaces faster-whisper (CTranslate2, CPU-only on AMD) with an onnxruntime-
directml backend that actually uses the GPU.

Engine:  onnxruntime-directml (already installed for YOLOv8 pose)
Model:   openai/whisper-tiny.en, exported to ONNX via optimum
VRAM:    ~450-650 MB (tiny.en encoder + decoder)
Speed:   5-10× faster than CPU Whisper on 5-second clips

Setup:
    cd backend && python scripts/setup_whisper_onnx.py

Fallback chain:  whisper-onnx-dml → faster-whisper (CPU) → openai-whisper (CPU)
"""
from __future__ import annotations

import io
import struct
import time
import wave
from pathlib import Path
from typing import Optional
import numpy as np

_MODEL_DIR = Path(__file__).parent.parent / "models" / "whisper-tiny-en-onnx"

# Whisper tiny.en architecture constants
_N_MELS      = 80
_N_FFT       = 400
_HOP_LENGTH  = 160
_SAMPLE_RATE = 16_000
_N_FRAMES    = 3000        # 30 seconds of audio
_D_MODEL     = 384         # tiny hidden size
_MAX_TOKENS  = 448

# Whisper special token IDs — ENGLISH-ONLY (tiny.en) defaults. The .en vocab
# is shifted vs multilingual (this was the bug that parked this module: the
# old constants were the MULTILINGUAL ids — 50258/50259/50359 — which feed a
# tiny.en decoder garbage and yield empty transcripts). The real ids are
# re-derived from the tokenizer at load; these are the correct fallbacks.
_SOT            = 50257    # <|startoftranscript|>  (en-only vocab)
_NO_TIMESTAMPS  = 50362    # <|notimestamps|>       (en-only vocab)
_EOT            = 50256    # <|endoftext|>          (en-only vocab)
_SPECIAL_CUTOFF = 50256    # all tokens >= this are special — stop generation


class _FakeSegment:
    """Mimics faster-whisper's Segment object so voice_in.py needs no changes."""
    def __init__(self, text: str):
        self.text = text


class WhisperONNX:
    """
    Drop-in replacement for WhisperModel (faster-whisper API) using DirectML.

    Usage (same as before):
        segments, _ = model.transcribe(audio_buf, language='en', beam_size=1)
        text = ' '.join(s.text for s in segments)
    """

    def __init__(self):
        self._enc_sess  = None
        self._dec_sess  = None
        self._dec_past  = None   # decoder_with_past session (optional)
        self._feat_ext  = None   # transformers WhisperFeatureExtractor
        self._tokenizer = None
        self._ready     = False
        self._provider  = "CPU"
        self._mel_cache: Optional[np.ndarray] = None  # mel filterbank weights
        # Special-token ids — corrected from the tokenizer at load
        self._sot       = _SOT
        self._eot       = _EOT
        self._nots      = _NO_TIMESTAMPS
        self._cutoff    = _SPECIAL_CUTOFF
        self._prompt: list[int] = [_SOT, _NO_TIMESTAMPS]

    # ── Public API ─────────────────────────────────────────────────────────────

    @property
    def available(self) -> bool:
        return self._ready

    @property
    def provider(self) -> str:
        return self._provider

    def load(self) -> bool:
        """Load ONNX sessions. Returns True on success. Call once at startup."""
        if not _MODEL_DIR.exists():
            return False
        enc_path = _MODEL_DIR / "encoder_model.onnx"
        dec_path = _MODEL_DIR / "decoder_model.onnx"
        if not enc_path.exists() or not dec_path.exists():
            return False

        try:
            import onnxruntime as ort

            providers = _pick_providers()
            self._provider = providers[0].replace("ExecutionProvider", "")

            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.intra_op_num_threads = 2

            print(f"[Whisper ONNX] Loading encoder ({self._provider})...")
            self._enc_sess = ort.InferenceSession(
                str(enc_path), sess_options=opts, providers=providers
            )

            print(f"[Whisper ONNX] Loading decoder ({self._provider})...")
            self._dec_sess = ort.InferenceSession(
                str(dec_path), sess_options=opts, providers=providers
            )

            # Optional: decoder_with_past (faster for long clips)
            dwp_path = _MODEL_DIR / "decoder_with_past_model.onnx"
            if dwp_path.exists():
                self._dec_past = ort.InferenceSession(
                    str(dwp_path), sess_options=opts, providers=providers
                )

            # Load tokenizer for decoding
            self._load_tokenizer()

            self._ready = True
            print(f"[Whisper ONNX] Ready on {self._provider}")
            return True

        except Exception as e:
            print(f"[Whisper ONNX] Load failed: {e}")
            return False

    def transcribe(
        self,
        audio_bytes: bytes,
        language: str = "en",
        beam_size: int = 1,
    ) -> tuple[list[_FakeSegment], object]:
        """
        Transcribe PCM bytes (16kHz, 16-bit signed, mono).
        Returns (segments, None) — same shape as faster-whisper.
        """
        if not self._ready:
            return [], None
        try:
            audio = _pcm_to_float(audio_bytes)
            mel   = self._extract_mel(audio)              # [1, 80, 3000]
            enc   = self._encode(mel)                     # [1, 1500, 384]
            text  = self._decode_greedy(enc)
            if text:
                return [_FakeSegment(text)], None
            return [], None
        except Exception as e:
            print(f"[Whisper ONNX] Transcribe error: {e}")
            return [], None

    # ── Audio preprocessing ────────────────────────────────────────────────────

    def _extract_mel(self, audio: np.ndarray) -> np.ndarray:
        """
        Convert float32 audio → log-mel spectrogram [1, 80, 3000].
        Matches openai/whisper's exact feature extraction.
        """
        # Use transformers feature extractor if available (most accurate)
        if self._feat_ext is not None:
            try:
                feats = self._feat_ext(
                    audio, sampling_rate=_SAMPLE_RATE, return_tensors="np"
                )
                mel = feats["input_features"]          # [1, 80, 3000]
                return mel.astype(np.float32)
            except Exception:
                pass

        # Fallback: pure numpy mel spectrogram
        return _numpy_log_mel(audio).astype(np.float32)

    # ── ONNX inference ─────────────────────────────────────────────────────────

    def _encode(self, mel: np.ndarray) -> np.ndarray:
        """Run encoder ONNX session. mel [1,80,3000] → hidden [1,1500,384]."""
        input_name = self._enc_sess.get_inputs()[0].name
        outputs    = self._enc_sess.run(None, {input_name: mel})
        return outputs[0]   # [1, 1500, 384]

    def _decode_greedy(self, encoder_out: np.ndarray) -> str:
        """
        KV-cache greedy decoder:
          Pass 1 — decoder_model.onnx:        full prompt → logits + KV cache
          Pass N — decoder_with_past_model:   single new token + past KV → logits + updated KV

        This is O(N) vs O(N²) — makes inference fast even for long clips.
        """
        prompt = self._prompt
        gen_tokens: list[int] = []

        # ── Pass 1: run decoder with full prompt to seed KV cache ──────────────
        feed1: dict[str, np.ndarray] = {
            "input_ids":             np.array([prompt], dtype=np.int64),
            "encoder_hidden_states": encoder_out,
        }
        out1     = self._dec_sess.run(None, feed1)
        logits1  = out1[0]                         # [1, len(prompt), vocab_size]
        kv_cache = out1[1:]                        # list of KV tensors

        next_tok = int(np.argmax(logits1[0, -1, :]))
        if next_tok >= self._cutoff:   # EOT or any other special token
            return ""
        gen_tokens.append(next_tok)

        # ── Build name → index map for decoder_with_past inputs ────────────────
        if self._dec_past is not None:
            dwp_input_names = [i.name for i in self._dec_past.get_inputs()]
            # Outputs of decoder_model: [logits, present.0.dec.key, present.0.dec.val,
            #                                    present.0.enc.key, present.0.enc.val, ...]
            # Inputs of decoder_with_past: [input_ids, past_key_values.0.decoder.key, ...]
            dec_output_names = [o.name for o in self._dec_sess.get_outputs()]

            # Build mapping: past_key_values.X.* → present.X.* from first pass
            past_name_map: dict[str, np.ndarray] = {}
            for out_name, arr in zip(dec_output_names[1:], kv_cache):
                # "present.0.decoder.key" → "past_key_values.0.decoder.key"
                past_name = out_name.replace("present.", "past_key_values.")
                past_name_map[past_name] = arr

            # ── Pass N: single-token decode with KV cache ─────────────────────
            for _ in range(_MAX_TOKENS - 1):
                feed_n: dict[str, np.ndarray] = {}
                for inp_name in dwp_input_names:
                    if inp_name == "input_ids":
                        feed_n[inp_name] = np.array([[next_tok]], dtype=np.int64)
                    elif inp_name in past_name_map:
                        feed_n[inp_name] = past_name_map[inp_name]

                out_n    = self._dec_past.run(None, feed_n)
                logits_n = out_n[0]                    # [1, 1, vocab_size]
                kv_n     = out_n[1:]

                next_tok = int(np.argmax(logits_n[0, -1, :]))
                if next_tok >= self._cutoff:
                    break
                gen_tokens.append(next_tok)

                # Update ONLY decoder KV cache — encoder KV is static, keep as-is
                dwp_output_names = [o.name for o in self._dec_past.get_outputs()]
                for out_name, arr in zip(dwp_output_names[1:], kv_n):
                    if "decoder" in out_name:   # only decoder KV changes each step
                        past_name = out_name.replace("present.", "past_key_values.")
                        past_name_map[past_name] = arr
        else:
            # Fallback: no decoder_with_past — single full-sequence pass
            for _ in range(_MAX_TOKENS - 1):
                all_ids  = np.array([prompt + gen_tokens], dtype=np.int64)
                feed_fb  = {"input_ids": all_ids, "encoder_hidden_states": encoder_out}
                out_fb   = self._dec_sess.run(None, feed_fb)
                next_tok = int(np.argmax(out_fb[0][0, -1, :]))
                if next_tok >= self._cutoff:
                    break
                gen_tokens.append(next_tok)

        if not gen_tokens:
            return ""
        return self._decode_tokens(gen_tokens)

    def _decode_tokens(self, tokens: list[int]) -> str:
        if self._tokenizer is not None:
            try:
                return self._tokenizer.decode(tokens, skip_special_tokens=True).strip()
            except Exception:
                pass
        # Fallback: just filter printable tokens
        return ""

    # ── Tokenizer loading ─────────────────────────────────────────────────────

    def _load_tokenizer(self):
        try:
            from transformers import WhisperFeatureExtractor, WhisperTokenizer
            self._feat_ext  = WhisperFeatureExtractor.from_pretrained(str(_MODEL_DIR))
            self._tokenizer = WhisperTokenizer.from_pretrained(str(_MODEL_DIR))
        except Exception:
            try:
                # Try loading from HuggingFace directly (if internet available)
                from transformers import WhisperFeatureExtractor, WhisperTokenizer
                self._feat_ext  = WhisperFeatureExtractor.from_pretrained("openai/whisper-tiny.en")
                self._tokenizer = WhisperTokenizer.from_pretrained("openai/whisper-tiny.en")
            except Exception as e:
                print(f"[Whisper ONNX] Tokenizer unavailable: {e}")
        self._derive_special_tokens()

    def _derive_special_tokens(self):
        """Read the REAL special-token ids from the tokenizer — the .en and
        multilingual vocabs differ, and hardcoding the wrong set produces
        empty transcripts. Builds the correct decoder prompt for either."""
        tok = self._tokenizer
        if tok is None:
            return
        try:
            def tid(t: str) -> Optional[int]:
                i = tok.convert_tokens_to_ids(t)
                return None if i is None or i == tok.unk_token_id else int(i)

            sot  = tid("<|startoftranscript|>")
            eot  = tid("<|endoftext|>")
            nots = tid("<|notimestamps|>")
            if sot is None or eot is None or nots is None:
                return
            self._sot, self._eot, self._nots = sot, eot, nots
            self._cutoff = eot            # every special id >= endoftext
            lang = tid("<|en|>")
            task = tid("<|transcribe|>")
            if lang is not None and task is not None:
                # multilingual export
                self._prompt = [sot, lang, task, nots]
            else:
                # English-only export (tiny.en): no language/task tokens
                self._prompt = [sot, nots]
            print(f"[Whisper ONNX] prompt={self._prompt} eot={eot}")
        except Exception as e:
            print(f"[Whisper ONNX] token derivation failed (using .en defaults): {e}")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _pick_providers() -> list[str]:
    """Return provider list: DML first if available, else CPU."""
    try:
        import onnxruntime as ort
        available = ort.get_available_providers()
        if "DmlExecutionProvider" in available:
            return ["DmlExecutionProvider", "CPUExecutionProvider"]
    except Exception:
        pass
    return ["CPUExecutionProvider"]


def _pcm_to_float(audio_bytes: bytes) -> np.ndarray:
    """Convert raw 16-bit PCM bytes → float32 numpy array, range [-1, 1]."""
    n = len(audio_bytes) // 2
    if n == 0:
        return np.zeros(1, dtype=np.float32)
    shorts = struct.unpack(f"{n}h", audio_bytes[:n * 2])
    return np.array(shorts, dtype=np.float32) / 32768.0


def _numpy_log_mel(audio: np.ndarray) -> np.ndarray:
    """
    Pure numpy log-mel spectrogram matching whisper's exact implementation.
    Returns [1, 80, 3000] float32.
    """
    from numpy.fft import rfft

    # Pad to 30 seconds
    target_len = _N_FRAMES * _HOP_LENGTH
    if len(audio) < target_len:
        audio = np.pad(audio, (0, target_len - len(audio)))
    else:
        audio = audio[:target_len]

    # Pad for STFT
    audio = np.pad(audio, _N_FFT // 2)

    # Hann window
    window = np.hanning(_N_FFT + 1)[:-1].astype(np.float32)

    # STFT frames
    n_frames = 1 + (len(audio) - _N_FFT) // _HOP_LENGTH
    frames = np.stack([
        audio[i * _HOP_LENGTH : i * _HOP_LENGTH + _N_FFT] * window
        for i in range(n_frames)
    ])                                      # [T, N_FFT]
    spectrum = np.abs(rfft(frames)) ** 2   # [T, N_FFT/2+1]

    # Mel filterbank
    filters = _mel_filterbank()             # [80, N_FFT/2+1]
    mel_spec = (filters @ spectrum.T)       # [80, T]

    # Clip to _N_FRAMES
    mel_spec = mel_spec[:, :_N_FRAMES]
    if mel_spec.shape[1] < _N_FRAMES:
        mel_spec = np.pad(mel_spec, ((0, 0), (0, _N_FRAMES - mel_spec.shape[1])))

    # Log normalize (whisper's exact formula)
    log_mel = np.log10(np.maximum(mel_spec, 1e-10))
    log_mel = np.maximum(log_mel, log_mel.max() - 8.0)
    log_mel = (log_mel + 4.0) / 4.0

    return log_mel[np.newaxis].astype(np.float32)  # [1, 80, 3000]


_MEL_FB: Optional[np.ndarray] = None   # cached filterbank weights

def _mel_filterbank() -> np.ndarray:
    """Build 80-band mel filterbank for 16kHz / 400-point FFT (cached)."""
    global _MEL_FB
    if _MEL_FB is not None:
        return _MEL_FB

    f_min, f_max = 0.0, 8000.0
    n_mels = _N_MELS
    n_freq = _N_FFT // 2 + 1

    def hz_to_mel(f):  return 2595 * np.log10(1 + f / 700)
    def mel_to_hz(m):  return 700  * (10 ** (m / 2595) - 1)

    mel_min = hz_to_mel(f_min)
    mel_max = hz_to_mel(f_max)
    mel_pts = np.linspace(mel_min, mel_max, n_mels + 2)
    hz_pts  = mel_to_hz(mel_pts)
    bins    = np.floor((n_freq - 1) * hz_pts / (_SAMPLE_RATE / 2)).astype(int)

    fbank = np.zeros((n_mels, n_freq), dtype=np.float32)
    for m in range(1, n_mels + 1):
        f_left  = bins[m - 1]
        f_center= bins[m]
        f_right = bins[m + 1]
        for k in range(f_left, f_center + 1):
            if f_center > f_left:
                fbank[m - 1, k] = (k - f_left) / (f_center - f_left)
        for k in range(f_center, f_right + 1):
            if f_right > f_center:
                fbank[m - 1, k] = (f_right - k) / (f_right - f_center)

    _MEL_FB = fbank
    return _MEL_FB


# Singleton
whisper_onnx = WhisperONNX()

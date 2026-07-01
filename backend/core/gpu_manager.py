"""
CORVUS GPU Manager — DirectML VRAM budget + ONNX model lifecycle for AMD RX 6600.

Memory layout (RX 6600 — 8 GB GDDR6):
  Driver / OS overhead   ~400 MB  (always reserved)
  ONNX vision models     ~120 MB  (pose + future depth / segment models)
  Ollama qwen2.5:7b Q4  ~4200 MB  (chat — fits alone)
  Ollama llava:7b Q4    ~4700 MB  (vision — swaps with qwen2.5 via keep_alive)
  Free buffer            ~3280 MB  (when qwen2.5 loaded)

Adding future models:
  Call gpu_manager.register_model(name, path, vram_mb) at module init.
  The manager tracks allocation against the budget and warns when over.

DirectML works on every DirectX 12 GPU — AMD, Intel, NVIDIA.
No separate ROCm / CUDA install needed for ONNX inference.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# ── VRAM constants for RX 6600 (update if user upgrades GPU) ──────────────────
TOTAL_VRAM_MB    = 8_192
DRIVER_OVERHEAD  = 400
OLLAMA_CHAT_MB   = 4_200   # qwen2.5:7b Q4_K_M
OLLAMA_VISION_MB = 4_700   # llava:7b Q4_K_M (swaps, not concurrent)
VRAM_FOR_ONNX    = TOTAL_VRAM_MB - DRIVER_OVERHEAD - OLLAMA_CHAT_MB  # 3 592 MB


@dataclass
class ModelEntry:
    name:      str
    path:      str
    vram_mb:   int
    loaded:    bool   = False
    load_time: float  = 0.0
    last_used: float  = 0.0
    session:   object = field(default=None, repr=False)


class GPUManager:
    """
    Central registry for all ONNX models running under DirectML.

    Responsibilities:
      - Detect DirectML at startup, fall back to CPU gracefully.
      - Track VRAM allocation vs budget; warn but never hard-fail.
      - Lazy-load sessions on first use; cache thereafter.
      - Provide a single provider list so every model uses the same backend.

    Designed to be extended: new subsystems (depth, segmentation, face-id, …)
    call register_model() at import time and load_session() at inference time.
    """

    def __init__(self):
        self._lock          = threading.Lock()
        self._models:        dict[str, ModelEntry] = {}
        self._providers:     list[str]             = []
        self._dml_available: bool                  = False
        self._initialized:   bool                  = False

    # ── Initialization ─────────────────────────────────────────────────────────

    def initialize(self) -> bool:
        """Probe onnxruntime for DirectML support. Idempotent."""
        if self._initialized:
            return self._dml_available

        try:
            import onnxruntime as ort
            available = list(ort.get_available_providers())
            if "DmlExecutionProvider" in available:
                self._providers     = ["DmlExecutionProvider", "CPUExecutionProvider"]
                self._dml_available = True
                print("[CORVUS GPU] DirectML online — AMD RX 6600 active")
                print(f"[CORVUS GPU] ONNX VRAM budget: {VRAM_FOR_ONNX} MB")
            else:
                self._providers     = ["CPUExecutionProvider"]
                self._dml_available = False
                print("[CORVUS GPU] DirectML not found — ONNX running on CPU")
                print("             Run:  python scripts/setup_gpu.py  to enable GPU")
        except ImportError:
            self._providers     = ["CPUExecutionProvider"]
            self._dml_available = False
            print("[CORVUS GPU] onnxruntime not installed — CPU-only mode")

        self._initialized = True
        return self._dml_available

    # ── Model registry ─────────────────────────────────────────────────────────

    def register_model(self, name: str, path: str, vram_mb: int) -> ModelEntry:
        """
        Register a model for later loading.  Safe to call multiple times —
        subsequent calls with the same name update the path/vram fields only
        if the session has not yet been loaded.
        """
        with self._lock:
            if name in self._models and self._models[name].loaded:
                return self._models[name]
            entry = ModelEntry(name=name, path=path, vram_mb=vram_mb)
            self._models[name] = entry

        # Warn if over budget (soft-limit only — never raises)
        allocated = sum(e.vram_mb for e in self._models.values())
        if allocated > VRAM_FOR_ONNX:
            print(
                f"[CORVUS GPU] ⚠ VRAM budget exceeded: "
                f"{allocated} MB allocated > {VRAM_FOR_ONNX} MB budget. "
                f"Performance may degrade."
            )
        return entry

    def load_session(self, name: str):
        """
        Return a cached InferenceSession, loading it on first call.
        Returns None if the model was never registered or if loading fails.
        Thread-safe; loads outside the lock to avoid blocking callers.
        """
        if not self._initialized:
            self.initialize()

        with self._lock:
            entry = self._models.get(name)
            if entry is None:
                return None
            if entry.session is not None:
                entry.last_used = time.monotonic()
                return entry.session

        # ── Load outside lock (slow I/O + GPU warm-up) ────────────────────────
        try:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.enable_mem_pattern       = True
            opts.enable_cpu_mem_arena     = True

            sess = ort.InferenceSession(
                entry.path,
                providers=self._providers,
                sess_options=opts,
            )

            with self._lock:
                entry.session   = sess
                entry.loaded    = True
                entry.load_time = time.monotonic()
                entry.last_used = time.monotonic()

            backend = "DirectML (AMD GPU)" if self._dml_available else "CPU"
            print(f"[CORVUS GPU] ✓ {entry.name} loaded on {backend} (~{entry.vram_mb} MB)")
            return sess

        except Exception as exc:
            print(f"[CORVUS GPU] ✗ Failed to load '{name}': {exc}")
            return None

    # ── Accessors ──────────────────────────────────────────────────────────────

    @property
    def using_gpu(self) -> bool:
        return self._dml_available

    @property
    def providers(self) -> list[str]:
        if not self._initialized:
            self.initialize()
        return self._providers

    def status(self) -> dict:
        """Return a dict suitable for broadcasting to the frontend."""
        loaded = [e for e in self._models.values() if e.loaded]
        return {
            "backend":      "DirectML" if self._dml_available else "CPU",
            "vram_budget":  VRAM_FOR_ONNX,
            "vram_used":    sum(e.vram_mb for e in loaded),
            "models":       [{"name": e.name, "vram_mb": e.vram_mb} for e in loaded],
        }

    def summary(self) -> str:
        loaded = [e for e in self._models.values() if e.loaded]
        total  = sum(e.vram_mb for e in loaded)
        device = "DirectML (AMD RX 6600)" if self._dml_available else "CPU"
        lines  = [f"GPU Manager — {device}  |  {total}/{VRAM_FOR_ONNX} MB ONNX"]
        for e in loaded:
            lines.append(f"  {e.name:24s}  {e.vram_mb:4d} MB")
        return "\n".join(lines)


# Singleton — import this everywhere
gpu_manager = GPUManager()

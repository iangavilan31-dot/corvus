from pydantic_settings import BaseSettings
from pydantic import Field
from pathlib import Path
from typing import Optional


class Settings(BaseSettings):
    # ── AI Mode ──────────────────────────────────────────────────────────────
    cloud_mode: bool = Field(False, env="CLOUD_MODE")
    openai_api_key: Optional[str] = Field(None, env="OPENAI_API_KEY")
    anthropic_api_key: Optional[str] = Field(None, env="ANTHROPIC_API_KEY")

    # ── Local AI ─────────────────────────────────────────────────────────────
    ollama_base_url: str = Field("http://localhost:11434", env="OLLAMA_BASE_URL")
    local_model: str = Field("llama3.2:3b", env="LOCAL_MODEL")
    # Voice-intent stays on the FAST model (this GPU runs 3B in ~1-2s;
    # 8B+ is ~40s here — unusable for live voice, and 3B + the structured
    # prompt already reasons well). The autonomous agent — latency-tolerant,
    # runs in the background — uses a stronger planner.
    intent_model: str = Field("llama3.2:3b", env="INTENT_MODEL")
    agent_model: str = Field("llama3.1:8b", env="AGENT_MODEL")
    local_vision_model: str = Field("llava", env="VISION_MODEL")
    tts_engine: str = Field("piper", env="TTS_ENGINE")
    stt_engine: str = Field("faster-whisper", env="STT_ENGINE")

    # ── Cloud AI (optional) ───────────────────────────────────────────────────
    cloud_model: str = Field("gpt-4o", env="CLOUD_MODEL")
    cloud_vision_model: str = Field("gpt-4o", env="CLOUD_VISION_MODEL")

    # ── Coder (Claude preferred, GPT-4o fallback, local Ollama offline) ──────
    coder_model: str = Field("claude-sonnet-4-6", env="CODER_MODEL")
    # Local coding fallback — a purpose-built coder model beats the 3B chat
    # model at strict-JSON patch generation. Latency-tolerant path, so the
    # bigger model is worth the partial CPU offload on 8 GB VRAM.
    local_coder_model: str = Field("qwen2.5-coder:14b", env="LOCAL_CODER_MODEL")

    # ── Vision triggers ───────────────────────────────────────────────────────
    # 0 = disabled (analysis only on explicit scan/wake command — recommended)
    vision_interval: int = Field(0, env="VISION_INTERVAL")
    vision_on_wake: bool = Field(False, env="VISION_ON_WAKE")
    vision_on_message: bool = Field(False, env="VISION_ON_MESSAGE")

    # ── GPU / ONNX pipeline ───────────────────────────────────────────────────
    use_gpu: bool = Field(True, env="USE_GPU")               # DirectML on/off override
    models_dir: str = Field("models", env="MODELS_DIR")      # relative to backend/
    pose_skip_frames: int = Field(30, env="POSE_SKIP_FRAMES")     # ONNX pose every N frames
    posture_skip_frames: int = Field(90, env="POSTURE_SKIP_FRAMES")  # FaceMesh every N frames

    # ── Camera ────────────────────────────────────────────────────────────────
    # The spatial UI owns the webcam (browser MediaPipe). Backend keeps its
    # hands off it so the browser can open it. Set CAMERA_ENABLED=true only
    # if you want backend-side vision instead.
    camera_enabled: bool = Field(False, env="CAMERA_ENABLED")
    camera_index: int = Field(0, env="CAMERA_INDEX")
    frame_quality: int = Field(75, env="FRAME_QUALITY")

    # ── Workspace (for code editing) ──────────────────────────────────────────
    workspace_path: Optional[str] = Field(None, env="WORKSPACE_PATH")

    # ── Memory ────────────────────────────────────────────────────────────────
    vault_path: str = Field("../vault", env="VAULT_PATH")
    chroma_path: str = Field("../memory/chroma", env="CHROMA_PATH")
    sqlite_path: str = Field("../memory/corvus.db", env="SQLITE_PATH")

    # ── School / Homework ─────────────────────────────────────────────────────
    de_email: Optional[str] = Field(None, env="DE_EMAIL")
    de_password: Optional[str] = Field(None, env="DE_PASSWORD")
    google_email: Optional[str] = Field(None, env="GOOGLE_EMAIL")
    google_password: Optional[str] = Field(None, env="GOOGLE_PASSWORD")
    vhl_email: Optional[str] = Field(None, env="VHL_EMAIL")
    vhl_password: Optional[str] = Field(None, env="VHL_PASSWORD")

    # ── User ─────────────────────────────────────────────────────────────────
    user_name: str = Field("Ian", env="USER_NAME")

    # ── Voice ─────────────────────────────────────────────────────────────────
    wake_words: str = Field("hey nova,nova,nova listen", env="WAKE_WORDS")
    tts_voice: str = Field("onyx", env="TTS_VOICE")
    tts_speed: float = Field(0.95, env="TTS_SPEED")
    piper_model: str = Field("en_US-lessac-high", env="PIPER_MODEL")
    max_context_messages: int = Field(20, env="MAX_CONTEXT_MESSAGES")

    # ── Server ────────────────────────────────────────────────────────────────
    port: int = Field(8000, env="PORT")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def wake_word_list(self) -> list[str]:
        return [w.strip().lower() for w in self.wake_words.split(",")]

    @property
    def vault_dir(self) -> Path:
        return Path(self.vault_path).expanduser().resolve()

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.startswith("sk-"))

    @property
    def can_use_cloud(self) -> bool:
        return self.cloud_mode and self.has_openai


settings = Settings()

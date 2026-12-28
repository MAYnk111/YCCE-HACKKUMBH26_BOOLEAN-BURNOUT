"""Application configuration management using pydantic-settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="CEDALION_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    env: Literal["dev", "staging", "prod", "test"] = "dev"
    app_name: str = "Cedalion MED-04 AI Backend"
    version: str = "0.1.0"
    api_prefix: str = "/api/v1/ai"
    host: str = "0.0.0.0"
    port: int = 8000

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = False
    log_redact_clinical_text: bool = True

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:5173",
            "http://localhost:8080",
            "http://127.0.0.1:8080",
            "http://localhost:8767",
            "http://127.0.0.1:8767",
            "http://127.0.0.1:18769",
        ]
    )
    cors_origin_regex: str | None = Field(
        default=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    )

    # Authentication integration (Firebase Admin SDK + Supabase JWT)
    auth_mode: Literal["disabled", "optional", "required"] = "disabled"

    def model_post_init(self, __context: object) -> None:
        if self.env == "prod" and self.auth_mode == "disabled":
            raise ValueError("CEDALION_AUTH_MODE cannot be 'disabled' when CEDALION_ENV=prod.")
    # Temporary demo fallback flag (CEDALION_DEMO_RECOGNITION). Disabled by default.
    demo_recognition: bool = False
    firebase_project_id: str | None = None
    firebase_credentials_path: str | None = None
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_jwt_secret: str | None = None

    # Optional WebRTC STUN/TURN configuration (read from env; never hardcode credentials)
    turn_server_url: str | None = None
    turn_username: str | None = None
    turn_credential: str | None = None

    # Filesystem directories
    data_dir: Path = Path("./data")
    checkpoints_dir: Path = Path("./checkpoints")
    signkit_dir: Path = Path("./external/Sign-Kit")
    mediapipe_model_path: Path | None = None
    mediapipe_hand_model_path: Path | None = None
    whisper_download_dir: Path | None = None

    # Confidence thresholds for clinical translation safety
    confidence_high: float = Field(default=0.80, ge=0.0, le=1.0)
    confidence_confirm: float = Field(default=0.55, ge=0.0, le=1.0)

    # Downstream ML / LLM / Speech settings (activated in later phases)
    recognizer_backend: Literal["cedalion_ctc_transformer", "openhands_slgcn"] = "cedalion_ctc_transformer"
    openhands_python_path: Path | None = None
    openhands_checkpoint_dir: Path | None = None
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    whisper_model: str = "base.en"
    device: str = "cuda"

    # WebSocket operational limits
    ws_max_frame_landmarks: int = Field(default=1500, ge=1)
    ws_heartbeat_interval_sec: int = Field(default=30, ge=5)

    @field_validator("confidence_confirm")
    @classmethod
    def _validate_thresholds(cls, v: float, info) -> float:
        high = info.data.get("confidence_high", 0.80)
        if v > high:
            raise ValueError("confidence_confirm must be <= confidence_high")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()

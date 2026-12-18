"""Schemas for doctor speech-to-patient-ISL WebSocket streaming."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from cedalion.schemas.translation import SignKitAnimationStep


class SpeechWSClientEvent(BaseModel):
    """Inbound WebSocket message on /api/v1/ai/ws/speech."""

    type: Literal["session_start", "audio_config", "audio_chunk", "transcript_input", "end_of_speech", "ping"]
    session_id: str | None = None
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000)
    encoding: Literal["pcm_s16le", "opus", "wav", "webm"] = "pcm_s16le"
    audio_b64: str | None = None
    text: str | None = None
    sequence_id: int | None = Field(default=None, ge=0)


class SpeechWSServerEvent(BaseModel):
    """Outbound WebSocket message from /api/v1/ai/ws/speech."""

    type: Literal[
        "session_ack",
        "stt_partial",
        "stt_final",
        "patient_signed_output",
        "pong",
        "error",
    ]
    session_id: str
    sequence_id: int | None = None
    transcript: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False
    caption_text: str | None = None
    isl_glosses: list[str] = Field(default_factory=list)
    non_manual_cues: list[str] = Field(default_factory=list)
    clinical_slots: dict[str, Any] = Field(default_factory=dict)
    animations: list[SignKitAnimationStep] = Field(default_factory=list)
    missing_glosses: list[str] = Field(default_factory=list)
    coverage_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)
    stt_ready: bool = False
    signkit_ready: bool = False
    message: str | None = None

"""Versioned Phase 4F integration event schemas for real-time Patient <-> Doctor communication."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from cedalion.schemas.common import ConfidenceLevel
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.schemas.translation import SignKitPlaybackPlan

REALTIME_SCHEMA_VERSION = "1.0.0"


class _RealtimeBaseEvent(BaseModel):
    schema_version: str = REALTIME_SCHEMA_VERSION
    event_id: str = Field(default_factory=lambda: f"evt-{uuid4().hex[:12]}")
    sequence_id: int = Field(default=0, ge=0)
    consultation_id: str = Field(default="default", min_length=1, max_length=64)
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LandmarkBatchEvent(_RealtimeBaseEvent):
    type: Literal["landmark_batch"] = "landmark_batch"
    batch_id: str = Field(default_factory=lambda: f"batch-{uuid4().hex[:8]}")
    frames: list[LandmarkFrame] = Field(default_factory=list, max_length=300)
    capture_fps: float = Field(default=15.0, gt=0.0, le=120.0)
    dropped_frames: int = Field(default=0, ge=0)


class PartialRecognitionEvent(_RealtimeBaseEvent):
    type: Literal["partial_recognition"] = "partial_recognition"
    window_id: int = Field(ge=0)
    partial_gloss: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    is_stable: bool = False
    is_isolated_baseline: bool = True
    backend: str = "mock_streaming"
    model_mode: Literal["isolated", "continuous", "mock"] = "isolated"
    inference_latency_ms: float = Field(default=0.0, ge=0.0)


class FinalizedGlossEvent(_RealtimeBaseEvent):
    type: Literal["finalized_gloss_sequence"] = "finalized_gloss_sequence"
    gloss_sequence: list[str] = Field(default_factory=list)
    clinical_english: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    needs_confirmation: bool = True
    clarification_prompt: str | None = None
    is_isolated_baseline: bool = True
    disclaimer: str = "Development prototype; isolated baseline recognition not clinically validated."
    warnings: list[str] = Field(default_factory=list)
    capture_to_event_ms: float = Field(default=0.0, ge=0.0)
    inference_latency_ms: float = Field(default=0.0, ge=0.0)


class DoctorTranscriptEvent(_RealtimeBaseEvent):
    type: Literal["doctor_transcript"] = "doctor_transcript"
    phase: Literal["partial", "final"] = "final"
    transcript: str = ""
    source_mode: Literal["mic_stream", "mic_edited", "typed", "prepared_sample"] = "mic_stream"
    stt_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_uncertain: bool = False
    interrupted: bool = False
    warnings: list[str] = Field(default_factory=list)
    latency_ms: float = Field(default=0.0, ge=0.0)


class TranslatedISLEvent(_RealtimeBaseEvent):
    type: Literal["translated_isl_glosses"] = "translated_isl_glosses"
    transcript: str
    isl_glosses: list[str] = Field(default_factory=list)
    non_manual_cues: list[str] = Field(default_factory=list)
    clinical_slots: dict[str, Any] = Field(default_factory=dict)
    playback_plan: SignKitPlaybackPlan | None = None
    translation_latency_ms: float = Field(default=0.0, ge=0.0)
    warnings: list[str] = Field(default_factory=list)


class SubtitleUpdateEvent(_RealtimeBaseEvent):
    type: Literal["subtitle_update"] = "subtitle_update"
    caption_text: str
    active_gloss: str | None = None
    gloss_index: int = Field(default=-1, ge=-1)
    supported_animation: bool = False


class AvatarPlaybackStateEvent(_RealtimeBaseEvent):
    type: Literal["avatar_playback_state"] = "avatar_playback_state"
    generation_id: int = Field(default=0, ge=0)
    status: Literal["queued", "playing", "paused", "resumed", "completed", "cancelled", "reset"]
    current_gloss: str | None = None
    gloss_index: int = Field(default=-1, ge=-1)
    subtitle_text: str = ""
    available: bool = False
    scheduling_latency_ms: float = Field(default=0.0, ge=0.0)


class ConnectionStatusEvent(_RealtimeBaseEvent):
    type: Literal["connection_status"] = "connection_status"
    role: Literal["patient", "doctor", "system"] = "system"
    connection_id: str = ""
    state: Literal["connected", "reconnected", "disconnected"] = "connected"
    patient_connected_count: int = Field(default=0, ge=0)
    doctor_connected_count: int = Field(default=0, ge=0)
    room_event_seq: int = Field(default=0, ge=0)


class UncertaintyConfirmationEvent(_RealtimeBaseEvent):
    type: Literal["uncertainty_confirmation"] = "uncertainty_confirmation"
    recognized_sign: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str
    clarification_prompt: str
    requires_human_action: bool = True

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
    logical_event: str = "patient.sign.partial"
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
    logical_event: str = "patient.sign.final"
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
    logical_event: str = "doctor.speech.transcribed"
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
    logical_event: str = "translation.gloss.ready"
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
    logical_event: str = "patient.sign.uncertain"
    recognized_sign: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str
    clarification_prompt: str
    requires_human_action: bool = True


class RecognitionStatusEvent(_RealtimeBaseEvent):
    type: Literal["recognition_status"] = "recognition_status"
    logical_event: str = "patient.landmarks.status"
    stage: Literal[
        "no_hands_detected",
        "collecting_window",
        "uncertain_low_confidence",
        "isolated_candidate",
        "error",
    ] = "collecting_window"
    hands_detected: int = Field(default=0, ge=0, le=2)
    left_hand_landmarks: int = Field(default=0, ge=0, le=21)
    right_hand_landmarks: int = Field(default=0, ge=0, le=21)
    pose_landmarks: int = Field(default=0, ge=0, le=33)
    pose_detected: bool = False
    pose_upper_body_ok: bool = False
    landmark_completeness_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    hand_tracking_state: str = "no_hands"
    detection_source: str = "none"
    failure_reason: str | None = None
    quality_ok: bool = False
    processed_fps: float = Field(default=0.0, ge=0.0)
    capture_fps: float | None = Field(default=None, ge=0.0)
    frame_age_ms: float | None = Field(default=None, ge=0.0)
    brightness: float | None = None
    blur_score: float | None = None
    extraction_latency_ms: float | None = Field(default=None, ge=0.0)
    inference_latency_ms: float | None = Field(default=None, ge=0.0)
    buffer_depth: int = Field(default=0, ge=0)
    window_size: int = Field(default=16, ge=1)
    window_fill_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    stability_progress: str = "0/2"
    stable_predictions_count: int = Field(default=0, ge=0)
    frames_received: int = Field(default=0, ge=0)
    dropped_frames: int = Field(default=0, ge=0)
    frame_width: int = Field(default=0, ge=0)
    frame_height: int = Field(default=0, ge=0)
    orientation_deg: int = Field(default=0)
    preview_mirrored: bool | None = None
    inference_mirrored: bool = False
    positioning_hint: str = "Keep your face, upper body and both hands visible."
    last_raw_gloss: str | None = None
    last_stable_gloss: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_confirmation: bool = True
    model_name: str = ""
    model_mode: str = "isolated"
    ctc_status: str = "untrained_disabled"
    top_predictions: list[dict[str, Any]] = Field(default_factory=list)
    skeleton_overlay: dict[str, Any] | None = None
    last_inference_utc: str | None = None
    last_error: str | None = None


class PatientPainReportedEvent(_RealtimeBaseEvent):
    type: Literal["patient.pain.reported"] = "patient.pain.reported"
    body_region: str
    body_region_label: str = ""
    side: Literal["left", "right", "center"] = "center"
    symptom: Literal["pain", "discomfort", "numbness", "swelling", "burning_sensation", "other"] = "pain"
    intensity: int | None = Field(default=None, ge=0, le=10)
    duration: str = ""
    view: Literal["front", "back"] = "front"
    note: str = ""
    regions: list[dict[str, Any]] = Field(default_factory=list)
    transcript_text: str = ""
    patient_reported_only: bool = True

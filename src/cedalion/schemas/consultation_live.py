"""Schemas for two-sided live Patient <-> Doctor consultation sessions and Judge Demo Mode."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from cedalion.schemas.common import ConfidenceLevel
from cedalion.schemas.translation import SignKitPlaybackPlan

CONSULTATION_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,48}$")


def validate_consultation_id(value: str) -> str:
    cleaned = value.strip()
    if not CONSULTATION_ID_RE.match(cleaned):
        raise ValueError("consultation_id must be 3-48 characters matching [a-zA-Z0-9_-].")
    return cleaned


class ConsultationCandidateItem(BaseModel):
    canonical_gloss: str = Field(min_length=1, max_length=64)
    raw_label: str = Field(min_length=1, max_length=128)
    confidence: float = Field(ge=0.0, le=1.0)
    clinical_status: str = Field(max_length=64)
    clinical_note: str = Field(default="", max_length=500)


class PatientRecognitionBroadcastRequest(BaseModel):
    message_id: str = Field(default_factory=lambda: f"pat-{uuid4().hex[:12]}", min_length=4, max_length=64)
    recognized_sign: str | None = Field(default=None, max_length=64)
    raw_label: str | None = Field(default=None, max_length=128)
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    clinical_mapping_status: str = Field(default="unsupported", max_length=64)
    top_predictions: list[ConsultationCandidateItem] = Field(default_factory=list, max_length=10)
    clinical_english: str = Field(default="", max_length=1000)
    needs_confirmation: bool = True
    clarification_prompt: str | None = Field(default=None, max_length=1000)
    warnings: list[str] = Field(default_factory=list, max_length=15)
    latency_ms: float = Field(default=0.0, ge=0.0)
    frames_processed: int = Field(default=0, ge=0)
    valid_hand_frames: int = Field(default=0, ge=0)
    backend: str = Field(default="openhands_slgcn", max_length=64)
    is_prepared_sample: bool = False
    sample_label: str | None = Field(default=None, max_length=120)


class DoctorResponseBroadcastRequest(BaseModel):
    message_id: str = Field(default_factory=lambda: f"doc-{uuid4().hex[:12]}", min_length=4, max_length=64)
    text: str = Field(min_length=1, max_length=1500)
    source_mode: Literal["mic_edited", "typed", "prepared_sample"] = "typed"
    stt_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    doctor_confirmed: bool = True
    fallback_mode: Literal["caption_only", "english_fingerspelling"] = "caption_only"
    avatar_id: Literal["ybot", "xbot"] = "ybot"
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    letter_pause_ms: int = Field(default=250, ge=0, le=2000)
    is_prepared_sample: bool = False
    sample_label: str | None = Field(default=None, max_length=120)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        stripped = " ".join(value.strip().split())
        if not stripped:
            raise ValueError("Doctor message text cannot be blank.")
        return stripped


class PreparedSampleTriggerRequest(BaseModel):
    scenario_id: Literal[
        "supported_sick",
        "supported_doctor",
        "ambiguous_cold",
        "unsupported_laptop",
        "doctor_dosage_negation",
    ]
    message_id: str = Field(default_factory=lambda: f"sample-{uuid4().hex[:12]}", min_length=4, max_length=64)


class PatientPainRegionItem(BaseModel):
    body_region: str = Field(min_length=2, max_length=64)
    body_region_label: str = Field(default="", max_length=96)
    side: Literal["left", "right", "center"] = "center"
    view: Literal["front", "back"] = "front"
    intensity: int | None = Field(default=None, ge=0, le=10)
    symptom: str = Field(default="", max_length=32)
    duration: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=250)


class PatientPainReportRequest(BaseModel):
    message_id: str = Field(default_factory=lambda: f"pain-{uuid4().hex[:12]}", min_length=4, max_length=64)
    body_region: str = Field(min_length=2, max_length=64)
    body_region_label: str = Field(default="", max_length=96)
    side: Literal["left", "right", "center"] = "center"
    view: Literal["front", "back"] = "front"
    symptom: Literal["pain", "discomfort", "numbness", "swelling", "burning_sensation", "other"] = "pain"
    intensity: int | None = Field(default=None, ge=0, le=10)
    duration: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=500)
    regions: list[PatientPainRegionItem] = Field(default_factory=list, max_length=24)
    confirmed: bool = True


class ConsultationMessageRecord(BaseModel):
    message_id: str
    consultation_id: str
    sender_role: Literal["patient", "doctor", "system"]
    event_kind: Literal[
        "patient_recognition",
        "doctor_signed_response",
        "patient_pain_report",
        "system_reset",
    ]
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    is_prepared_sample: bool = False
    sample_label: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ConsultationRoomStateResponse(BaseModel):
    consultation_id: str
    patient_connected_count: int
    doctor_connected_count: int
    history: list[ConsultationMessageRecord] = Field(default_factory=list)
    service_status: dict[str, Any] = Field(default_factory=dict)
    auth_notice: str = ""


class DoctorSignedBroadcastPayload(BaseModel):
    transcript: str
    source_mode: str
    stt_confidence: float | None = None
    doctor_confirmed: bool = True
    matched_expression: dict[str, Any] | None = None
    expression_coverage_status: Literal["fully_animated", "partially_animated", "caption_only"] = "caption_only"
    safety_flags: list[str] = Field(default_factory=list)
    isl_glosses: list[str] = Field(default_factory=list)
    non_manual_cues: list[str] = Field(default_factory=list)
    clinical_slots: dict[str, Any] = Field(default_factory=dict)
    playback_plan: SignKitPlaybackPlan
    warnings: list[str] = Field(default_factory=list)
    delivery_latency_ms: float = 0.0

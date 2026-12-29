"""Compact Pydantic schemas for LLM structured extraction, agent state, and API contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


class TranscriptSegment(BaseModel):
    """Single confirmed consultation transcript segment."""

    segment_id: str = Field(min_length=1, max_length=128)
    speaker: Literal["doctor", "patient"]
    text: str = Field(min_length=1, max_length=4000)
    timestamp_iso: str | None = None
    confirmed: bool = True


# ---------------------------------------------------------------------------
# Compact LLM Extraction Output Schema (consumed by all 3 deterministic agents)
# ---------------------------------------------------------------------------


class ExtractedReminder(BaseModel):
    category: Literal["medication", "exercise", "hydration", "test"]
    title: str = Field(min_length=1, max_length=160)
    medication_name: str | None = Field(default=None, max_length=120)
    dose: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
    frequency: str | None = Field(default=None, max_length=80)
    schedule_kind: Literal["one_time", "recurring"] = "recurring"
    time_of_day: str | None = Field(default=None, max_length=32)
    interval_hours: int | None = Field(default=None, ge=1, le=720)
    duration_days: int | None = Field(default=None, ge=1, le=365)
    negated: bool = False
    ambiguity_reason: str | None = Field(default=None, max_length=200)
    source_segment_ids: list[str] = Field(default_factory=list)


class ExtractedFollowup(BaseModel):
    purpose: str = Field(min_length=1, max_length=200)
    target_date_expression: str | None = Field(default=None, max_length=100)
    resolved_date: str | None = Field(default=None, max_length=32)
    tests_ordered: list[str] = Field(default_factory=list)
    checkin_prompt: str | None = Field(default=None, max_length=240)
    urgency: Literal["routine", "soon", "urgent"] = "routine"
    source_segment_ids: list[str] = Field(default_factory=list)


class ExtractedMemo(BaseModel):
    patient_symptoms: list[str] = Field(default_factory=list)
    doctor_observations: list[str] = Field(default_factory=list)
    diagnosis: str | None = Field(default=None, max_length=240)
    medication_instructions: list[str] = Field(default_factory=list)
    tests_and_care: list[str] = Field(default_factory=list)
    followup_requirements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_segment_ids: list[str] = Field(default_factory=list)


class ConsultationExtractionOutput(BaseModel):
    """Single compact schema returned by the shared LLM extraction call."""

    reminders: list[ExtractedReminder] = Field(default_factory=list)
    followups: list[ExtractedFollowup] = Field(default_factory=list)
    memo: ExtractedMemo = Field(default_factory=ExtractedMemo)
    clarifications: list[str] = Field(default_factory=list)
    source_segment_ids: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Telemetry, Agent Output & Persistence Models
# ---------------------------------------------------------------------------


class LLMUsageMetrics(BaseModel):
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    latency_ms: float = 0.0
    provider: str = "gemini"
    model: str = "gemini-3.5-flash-lite"
    cache_hit: bool = False
    truncated: bool = False
    finish_reason: str | None = None
    is_demo_fallback: bool = False


class ReminderRecord(BaseModel):
    id: str
    run_id: str
    consultation_id: str
    patient_id: str
    doctor_id: str
    category: Literal["medication", "exercise", "hydration", "test"]
    title: str
    medication_name: str | None = None
    dose: str | None = None
    unit: str | None = None
    frequency: str | None = None
    schedule_kind: Literal["one_time", "recurring"] = "recurring"
    time_of_day: str | None = None
    interval_hours: int | None = None
    duration_days: int | None = None
    timezone: str = "Asia/Kolkata"
    negated: bool = False
    needs_confirmation: bool = False
    ambiguity_reason: str | None = None
    status: Literal[
        "proposed",
        "pending_confirmation",
        "active",
        "acknowledged",
        "snoozed",
        "cancelled",
        "completed",
    ] = "proposed"
    next_trigger_at: str | None = None
    snoozed_until: str | None = None
    dedupe_key: str
    source_segment_ids: list[str] = Field(default_factory=list)
    approved_by_doctor: bool = False
    created_at: str
    updated_at: str


class FollowupRecord(BaseModel):
    id: str
    run_id: str
    consultation_id: str
    patient_id: str
    doctor_id: str
    purpose: str
    target_date_expression: str | None = None
    resolved_date: str | None = None
    timezone: str = "Asia/Kolkata"
    tests_ordered: list[str] = Field(default_factory=list)
    checkin_prompt: str | None = None
    urgency: Literal["routine", "soon", "urgent"] = "routine"
    status: Literal["pending", "confirmed", "completed", "cancelled"] = "pending"
    booking_confirmed: bool = False
    is_overdue: bool = False
    latest_checkin_summary: str | None = None
    checkin_history: list[dict[str, Any]] = Field(default_factory=list)
    source_segment_ids: list[str] = Field(default_factory=list)
    approved_by_doctor: bool = False
    created_at: str
    updated_at: str


class MedicalMemoRecord(BaseModel):
    id: str
    run_id: str
    consultation_id: str
    patient_id: str
    doctor_id: str
    patient_symptoms: list[str] = Field(default_factory=list)
    doctor_observations: list[str] = Field(default_factory=list)
    diagnosis: str | None = None
    medication_instructions: list[str] = Field(default_factory=list)
    tests_and_care: list[str] = Field(default_factory=list)
    followup_requirements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    formatted_text: str
    accessible_isl_text: str
    isl_glosses: list[str] = Field(default_factory=list)
    source_segment_ids: list[str] = Field(default_factory=list)
    approved_by_doctor: bool = False
    edited_by_doctor: bool = False
    created_at: str
    updated_at: str


class RagHit(BaseModel):
    doc_id: str
    record_type: str
    consultation_id: str
    snippet: str
    score: float
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentRunRecord(BaseModel):
    run_id: str
    consultation_id: str
    patient_id: str
    doctor_id: str
    transcript_version: int = 1
    content_hash: str
    status: Literal[
        "running",
        "awaiting_approval",
        "approved",
        "rejected",
        "failed",
    ]
    rag_skipped: bool = True
    rag_hits: list[RagHit] = Field(default_factory=list)
    proposed_reminders: list[ReminderRecord] = Field(default_factory=list)
    proposed_followups: list[FollowupRecord] = Field(default_factory=list)
    proposed_memo: MedicalMemoRecord | None = None
    clarifications: list[str] = Field(default_factory=list)
    safety_warnings: list[str] = Field(default_factory=list)
    safety_passed: bool = True
    usage: LLMUsageMetrics = Field(default_factory=LLMUsageMetrics)
    trace_events: list[dict[str, Any]] = Field(default_factory=list)
    error_message: str | None = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# API Request / Response Contracts
# ---------------------------------------------------------------------------


class ProcessConsultationRequest(BaseModel):
    consultation_id: str = Field(min_length=1, max_length=128)
    patient_id: str = Field(min_length=1, max_length=128)
    doctor_id: str = Field(min_length=1, max_length=128)
    transcript_version: int = Field(default=1, ge=1)
    consultation_timestamp: str | None = None
    timezone: str | None = None
    segments: list[TranscriptSegment] = Field(min_length=1)
    use_rag: bool = True
    allow_demo_fallback: bool = False


class MemoEditPayload(BaseModel):
    patient_symptoms: list[str] | None = None
    doctor_observations: list[str] | None = None
    diagnosis: str | None = None
    medication_instructions: list[str] | None = None
    tests_and_care: list[str] | None = None
    followup_requirements: list[str] | None = None
    warnings: list[str] | None = None


class ApproveRunRequest(BaseModel):
    approved: bool = True
    doctor_id: str = Field(min_length=1, max_length=128)
    approved_reminder_ids: list[str] | None = None
    reminder_time_overrides: dict[str, str] = Field(default_factory=dict)
    approved_followup_ids: list[str] | None = None
    confirm_followup_booking_ids: list[str] = Field(default_factory=list)
    memo_edits: MemoEditPayload | None = None
    index_in_rag: bool = True
    schedule_synthetic_test_reminder: bool = False
    synthetic_test_delay_seconds: int = Field(default=35, ge=5, le=120)


class SnoozeRequest(BaseModel):
    minutes: int = Field(default=15, ge=1, le=720)


class CheckinRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    progress_status: Literal["improving", "same", "worse", "needs_call"] = "improving"
    notes: str = Field(min_length=1, max_length=1000)
    completed: bool = False


class MemoSearchRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=3, ge=1, le=10)


class SyntheticTestReminderRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    doctor_id: str = Field(min_length=1, max_length=128)
    consultation_id: str = Field(default="synthetic-test-consult")
    title: str = Field(default="Synthetic Hydration & Medication Check")
    delay_seconds: int = Field(default=35, ge=5, le=120)


class AgentHealthResponse(BaseModel):
    status: str = "ok"
    service: str = "Cedalion Agentic Care Orchestrator"
    llm_provider: str
    llm_model: str
    llm_configured: bool
    langgraph_ready: bool
    rag_status: dict[str, Any]
    scheduler_status: dict[str, Any]
    langsmith_status: dict[str, Any]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

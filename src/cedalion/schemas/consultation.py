"""Schemas for consultation summaries and human-confirmed smart care memos."""

from typing import Literal

from pydantic import BaseModel, Field


class ConsultationTurn(BaseModel):
    speaker: Literal["patient", "doctor"]
    text: str = Field(min_length=1, max_length=4000)
    glosses: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confirmed: bool = True


class CareTaskProposal(BaseModel):
    task_type: Literal["follow_up", "symptom_monitoring", "report_upload", "clarification"]
    title: str
    description: str
    requires_confirmation: Literal[True] = True
    confirmed: bool = False


class ConsultationSummaryRequest(BaseModel):
    session_id: str = Field(min_length=1)
    turns: list[ConsultationTurn] = Field(min_length=1)
    verified_doctor_instructions: list[str] = Field(default_factory=list)
    patient_consent_for_summary: bool = True


class ConsultationSummaryResponse(BaseModel):
    session_id: str
    summary_text: str
    extracted_verified_instructions: list[str]
    proposed_tasks: list[CareTaskProposal]
    unconfirmed_turn_count: int = Field(ge=0)
    requires_clinician_and_patient_review: bool = True
    warnings: list[str] = Field(default_factory=list)

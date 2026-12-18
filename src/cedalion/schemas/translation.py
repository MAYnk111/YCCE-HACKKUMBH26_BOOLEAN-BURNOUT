"""Schemas for English-to-ISL translation and clinical translation validation."""

from typing import Literal

from pydantic import BaseModel, Field

from cedalion.schemas.common import ConfidenceLevel


class SignKitAnimationStep(BaseModel):
    """Represents a single Sign Kit animation step or safe caption fallback."""

    gloss: str
    animation_id: str | None = None
    available: bool = False
    start_ms: int = Field(default=0, ge=0)
    end_ms: int = Field(default=900, ge=0)
    duration_ms: int = Field(default=900, ge=100)
    fallback_mode: Literal["none", "caption_and_clarification"] = "caption_and_clarification"
    keyframes: list[list[list[object]]] = Field(default_factory=list)
    non_manual_cue: str | None = None
    non_manual_keyframes: list[list[list[object]]] = Field(default_factory=list)


class SignKitPlaybackPlan(BaseModel):
    """Synchronized Sign-Kit 3D avatar playback plan with timing and captions."""

    avatar_id: Literal["ybot", "xbot"] = "ybot"
    avatar_note: str
    caption_text: str
    isl_glosses: list[str]
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    total_duration_ms: int = Field(ge=0)
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    signkit_ready: bool
    missing_glosses: list[str] = Field(default_factory=list)
    default_pose: list[list[list[object]]] = Field(default_factory=list)
    steps: list[SignKitAnimationStep]
    warnings: list[str] = Field(default_factory=list)


class TranslateToISLRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    preserve_clinical_terms: bool = True


class TranslateToISLResponse(BaseModel):
    source_text: str
    isl_glosses: list[str]
    sov_structure: dict[str, list[str]] = Field(default_factory=dict)
    animations: list[SignKitAnimationStep]
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    signkit_ready: bool
    high_contrast_caption: str
    warnings: list[str] = Field(default_factory=list)


class ValidateTranslationRequest(BaseModel):
    session_id: str = Field(min_length=1)
    gloss_sequence: list[str] = Field(min_length=1)
    candidate_english: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0.0, le=1.0)
    patient_confirmed: bool | None = None
    patient_correction: str | None = Field(default=None, max_length=2000)


class ValidateTranslationResponse(BaseModel):
    session_id: str
    approved: bool
    status: Literal["confirmed", "needs_confirmation", "corrected", "rejected_safety"]
    confidence_level: ConfidenceLevel
    final_english: str
    clarification_prompt: str | None = None
    safety_warnings: list[str] = Field(default_factory=list)

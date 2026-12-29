"""Schemas for English-to-ISL translation and clinical translation validation."""

from typing import Literal

from pydantic import BaseModel, Field

from cedalion.schemas.common import ConfidenceLevel


class AnimationMetadataSchema(BaseModel):
    """Structured provenance, license, rig, timing, and validation metadata for an animation."""

    gloss: str
    asset_path: str
    asset_source: str
    license_id: str
    permission_status: Literal["permission_required", "project_internal", "unverified_external", "approved"]
    supported_rigs: list[str] = Field(default_factory=lambda: ["ybot", "xbot"])
    duration_ms: int = Field(ge=0)
    default_speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    validation_status: Literal["unverified_external", "technical_only", "expert_validated", "rejected"]
    isl_expert_validated: bool = False


class SignKitAnimationStep(BaseModel):
    """Represents a single Sign Kit animation step or safe caption fallback."""

    gloss: str
    animation_id: str | None = None
    available: bool = False
    step_kind: Literal["word", "alphabet", "caption_only"] = "word"
    source_word: str | None = None
    letter: str | None = None
    letter_index: int | None = None
    word_length: int | None = None
    word_index: int | None = None
    pause_after_ms: int | None = None
    reset_neutral_after: bool = False
    start_ms: int = Field(default=0, ge=0)
    end_ms: int = Field(default=900, ge=0)
    duration_ms: int = Field(default=900, ge=100)
    fallback_mode: Literal["none", "caption_and_clarification"] = "caption_and_clarification"
    keyframes: list[list[list[object]]] = Field(default_factory=list)
    non_manual_cue: str | None = None
    non_manual_keyframes: list[list[list[object]]] = Field(default_factory=list)
    metadata: AnimationMetadataSchema | None = None


class SignKitPlaybackPlan(BaseModel):
    """Synchronized Sign-Kit 3D avatar playback plan with timing and captions."""

    avatar_id: Literal["ybot", "xbot"] = "ybot"
    avatar_note: str
    playback_mode: Literal[
        "isl_word_or_caption",
        "isl_word_animation",
        "hybrid_word_and_fingerspelling",
        "english_fingerspelling_fallback",
    ] = "isl_word_or_caption"
    mode_label: str = "Sign-Kit Word Lookup + Caption Fallback"
    caption_text: str
    isl_glosses: list[str]
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)
    letter_pause_ms: int = Field(default=250, ge=0, le=2000)
    word_pause_ms: int = Field(default=600, ge=0, le=2000)
    total_duration_ms: int = Field(ge=0)
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    mapped_asset_count: int = Field(default=0, ge=0)
    expert_validated_animated_count: int = Field(default=0, ge=0)
    signkit_ready: bool
    missing_glosses: list[str] = Field(default_factory=list)
    word_breakdown: list[dict[str, object]] = Field(default_factory=list)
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

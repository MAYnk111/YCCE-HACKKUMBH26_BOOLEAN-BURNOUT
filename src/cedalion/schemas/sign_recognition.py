"""Schemas for live landmark streaming and continuous ISL recognition WebSockets."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from cedalion.schemas.common import ConfidenceLevel


class LandmarkPoint(BaseModel):
    x: float
    y: float
    z: float = 0.0
    visibility: float | None = Field(default=None, ge=0.0, le=1.0)


class LandmarkFrame(BaseModel):
    """Single video frame's extracted hands, pose, and non-manual face landmarks."""

    frame_index: int = Field(ge=0)
    timestamp_ms: int = Field(ge=0)
    left_hand: list[LandmarkPoint] = Field(default_factory=list, max_length=21)
    right_hand: list[LandmarkPoint] = Field(default_factory=list, max_length=21)
    pose: list[LandmarkPoint] = Field(default_factory=list, max_length=33)
    face: list[LandmarkPoint] = Field(default_factory=list, max_length=478)
    image_width: int | None = Field(default=None, gt=0)
    image_height: int | None = Field(default=None, gt=0)

    @field_validator("left_hand", "right_hand")
    @classmethod
    def _validate_hand_count(cls, v: list[LandmarkPoint]) -> list[LandmarkPoint]:
        if len(v) not in (0, 21):
            raise ValueError("Hand landmarks must contain either 0 or 21 points.")
        return v


class GlossToken(BaseModel):
    gloss: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)


class SignRecognitionWSClientEvent(BaseModel):
    """Inbound WebSocket message on /api/v1/ai/ws/sign-recognition."""

    type: Literal["session_start", "landmark_frame", "end_of_utterance", "ping"]
    session_id: str | None = None
    frame: LandmarkFrame | None = None
    sequence_id: int | None = Field(default=None, ge=0)


class SignRecognitionWSServerEvent(BaseModel):
    """Outbound WebSocket message from /api/v1/ai/ws/sign-recognition."""

    type: Literal[
        "session_ack",
        "frame_ack",
        "partial_gloss",
        "final_translation",
        "clarification_required",
        "pong",
        "error",
    ]
    session_id: str
    sequence_id: int | None = None
    gloss_sequence: list[GlossToken] = Field(default_factory=list)
    clinical_english: str | None = None
    sov_frame: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel | None = None
    needs_confirmation: bool = False
    clarification_prompt: str | None = None
    warnings: list[str] = Field(default_factory=list)
    model_ready: bool = False
    message: str | None = None

"""Doctor audio transcription to ISL glosses and Sign-Kit playback endpoint."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.schemas.translation import SignKitPlaybackPlan
from cedalion.speech.pipeline import DoctorSpeechToISLPipeline

router = APIRouter(prefix="/speech", tags=["speech"])


class TranscribeToISLResponse(BaseModel):
    transcript: str
    stt_confidence: float = Field(ge=0.0, le=1.0)
    is_uncertain: bool
    stt_ready: bool
    stt_inference_ms: float
    isl_glosses: list[str] = Field(default_factory=list)
    non_manual_cues: list[str] = Field(default_factory=list)
    clinical_slots: dict[str, Any] = Field(default_factory=dict)
    playback_plan: SignKitPlaybackPlan | None = None
    warnings: list[str] = Field(default_factory=list)


@router.post(
    "/transcribe-to-isl",
    response_model=TranscribeToISLResponse,
    summary="Transcribe doctor microphone audio and generate Sign-Kit patient output",
)
async def transcribe_to_isl(
    audio: UploadFile = File(...),
    encoding: Literal["wav", "webm", "opus", "pcm_s16le"] = Form(default="wav"),
    sample_rate_hz: int = Form(default=16000),
    avatar_id: Literal["ybot", "xbot"] = Form(default="ybot"),
    speed: float = Form(default=0.12),
    pause_ms: int = Form(default=600),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> TranscribeToISLResponse:
    raw = await audio.read()
    pipeline = DoctorSpeechToISLPipeline(
        container.speech_processor,
        container.text_to_isl,
        container.signkit_adapter,
    )
    res = pipeline.process_audio_bytes(
        raw,
        encoding=encoding,
        sample_rate_hz=sample_rate_hz,
        avatar_id=avatar_id,
        speed=speed,
        pause_ms=pause_ms,
    )
    return TranscribeToISLResponse(
        transcript=res.transcript,
        stt_confidence=res.stt_confidence,
        is_uncertain=res.is_uncertain,
        stt_ready=container.speech_processor.is_stt_ready,
        stt_inference_ms=res.stt_inference_ms,
        isl_glosses=res.conversion.glosses if res.conversion else [],
        non_manual_cues=res.conversion.non_manual_cues if res.conversion else [],
        clinical_slots=res.conversion.clinical_slots if res.conversion else {},
        playback_plan=res.playback_plan,
        warnings=res.warnings,
    )

"""Doctor audio transcription to ISL glosses and Sign-Kit playback endpoint."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.schemas.translation import SignKitPlaybackPlan
from cedalion.speech.audio_utils import decode_audio_bytes
from cedalion.speech.pipeline import DoctorSpeechToISLPipeline

router = APIRouter(prefix="/speech", tags=["speech"])


class TranscribeOnlyResponse(BaseModel):
    transcript: str
    stt_confidence: float = Field(ge=0.0, le=1.0)
    is_uncertain: bool
    stt_ready: bool
    stt_inference_ms: float
    warnings: list[str] = Field(default_factory=list)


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


@router.post(
    "/transcribe",
    response_model=TranscribeOnlyResponse,
    summary="Transcribe doctor microphone audio to editable English text before sending ISL",
)
async def transcribe_speech_only(
    audio: UploadFile = File(...),
    encoding: Literal["wav", "webm", "opus", "pcm_s16le"] = Form(default="wav"),
    sample_rate_hz: int = Form(default=16000),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> TranscribeOnlyResponse:
    raw = await audio.read()
    try:
        waveform = decode_audio_bytes(raw, encoding=encoding, sample_rate_hz=sample_rate_hz)
    except Exception as exc:  # noqa: BLE001
        return TranscribeOnlyResponse(
            transcript="",
            stt_confidence=0.0,
            is_uncertain=True,
            stt_ready=container.speech_processor.is_stt_ready,
            stt_inference_ms=0.0,
            warnings=[f"Audio decoding failed ({exc}); use typed message fallback."],
        )

    stt = container.speech_processor.transcribe_waveform(waveform)
    return TranscribeOnlyResponse(
        transcript=stt.text,
        stt_confidence=stt.confidence,
        is_uncertain=stt.is_uncertain,
        stt_ready=container.speech_processor.is_stt_ready,
        stt_inference_ms=stt.inference_ms,
        warnings=stt.warnings,
    )

"""Orchestrator for Phase 7: Doctor audio/text -> STT -> Clinical ISL -> Sign Kit & captions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from cedalion.language.text_to_isl import ISLConversionResult, TextToISLConverter
from cedalion.schemas.translation import SignKitPlaybackPlan
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.speech.audio_utils import decode_audio_bytes
from cedalion.speech.speech_processor import SpeechProcessor, SpeechTranscriptionResult


@dataclass
class DoctorSpeechToISLResult:
    transcript: str
    stt_confidence: float
    is_uncertain: bool
    conversion: ISLConversionResult | None
    playback_plan: SignKitPlaybackPlan | None
    warnings: list[str] = field(default_factory=list)
    stt_inference_ms: float = 0.0


class DoctorSpeechToISLPipeline:
    """Executes Doctor microphone audio/transcript -> ISL glosses -> Sign-Kit playback."""

    def __init__(
        self,
        speech_processor: SpeechProcessor,
        text_to_isl: TextToISLConverter,
        signkit_adapter: SignKitAdapter,
    ) -> None:
        self._speech = speech_processor
        self._text_to_isl = text_to_isl
        self._signkit = signkit_adapter

    def process_text(
        self,
        transcript: str,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = 0.12,
        pause_ms: int = 600,
        stt_confidence: float = 1.0,
        is_uncertain: bool = False,
        extra_warnings: list[str] | None = None,
    ) -> DoctorSpeechToISLResult:
        clean = " ".join(transcript.strip().split())
        warnings = list(extra_warnings or [])
        if not clean:
            return DoctorSpeechToISLResult(
                transcript="",
                stt_confidence=stt_confidence,
                is_uncertain=True,
                conversion=None,
                playback_plan=None,
                warnings=warnings + ["Empty speech transcript; nothing signed."],
            )

        conv = self._text_to_isl.convert(clean)
        plan = self._signkit.build_playback_plan(
            conv.glosses,
            caption_text=conv.high_contrast_caption,
            non_manual_cues=conv.non_manual_cues,
            avatar_id=avatar_id,
            speed=speed,
            pause_ms=pause_ms,
        )
        all_warnings = warnings + conv.warnings + plan.warnings
        return DoctorSpeechToISLResult(
            transcript=clean,
            stt_confidence=stt_confidence,
            is_uncertain=is_uncertain,
            conversion=conv,
            playback_plan=plan,
            warnings=all_warnings,
        )

    def process_audio_bytes(
        self,
        raw_bytes: bytes,
        *,
        encoding: str = "wav",
        sample_rate_hz: int = 16000,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = 0.12,
        pause_ms: int = 600,
    ) -> DoctorSpeechToISLResult:
        waveform = decode_audio_bytes(raw_bytes, encoding=encoding, sample_rate_hz=sample_rate_hz)
        return self.process_waveform(waveform, avatar_id=avatar_id, speed=speed, pause_ms=pause_ms)

    def process_waveform(
        self,
        audio_f32: np.ndarray,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = 0.12,
        pause_ms: int = 600,
    ) -> DoctorSpeechToISLResult:
        stt: SpeechTranscriptionResult = self._speech.transcribe_waveform(audio_f32)
        if not stt.text:
            return DoctorSpeechToISLResult(
                transcript="",
                stt_confidence=stt.confidence,
                is_uncertain=True,
                conversion=None,
                playback_plan=None,
                warnings=stt.warnings,
                stt_inference_ms=stt.inference_ms,
            )
        result = self.process_text(
            stt.text,
            avatar_id=avatar_id,
            speed=speed,
            pause_ms=pause_ms,
            stt_confidence=stt.confidence,
            is_uncertain=stt.is_uncertain,
            extra_warnings=stt.warnings,
        )
        result.stt_inference_ms = stt.inference_ms
        return result

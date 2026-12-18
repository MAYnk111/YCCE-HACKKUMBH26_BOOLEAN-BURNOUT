"""Real-time Doctor microphone streaming session with partial/final dedup and typed fallback."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal, Protocol

import numpy as np

from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.schemas.realtime_events import DoctorTranscriptEvent, TranslatedISLEvent
from cedalion.signkit.adapter import SignKitAdapter


class StreamingSTTBackend(Protocol):
    is_stt_ready: bool

    def transcribe_waveform(self, audio_f32: np.ndarray) -> object: ...


@dataclass
class DoctorAudioMetrics:
    chunks_received: int = 0
    partial_emits: int = 0
    duplicate_partials_suppressed: int = 0
    interrupted_streams: int = 0
    peak_stt_latency_ms: float = 0.0
    peak_translation_latency_ms: float = 0.0


class DoctorStreamingSession:
    """Manages Doctor live microphone start/stop/interruption, partial/final dedup, and TextToISL."""

    def __init__(
        self,
        stt_backend: StreamingSTTBackend,
        text_to_isl: TextToISLConverter,
        signkit_adapter: SignKitAdapter,
        *,
        consultation_id: str = "default",
        max_audio_seconds: float = 30.0,
        sample_rate_hz: int = 16000,
    ) -> None:
        self._stt = stt_backend
        self._converter = text_to_isl
        self._signkit = signkit_adapter
        self._consultation_id = consultation_id
        self._sr = sample_rate_hz
        self._max_samples = int(max_audio_seconds * sample_rate_hz)

        self._active = False
        self._audio_buf: np.ndarray = np.zeros(0, dtype=np.float32)
        self._seq = 0
        self._last_partial_text: str = ""
        self._emitted_final_keys: set[str] = set()
        self.metrics = DoctorAudioMetrics()

    @property
    def is_recording(self) -> bool:
        return self._active

    def start_stream(self) -> None:
        self._active = True
        self._audio_buf = np.zeros(0, dtype=np.float32)
        self._last_partial_text = ""

    def interrupt_stream(self) -> DoctorTranscriptEvent | None:
        """Stop an active stream cleanly mid-utterance and reset buffer without corrupting state."""
        if not self._active:
            return None
        self.metrics.interrupted_streams += 1
        partial = self._last_partial_text.strip()
        self._active = False
        self._audio_buf = np.zeros(0, dtype=np.float32)
        self._seq += 1
        return DoctorTranscriptEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            phase="partial",
            transcript=partial,
            source_mode="mic_stream",
            is_uncertain=True,
            interrupted=True,
            warnings=["Microphone stream interrupted before completion; verify or use typed fallback."],
        )

    def push_audio_waveform(self, chunk: np.ndarray) -> DoctorTranscriptEvent | None:
        """Append PCM audio chunk and emit deduplicated partial transcript event if changed."""
        if not self._active:
            self.start_stream()
        self.metrics.chunks_received += 1
        flat = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if flat.size > 0:
            merged = np.concatenate([self._audio_buf, flat])
            if len(merged) > self._max_samples:
                merged = merged[-self._max_samples :]
            self._audio_buf = merged

        if not self._stt.is_stt_ready or len(self._audio_buf) < int(0.5 * self._sr):
            return None

        t0 = time.perf_counter()
        stt_res = self._stt.transcribe_waveform(self._audio_buf)
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.metrics.peak_stt_latency_ms = max(self.metrics.peak_stt_latency_ms, lat_ms)

        txt = " ".join(str(getattr(stt_res, "text", "") or "").split())
        if not txt:
            return None
        if txt == self._last_partial_text:
            self.metrics.duplicate_partials_suppressed += 1
            return None

        self._last_partial_text = txt
        self.metrics.partial_emits += 1
        self._seq += 1
        return DoctorTranscriptEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            phase="partial",
            transcript=txt,
            source_mode="mic_stream",
            stt_confidence=float(getattr(stt_res, "confidence", 0.0)),
            is_uncertain=bool(getattr(stt_res, "is_uncertain", True)),
            warnings=list(getattr(stt_res, "warnings", [])),
            latency_ms=lat_ms,
        )

    def finalize_audio(
        self,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
    ) -> tuple[DoctorTranscriptEvent, TranslatedISLEvent | None]:
        """Stop microphone recording, emit final STT event, and translate into ISL playback plan."""
        self._active = False
        buf = self._audio_buf
        self._audio_buf = np.zeros(0, dtype=np.float32)

        if not self._stt.is_stt_ready:
            self._seq += 1
            return (
                DoctorTranscriptEvent(
                    sequence_id=self._seq,
                    consultation_id=self._consultation_id,
                    phase="final",
                    transcript="",
                    source_mode="mic_stream",
                    is_uncertain=True,
                    warnings=["Speech recognition model not loaded; please use typed message fallback."],
                ),
                None,
            )

        if len(buf) == 0:
            self._seq += 1
            return (
                DoctorTranscriptEvent(
                    sequence_id=self._seq,
                    consultation_id=self._consultation_id,
                    phase="final",
                    transcript="",
                    source_mode="mic_stream",
                    is_uncertain=True,
                    warnings=["No audio captured before microphone stop; please re-speak or type."],
                ),
                None,
            )

        t0 = time.perf_counter()
        stt_res = self._stt.transcribe_waveform(buf)
        stt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.metrics.peak_stt_latency_ms = max(self.metrics.peak_stt_latency_ms, stt_ms)
        txt = " ".join(str(getattr(stt_res, "text", "") or "").split())
        conf = float(getattr(stt_res, "confidence", 0.0))
        unc = bool(getattr(stt_res, "is_uncertain", not bool(txt)))
        warns = list(getattr(stt_res, "warnings", []))

        self._seq += 1
        t_evt = DoctorTranscriptEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            phase="final",
            transcript=txt,
            source_mode="mic_stream",
            stt_confidence=conf,
            is_uncertain=unc,
            warnings=warns,
            latency_ms=stt_ms,
        )
        if not txt:
            return t_evt, None
        isl_evt = self.translate_text(txt, source_mode="mic_edited", stt_confidence=conf, avatar_id=avatar_id)
        return t_evt, isl_evt

    def translate_text(
        self,
        text: str,
        *,
        source_mode: Literal["mic_edited", "typed", "prepared_sample"] = "typed",
        stt_confidence: float | None = None,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
    ) -> TranslatedISLEvent:
        """Convert finalized or typed Doctor English text into ordered ISL glosses & verified Sign-Kit plan."""
        t0 = time.perf_counter()
        conv = self._converter.convert(text)
        plan = self._signkit.build_playback_plan(
            conv.glosses,
            caption_text=conv.high_contrast_caption,
            non_manual_cues=conv.non_manual_cues,
            avatar_id=avatar_id,
        )
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        self.metrics.peak_translation_latency_ms = max(self.metrics.peak_translation_latency_ms, lat_ms)
        self._seq += 1
        return TranslatedISLEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            transcript=conv.high_contrast_caption,
            isl_glosses=conv.glosses,
            non_manual_cues=conv.non_manual_cues,
            clinical_slots=conv.clinical_slots,
            playback_plan=plan,
            translation_latency_ms=lat_ms,
            warnings=conv.warnings + [w for w in plan.warnings if w not in conv.warnings],
        )

"""Doctor speech-to-text and TTS pipeline wrapper (Faster-Whisper loaded in Phase 7)."""

from __future__ import annotations

from cedalion.schemas.common import ComponentReadiness, ComponentStatus


class SpeechProcessor:
    """Manages Faster-Whisper STT and doctor-facing TTS synthesis."""

    def __init__(self, whisper_model: str = "small", device: str = "cuda") -> None:
        self._whisper_model = whisper_model
        self._device = device
        self._stt_loaded = False
        self._tts_loaded = False

    @property
    def is_stt_ready(self) -> bool:
        return self._stt_loaded

    def transcribe_chunk(self, audio_bytes: bytes, sample_rate_hz: int = 16000) -> str | None:
        """Transcribe audio bytes when Faster-Whisper is loaded; returns None when unloaded."""
        if not self._stt_loaded or not audio_bytes:
            return None
        return None

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="speech_recognition",
            status=ComponentStatus.READY if self._stt_loaded else ComponentStatus.NOT_LOADED,
            phase="Phase 7",
            detail=(
                f"Faster-Whisper ({self._whisper_model}) ready on {self._device}."
                if self._stt_loaded
                else f"Faster-Whisper ({self._whisper_model}) not loaded yet; scheduled for Phase 7."
            ),
        )

"""Doctor speech-to-text (Faster-Whisper) and TTS (pyttsx3) pipeline."""

from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.speech.audio_utils import TARGET_SAMPLE_RATE, assess_audio_signal, decode_audio_bytes

logger = logging.getLogger(__name__)


def _register_torch_cuda_dlls() -> None:
    """Ensure PyTorch's bundled cublas64_12.dll is visible to ctranslate2 on Windows."""
    try:
        import torch

        torch_lib = Path(torch.__file__).resolve().parent / "lib"
        if torch_lib.is_dir():
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(torch_lib))
            path_env = os.environ.get("PATH", "")
            if str(torch_lib) not in path_env:
                os.environ["PATH"] = str(torch_lib) + os.pathsep + path_env
    except Exception:
        pass


@dataclass
class SpeechTranscriptionResult:
    text: str
    confidence: float
    avg_logprob: float | None
    no_speech_prob: float | None
    duration_ms: int
    inference_ms: float
    is_uncertain: bool
    warnings: list[str] = field(default_factory=list)


class SpeechProcessor:
    """Manages Faster-Whisper STT (CUDA float16 / CPU int8) and doctor-facing TTS."""

    def __init__(
        self,
        whisper_model: str = "base.en",
        device: str = "cuda",
        download_root: Path | None = None,
    ) -> None:
        self._whisper_model_name = whisper_model
        self._requested_device = device
        self._download_root = download_root
        self._model = None
        self._active_device = "cpu"
        self._compute_type = "int8"
        self._stt_loaded = False
        self._session_audio: dict[str, list[np.ndarray]] = {}

    @property
    def is_stt_ready(self) -> bool:
        return self._stt_loaded

    def has_local_model_cache(self) -> bool:
        if self._download_root is None or not self._download_root.is_dir():
            return False
        repo_dir_name = f"models--Systran--faster-whisper-{self._whisper_model_name}"
        return (self._download_root / repo_dir_name).is_dir() or any(self._download_root.glob("*.bin"))

    def load_model(self, *, local_files_only: bool = False) -> bool:
        """Load Faster-Whisper model onto CUDA (float16) or CPU (int8)."""
        try:
            import ctranslate2
            from faster_whisper import WhisperModel

            _register_torch_cuda_dlls()
            has_cuda = self._requested_device == "cuda" and ctranslate2.get_cuda_device_count() > 0
            dev = "cuda" if has_cuda else "cpu"
            ctype = "float16" if has_cuda else "int8"

            kwargs: dict[str, object] = {
                "device": dev,
                "compute_type": ctype,
                "local_files_only": local_files_only,
            }
            if self._download_root is not None:
                self._download_root.mkdir(parents=True, exist_ok=True)
                kwargs["download_root"] = str(self._download_root)

            self._model = WhisperModel(self._whisper_model_name, **kwargs)  # type: ignore[arg-type]
            self._active_device = dev
            self._compute_type = ctype
            self._stt_loaded = True
            logger.info(
                "Loaded Faster-Whisper '%s' (%s/%s)",
                self._whisper_model_name,
                dev,
                ctype,
            )
            return True
        except Exception as exc:
            logger.warning("Faster-Whisper load skipped/failed (%s): %s", type(exc).__name__, exc)
            self._stt_loaded = False
            return False

    def start_session(self, session_id: str) -> None:
        self._session_audio[session_id] = []

    def end_session(self, session_id: str) -> None:
        self._session_audio.pop(session_id, None)

    def push_audio_chunk(
        self,
        session_id: str,
        raw_bytes: bytes,
        *,
        encoding: str = "pcm_s16le",
        sample_rate_hz: int = TARGET_SAMPLE_RATE,
    ) -> np.ndarray:
        audio = decode_audio_bytes(raw_bytes, encoding=encoding, sample_rate_hz=sample_rate_hz)
        if session_id not in self._session_audio:
            self.start_session(session_id)
        if audio.size > 0:
            self._session_audio[session_id].append(audio)
        return audio

    def get_session_audio(self, session_id: str) -> np.ndarray:
        chunks = self._session_audio.get(session_id, [])
        if not chunks:
            return np.zeros((0,), dtype=np.float32)
        return np.concatenate(chunks, axis=0)

    def transcribe_waveform(self, audio_f32: np.ndarray) -> SpeechTranscriptionResult:
        """Transcribe a 16 kHz float32 mono waveform with noise/silence checks."""
        quality = assess_audio_signal(audio_f32, TARGET_SAMPLE_RATE)
        warnings = list(quality.warnings)

        if not self._stt_loaded or self._model is None:
            return SpeechTranscriptionResult(
                text="",
                confidence=0.0,
                avg_logprob=None,
                no_speech_prob=None,
                duration_ms=quality.duration_ms,
                inference_ms=0.0,
                is_uncertain=True,
                warnings=warnings + ["Faster-Whisper STT model is not loaded."],
            )

        if audio_f32.size == 0 or not quality.has_speech_energy:
            return SpeechTranscriptionResult(
                text="",
                confidence=0.0,
                avg_logprob=None,
                no_speech_prob=1.0,
                duration_ms=quality.duration_ms,
                inference_ms=0.0,
                is_uncertain=True,
                warnings=warnings,
            )

        t0 = time.perf_counter()
        segments_iter, _ = self._model.transcribe(
            audio_f32,
            beam_size=1,
            language="en",
            vad_filter=False,
            condition_on_previous_text=False,
        )
        segments = list(segments_iter)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        text = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
        if not segments or not text:
            return SpeechTranscriptionResult(
                text="",
                confidence=0.0,
                avg_logprob=None,
                no_speech_prob=1.0,
                duration_ms=quality.duration_ms,
                inference_ms=elapsed_ms,
                is_uncertain=True,
                warnings=warnings + ["No intelligible English speech detected."],
            )

        avg_lp = float(sum(s.avg_logprob for s in segments) / len(segments))
        max_nsp = float(max(s.no_speech_prob for s in segments))
        conf = max(0.0, min(1.0, math.exp(avg_lp)))
        uncertain = conf < 0.55 or max_nsp > 0.60 or quality.too_short
        if max_nsp > 0.60:
            warnings.append(f"High background noise / low speech probability (no_speech_prob={max_nsp:.2f}).")
        if conf < 0.55:
            warnings.append(f"Low STT confidence ({conf:.2f}); please verify transcript before signing.")

        return SpeechTranscriptionResult(
            text=text,
            confidence=round(conf, 4),
            avg_logprob=round(avg_lp, 4),
            no_speech_prob=round(max_nsp, 4),
            duration_ms=quality.duration_ms,
            inference_ms=elapsed_ms,
            is_uncertain=uncertain,
            warnings=warnings,
        )

    def transcribe_chunk(self, audio_bytes: bytes, sample_rate_hz: int = TARGET_SAMPLE_RATE) -> str | None:
        """Transcribe raw PCM/WAV bytes; returns None when STT is unloaded or silent."""
        if not self._stt_loaded or not audio_bytes:
            return None
        audio = decode_audio_bytes(audio_bytes, encoding="pcm_s16le", sample_rate_hz=sample_rate_hz)
        res = self.transcribe_waveform(audio)
        return res.text or None

    def synthesize_wav(self, text: str, out_wav: Path) -> Path:
        """Generate spoken WAV audio for doctor-facing output via offline pyttsx3."""
        import pyttsx3

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        engine = pyttsx3.init()
        engine.save_to_file(text, str(out_wav))
        engine.runAndWait()
        return out_wav

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="speech_recognition",
            status=ComponentStatus.READY if self._stt_loaded else ComponentStatus.NOT_LOADED,
            phase="Phase 7",
            detail=(
                f"Faster-Whisper ({self._whisper_model_name}) ready on {self._active_device}/{self._compute_type}."
                if self._stt_loaded
                else f"Faster-Whisper ({self._whisper_model_name}) not loaded yet."
            ),
        )

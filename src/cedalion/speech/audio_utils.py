"""Audio decoding, resampling to 16 kHz mono float32, and signal quality checks."""

from __future__ import annotations

import io
import shutil
import subprocess
import wave
from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy.signal import resample_poly

TARGET_SAMPLE_RATE = 16000


@dataclass(frozen=True)
class AudioQualityReport:
    duration_ms: int
    rms: float
    peak: float
    clipping_ratio: float
    has_speech_energy: bool
    too_short: bool
    warnings: list[str]


def resample_to_16k(audio: np.ndarray, src_sr: int) -> np.ndarray:
    """Resample 1D float32 audio to 16,000 Hz cleanly."""
    if src_sr == TARGET_SAMPLE_RATE or audio.size == 0:
        return audio.astype(np.float32)
    g = gcd(TARGET_SAMPLE_RATE, src_sr)
    up = TARGET_SAMPLE_RATE // g
    down = src_sr // g
    return resample_poly(audio, up, down).astype(np.float32)


def decode_audio_bytes(
    raw_bytes: bytes,
    *,
    encoding: str = "pcm_s16le",
    sample_rate_hz: int = TARGET_SAMPLE_RATE,
) -> np.ndarray:
    """Decode PCM S16LE, WAV, or Opus/WebM bytes into 16 kHz mono float32 waveform."""
    if not raw_bytes:
        return np.zeros((0,), dtype=np.float32)

    enc = encoding.lower()
    if enc == "pcm_s16le":
        usable = len(raw_bytes) - (len(raw_bytes) % 2)
        if usable == 0:
            return np.zeros((0,), dtype=np.float32)
        pcm = np.frombuffer(raw_bytes[:usable], dtype=np.int16).astype(np.float32) / 32768.0
        return resample_to_16k(pcm, sample_rate_hz)

    if enc == "wav" or raw_bytes[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if sw != 2:
            raise ValueError(f"Unsupported WAV sample width: {sw * 8}-bit (expected 16-bit PCM).")
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            arr = arr.reshape(-1, ch).mean(axis=1)
        return resample_to_16k(arr, sr)

    # Compressed formats (opus, webm, ogg, mp3) via ffmpeg stdio pipe
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(f"ffmpeg is required to decode '{encoding}' audio streams.")
    proc = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=raw_bytes,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError(f"Failed to decode '{encoding}' audio: {proc.stderr.decode('utf-8', 'ignore')[:200]}")
    pcm = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm


def assess_audio_signal(audio_f32: np.ndarray, sample_rate_hz: int = TARGET_SAMPLE_RATE) -> AudioQualityReport:
    """Check audio duration, silence/energy, and clipping before Whisper inference."""
    n = len(audio_f32)
    duration_ms = int(round((n / max(sample_rate_hz, 1)) * 1000.0))
    if n == 0:
        return AudioQualityReport(0, 0.0, 0.0, 0.0, False, True, ["Empty audio buffer."])

    rms = float(np.sqrt(np.mean(np.square(audio_f32))))
    peak = float(np.max(np.abs(audio_f32)))
    clip_ratio = float(np.mean(np.abs(audio_f32) >= 0.99))

    too_short = duration_ms < 250
    has_speech_energy = rms >= 0.003
    warnings: list[str] = []
    if too_short:
        warnings.append(f"Audio clip is very short ({duration_ms} ms); speech may be incomplete.")
    if not has_speech_energy:
        warnings.append("Audio signal is near silence; please check doctor microphone input.")
    if clip_ratio > 0.02:
        warnings.append(f"Audio clipping detected ({clip_ratio:.1%} samples saturated).")

    return AudioQualityReport(
        duration_ms=duration_ms,
        rms=round(rms, 5),
        peak=round(peak, 4),
        clipping_ratio=round(clip_ratio, 4),
        has_speech_energy=has_speech_energy,
        too_short=too_short,
        warnings=warnings,
    )

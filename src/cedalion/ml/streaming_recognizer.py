"""Real-time Patient-to-Doctor bounded streaming recognizer with overlap dedup and backpressure."""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Protocol

import numpy as np

from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.ml.clinical_recognition import ClinicalRecognitionOutput, ClinicalRecognitionPipeline
from cedalion.schemas.common import ConfidenceLevel
from cedalion.schemas.realtime_events import (
    FinalizedGlossEvent,
    PartialRecognitionEvent,
    UncertaintyConfirmationEvent,
)
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame
from cedalion.vision.features import RawLandmarkSequence, frames_to_raw_sequence

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WindowPrediction:
    gloss: str | None
    confidence: float
    top_k: list[tuple[str, float]] = field(default_factory=list)
    clinical_english: str = ""
    needs_confirmation: bool = True
    clarification_prompt: str | None = None
    warnings: list[str] = field(default_factory=list)
    inference_latency_ms: float = 0.0
    is_isolated_baseline: bool = True
    model_mode: Literal["isolated", "continuous", "mock"] = "isolated"


class StreamingRecognizerBackend(Protocol):
    name: str
    model_mode: Literal["isolated", "continuous", "mock"]
    is_ready: bool

    def predict_window(self, raw_seq: RawLandmarkSequence) -> WindowPrediction: ...


class MockStreamingRecognizer:
    """Deterministic sequence recognizer strictly for automated integration tests."""

    name = "mock_streaming_recognizer"
    model_mode: Literal["isolated", "continuous", "mock"] = "mock"
    is_ready = True

    def __init__(self, script: list[tuple[str, float]] | None = None) -> None:
        self._script = list(script or [("FEVER", 0.91)])
        self._calls = 0

    def predict_window(self, raw_seq: RawLandmarkSequence) -> WindowPrediction:
        t0 = time.perf_counter()
        idx = min(self._calls, len(self._script) - 1)
        gloss, conf = self._script[idx]
        self._calls += 1
        return WindowPrediction(
            gloss=gloss,
            confidence=float(conf),
            top_k=[(gloss, float(conf))],
            clinical_english=f"Mock window gloss: {gloss.lower()}." if conf >= 0.55 else "",
            needs_confirmation=conf < 0.80,
            clarification_prompt=f"Uncertain mock sign '{gloss}' ({conf:.2f}); please confirm." if conf < 0.55 else None,
            inference_latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            is_isolated_baseline=False,
            model_mode="mock",
        )


class OpenHandsIsolatedStreamingBackend:
    """Wraps pretrained OpenHands SL-GCN strictly as an isolated-sign baseline."""

    name = "openhands_slgcn_isolated"
    model_mode: Literal["isolated", "continuous", "mock"] = "isolated"

    def __init__(self, clinical_pipeline: ClinicalRecognitionPipeline) -> None:
        self._pipe = clinical_pipeline

    @property
    def is_ready(self) -> bool:
        return self._pipe.is_ready

    def predict_window(self, raw_seq: RawLandmarkSequence) -> WindowPrediction:
        out: ClinicalRecognitionOutput = self._pipe.recognize_raw_sequence(raw_seq, top_k=5)
        return WindowPrediction(
            gloss=out.recognized_sign,
            confidence=out.confidence,
            top_k=[(c.canonical_gloss, c.confidence) for c in out.top_predictions],
            clinical_english=out.clinical_english,
            needs_confirmation=True,  # Isolated recognizer outputs never auto-finalize continuous clinical claims
            clarification_prompt=out.clarification_prompt,
            warnings=list(out.warnings),
            inference_latency_ms=out.latency_ms,
            is_isolated_baseline=True,
            model_mode="isolated",
        )


class CedalionCTCStreamingBackend:
    """Streaming interface for CedalionCTCTransformer (inactive until valid ISL checkpoint exists)."""

    name = "cedalion_ctc_transformer"
    model_mode: Literal["isolated", "continuous", "mock"] = "continuous"

    def __init__(self, checkpoint_ready: bool = False) -> None:
        self.is_ready = False
        if checkpoint_ready:
            logger.info("CedalionCTCStreamingBackend remains gated until Phase 4D evaluation approval.")

    def predict_window(self, raw_seq: RawLandmarkSequence) -> WindowPrediction:
        return WindowPrediction(
            gloss=None,
            confidence=0.0,
            needs_confirmation=True,
            clarification_prompt="CedalionCTCTransformer has 0 trained continuous ISL checkpoints yet.",
            warnings=["Untrained CedalionCTCTransformer cannot run in live demo."],
            is_isolated_baseline=False,
            model_mode="continuous",
        )


@dataclass
class StreamMetrics:
    frames_received: int = 0
    frames_dropped_backpressure: int = 0
    frames_dropped_camera_gap: int = 0
    windows_evaluated: int = 0
    duplicate_glosses_suppressed: int = 0
    max_buffer_depth: int = 0
    peak_inference_latency_ms: float = 0.0


class PatientStreamingPipeline:
    """Bounded chunked landmark pipeline with overlap suppression, backpressure, and assembly."""

    def __init__(
        self,
        backend: StreamingRecognizerBackend,
        reconstructor: GlossReconstructor,
        *,
        consultation_id: str = "default",
        max_buffer_frames: int = 60,
        window_size: int = 16,
        stride: int = 8,
        stability_count: int = 2,
        slow_inference_budget_ms: float = 250.0,
    ) -> None:
        if stride <= 0 or window_size <= 0 or max_buffer_frames < window_size:
            raise ValueError("Require 0 < stride, 0 < window_size <= max_buffer_frames.")
        self._backend = backend
        self._reconstructor = reconstructor
        self._consultation_id = consultation_id
        self._buffer: deque[LandmarkFrame] = deque(maxlen=max_buffer_frames)
        self._window_size = window_size
        self._stride = stride
        self._stability_count = stability_count
        self._slow_budget_ms = slow_inference_budget_ms

        self._frames_since_step = 0
        self._seq_counter = 0
        self._window_id = 0
        self._recent_glosses: deque[str] = deque(maxlen=stability_count)
        self._last_committed_gloss: str | None = None
        self._last_committed_end_ms: int = -10_000
        self._committed_tokens: list[GlossToken] = []
        self._last_warnings: list[str] = []
        self._last_uncertainty: UncertaintyConfirmationEvent | None = None
        self._last_candidate_gloss: str | None = None
        self._last_candidate_top_k: list[tuple[str, float]] = []
        self._last_frame_ts_ms: int | None = None
        self._backlog_pending_frames = 0
        self._last_window_stable: bool = False
        self._last_inference_ms: float = 0.0
        self._last_inference_utc: str | None = None
        self._debug_timeline: deque[dict[str, object]] = deque(maxlen=40)
        self.metrics = StreamMetrics()

    def get_buffered_frames(self) -> list[LandmarkFrame]:
        """Return a shallow snapshot of buffered frames without mutating pipeline state."""
        return list(self._buffer)

    def debug_snapshot(self) -> dict[str, object]:
        """Read-only streaming recognizer & consensus snapshot for Phase 4K debug UI."""
        recent = list(self._recent_glosses)
        same_count = len(recent) if len(set(recent)) == 1 else (1 if recent else 0)
        return {
            "buffer_depth": len(self._buffer),
            "max_buffer_frames": self._buffer.maxlen or self._window_size,
            "window_size": self._window_size,
            "stride": self._stride,
            "window_fill_pct": round(min(100.0, (len(self._buffer) / max(1, self._window_size)) * 100.0), 2),
            "stability_required": self._stability_count,
            "stability_progress": f"{same_count}/{self._stability_count}",
            "recent_window_glosses": recent,
            "last_raw_gloss": self._last_candidate_gloss,
            "last_stable_gloss": self._last_committed_gloss,
            "last_window_stable": self._last_window_stable,
            "top_predictions": [
                {"gloss": g, "confidence": round(float(c), 4)}
                for g, c in self._last_candidate_top_k[:5]
            ],
            "needs_confirmation": bool(
                self._last_uncertainty is not None or self._backend.model_mode == "isolated"
            ),
            "clarification_prompt": self._last_uncertainty.clarification_prompt if self._last_uncertainty else None,
            "calibration_status": "uncalibrated_softmax_isolated" if self._backend.model_mode == "isolated" else self._backend.model_mode,
            "last_inference_latency_ms": self._last_inference_ms,
            "last_inference_utc": self._last_inference_utc,
            "stable_predictions_count": len(self._committed_tokens),
            "peak_inference_latency_ms": self.metrics.peak_inference_latency_ms,
            "frames_received": self.metrics.frames_received,
            "frames_dropped_backpressure": self.metrics.frames_dropped_backpressure,
            "frames_dropped_camera_gap": self.metrics.frames_dropped_camera_gap,
            "windows_evaluated": self.metrics.windows_evaluated,
            "duplicate_glosses_suppressed": self.metrics.duplicate_glosses_suppressed,
            "timeline": list(self._debug_timeline),
        }

    @property
    def last_candidate_gloss(self) -> str | None:
        return self._last_candidate_gloss

    @property
    def last_candidate_top_k(self) -> list[tuple[str, float]]:
        return list(self._last_candidate_top_k)

    @property
    def committed_tokens_count(self) -> int:
        return len(self._committed_tokens)

    def reset(self) -> None:
        self._buffer.clear()
        self._frames_since_step = 0
        self._recent_glosses.clear()
        self._last_committed_gloss = None
        self._last_committed_end_ms = -10_000
        self._committed_tokens.clear()
        self._last_warnings.clear()
        self._last_uncertainty = None
        self._last_candidate_gloss = None
        self._last_candidate_top_k = []
        self._last_frame_ts_ms = None
        self._backlog_pending_frames = 0
        self._last_window_stable = False
        self._last_inference_ms = 0.0
        self._last_inference_utc = None
        self._debug_timeline.clear()

    def push_frames(
        self,
        frames: list[LandmarkFrame],
        *,
        simulated_slow_ms: float = 0.0,
    ) -> tuple[list[PartialRecognitionEvent], list[UncertaintyConfirmationEvent]]:
        """Ingest captured frames incrementally with bounded memory and overlap deduplication."""
        partials: list[PartialRecognitionEvent] = []
        uncertainties: list[UncertaintyConfirmationEvent] = []

        for fr in frames:
            self.metrics.frames_received += 1
            ts = int(fr.timestamp_ms)
            if self._last_frame_ts_ms is not None and (ts - self._last_frame_ts_ms) > 500:
                # Temporary camera pause / frame drop gap: reset overlap streak safely without crashing
                self._recent_glosses.clear()
                self.metrics.frames_dropped_camera_gap += 1
            self._last_frame_ts_ms = ts
            self._buffer.append(fr)
            self.metrics.max_buffer_depth = max(self.metrics.max_buffer_depth, len(self._buffer))
            self._frames_since_step += 1

            # Backpressure guard: if previous inference exceeded budget, skip intermediate overlapping steps
            if simulated_slow_ms > self._slow_budget_ms and self._frames_since_step < self._window_size:
                self.metrics.frames_dropped_backpressure += 1
                continue

            if len(self._buffer) >= self._window_size and self._frames_since_step >= self._stride:
                self._frames_since_step = 0
                window_frames = list(self._buffer)[-self._window_size :]
                has_any_hand = any(len(f.left_hand) == 21 or len(f.right_hand) == 21 for f in window_frames)
                if not has_any_hand and self._backend.name.startswith("openhands"):
                    self.metrics.windows_evaluated += 1
                    self._window_id += 1
                    self._seq_counter += 1
                    self._recent_glosses.clear()
                    self._last_candidate_gloss = None
                    self._last_candidate_top_k = []
                    self._last_window_stable = False
                    self._last_inference_ms = 0.0
                    partials.append(
                        PartialRecognitionEvent(
                            sequence_id=self._seq_counter,
                            consultation_id=self._consultation_id,
                            window_id=self._window_id,
                            partial_gloss=None,
                            confidence=0.0,
                            is_stable=False,
                            is_isolated_baseline=self._backend.model_mode == "isolated",
                            backend=self._backend.name,
                            model_mode=self._backend.model_mode,
                            inference_latency_ms=0.0,
                        )
                    )
                    self._debug_timeline.append(
                        {
                            "window_id": self._window_id,
                            "timestamp_ms": int(window_frames[-1].timestamp_ms),
                            "raw_gloss": None,
                            "confidence": 0.0,
                            "is_stable": False,
                            "stable_gloss": self._last_committed_gloss,
                            "latency_ms": 0.0,
                            "low_or_unknown": True,
                        }
                    )
                    continue
                raw_seq = frames_to_raw_sequence(window_frames)
                t0 = time.perf_counter()
                pred = self._backend.predict_window(raw_seq)
                inf_ms = max(pred.inference_latency_ms, round((time.perf_counter() - t0) * 1000.0, 3))
                if simulated_slow_ms > 0:
                    inf_ms = simulated_slow_ms
                self.metrics.windows_evaluated += 1
                self.metrics.peak_inference_latency_ms = max(self.metrics.peak_inference_latency_ms, inf_ms)
                self._last_inference_utc = datetime.now(timezone.utc).isoformat()

                self._window_id += 1
                self._seq_counter += 1
                gloss = pred.gloss.upper() if pred.gloss else None
                if gloss:
                    self._last_candidate_gloss = gloss
                    self._last_candidate_top_k = list(pred.top_k)
                    self._last_warnings = list(pred.warnings)

                if pred.needs_confirmation and (pred.confidence < 0.55 or pred.clarification_prompt):
                    u_evt = UncertaintyConfirmationEvent(
                        sequence_id=self._seq_counter,
                        consultation_id=self._consultation_id,
                        recognized_sign=gloss,
                        confidence=pred.confidence,
                        reason="low_confidence_or_isolated_limitation",
                        clarification_prompt=pred.clarification_prompt
                        or f"Uncertain prediction '{gloss}' ({pred.confidence:.0%}); human confirmation required.",
                    )
                    uncertainties.append(u_evt)
                    self._last_uncertainty = u_evt

                if gloss and pred.confidence >= 0.55:
                    self._recent_glosses.append(gloss)
                    stable = (
                        len(self._recent_glosses) == self._stability_count
                        and len(set(self._recent_glosses)) == 1
                    )
                else:
                    self._recent_glosses.clear()
                    stable = False

                partials.append(
                    PartialRecognitionEvent(
                        sequence_id=self._seq_counter,
                        consultation_id=self._consultation_id,
                        window_id=self._window_id,
                        partial_gloss=gloss,
                        confidence=pred.confidence,
                        is_stable=stable,
                        is_isolated_baseline=pred.is_isolated_baseline,
                        backend=self._backend.name,
                        model_mode=pred.model_mode,
                        inference_latency_ms=inf_ms,
                    )
                )
                self._last_window_stable = stable
                self._last_inference_ms = inf_ms
                self._debug_timeline.append(
                    {
                        "window_id": self._window_id,
                        "timestamp_ms": int(window_frames[-1].timestamp_ms),
                        "raw_gloss": gloss,
                        "confidence": round(float(pred.confidence), 4),
                        "is_stable": stable,
                        "stable_gloss": gloss if stable else self._last_committed_gloss,
                        "latency_ms": inf_ms,
                        "low_or_unknown": bool(gloss is None or pred.confidence < 0.55),
                    }
                )

                if stable and gloss:
                    start_ms = int(window_frames[0].timestamp_ms)
                    end_ms = int(window_frames[-1].timestamp_ms)
                    # Overlapping window deduplication: do not commit same gloss twice over overlapping time bounds
                    if gloss == self._last_committed_gloss and start_ms <= self._last_committed_end_ms:
                        self.metrics.duplicate_glosses_suppressed += 1
                    else:
                        self._committed_tokens.append(
                            GlossToken(gloss=gloss, start_ms=start_ms, end_ms=end_ms, confidence=pred.confidence)
                        )
                        self._last_committed_gloss = gloss
                        self._last_committed_end_ms = end_ms
                        self._last_warnings = list(pred.warnings)

        return partials, uncertainties

    def finalize_utterance(self, *, capture_started_perf: float | None = None) -> FinalizedGlossEvent:
        """Finalize committed utterance into structured English/clarification without overclaiming."""
        self._seq_counter += 1
        cap_ms = (
            round((time.perf_counter() - capture_started_perf) * 1000.0, 2)
            if capture_started_perf is not None
            else 0.0
        )

        # Isolated OpenHands guardrail: never fabricate continuous sentences from arbitrary isolated predictions
        if self._backend.model_mode == "isolated":
            last_tok = self._committed_tokens[-1] if self._committed_tokens else None
            glosses = [last_tok.gloss] if last_tok else []
            conf = last_tok.confidence if last_tok else (self._last_uncertainty.confidence if self._last_uncertainty else 0.0)
            if glosses:
                clarification = "Isolated OpenHands SL-GCN baseline only; cannot treat isolated signs as verified continuous ISL sentences."
                english = f"Isolated sign candidate: {glosses[0].lower()} (confirmation required)."
            elif self._last_uncertainty is not None:
                cand_label = self._last_uncertainty.recognized_sign or self._last_candidate_gloss or "UNKNOWN"
                clarification = (
                    f"Unconfirmed candidate '{cand_label}' did not reach stability consensus across streaming windows "
                    f"(final recognized sign withheld as NONE). {self._last_uncertainty.clarification_prompt}"
                )
                english = ""
            else:
                clarification = "No confident sign detected."
                english = ""
            evt = FinalizedGlossEvent(
                sequence_id=self._seq_counter,
                consultation_id=self._consultation_id,
                gloss_sequence=glosses,
                clinical_english=english,
                confidence=conf,
                confidence_level=ConfidenceLevel.HIGH if conf >= 0.80 else (ConfidenceLevel.MEDIUM if conf >= 0.55 else ConfidenceLevel.LOW),
                needs_confirmation=True,
                clarification_prompt=clarification,
                is_isolated_baseline=True,
                warnings=self._last_warnings
                + ["OpenHands SL-GCN is an isolated-sign recognizer; continuous sentence assembly requires trained CTC weights."],
                capture_to_event_ms=cap_ms,
                inference_latency_ms=self.metrics.peak_inference_latency_ms,
            )
            self.reset()
            return evt

        if not self._committed_tokens:
            clar = (
                self._last_uncertainty.clarification_prompt
                if self._last_uncertainty
                else "No stable signs recognized in buffered utterance; please re-sign."
            )
            evt = FinalizedGlossEvent(
                sequence_id=self._seq_counter,
                consultation_id=self._consultation_id,
                gloss_sequence=[],
                clinical_english="",
                confidence=0.0,
                confidence_level=ConfidenceLevel.LOW,
                needs_confirmation=True,
                clarification_prompt=clar,
                is_isolated_baseline=False,
                warnings=list(self._last_warnings),
                capture_to_event_ms=cap_ms,
                inference_latency_ms=self.metrics.peak_inference_latency_ms,
            )
            self.reset()
            return evt

        mean_conf = float(np.mean([t.confidence for t in self._committed_tokens]))
        recon = self._reconstructor.reconstruct_clinical(
            self._committed_tokens,
            utterance_confidence=mean_conf,
        )
        evt = FinalizedGlossEvent(
            sequence_id=self._seq_counter,
            consultation_id=self._consultation_id,
            gloss_sequence=[t.gloss for t in recon.gloss_sequence],
            clinical_english=recon.clinical_english,
            confidence=recon.confidence,
            confidence_level=recon.confidence_level,
            needs_confirmation=recon.needs_confirmation,
            clarification_prompt=recon.clarification_prompt,
            is_isolated_baseline=False,
            warnings=recon.warnings + self._last_warnings,
            capture_to_event_ms=cap_ms,
            inference_latency_ms=self.metrics.peak_inference_latency_ms,
        )
        self.reset()
        return evt

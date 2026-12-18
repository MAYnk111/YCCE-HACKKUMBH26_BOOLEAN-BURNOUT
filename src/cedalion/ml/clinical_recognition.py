"""Clinical OpenHands SL-GCN integration, verified safety mapping, and SOV English output."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

import numpy as np

from cedalion.data.clinical_coverage import _SEMANTIC_EQUIVALENCE_REVIEWS
from cedalion.language.clinical_lexicon import CLINICAL_LEXICON, canonicalize_gloss
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.ml.openhands_adapter import (
    PersistentOpenHandsWorker,
    load_openhands_include_glosses,
    map_openhands_word_to_cedalion_gloss,
    raw_sequence_to_openhands_75,
    resolve_openhands_artifacts,
    select_and_normalize_openhands_27,
)
from cedalion.schemas.common import ComponentReadiness, ComponentStatus, ConfidenceLevel
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame
from cedalion.vision.features import RawLandmarkSequence, frames_to_raw_sequence

logger = logging.getLogger(__name__)

ClinicalMappingStatus = Literal[
    "verified_equivalent",
    "needs_clip_verification",
    "semantic_mismatch",
    "general_include_non_clinical",
    "unsupported",
]


@dataclass(frozen=True)
class ClinicalCandidatePrediction:
    canonical_gloss: str
    raw_label: str
    confidence: float
    clinical_status: ClinicalMappingStatus
    clinical_note: str


@dataclass
class ClinicalRecognitionOutput:
    recognized_sign: str | None
    raw_label: str | None
    confidence: float
    confidence_level: ConfidenceLevel
    clinical_mapping_status: ClinicalMappingStatus
    top_predictions: list[ClinicalCandidatePrediction] = field(default_factory=list)
    gloss_sequence: list[GlossToken] = field(default_factory=list)
    clinical_english: str = ""
    sov_frame: dict[str, object] = field(default_factory=dict)
    needs_confirmation: bool = True
    clarification_prompt: str | None = None
    warnings: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    frames_processed: int = 0
    valid_hand_frames: int = 0
    backend: str = "openhands_slgcn"


def classify_clinical_gloss_mapping(
    raw_label: str,
    *,
    is_from_include: bool = True,
) -> tuple[str, ClinicalMappingStatus, str]:
    """Audit predicted gloss against the 89-gloss CLINICAL_LEXICON without unsafe auto-equivalences."""
    cleaned = map_openhands_word_to_cedalion_gloss(raw_label) if "." in raw_label else canonicalize_gloss(raw_label)
    canon = canonicalize_gloss(cleaned)

    if canon in CLINICAL_LEXICON:
        if is_from_include and canon in _SEMANTIC_EQUIVALENCE_REVIEWS:
            review_status, reason = _SEMANTIC_EQUIVALENCE_REVIEWS[canon]
            status_val: ClinicalMappingStatus = (
                "semantic_mismatch" if review_status == "semantic_mismatch" else "needs_clip_verification"
            )
            return canon, status_val, reason
        return canon, "verified_equivalent", f"Verified clinical gloss '{canon}' ({CLINICAL_LEXICON[canon].role})."

    if is_from_include and raw_label.strip():
        return (
            canon,
            "general_include_non_clinical",
            f"INCLUDE sign '{raw_label}' -> '{canon}' is outside the 89-gloss clinical lexicon; confirm relevance before clinical action.",
        )

    return (
        canon,
        "unsupported",
        f"Recognized token '{canon}' is unsupported in the verified clinical lexicon.",
    )


class ClinicalRecognitionPipeline:
    """Integrates OpenHands 75->27 SL-GCN (native T) with clinical vocabulary safety and SOV NLP."""

    def __init__(
        self,
        reconstructor: GlossReconstructor,
        *,
        data_dir: Path | None = None,
        python_path: Path | None = None,
        checkpoint_dir: Path | None = None,
        confidence_high: float = 0.80,
        confidence_confirm: float = 0.55,
        min_top1_top2_margin: float = 0.15,
        min_valid_frames: int = 1,
        predict_fn: Callable[[np.ndarray, int], dict[str, object]] | None = None,
        gloss_list: list[str] | None = None,
    ) -> None:
        self._reconstructor = reconstructor
        self._confidence_high = confidence_high
        self._confidence_confirm = confidence_confirm
        self._min_top1_top2_margin = min_top1_top2_margin
        self._min_valid_frames = min_valid_frames
        self._predict_fn = predict_fn
        self._worker: PersistentOpenHandsWorker | None = None
        self._gloss_list: list[str] = list(gloss_list or [])
        self._ready = False
        self._init_error: str | None = None

        if predict_fn is not None and self._gloss_list:
            self._ready = True
            return

        if data_dir is not None or (python_path is not None and checkpoint_dir is not None):
            paths = resolve_openhands_artifacts(
                data_dir or Path("."),
                python_path=python_path,
                checkpoint_dir=checkpoint_dir,
            )
            try:
                if paths["train_csv"].is_file():
                    self._gloss_list = load_openhands_include_glosses(paths["train_csv"])
                worker = PersistentOpenHandsWorker(
                    paths["python_exe"],
                    paths["config_path"],
                    paths["checkpoint_path"],
                )
                if worker.is_available and len(self._gloss_list) == 263:
                    self._worker = worker
                    self._ready = True
                else:
                    self._init_error = "OpenHands isolated venv, checkpoint, or 263-class metadata not present."
            except PermissionError as exc:
                self._init_error = f"OpenHands assets blocked by permissions: {exc}"
            except Exception as exc:  # noqa: BLE001
                self._init_error = f"Failed to initialize OpenHands backend: {exc}"

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def gloss_count(self) -> int:
        return len(self._gloss_list)

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="openhands_clinical_recognizer",
            status=ComponentStatus.READY if self._ready else ComponentStatus.NOT_LOADED,
            phase="Phase 4C.3",
            detail=(
                f"OpenHands SL-GCN clinical pipeline ready ({len(self._gloss_list)} INCLUDE classes, native-T preprocessing)."
                if self._ready
                else (self._init_error or "OpenHands clinical pipeline not configured.")
            ),
        )

    def close(self) -> None:
        if self._worker is not None:
            self._worker.close()

    def _run_model(self, pose_27_native: np.ndarray, top_k: int) -> dict[str, object]:
        if self._predict_fn is not None:
            return self._predict_fn(pose_27_native, top_k)
        if self._worker is None:
            raise RuntimeError(self._init_error or "OpenHands backend unavailable.")
        return self._worker.predict_from_pose27(pose_27_native, top_k=top_k)

    def recognize_frames(
        self,
        frames: list[LandmarkFrame],
        *,
        non_manual_cues: list[str] | None = None,
        top_k: int = 5,
    ) -> ClinicalRecognitionOutput:
        """Recognize an utterance from LandmarkFrames using native-T OpenHands 75->27 preprocessing."""
        if not frames:
            return self._invalid_output("No frames provided for sign recognition.")
        raw = frames_to_raw_sequence(frames)
        return self.recognize_raw_sequence(raw, non_manual_cues=non_manual_cues, top_k=top_k)

    def recognize_raw_sequence(
        self,
        seq: RawLandmarkSequence,
        *,
        non_manual_cues: list[str] | None = None,
        top_k: int = 5,
    ) -> ClinicalRecognitionOutput:
        """Full patient sign -> OpenHands SL-GCN -> clinical safety audit -> SOV English output."""
        t0 = time.perf_counter()
        n_frames = int(len(seq.timestamps_ms))
        if n_frames == 0:
            return self._invalid_output("Empty landmark sequence (0 frames).")

        if not np.isfinite(seq.pose).all() or not np.isfinite(seq.left_hand).all() or not np.isfinite(seq.right_hand).all():
            return self._invalid_output("Invalid non-finite (NaN/Inf) coordinates detected in input landmarks.", frames_processed=n_frames)

        valid_hands = int(np.logical_or(seq.valid_mask[:, 1], seq.valid_mask[:, 2]).sum()) if seq.valid_mask.shape == (n_frames, 4) else 0
        pose_ok = int(seq.valid_mask[:, 0].sum()) if seq.valid_mask.shape == (n_frames, 4) else n_frames

        if pose_ok == 0 and valid_hands == 0:
            return self._invalid_output(
                "No valid pose or hand landmarks detected in recording.",
                frames_processed=n_frames,
                valid_hand_frames=0,
            )

        # Native variable length (num_frames=None per include_slgcn config.yaml)
        pose_75 = raw_sequence_to_openhands_75(seq)
        pose_27 = select_and_normalize_openhands_27(pose_75, num_frames=None)
        if not np.isfinite(pose_27).all():
            return self._invalid_output("Normalization produced non-finite values.", frames_processed=n_frames, valid_hand_frames=valid_hands)

        if not self._ready:
            return ClinicalRecognitionOutput(
                recognized_sign=None,
                raw_label=None,
                confidence=0.0,
                confidence_level=ConfidenceLevel.LOW,
                clinical_mapping_status="unsupported",
                needs_confirmation=True,
                clarification_prompt="Sign recognition backend is not loaded; please type message or confirm manually.",
                warnings=[self._init_error or "OpenHands recognition backend is not loaded."],
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                frames_processed=n_frames,
                valid_hand_frames=valid_hands,
            )

        raw_pred = self._run_model(pose_27, max(1, min(top_k, len(self._gloss_list))))
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return self.build_output_from_topk(
            top_indices=[int(i) for i in raw_pred["top_indices"]],
            top_probs=[float(p) for p in raw_pred["top_probs"]],
            duration_ms=max(1, int(seq.timestamps_ms[-1] - seq.timestamps_ms[0])) if n_frames > 1 else 400,
            non_manual_cues=non_manual_cues,
            latency_ms=latency_ms,
            frames_processed=n_frames,
            valid_hand_frames=valid_hands,
        )

    def build_output_from_topk(
        self,
        *,
        top_indices: list[int],
        top_probs: list[float],
        duration_ms: int = 1000,
        non_manual_cues: list[str] | None = None,
        latency_ms: float = 0.0,
        frames_processed: int = 0,
        valid_hand_frames: int = 0,
    ) -> ClinicalRecognitionOutput:
        """Apply clinical vocabulary safety audit & SOV reconstruction to top-K model predictions."""
        if not top_indices or not top_probs:
            return self._invalid_output("Model returned empty prediction list.", frames_processed=frames_processed)

        candidates: list[ClinicalCandidatePrediction] = []
        for idx, prob in zip(top_indices, top_probs):
            raw_word = self._gloss_list[idx] if 0 <= idx < len(self._gloss_list) else f"CLASS_{idx}"
            canon, status, note = classify_clinical_gloss_mapping(raw_word, is_from_include=True)
            candidates.append(
                ClinicalCandidatePrediction(
                    canonical_gloss=canon,
                    raw_label=raw_word,
                    confidence=round(float(prob), 4),
                    clinical_status=status,
                    clinical_note=note,
                )
            )

        best = candidates[0]
        top1_top2_margin = round(best.confidence - candidates[1].confidence, 4) if len(candidates) >= 2 else 1.0
        too_few_frames = frames_processed > 0 and frames_processed < self._min_valid_frames
        no_hands_detected = frames_processed > 0 and valid_hand_frames == 0
        ambiguous_margin = len(candidates) >= 2 and top1_top2_margin < self._min_top1_top2_margin

        warnings: list[str] = []
        if no_hands_detected:
            warnings.append("No hands detected across frames; prediction reliability is degraded.")
        elif frames_processed > 0 and (valid_hand_frames / frames_processed) < 0.35:
            warnings.append(f"Low hand detection coverage ({valid_hand_frames}/{frames_processed} frames).")
        if too_few_frames:
            warnings.append(
                f"Clip too short ({frames_processed} frames < {self._min_valid_frames} minimum); temporal reliability is reduced."
            )
        elif frames_processed > 0 and frames_processed < 4:
            warnings.append(
                f"Very short clip ({frames_processed} frames < 4 recommended); temporal reliability may be reduced."
            )
        if ambiguous_margin:
            warnings.append(
                f"Narrow Top-1/Top-2 probability margin ({top1_top2_margin:.2f} < {self._min_top1_top2_margin:.2f}: "
                f"'{best.canonical_gloss}' vs '{candidates[1].canonical_gloss}')."
            )

        if best.clinical_status in {"semantic_mismatch", "needs_clip_verification", "general_include_non_clinical", "unsupported"}:
            warnings.append(best.clinical_note)

        # Never fabricate a clinical symptom when confidence is low, frames are too short, or hands are absent
        if best.confidence < self._confidence_confirm or too_few_frames:
            reason_msg = (
                f"Clip length too short ({frames_processed} frames < {self._min_valid_frames}; top candidate '{best.canonical_gloss}')"
                if too_few_frames and best.confidence >= self._confidence_confirm
                else f"Low recognition confidence ({best.confidence:.2f} < {self._confidence_confirm:.2f}; top candidate '{best.canonical_gloss}')"
            )
            return ClinicalRecognitionOutput(
                recognized_sign=best.canonical_gloss,
                raw_label=best.raw_label,
                confidence=best.confidence,
                confidence_level=ConfidenceLevel.LOW,
                clinical_mapping_status=best.clinical_status,
                top_predictions=candidates,
                gloss_sequence=[],
                clinical_english="",
                sov_frame={},
                needs_confirmation=True,
                clarification_prompt=f"{reason_msg}. Please re-sign clearly or confirm manually.",
                warnings=warnings + ["Suppressed automatic clinical translation pending clearer signing."],
                latency_ms=latency_ms,
                frames_processed=frames_processed,
                valid_hand_frames=valid_hand_frames,
            )

        tok = GlossToken(
            gloss=best.canonical_gloss,
            start_ms=0,
            end_ms=max(1, duration_ms),
            confidence=best.confidence,
        )
        recon = self._reconstructor.reconstruct_clinical(
            [tok],
            non_manual_cues=non_manual_cues,
            utterance_confidence=best.confidence,
        )
        combined_warnings = warnings + [w for w in recon.warnings if w not in warnings]
        needs_conf = (
            recon.needs_confirmation
            or best.clinical_status != "verified_equivalent"
            or no_hands_detected
            or ambiguous_margin
        )

        clarification = recon.clarification_prompt
        if best.clinical_status == "semantic_mismatch":
            clarification = (
                f"Ambiguous clinical mapping for '{best.canonical_gloss}' (INCLUDE '{best.raw_label}'). "
                f"{best.clinical_note} Please confirm intended clinical meaning before acting."
            )
            # Suppress unverified auto-statement for clinically mismatched senses
            clinical_eng = f"Unconfirmed sign '{best.canonical_gloss}' (requires clinical meaning confirmation)."
        elif best.clinical_status == "needs_clip_verification":
            clarification = f"Candidate sign '{best.canonical_gloss}' requires clinical sense confirmation: {best.clinical_note}"
            clinical_eng = recon.clinical_english
        elif best.clinical_status == "general_include_non_clinical":
            clarification = (
                f"Recognized non-clinical sign '{best.canonical_gloss}' ({best.confidence:.0%}). "
                "Please confirm if this was intended in a clinical context."
            )
            clinical_eng = f"Recognized general ISL sign: {best.canonical_gloss.lower()}."
        elif no_hands_detected or ambiguous_margin:
            detail = (
                "zero hand landmarks were detected"
                if no_hands_detected
                else f"top candidates '{best.canonical_gloss}' ({best.confidence:.0%}) and '{candidates[1].canonical_gloss}' ({candidates[1].confidence:.0%}) are too close"
            )
            clarification = f"Uncertain recognition ({detail}). Please confirm before acting: {recon.clinical_english}"
            clinical_eng = recon.clinical_english
        else:
            clinical_eng = recon.clinical_english

        return ClinicalRecognitionOutput(
            recognized_sign=best.canonical_gloss,
            raw_label=best.raw_label,
            confidence=best.confidence,
            confidence_level=recon.confidence_level,
            clinical_mapping_status=best.clinical_status,
            top_predictions=candidates,
            gloss_sequence=recon.gloss_sequence,
            clinical_english=clinical_eng,
            sov_frame=recon.sov_frame,
            needs_confirmation=needs_conf,
            clarification_prompt=clarification,
            warnings=combined_warnings,
            latency_ms=latency_ms,
            frames_processed=frames_processed,
            valid_hand_frames=valid_hand_frames,
        )

    def _invalid_output(
        self,
        reason: str,
        *,
        frames_processed: int = 0,
        valid_hand_frames: int = 0,
    ) -> ClinicalRecognitionOutput:
        return ClinicalRecognitionOutput(
            recognized_sign=None,
            raw_label=None,
            confidence=0.0,
            confidence_level=ConfidenceLevel.LOW,
            clinical_mapping_status="unsupported",
            needs_confirmation=True,
            clarification_prompt=f"Unable to recognize sign reliably ({reason}). Please re-sign clearly.",
            warnings=[reason],
            frames_processed=frames_processed,
            valid_hand_frames=valid_hand_frames,
        )

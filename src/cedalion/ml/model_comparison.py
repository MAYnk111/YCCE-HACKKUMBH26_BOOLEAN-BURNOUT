"""Mentoring-only 3-model comparison service (OpenHands SL-GCN vs CTC Transformer vs TCN-BiGRU)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
import torch

from cedalion.language.clinical_lexicon import canonicalize_gloss
from cedalion.ml.clinical_recognition import ClinicalRecognitionOutput, ClinicalRecognitionPipeline
from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import align_gloss_sequence
from cedalion.ml.openhands_adapter import map_openhands_word_to_cedalion_gloss
from cedalion.ml.trainer import load_model_checkpoint
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features, frames_to_raw_sequence

logger = logging.getLogger(__name__)

INTERNAL_SPLIT_WARNING = (
    "internal_split_unverified_signers: Phase 4G CTC Transformer & TCN-BiGRU were trained on ISL-CSLTR "
    "without verified signer IDs; signer leakage cannot be ruled out. Neither continuous ISL fluency, "
    "signer-independent generalization, nor clinical accuracy is established."
)


@dataclass(frozen=True)
class HeldOutTestClipSpec:
    clip_id: str
    dataset: Literal["isl_csltr", "include"]
    label_summary: str
    ground_truth_glosses: list[str]
    video_path: Path
    protocol: str


@dataclass
class _LoadedCTCModelEntry:
    key: str
    display_name: str
    expected_arch: str
    checkpoint_path: Path
    status: Literal["ready", "unavailable"]
    error_detail: str | None = None
    model: torch.nn.Module | None = None
    vocab: SignVocabulary | None = None
    temporal_subsample: int = 2
    device: str = "cpu"
    epoch: int | None = None
    val_loss: float | None = None


def extract_video_landmarks_once(
    video_path: Path,
    mediapipe_model_path: Path | None,
    *,
    max_frames: int = 600,
) -> tuple[list[LandmarkFrame], RawLandmarkSequence, int]:
    """Decode a video once with OpenCV + MediaPipe Holistic into LandmarkFrames + RawLandmarkSequence."""
    if mediapipe_model_path is None or not mediapipe_model_path.is_file():
        raise RuntimeError("MediaPipe HolisticLandmarker model bundle is unavailable.")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        raise ValueError(f"Could not decode video file: {video_path.name}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
    if fps <= 1.0 or fps > 240.0:
        fps = 25.0

    frames: list[LandmarkFrame] = []
    valid_hand_frames = 0
    try:
        with MediaPipeHolisticExtractor(mediapipe_model_path, video_mode=False) as extractor:
            idx = 0
            while len(frames) < max_frames:
                ok, bgr = cap.read()
                if not ok:
                    break
                ts_ms = int(round((idx * 1000.0) / fps))
                fr = extractor.process_bgr_frame(bgr, frame_index=idx, timestamp_ms=ts_ms)
                if len(fr.left_hand) == 21 or len(fr.right_hand) == 21:
                    valid_hand_frames += 1
                frames.append(fr)
                idx += 1
    finally:
        cap.release()

    if not frames:
        raise ValueError("Video contained zero decodable frames.")

    raw_seq = frames_to_raw_sequence(frames)
    return frames, raw_seq, valid_hand_frames


def _evaluate_ground_truth_alignment(
    predicted: list[str],
    ground_truth: list[str] | None,
) -> dict[str, object] | None:
    if not ground_truth:
        return None
    edits, subs, dels, ins, _ = align_gloss_sequence(ground_truth, predicted)
    ger = round(edits / max(len(ground_truth), 1), 4)
    exact = predicted == ground_truth
    return {
        "ground_truth_glosses": list(ground_truth),
        "ger": ger,
        "ser": 0.0 if exact else 1.0,
        "exact_match": exact,
        "substitutions": subs,
        "deletions": dels,
        "insertions": ins,
    }


class ModelComparisonService:
    """Mentoring-only evaluator running OpenHands SL-GCN, CTC Transformer, and TCN-BiGRU cleanly."""

    def __init__(
        self,
        *,
        data_dir: Path,
        device: str = "cuda",
        checkpoint_overrides: dict[str, Path] | None = None,
    ) -> None:
        self._data_dir = data_dir
        self._requested_device = "cuda" if (device == "cuda" and torch.cuda.is_available()) else "cpu"
        overrides = checkpoint_overrides or {}
        self._specs: dict[str, tuple[str, str, Path]] = {
            "cedalion_ctc_transformer": (
                "Cedalion CTC Transformer",
                "transformer",
                overrides.get(
                    "cedalion_ctc_transformer",
                    data_dir / "experiments" / "phase4g_internal_ctc" / "best.pt",
                ),
            ),
            "tcn_bigru": (
                "TCN-BiGRU",
                "bigru",
                overrides.get(
                    "tcn_bigru",
                    data_dir / "experiments" / "phase4g_internal_ctc_v2" / "best.pt",
                ),
            ),
        }
        self._ctc_cache: dict[str, _LoadedCTCModelEntry] = {}

    def _get_or_verify_ctc_model(self, model_key: str) -> _LoadedCTCModelEntry:
        cached = self._ctc_cache.get(model_key)
        display_name, expected_arch, ckpt_path = self._specs[model_key]
        if cached is not None and cached.status == "ready" and ckpt_path.is_file():
            return cached

        if not ckpt_path.is_file():
            entry = _LoadedCTCModelEntry(
                key=model_key,
                display_name=display_name,
                expected_arch=expected_arch,
                checkpoint_path=ckpt_path,
                status="unavailable",
                error_detail=f"Unavailable — checkpoint missing/incompatible ({ckpt_path} not found).",
            )
            self._ctc_cache[model_key] = entry
            return entry

        try:
            model, model_cfg, vocab, ckpt = load_model_checkpoint(ckpt_path, device=self._requested_device)
            if model_cfg.arch != expected_arch:
                raise ValueError(f"Expected arch '{expected_arch}', found '{model_cfg.arch}'.")
            if int(model_cfg.input_dim) != 654:
                raise ValueError(f"Expected input_dim=654, found {model_cfg.input_dim}.")
            if vocab.num_classes < 3 or vocab.token_to_id("<BLANK>") != BLANK_ID:
                raise ValueError("Incompatible CTC vocabulary mapping.")
            entry = _LoadedCTCModelEntry(
                key=model_key,
                display_name=display_name,
                expected_arch=expected_arch,
                checkpoint_path=ckpt_path,
                status="ready",
                model=model,
                vocab=vocab,
                temporal_subsample=int(model_cfg.temporal_subsample),
                device=self._requested_device,
                epoch=ckpt.get("epoch") if isinstance(ckpt, dict) else None,
                val_loss=round(float(ckpt["val_loss"]), 4) if isinstance(ckpt, dict) and isinstance(ckpt.get("val_loss"), (int, float)) else None,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Mentoring comparison checkpoint verification failed for %s: %s", model_key, exc)
            entry = _LoadedCTCModelEntry(
                key=model_key,
                display_name=display_name,
                expected_arch=expected_arch,
                checkpoint_path=ckpt_path,
                status="unavailable",
                error_detail=f"Unavailable — checkpoint missing/incompatible ({exc}).",
            )
        self._ctc_cache[model_key] = entry
        return entry

    def checkpoint_status_summary(self, *, clinical_recognizer: ClinicalRecognitionPipeline) -> list[dict[str, object]]:
        """Inspect readiness of all 3 models without running inference."""
        summary: list[dict[str, object]] = [
            {
                "model_key": "openhands_slgcn",
                "model_name": "OpenHands SL-GCN",
                "role": "active_baseline",
                "available": clinical_recognizer.is_ready,
                "status": "Available (Active Baseline)" if clinical_recognizer.is_ready else "Unavailable — OpenHands worker not ready",
                "checkpoint_path": str(self._data_dir / "models" / "openhands" / "include_slgcn"),
            }
        ]
        for key in ("cedalion_ctc_transformer", "tcn_bigru"):
            entry = self._get_or_verify_ctc_model(key)
            summary.append(
                {
                    "model_key": entry.key,
                    "model_name": entry.display_name,
                    "role": "experimental_mentoring_only",
                    "available": entry.status == "ready",
                    "status": (
                        f"Available (epoch={entry.epoch}, val_loss={entry.val_loss}, device={entry.device})"
                        if entry.status == "ready"
                        else (entry.error_detail or "Unavailable — checkpoint missing/incompatible")
                    ),
                    "checkpoint_path": str(entry.checkpoint_path),
                }
            )
        return summary

    def list_held_out_test_clips(self) -> list[HeldOutTestClipSpec]:
        """Load allowlisted held-out evaluation clips strictly read-only from existing manifests."""
        clips: list[HeldOutTestClipSpec] = []

        # 1. Held-out INCLUDE Electronics subset (evaluation-only)
        inc_manifest = self._data_dir / "include" / "metadata" / "downloaded_test_subset_manifest.json"
        if inc_manifest.is_file():
            try:
                rows = json.loads(inc_manifest.read_text(encoding="utf-8"))
                if isinstance(rows, list):
                    for item in rows:
                        rel = str(item.get("file_path") or "").strip()
                        if not rel:
                            continue
                        vpath = self._data_dir / "include" / "videos" / Path(rel)
                        if vpath.is_file():
                            folder_word = Path(rel).parent.name
                            gloss = map_openhands_word_to_cedalion_gloss(folder_word)
                            clips.append(
                                HeldOutTestClipSpec(
                                    clip_id=f"include::{rel}",
                                    dataset="include",
                                    label_summary=f"INCLUDE Test: {folder_word} -> {gloss} ({vpath.name})",
                                    ground_truth_glosses=[gloss],
                                    video_path=vpath,
                                    protocol="held_out_include_test_subset",
                                )
                            )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed reading INCLUDE held-out manifest: %s", exc)

        # 2. Held-out ISL-CSLTR internal benchmark test split (evaluation-only)
        isl_manifest = self._data_dir / "datasets" / "isl_csltr" / "metadata" / "internal_benchmark_manifest.json"
        if isl_manifest.is_file():
            try:
                data = json.loads(isl_manifest.read_text(encoding="utf-8"))
                for s in data.get("samples", []):
                    if s.get("split") != "test":
                        continue
                    vp_str = str(s.get("video_path") or "")
                    if not vp_str:
                        continue
                    vpath = Path(vp_str)
                    if not vpath.is_file():
                        continue
                    gt = [canonicalize_gloss(str(g)) for g in (s.get("gloss_sequence") or []) if str(g).strip()]
                    sent = str(s.get("canonical_sentence") or s.get("sentence_folder") or vpath.stem)
                    clips.append(
                        HeldOutTestClipSpec(
                            clip_id=f"isl_csltr::{s.get('sample_id', vpath.name)}",
                            dataset="isl_csltr",
                            label_summary=f"ISL-CSLTR Test: \"{sent}\" -> {' '.join(gt)} ({vpath.name})",
                            ground_truth_glosses=gt,
                            video_path=vpath,
                            protocol=str(data.get("protocol") or "internal_split_unverified_signers"),
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed reading ISL-CSLTR benchmark manifest: %s", exc)

        return clips

    def get_held_out_clip(self, clip_id: str) -> HeldOutTestClipSpec | None:
        for clip in self.list_held_out_test_clips():
            if clip.clip_id == clip_id:
                return clip
        return None

    def _run_openhands(
        self,
        raw_seq: RawLandmarkSequence,
        clinical_recognizer: ClinicalRecognitionPipeline,
        *,
        ground_truth_glosses: list[str] | None,
    ) -> dict[str, object]:
        t0 = time.perf_counter()
        if not clinical_recognizer.is_ready:
            return {
                "model_key": "openhands_slgcn",
                "model_name": "OpenHands SL-GCN",
                "role": "active_baseline",
                "available": False,
                "loading_status": "Unavailable — OpenHands worker or checkpoint not ready",
                "predicted_gloss": None,
                "predicted_sequence": [],
                "confidence": None,
                "blank_ratio": None,
                "mean_blank_prob": None,
                "inference_latency_ms": 0.0,
                "error_detail": "OpenHands SL-GCN backend is not initialized.",
                "ground_truth_eval": _evaluate_ground_truth_alignment([], ground_truth_glosses),
                "notes": ["Active baseline unavailable in current environment."],
            }

        try:
            out: ClinicalRecognitionOutput = clinical_recognizer.recognize_raw_sequence(raw_seq, top_k=5)
            lat_ms = round(max(out.latency_ms, (time.perf_counter() - t0) * 1000.0), 2)
            pred_label = out.recognized_sign or out.raw_label
            pred_seq = [pred_label] if pred_label else []
            notes = [
                f"mapping_status={out.clinical_mapping_status}",
                "Isolated 263-class INCLUDE baseline (single-sign classification only).",
            ]
            if out.clarification_prompt:
                notes.append(out.clarification_prompt)
            return {
                "model_key": "openhands_slgcn",
                "model_name": "OpenHands SL-GCN",
                "role": "active_baseline",
                "available": True,
                "loading_status": "Loaded & Active (CUDA/Worker)",
                "predicted_gloss": pred_label,
                "predicted_sequence": pred_seq,
                "confidence": round(float(out.confidence), 4),
                "blank_ratio": None,
                "mean_blank_prob": None,
                "inference_latency_ms": lat_ms,
                "top_candidates": [
                    {
                        "gloss": c.canonical_gloss,
                        "raw_label": c.raw_label,
                        "confidence": round(float(c.confidence), 4),
                        "status": c.clinical_status,
                    }
                    for c in out.top_predictions[:5]
                ],
                "error_detail": None,
                "ground_truth_eval": _evaluate_ground_truth_alignment(pred_seq, ground_truth_glosses),
                "notes": notes,
                "_clinical_output": out,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "model_key": "openhands_slgcn",
                "model_name": "OpenHands SL-GCN",
                "role": "active_baseline",
                "available": False,
                "loading_status": "Error during inference",
                "predicted_gloss": None,
                "predicted_sequence": [],
                "confidence": None,
                "blank_ratio": None,
                "mean_blank_prob": None,
                "inference_latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": str(exc),
                "ground_truth_eval": _evaluate_ground_truth_alignment([], ground_truth_glosses),
                "notes": [],
            }

    @torch.no_grad()
    def _run_ctc_model(
        self,
        model_key: str,
        feats: np.ndarray,
        timestamps_ms: np.ndarray,
        *,
        ground_truth_glosses: list[str] | None,
    ) -> dict[str, object]:
        entry = self._get_or_verify_ctc_model(model_key)
        if entry.status != "ready" or entry.model is None or entry.vocab is None:
            return {
                "model_key": entry.key,
                "model_name": entry.display_name,
                "role": "experimental_mentoring_only",
                "available": False,
                "loading_status": entry.error_detail or "Unavailable — checkpoint missing/incompatible",
                "predicted_gloss": None,
                "predicted_sequence": [],
                "confidence": None,
                "blank_ratio": None,
                "mean_blank_prob": None,
                "inference_latency_ms": 0.0,
                "error_detail": entry.error_detail or "Unavailable — checkpoint missing/incompatible",
                "ground_truth_eval": _evaluate_ground_truth_alignment([], ground_truth_glosses),
                "notes": [INTERNAL_SPLIT_WARNING],
            }

        t0 = time.perf_counter()
        try:
            x = torch.from_numpy(feats).unsqueeze(0).to(entry.device)
            lengths = torch.tensor([feats.shape[0]], dtype=torch.long, device=entry.device)
            outputs = entry.model(x, lengths)
            logits = outputs["ctc_logits"][0].detach().cpu().numpy()
            if entry.device == "cuda":
                torch.cuda.empty_cache()

            shifted = logits - np.max(logits, axis=-1, keepdims=True)
            exp = np.exp(shifted)
            probs = exp / np.sum(exp, axis=-1, keepdims=True)
            pred_ids = np.argmax(probs, axis=-1)
            blank_ratio = round(float(np.mean(pred_ids == BLANK_ID)), 4)
            mean_blank_prob = round(float(np.mean(probs[:, BLANK_ID])), 4)

            tokens, seq_conf = decode_ctc_with_timestamps(
                logits,
                timestamps_ms,
                entry.vocab,
                temporal_subsample=entry.temporal_subsample,
                smooth_kernel=1,
                min_segment_confidence=0.0,
            )
            seq = [t.gloss for t in tokens]
            genuine_conf = round(float(seq_conf), 4) if tokens else None
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            notes = [
                f"checkpoint={entry.checkpoint_path.name} (epoch={entry.epoch}, val_loss={entry.val_loss}, device={entry.device})",
                f"output_steps={logits.shape[0]}, blank_argmax_ratio={blank_ratio:.2%}, mean_P(<BLANK>)={mean_blank_prob:.2%}",
            ]
            if not tokens:
                notes.append("All CTC output timesteps collapsed to <BLANK>; no genuine confidence available.")

            return {
                "model_key": entry.key,
                "model_name": entry.display_name,
                "role": "experimental_mentoring_only",
                "available": True,
                "loading_status": f"Loaded (epoch {entry.epoch}, {entry.device.upper()} experimental checkpoint)",
                "predicted_gloss": " ".join(seq) if seq else None,
                "predicted_sequence": seq,
                "confidence": genuine_conf,
                "blank_ratio": blank_ratio,
                "mean_blank_prob": mean_blank_prob,
                "inference_latency_ms": lat_ms,
                "error_detail": None,
                "ground_truth_eval": _evaluate_ground_truth_alignment(seq, ground_truth_glosses),
                "notes": notes,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "model_key": entry.key,
                "model_name": entry.display_name,
                "role": "experimental_mentoring_only",
                "available": False,
                "loading_status": f"Error during inference: {exc}",
                "predicted_gloss": None,
                "predicted_sequence": [],
                "confidence": None,
                "blank_ratio": None,
                "mean_blank_prob": None,
                "inference_latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": str(exc),
                "ground_truth_eval": _evaluate_ground_truth_alignment([], ground_truth_glosses),
                "notes": [],
            }

    def compare_raw_sequence(
        self,
        raw_seq: RawLandmarkSequence,
        *,
        clinical_recognizer: ClinicalRecognitionPipeline,
        session_id: str,
        input_source: str,
        valid_hand_frames: int,
        ground_truth_glosses: list[str] | None = None,
        ground_truth_protocol: str | None = None,
    ) -> dict[str, object]:
        """Run OpenHands, Transformer, and BiGRU sequentially on the same RawLandmarkSequence."""
        t_total = time.perf_counter()
        feats, _ = build_temporal_features(raw_seq, include_velocity=True)

        # Evaluate models sequentially to avoid GPU contention / VRAM spikes
        oh_res = self._run_openhands(raw_seq, clinical_recognizer, ground_truth_glosses=ground_truth_glosses)
        tr_res = self._run_ctc_model(
            "cedalion_ctc_transformer",
            feats,
            raw_seq.timestamps_ms,
            ground_truth_glosses=ground_truth_glosses,
        )
        bg_res = self._run_ctc_model(
            "tcn_bigru",
            feats,
            raw_seq.timestamps_ms,
            ground_truth_glosses=ground_truth_glosses,
        )

        oh_raw = oh_res.pop("_clinical_output", None)
        oh_clinical_payload: dict[str, object] = {}
        if isinstance(oh_raw, ClinicalRecognitionOutput):
            oh_clinical_payload = {
                "recognized_sign": oh_raw.recognized_sign,
                "raw_label": oh_raw.raw_label,
                "confidence": oh_raw.confidence,
                "confidence_level": oh_raw.confidence_level.value,
                "clinical_mapping_status": oh_raw.clinical_mapping_status,
                "top_predictions": [
                    {
                        "canonical_gloss": c.canonical_gloss,
                        "raw_label": c.raw_label,
                        "confidence": c.confidence,
                        "clinical_status": c.clinical_status,
                        "clinical_note": c.clinical_note,
                    }
                    for c in oh_raw.top_predictions
                ],
                "clinical_english": oh_raw.clinical_english,
                "needs_confirmation": oh_raw.needs_confirmation,
                "clarification_prompt": oh_raw.clarification_prompt,
                "warnings": oh_raw.warnings,
                "latency_ms": oh_raw.latency_ms,
                "frames_processed": int(len(raw_seq.timestamps_ms)),
                "valid_hand_frames": int(valid_hand_frames),
                "backend": oh_raw.backend,
            }

        results = [oh_res, tr_res, bg_res]
        avail_results = [r for r in results if r["available"]]

        # Pairwise agreement / disagreement analysis
        agreeing_pairs: list[str] = []
        differing_pairs: list[str] = []
        for i in range(len(results)):
            for j in range(i + 1, len(results)):
                a, b = results[i], results[j]
                if not (a["available"] and b["available"]):
                    continue
                pair_label = f"{a['model_name']} vs {b['model_name']}"
                seq_a = [canonicalize_gloss(x) for x in a["predicted_sequence"]]
                seq_b = [canonicalize_gloss(x) for x in b["predicted_sequence"]]
                if seq_a == seq_b:
                    agreeing_pairs.append(f"{pair_label} (both: {' '.join(seq_a) or '<EMPTY>'})")
                else:
                    differing_pairs.append(
                        f"{pair_label} ({' '.join(seq_a) or '<EMPTY>'} vs {' '.join(seq_b) or '<EMPTY>'})"
                    )

        all_seq_norms = {
            tuple(canonicalize_gloss(x) for x in r["predicted_sequence"]) for r in avail_results
        }
        fastest = min(avail_results, key=lambda r: float(r["inference_latency_ms"]), default=None)
        slowest = max(avail_results, key=lambda r: float(r["inference_latency_ms"]), default=None)

        return {
            "mentoring_only": True,
            "session_id": session_id,
            "input_source": input_source,
            "frames_processed": int(len(raw_seq.timestamps_ms)),
            "valid_hand_frames": int(valid_hand_frames),
            "feature_shape": [int(feats.shape[0]), int(feats.shape[1])],
            "ground_truth_glosses": list(ground_truth_glosses) if ground_truth_glosses else None,
            "ground_truth_protocol": ground_truth_protocol,
            "protocol_warning": INTERNAL_SPLIT_WARNING,
            "clinical_pipeline_isolated": True,
            "openhands_clinical_payload": oh_clinical_payload,
            "models": results,
            "summary": {
                "available_count": len(avail_results),
                "all_available_agree": len(avail_results) >= 2 and len(all_seq_norms) == 1,
                "agreeing_pairs": agreeing_pairs,
                "differing_pairs": differing_pairs,
                "fastest_model": f"{fastest['model_name']} ({fastest['inference_latency_ms']} ms)" if fastest else None,
                "slowest_model": f"{slowest['model_name']} ({slowest['inference_latency_ms']} ms)" if slowest else None,
                "total_comparison_latency_ms": round((time.perf_counter() - t_total) * 1000.0, 2),
            },
        }

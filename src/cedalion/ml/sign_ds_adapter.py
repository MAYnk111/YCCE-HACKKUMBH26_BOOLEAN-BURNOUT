"""Adapter for the isolated-sign `sign_ds` CedalionCTCTransformer checkpoint.

Keeps OpenHands SL-GCN completely untouched and exposes `sign_ds` as an explicit,
selectable experimental backend for the patient-side demo and manual testing.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import torch

from cedalion.ml.models import CedalionCTCTransformer, ModelConfig
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence

logger = logging.getLogger(__name__)

DEFAULT_SIGN_DS_CHECKPOINT = Path(
    r"C:\Users\ADMIN\cedalion_data\sign_ds\checkpoints\sign_ds_isolated_p1_to_p2.pt"
)
DEFAULT_SIGN_DS_THRESHOLD = 0.45
MIN_SIGN_DS_FRAMES = 4
EXPECTED_FEATURE_DIM = 654
UNCERTAIN_MESSAGE = "Uncertain — please repeat"
MODEL_NAME = "sign_ds_isolated_p1_to_p2 (24 keywords, Experimental)"
BACKEND_ID = "sign_ds_isolated"


@dataclass
class SignDSResult:
    status: str  # "recognised" | "uncertain" | "insufficient_frames" | "error"
    recognized_keyword: str | None = None
    top_keyword: str | None = None
    confidence: float = 0.0
    threshold: float = DEFAULT_SIGN_DS_THRESHOLD
    message: str = ""
    top_predictions: list[dict[str, Any]] = field(default_factory=list)
    frames_processed: int = 0
    valid_hand_frames: int = 0
    feature_shape: list[int] = field(default_factory=list)
    latency_ms: float = 0.0
    model_name: str = MODEL_NAME
    backend: str = BACKEND_ID
    num_classes: int = 0
    experimental: bool = True
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_sign_ds_checkpoint_path(checkpoint_path: Path | None = None) -> Path:
    if checkpoint_path is not None:
        return Path(checkpoint_path)
    env_val = os.environ.get("CEDALION_SIGN_DS_CHECKPOINT", "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_SIGN_DS_CHECKPOINT


class SignDSAdapter:
    """Lazy-loading inference wrapper for `sign_ds_isolated_p1_to_p2.pt`."""

    def __init__(
        self,
        checkpoint_path: Path | None = None,
        device: str | None = None,
    ) -> None:
        self.checkpoint_path = resolve_sign_ds_checkpoint_path(checkpoint_path)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._lock = threading.Lock()
        self._model: CedalionCTCTransformer | None = None
        self._labels: list[str] = []
        self._config: ModelConfig | None = None
        self._load_error: str | None = None

    @property
    def is_available(self) -> bool:
        return self.checkpoint_path.is_file()

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and bool(self._labels)

    def load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            if not self.checkpoint_path.is_file():
                self._load_error = f"Checkpoint not found: {self.checkpoint_path}"
                raise FileNotFoundError(self._load_error)
            try:
                ckpt = torch.load(self.checkpoint_path, map_location=self.device, weights_only=False)
                cfg = ModelConfig.from_dict(ckpt["config"])
                labels = [str(lbl) for lbl in ckpt["labels"]]
                model = CedalionCTCTransformer(cfg).to(self.device).eval()
                model.load_state_dict(ckpt["model_state_dict"])
                self._model = model
                self._labels = labels
                self._config = cfg
                self._load_error = None
                logger.info(
                    "Loaded sign_ds checkpoint %s (%d keywords) on %s",
                    self.checkpoint_path.name,
                    len(labels),
                    self.device,
                )
            except Exception as exc:  # noqa: BLE001
                self._load_error = f"Failed to load sign_ds checkpoint: {exc}"
                logger.warning("%s", self._load_error)
                raise

    def status_summary(self) -> dict[str, Any]:
        return {
            "available": self.is_available,
            "loaded": self.is_loaded,
            "model_name": MODEL_NAME,
            "backend": BACKEND_ID,
            "checkpoint_path": str(self.checkpoint_path),
            "num_classes": len(self._labels) if self._labels else (24 if self.is_available else 0),
            "labels": list(self._labels),
            "device": self.device,
            "default_threshold": DEFAULT_SIGN_DS_THRESHOLD,
            "min_frames": MIN_SIGN_DS_FRAMES,
            "expected_feature_dim": EXPECTED_FEATURE_DIM,
            "experimental": True,
            "error": self._load_error,
        }

    @property
    def labels(self) -> list[str]:
        return list(self._labels)

    @torch.no_grad()
    def predict_features_probs(
        self,
        feats: np.ndarray,
    ) -> tuple[np.ndarray, list[str], float]:
        """Run forward pass on (T, 654) features and return (probs_np, labels, inference_ms)."""
        if feats.ndim != 2 or feats.shape[1] != EXPECTED_FEATURE_DIM:
            raise ValueError(f"Expected feature shape (T, {EXPECTED_FEATURE_DIM}), got {tuple(feats.shape)}.")
        if feats.shape[0] < MIN_SIGN_DS_FRAMES:
            raise ValueError(f"Need at least {MIN_SIGN_DS_FRAMES} frames (got {feats.shape[0]}).")
        self.load()
        assert self._model is not None
        t0 = time.perf_counter()
        x = torch.from_numpy(feats.astype(np.float32)).unsqueeze(0).to(self.device)
        lens = torch.tensor([feats.shape[0]], dtype=torch.long, device=self.device)
        logits = self._model(x, lens)["isolated_logits"][0]
        probs = torch.softmax(logits, dim=-1).detach().cpu().numpy().astype(np.float32)
        inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return probs, list(self._labels), inference_ms

    @torch.no_grad()
    def predict_features(
        self,
        feats: np.ndarray,
        *,
        threshold: float = DEFAULT_SIGN_DS_THRESHOLD,
        top_k: int = 5,
        frames_processed: int = 0,
        valid_hand_frames: int = 0,
    ) -> SignDSResult:
        t0 = time.perf_counter()
        if feats.ndim != 2 or feats.shape[1] != EXPECTED_FEATURE_DIM:
            return SignDSResult(
                status="error",
                threshold=threshold,
                message=f"Expected feature shape (T, {EXPECTED_FEATURE_DIM}), got {tuple(feats.shape)}.",
                frames_processed=frames_processed,
                valid_hand_frames=valid_hand_frames,
                feature_shape=list(feats.shape),
                error=f"Invalid feature shape: {tuple(feats.shape)}",
            )
        if feats.shape[0] < MIN_SIGN_DS_FRAMES:
            return SignDSResult(
                status="insufficient_frames",
                threshold=threshold,
                message=f"Need at least {MIN_SIGN_DS_FRAMES} frames for sign_ds recognition (got {feats.shape[0]}).",
                frames_processed=frames_processed or int(feats.shape[0]),
                valid_hand_frames=valid_hand_frames,
                feature_shape=list(feats.shape),
            )

        try:
            self.load()
        except Exception as exc:  # noqa: BLE001
            return SignDSResult(
                status="error",
                threshold=threshold,
                message=f"sign_ds model unavailable: {exc}",
                frames_processed=frames_processed or int(feats.shape[0]),
                valid_hand_frames=valid_hand_frames,
                feature_shape=list(feats.shape),
                error=str(exc),
            )

        assert self._model is not None
        x = torch.from_numpy(feats.astype(np.float32)).unsqueeze(0).to(self.device)
        lens = torch.tensor([feats.shape[0]], dtype=torch.long, device=self.device)
        logits = self._model(x, lens)["isolated_logits"][0]
        probs = torch.softmax(logits, dim=-1)

        k = max(1, min(int(top_k), len(self._labels)))
        top_probs, top_ids = torch.topk(probs, k=k)
        top_predictions = [
            {
                "keyword": self._labels[int(idx.item())],
                "confidence": round(float(p.item()), 4),
            }
            for p, idx in zip(top_probs, top_ids)
        ]

        top_keyword = top_predictions[0]["keyword"]
        conf = float(top_probs[0].item())
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        is_uncertain = conf < threshold

        return SignDSResult(
            status="uncertain" if is_uncertain else "recognised",
            recognized_keyword=None if is_uncertain else top_keyword,
            top_keyword=top_keyword,
            confidence=round(conf, 4),
            threshold=float(threshold),
            message=UNCERTAIN_MESSAGE if is_uncertain else top_keyword,
            top_predictions=top_predictions,
            frames_processed=frames_processed or int(feats.shape[0]),
            valid_hand_frames=valid_hand_frames,
            feature_shape=[int(feats.shape[0]), int(feats.shape[1])],
            latency_ms=latency_ms,
            num_classes=len(self._labels),
        )

    def predict_frames(
        self,
        frames: list[LandmarkFrame],
        *,
        threshold: float = DEFAULT_SIGN_DS_THRESHOLD,
        top_k: int = 5,
    ) -> SignDSResult:
        n_frames = len(frames)
        valid_hands = sum(1 for f in frames if (f.left_hand or f.right_hand))
        if n_frames < MIN_SIGN_DS_FRAMES:
            return SignDSResult(
                status="insufficient_frames",
                threshold=float(threshold),
                message=f"Need at least {MIN_SIGN_DS_FRAMES} frames for sign_ds recognition (got {n_frames}).",
                frames_processed=n_frames,
                valid_hand_frames=valid_hands,
            )

        raw_seq = frames_to_raw_sequence(frames)
        feats, _ = build_temporal_features(raw_seq, include_velocity=True)
        return self.predict_features(
            feats,
            threshold=threshold,
            top_k=top_k,
            frames_processed=n_frames,
            valid_hand_frames=valid_hands,
        )

"""Continuous ISL temporal sign recognition engine and checkpoint loader."""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

import torch

from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.models import ModelConfig
from cedalion.ml.trainer import load_model_checkpoint
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame
from cedalion.vision.features import (
    build_temporal_features,
    frames_to_raw_sequence,
    resample_sequence_indices,
)

logger = logging.getLogger(__name__)


class SignRecognitionEngine:
    """Manages temporal frame buffers and continuous ISL CTC inference."""

    def __init__(
        self,
        checkpoints_dir: Path,
        max_buffer_frames: int = 300,
        device: str = "cuda",
    ) -> None:
        self._checkpoints_dir = checkpoints_dir
        self._max_buffer_frames = max_buffer_frames
        self._device = "cuda" if (device == "cuda" and torch.cuda.is_available()) else "cpu"
        self._session_buffers: dict[str, deque[LandmarkFrame]] = {}
        self._model_loaded = False
        self._model: torch.nn.Module | None = None
        self._model_config: ModelConfig | None = None
        self._vocab: SignVocabulary | None = None
        self._loaded_checkpoint_path: Path | None = None
        self._openhands_pipeline: object | None = None

    @property
    def is_model_loaded(self) -> bool:
        oh_ready = bool(getattr(self._openhands_pipeline, "is_ready", False))
        return self._model_loaded or oh_ready

    def set_openhands_pipeline(self, pipeline: object) -> None:
        """Attach an isolated OpenHands ClinicalRecognitionPipeline backend."""
        self._openhands_pipeline = pipeline

    def get_buffered_frames(self, session_id: str) -> list[LandmarkFrame]:
        return list(self._session_buffers.get(session_id, ()))

    def recognize_clinical_buffered(self, session_id: str) -> object | None:
        """Run attached OpenHands clinical recognition pipeline if ready and no CTC checkpoint loaded."""
        if self._model_loaded:
            return None
        if self._openhands_pipeline is None or not getattr(self._openhands_pipeline, "is_ready", False):
            return None
        frames = list(self._session_buffers.get(session_id, ()))
        return self._openhands_pipeline.recognize_frames(frames)  # type: ignore[attr-defined]

    def load_checkpoint(self, checkpoint_path: Path) -> None:
        """Load a trained PyTorch ISL checkpoint for live inference."""
        if not checkpoint_path.is_file():
            raise FileNotFoundError(f"ISL checkpoint not found: {checkpoint_path}")
        model, model_cfg, vocab, _ = load_model_checkpoint(checkpoint_path, device=self._device)
        self._model = model
        self._model_config = model_cfg
        self._vocab = vocab
        self._loaded_checkpoint_path = checkpoint_path
        self._model_loaded = True
        logger.info(
            "Loaded ISL model (%s, vocab=%d) from %s on %s",
            model_cfg.arch,
            vocab.num_classes,
            checkpoint_path,
            self._device,
        )

    def start_session(self, session_id: str) -> None:
        self._session_buffers[session_id] = deque(maxlen=self._max_buffer_frames)

    def end_session(self, session_id: str) -> None:
        self._session_buffers.pop(session_id, None)

    def push_frame(self, session_id: str, frame: LandmarkFrame) -> int:
        if session_id not in self._session_buffers:
            self.start_session(session_id)
        buf = self._session_buffers[session_id]
        buf.append(frame)
        return len(buf)

    @torch.no_grad()
    def recognize_buffered(self, session_id: str) -> tuple[list[GlossToken], float | None]:
        """Run continuous CTC inference on buffered frames; never fabricate predictions."""
        if not self._model_loaded or self._model is None or self._vocab is None or self._model_config is None:
            return [], None

        frames = list(self._session_buffers.get(session_id, ()))
        if not frames:
            return [], 0.0

        raw = frames_to_raw_sequence(frames)
        feats, _ = build_temporal_features(raw, include_velocity=True)
        if len(feats) == 0:
            return [], 0.0

        idx = resample_sequence_indices(raw.timestamps_ms)
        ts_resampled = raw.timestamps_ms[idx]

        x = torch.from_numpy(feats).unsqueeze(0).to(self._device)  # (1, T, 654)
        lengths = torch.tensor([feats.shape[0]], dtype=torch.long, device=self._device)
        outputs = self._model(x, lengths)
        ctc_logits = outputs["ctc_logits"][0].detach().cpu().numpy()

        tokens, confidence = decode_ctc_with_timestamps(
            ctc_logits,
            ts_resampled,
            self._vocab,
            temporal_subsample=self._model_config.temporal_subsample,
        )
        return tokens, confidence

    def readiness(self) -> ComponentReadiness:
        if self._model_loaded and self._model_config is not None:
            detail = f"Continuous ISL model loaded ({self._model_config.arch} from {self._loaded_checkpoint_path})."
            phase = "Phase 4"
        elif self._openhands_pipeline is not None and getattr(self._openhands_pipeline, "is_ready", False):
            detail = "OpenHands isolated SL-GCN clinical backend active (263 INCLUDE classes, native-T preprocessing)."
            phase = "Phase 4C.3"
        else:
            detail = f"No trained ISL checkpoint loaded in {self._checkpoints_dir}; scheduled for Phase 4 training on dataset."
            phase = "Phase 4"
        return ComponentReadiness(
            name="sign_recognition",
            status=ComponentStatus.READY if self.is_model_loaded else ComponentStatus.NOT_LOADED,
            phase=phase,
            detail=detail,
        )

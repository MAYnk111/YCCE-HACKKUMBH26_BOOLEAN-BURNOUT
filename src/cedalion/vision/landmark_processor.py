"""Landmark validation, MediaPipe readiness, and normalization integration."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path

from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence


@dataclass(frozen=True)
class ProcessedLandmarkSummary:
    frame_index: int
    timestamp_ms: int
    has_left_hand: bool
    has_right_hand: bool
    has_pose: bool
    has_face: bool
    quality_ok: bool


class LandmarkProcessor:
    """Validates incoming landmark frames and builds normalized temporal feature tensors."""

    def __init__(self, model_path: Path | None = None) -> None:
        self._model_path = model_path
        self._cv2_installed = importlib.util.find_spec("cv2") is not None
        self._mp_installed = importlib.util.find_spec("mediapipe") is not None

    @property
    def is_mediapipe_ready(self) -> bool:
        return (
            self._cv2_installed
            and self._mp_installed
            and self._model_path is not None
            and self._model_path.is_file()
        )

    def validate_and_summarize(self, frame: LandmarkFrame) -> ProcessedLandmarkSummary:
        has_left = len(frame.left_hand) == 21
        has_right = len(frame.right_hand) == 21
        has_pose = len(frame.pose) > 0
        has_face = len(frame.face) > 0
        quality_ok = has_left or has_right or has_pose
        return ProcessedLandmarkSummary(
            frame_index=frame.frame_index,
            timestamp_ms=frame.timestamp_ms,
            has_left_hand=has_left,
            has_right_hand=has_right,
            has_pose=has_pose,
            has_face=has_face,
            quality_ok=quality_ok,
        )

    def frames_to_features(self, frames: list[LandmarkFrame], *, include_velocity: bool = True):
        """Convert validated LandmarkFrame sequence into unified (T, D) CTC-Transformer features."""
        raw = frames_to_raw_sequence(frames)
        return build_temporal_features(raw, include_velocity=include_velocity)

    def readiness(self) -> ComponentReadiness:
        if self.is_mediapipe_ready:
            return ComponentReadiness(
                name="landmark_processor",
                status=ComponentStatus.READY,
                phase="Phase 3",
                detail=f"OpenCV + MediaPipe HolisticLandmarker ready ({self._model_path}).",
            )
        if self._cv2_installed and self._mp_installed:
            return ComponentReadiness(
                name="landmark_processor",
                status=ComponentStatus.BASELINE_ONLY,
                phase="Phase 3",
                detail=(
                    "Normalization & OpenCV/MediaPipe packages installed; "
                    "set CEDALION_MEDIAPIPE_MODEL_PATH to holistic_landmarker.task for raw frame extraction."
                ),
            )
        return ComponentReadiness(
            name="landmark_processor",
            status=ComponentStatus.BASELINE_ONLY,
            phase="Phase 3",
            detail="Landmark schema validation and normalization active; MediaPipe runtime missing.",
        )

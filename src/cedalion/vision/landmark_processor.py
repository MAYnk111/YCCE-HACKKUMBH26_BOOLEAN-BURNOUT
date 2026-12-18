"""Landmark validation and normalization contracts (Phase 3 extends with MediaPipe CV)."""

from __future__ import annotations

from dataclasses import dataclass

from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.sign_recognition import LandmarkFrame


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
    """Processes incoming landmark frames and validates structural completeness."""

    def __init__(self) -> None:
        self._mediapipe_ready = False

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

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="landmark_processor",
            status=ComponentStatus.BASELINE_ONLY if not self._mediapipe_ready else ComponentStatus.READY,
            phase="Phase 3",
            detail=(
                "Landmark schema validation active; live OpenCV/MediaPipe extraction scheduled in Phase 3."
                if not self._mediapipe_ready
                else "MediaPipe extraction ready."
            ),
        )

"""Streaming buffer and memory-safe batch video extraction pipelines."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.constants import DEFAULT_TARGET_FPS
from cedalion.vision.extractor import MediaPipeHolisticExtractor, assess_frame_quality
from cedalion.vision.features import (
    RawLandmarkSequence,
    build_temporal_features,
    frames_to_raw_sequence,
)

logger = logging.getLogger(__name__)


class StreamingFeatureBuffer:
    """Sliding frame buffer converting live LandmarkFrames into unified (T, D) features."""

    def __init__(
        self,
        *,
        max_frames: int = 300,
        include_velocity: bool = True,
        max_gap_frames: int = 5,
        target_fps: float | None = DEFAULT_TARGET_FPS,
    ) -> None:
        self._frames: deque[LandmarkFrame] = deque(maxlen=max_frames)
        self._include_velocity = include_velocity
        self._max_gap_frames = max_gap_frames
        self._target_fps = target_fps

    def clear(self) -> None:
        self._frames.clear()

    def __len__(self) -> int:
        return len(self._frames)

    def push(self, frame: LandmarkFrame) -> int:
        self._frames.append(frame)
        return len(self._frames)

    def to_raw_sequence(self) -> RawLandmarkSequence:
        return frames_to_raw_sequence(list(self._frames))

    def build_features(self) -> tuple[np.ndarray, np.ndarray]:
        raw = self.to_raw_sequence()
        return build_temporal_features(
            raw,
            include_velocity=self._include_velocity,
            max_gap_frames=self._max_gap_frames,
            target_fps=self._target_fps,
        )


@dataclass
class VideoExtractionResult:
    video_path: Path
    output_npz: Path | None
    status: str  # "extracted" | "skipped_existing" | "corrupt_or_unreadable" | "empty_video"
    source_frames: int = 0
    sampled_frames: int = 0
    source_fps: float = 0.0
    quality_ok_ratio: float = 0.0


def extract_video_to_npz(
    video_path: Path,
    output_npz: Path,
    extractor: MediaPipeHolisticExtractor,
    *,
    target_fps: float = DEFAULT_TARGET_FPS,
    skip_existing: bool = True,
    max_frames: int = 1500,
) -> VideoExtractionResult:
    """Stream a single video clip frame-by-frame into a compressed .npz landmark file."""
    if skip_existing and output_npz.is_file():
        return VideoExtractionResult(video_path=video_path, output_npz=output_npz, status="skipped_existing")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        return VideoExtractionResult(video_path=video_path, output_npz=None, status="corrupt_or_unreadable")

    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    if src_fps <= 1.0 or src_fps > 240.0:
        src_fps = target_fps

    # Downsample step when source fps exceeds target_fps (e.g. 50fps -> 25fps)
    stride = max(1, int(round(src_fps / target_fps))) if src_fps > target_fps * 1.2 else 1

    frames: list[LandmarkFrame] = []
    quality_ok_count = 0
    frame_idx = 0

    try:
        while len(frames) < max_frames:
            ret, bgr = cap.read()
            if not ret or bgr is None:
                break
            if frame_idx % stride == 0:
                ts_ms = int(round((frame_idx / src_fps) * 1000.0))
                q = assess_frame_quality(bgr)
                if q.overall_ok:
                    quality_ok_count += 1
                lm_frame = extractor.process_bgr_frame(
                    bgr,
                    frame_index=len(frames),
                    timestamp_ms=ts_ms,
                )
                frames.append(lm_frame)
            frame_idx += 1
    finally:
        cap.release()

    if not frames:
        return VideoExtractionResult(
            video_path=video_path,
            output_npz=None,
            status="empty_video",
            source_frames=frame_idx,
            source_fps=src_fps,
        )

    raw_seq = frames_to_raw_sequence(frames)
    raw_seq.save_npz(output_npz)
    return VideoExtractionResult(
        video_path=video_path,
        output_npz=output_npz,
        status="extracted",
        source_frames=frame_idx,
        sampled_frames=len(frames),
        source_fps=round(src_fps, 2),
        quality_ok_ratio=round(quality_ok_count / len(frames), 4),
    )

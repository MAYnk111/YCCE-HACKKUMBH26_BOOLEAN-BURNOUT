"""MediaPipe HolisticLandmarker wrapper and OpenCV frame quality checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import (
    FACE_NONMANUAL_INDICES,
    HAND_LANDMARKS,
    POSE_TOTAL_LANDMARKS,
)


@dataclass(frozen=True)
class FrameQualityReport:
    """Basic photometric and resolution checks before landmark inference."""

    width: int
    height: int
    mean_brightness: float
    blur_laplacian_var: float
    brightness_ok: bool
    sharpness_ok: bool
    resolution_ok: bool
    overall_ok: bool


def assess_frame_quality(
    bgr_frame: np.ndarray,
    *,
    min_width: int = 240,
    min_height: int = 180,
    min_brightness: float = 25.0,
    max_brightness: float = 240.0,
    min_blur_var: float = 15.0,
) -> FrameQualityReport:
    """Assess webcam/video frame quality without retaining image buffers."""
    if bgr_frame.ndim < 2 or bgr_frame.size == 0:
        return FrameQualityReport(0, 0, 0.0, 0.0, False, False, False, False)

    h, w = bgr_frame.shape[:2]
    gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY) if bgr_frame.ndim == 3 else bgr_frame
    mean_b = float(gray.mean())
    blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    res_ok = w >= min_width and h >= min_height
    bright_ok = min_brightness <= mean_b <= max_brightness
    sharp_ok = blur_var >= min_blur_var
    return FrameQualityReport(
        width=w,
        height=h,
        mean_brightness=round(mean_b, 2),
        blur_laplacian_var=round(blur_var, 2),
        brightness_ok=bright_ok,
        sharpness_ok=sharp_ok,
        resolution_ok=res_ok,
        overall_ok=res_ok and bright_ok and sharp_ok,
    )


def _to_landmark_points(landmarks: list[Any], *, include_visibility: bool = False) -> list[LandmarkPoint]:
    points: list[LandmarkPoint] = []
    for lm in landmarks:
        vis = getattr(lm, "visibility", None) if include_visibility else None
        if vis is not None:
            vis = max(0.0, min(1.0, float(vis)))
        points.append(
            LandmarkPoint(
                x=float(lm.x),
                y=float(lm.y),
                z=float(lm.z),
                visibility=vis,
            )
        )
    return points


class MediaPipeHolisticExtractor:
    """Extracts pose, both hands, and 40 linguistic non-manual facial keypoints via MediaPipe Tasks."""

    def __init__(
        self,
        model_path: Path,
        *,
        video_mode: bool = False,
        min_pose_confidence: float = 0.5,
        min_hand_confidence: float = 0.5,
        min_face_confidence: float = 0.5,
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(
                f"MediaPipe Holistic model bundle not found at {model_path}. "
                "Run scripts/download_mediapipe_models.py to fetch holistic_landmarker.task."
            )
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        self._video_mode = video_mode
        mode = vision.RunningMode.VIDEO if video_mode else vision.RunningMode.IMAGE
        options = vision.HolisticLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=mode,
            min_pose_detection_confidence=min_pose_confidence,
            min_pose_presence_confidence=min_pose_confidence,
            min_hand_landmarks_confidence=min_hand_confidence,
            min_face_detection_confidence=min_face_confidence,
            min_face_presence_confidence=min_face_confidence,
        )
        self._landmarker = vision.HolisticLandmarker.create_from_options(options)
        self._last_timestamp_ms = -1

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def __enter__(self) -> "MediaPipeHolisticExtractor":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def process_bgr_frame(
        self,
        bgr_frame: np.ndarray,
        *,
        frame_index: int,
        timestamp_ms: int,
    ) -> LandmarkFrame:
        """Run MediaPipe HolisticLandmarker on one BGR frame and emit LandmarkFrame."""
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        if self._video_mode:
            ts = max(timestamp_ms, self._last_timestamp_ms + 1)
            self._last_timestamp_ms = ts
            result = self._landmarker.detect_for_video(mp_img, ts)
        else:
            result = self._landmarker.detect(mp_img)

        pose_pts = (
            _to_landmark_points(result.pose_landmarks[:POSE_TOTAL_LANDMARKS], include_visibility=True)
            if result.pose_landmarks
            else []
        )
        lh_pts = (
            _to_landmark_points(result.left_hand_landmarks[:HAND_LANDMARKS])
            if len(result.left_hand_landmarks) == HAND_LANDMARKS
            else []
        )
        rh_pts = (
            _to_landmark_points(result.right_hand_landmarks[:HAND_LANDMARKS])
            if len(result.right_hand_landmarks) == HAND_LANDMARKS
            else []
        )
        face_pts: list[LandmarkPoint] = []
        if result.face_landmarks:
            face_pts = _to_landmark_points(
                [result.face_landmarks[idx] for idx in FACE_NONMANUAL_INDICES if idx < len(result.face_landmarks)]
            )

        h, w = bgr_frame.shape[:2]
        return LandmarkFrame(
            frame_index=frame_index,
            timestamp_ms=timestamp_ms,
            left_hand=lh_pts,
            right_hand=rh_pts,
            pose=pose_pts,
            face=face_pts,
            image_width=w,
            image_height=h,
        )

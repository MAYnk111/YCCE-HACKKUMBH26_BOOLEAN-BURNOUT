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
    min_width: int = 160,
    min_height: int = 160,
    min_brightness: float = 20.0,
    max_brightness: float = 245.0,
    min_blur_var: float = 12.0,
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


def _to_landmark_points(
    landmarks: list[Any],
    *,
    include_visibility: bool = False,
    unmap_rect: tuple[int, int, int, int, int, int] | None = None,
) -> list[LandmarkPoint]:
    points: list[LandmarkPoint] = []
    if unmap_rect is not None:
        pad_l, pad_t, w1, h1, wp, hp = unmap_rect
        scale_z = float(wp) / float(max(1, w1))
    else:
        pad_l = pad_t = w1 = h1 = wp = hp = 0
        scale_z = 1.0

    for lm in landmarks:
        vis = getattr(lm, "visibility", None) if include_visibility else None
        if vis is not None:
            vis = max(0.0, min(1.0, float(vis)))
        x = float(lm.x)
        y = float(lm.y)
        z = float(lm.z)
        if unmap_rect is not None:
            x = max(0.0, min(1.0, ((x * float(wp)) - float(pad_l)) / float(max(1, w1))))
            y = max(0.0, min(1.0, ((y * float(hp)) - float(pad_t)) / float(max(1, h1))))
            z = z * scale_z
        points.append(
            LandmarkPoint(
                x=x,
                y=y,
                z=z,
                visibility=vis,
            )
        )
    return points


def _prepare_padded_rgb(bgr_frame: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int, int, int] | None]:
    """Upscale tiny frames and add symmetric border padding on tight/portrait frames for BlazePose/Palm."""
    h0, w0 = bgr_frame.shape[:2]
    if h0 <= 0 or w0 <= 0:
        return cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB), None
    short_side = min(h0, w0)
    scale = 1.0
    work = bgr_frame
    if short_side < 360:
        scale = min(2.0, 360.0 / float(short_side))
        w1 = max(1, int(round(w0 * scale)))
        h1 = max(1, int(round(h0 * scale)))
        work = cv2.resize(bgr_frame, (w1, h1), interpolation=cv2.INTER_LINEAR)
    else:
        w1, h1 = w0, h0

    # Pad to a balanced square-ish canvas when portrait/tight so wrists near borders stay inside ROIs.
    pad_base_x = max(24, int(round(w1 * 0.14)))
    pad_base_y = max(24, int(round(h1 * 0.12)))
    target_side = max(w1 + 2 * pad_base_x, h1 + 2 * pad_base_y)
    extra_x = max(0, target_side - w1)
    extra_y = max(0, target_side - h1)
    pad_l = extra_x // 2
    pad_r = extra_x - pad_l
    pad_t = extra_y // 2
    pad_b = extra_y - pad_t
    padded = cv2.copyMakeBorder(work, pad_t, pad_b, pad_l, pad_r, borderType=cv2.BORDER_CONSTANT, value=(0, 0, 0))
    hp, wp = padded.shape[:2]
    rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
    return rgb, (pad_l, pad_t, w1, h1, wp, hp)


class MediaPipeHolisticExtractor:
    """Extracts pose, both hands, and 40 linguistic non-manual facial keypoints via MediaPipe Tasks."""

    def __init__(
        self,
        model_path: Path,
        *,
        hand_model_path: Path | None = None,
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

        resolved_hand_model = hand_model_path or model_path.with_name("hand_landmarker.task")
        self._hand_landmarker = None
        if resolved_hand_model.is_file():
            hand_opts = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(resolved_hand_model)),
                running_mode=vision.RunningMode.IMAGE,
                num_hands=2,
                min_hand_detection_confidence=min(0.35, float(min_hand_confidence)),
                min_hand_presence_confidence=min(0.35, float(min_hand_confidence)),
                min_tracking_confidence=min(0.35, float(min_hand_confidence)),
            )
            self._hand_landmarker = vision.HandLandmarker.create_from_options(hand_opts)

        self._last_timestamp_ms = -1
        self.last_extraction_details: dict[str, Any] = {
            "detection_source": "none",
            "hand_fallback_used": False,
            "clahe_used": False,
            "pose_upper_body_ok": False,
        }

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None
        if self._hand_landmarker is not None:
            self._hand_landmarker.close()
            self._hand_landmarker = None

    def __enter__(self) -> "MediaPipeHolisticExtractor":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _run_hand_fallback(
        self,
        padded_bgr_rgb: np.ndarray,
        unmap_rect: tuple[int, int, int, int, int, int] | None,
        *,
        pose_pts: list[LandmarkPoint],
        existing_left: list[LandmarkPoint],
        existing_right: list[LandmarkPoint],
    ) -> tuple[list[LandmarkPoint], list[LandmarkPoint], bool]:
        """Run standalone HandLandmarker fallback when Holistic misses hands on close-up/cropped frames."""
        if self._hand_landmarker is None:
            return existing_left, existing_right, False

        def _detect(rgb_arr: np.ndarray) -> Any:
            mp_h_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb_arr)
            return self._hand_landmarker.detect(mp_h_img)

        res = _detect(padded_bgr_rgb)
        clahe_used = False
        if not res.hand_landmarks:
            mean_luma = float(np.mean(padded_bgr_rgb))
            if mean_luma < 90.0:
                ycrcb = cv2.cvtColor(padded_bgr_rgb, cv2.COLOR_RGB2YCrCb)
                clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
                ycrcb[:, :, 0] = clahe.apply(ycrcb[:, :, 0])
                enhanced_rgb = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2RGB)
                res_clahe = _detect(enhanced_rgb)
                if res_clahe.hand_landmarks:
                    res = res_clahe
                    clahe_used = True

        if not res.hand_landmarks:
            return existing_left, existing_right, clahe_used

        left_out = list(existing_left)
        right_out = list(existing_right)
        pose_lw = pose_pts[15] if len(pose_pts) > 16 and (pose_pts[15].visibility or 0.0) >= 0.25 else None
        pose_rw = pose_pts[16] if len(pose_pts) > 16 and (pose_pts[16].visibility or 0.0) >= 0.25 else None

        for idx, hand_lms in enumerate(res.hand_landmarks):
            pts = _to_landmark_points(hand_lms[:HAND_LANDMARKS], unmap_rect=unmap_rect)
            if len(pts) != HAND_LANDMARKS:
                continue
            cat = ""
            if res.handedness and idx < len(res.handedness) and res.handedness[idx]:
                cat = str(getattr(res.handedness[idx][0], "category_name", "") or "").lower()

            target_side: str | None = None
            wrist = pts[0]
            if pose_lw is not None or pose_rw is not None:
                d_l = ((wrist.x - pose_lw.x) ** 2 + (wrist.y - pose_lw.y) ** 2) ** 0.5 if pose_lw else 9.9
                d_r = ((wrist.x - pose_rw.x) ** 2 + (wrist.y - pose_rw.y) ** 2) ** 0.5 if pose_rw else 9.9
                if min(d_l, d_r) < 0.28:
                    target_side = "left" if d_l <= d_r else "right"

            if target_side is None:
                if cat == "left":
                    target_side = "left"
                elif cat == "right":
                    target_side = "right"
                elif not left_out:
                    target_side = "left"
                elif not right_out:
                    target_side = "right"

            if target_side == "left" and not left_out:
                left_out = pts
            elif target_side == "right" and not right_out:
                right_out = pts
            elif target_side == "left" and left_out and not right_out and not existing_right:
                right_out = pts
            elif target_side == "right" and right_out and not left_out and not existing_left:
                left_out = pts

        return left_out, right_out, clahe_used

    def process_bgr_frame(
        self,
        bgr_frame: np.ndarray,
        *,
        frame_index: int,
        timestamp_ms: int,
    ) -> LandmarkFrame:
        """Run MediaPipe HolisticLandmarker (plus padded/HandLandmarker fallback) on one BGR frame."""
        rgb, unmap_rect = _prepare_padded_rgb(bgr_frame)
        mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        if self._video_mode:
            ts = max(timestamp_ms, self._last_timestamp_ms + 1)
            self._last_timestamp_ms = ts
            result = self._landmarker.detect_for_video(mp_img, ts)
        else:
            result = self._landmarker.detect(mp_img)

        pose_pts = (
            _to_landmark_points(
                result.pose_landmarks[:POSE_TOTAL_LANDMARKS],
                include_visibility=True,
                unmap_rect=unmap_rect,
            )
            if result.pose_landmarks
            else []
        )
        lh_pts = (
            _to_landmark_points(result.left_hand_landmarks[:HAND_LANDMARKS], unmap_rect=unmap_rect)
            if len(result.left_hand_landmarks) == HAND_LANDMARKS
            else []
        )
        rh_pts = (
            _to_landmark_points(result.right_hand_landmarks[:HAND_LANDMARKS], unmap_rect=unmap_rect)
            if len(result.right_hand_landmarks) == HAND_LANDMARKS
            else []
        )
        face_pts: list[LandmarkPoint] = []
        if result.face_landmarks:
            face_pts = _to_landmark_points(
                [result.face_landmarks[idx] for idx in FACE_NONMANUAL_INDICES if idx < len(result.face_landmarks)],
                unmap_rect=unmap_rect,
            )

        holistic_found_hand = bool(lh_pts or rh_pts)
        fallback_used = False
        clahe_used = False
        if (not lh_pts or not rh_pts) and self._hand_landmarker is not None:
            new_lh, new_rh, clahe_used = self._run_hand_fallback(
                rgb,
                unmap_rect,
                pose_pts=pose_pts,
                existing_left=lh_pts,
                existing_right=rh_pts,
            )
            if len(new_lh) != len(lh_pts) or len(new_rh) != len(rh_pts):
                fallback_used = True
                lh_pts, rh_pts = new_lh, new_rh

        upper_visible = sum(
            1
            for idx in (11, 12, 13, 14, 15, 16)
            if idx < len(pose_pts) and (pose_pts[idx].visibility is None or pose_pts[idx].visibility >= 0.35)
        )
        pose_upper_body_ok = len(pose_pts) == POSE_TOTAL_LANDMARKS and upper_visible >= 4
        if fallback_used and holistic_found_hand:
            det_source = "hybrid"
        elif fallback_used:
            det_source = "hand_landmarker_fallback"
        elif lh_pts or rh_pts or pose_pts:
            det_source = "holistic"
        else:
            det_source = "none"

        self.last_extraction_details = {
            "detection_source": det_source,
            "hand_fallback_used": fallback_used,
            "clahe_used": clahe_used,
            "pose_upper_body_ok": pose_upper_body_ok,
        }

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

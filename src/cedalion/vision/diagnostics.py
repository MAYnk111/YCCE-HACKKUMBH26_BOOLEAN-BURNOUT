"""Read-only diagnostic inspectors for MediaPipe landmarks, temporal features, and OpenHands tensors."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from cedalion.ml.openhands_adapter import (
    OPENHANDS_MINIMAL_27_INDICES,
    OPENHANDS_SHOULDER_PAIR,
    raw_sequence_to_openhands_75,
    select_and_normalize_openhands_27,
)
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import (
    AUX_NONMANUAL_DIM,
    FACE_FEAT_DIM,
    FACE_NONMANUAL_COUNT,
    HAND_FEAT_DIM,
    HAND_LANDMARKS,
    POSE_FEAT_DIM,
    POSE_TOTAL_LANDMARKS,
    POSE_UPPER_BODY_COUNT,
    SPATIAL_FEAT_DIM,
    STATIC_FEAT_DIM,
    UNIFIED_FEAT_DIM,
)
from cedalion.vision.features import RawLandmarkSequence, build_temporal_features

# Official MediaPipe Pose (33 keypoints) skeleton bone connections
MEDIAPIPE_POSE_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 7),
    (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10),
    (11, 12),
    (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (27, 29), (27, 31), (29, 31),
    (24, 26), (26, 28), (28, 30), (28, 32), (30, 32),
)

# Official MediaPipe Hand (21 keypoints) skeleton bone connections
MEDIAPIPE_HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
)

POSE_KEYPOINT_LABELS: dict[int, str] = {
    0: "nose",
    11: "left_shoulder",
    12: "right_shoulder",
    13: "left_elbow",
    14: "right_elbow",
    15: "left_wrist",
    16: "right_wrist",
    23: "left_hip",
    24: "right_hip",
}


def get_mediapipe_landmark_schema() -> dict[str, Any]:
    """Return authoritative MediaPipe landmark topology & Cedalion/OpenHands tensor schema."""
    return {
        "pose_landmark_count": POSE_TOTAL_LANDMARKS,
        "hand_landmark_count": HAND_LANDMARKS,
        "face_nonmanual_count": FACE_NONMANUAL_COUNT,
        "pose_connections": [list(pair) for pair in MEDIAPIPE_POSE_CONNECTIONS],
        "hand_connections": [list(pair) for pair in MEDIAPIPE_HAND_CONNECTIONS],
        "pose_keypoint_labels": {str(k): v for k, v in POSE_KEYPOINT_LABELS.items()},
        "cedalion_ctc_feature_dim": UNIFIED_FEAT_DIM,
        "openhands_raw_pose_shape": [2, "T", 75],
        "openhands_model_input_shape": [2, "T", 27],
        "openhands_minimal_27_indices": list(OPENHANDS_MINIMAL_27_INDICES),
        "visibility_supported": {
            "pose": True,
            "left_hand": False,
            "right_hand": False,
            "face": False,
        },
        "presence_score_supported": False,
    }


def _safe_float(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _serialize_points(points: list[LandmarkPoint], *, expected: int) -> tuple[list[dict[str, float | int | None]], int, int]:
    """Serialize landmark points JSON-safely while counting non-finite and out-of-frame values."""
    serialized: list[dict[str, float | int | None]] = []
    non_finite_coords = 0
    out_of_bounds_points = 0
    for idx, pt in enumerate(points[:expected]):
        fx = _safe_float(pt.x)
        fy = _safe_float(pt.y)
        fz = _safe_float(pt.z)
        fv = _safe_float(pt.visibility)
        if fx is None or fy is None or fz is None or (pt.visibility is not None and fv is None):
            non_finite_coords += sum(
                1 for raw in (pt.x, pt.y, pt.z) if not math.isfinite(float(raw))
            ) + (1 if pt.visibility is not None and not math.isfinite(float(pt.visibility)) else 0)
        else:
            if fx < 0.0 or fx > 1.0 or fy < 0.0 or fy > 1.0:
                out_of_bounds_points += 1
        serialized.append(
            {
                "index": idx,
                "x": round(fx, 5) if fx is not None else None,
                "y": round(fy, 5) if fy is not None else None,
                "z": round(fz, 5) if fz is not None else None,
                "visibility": round(fv, 4) if fv is not None else None,
            }
        )
    return serialized, non_finite_coords, out_of_bounds_points


def _tracking_status(count: int, expected: int) -> str:
    if count <= 0:
        return "missing"
    if count >= expected:
        return "tracked"
    return "partial"


def inspect_landmark_frame(
    frame: LandmarkFrame,
    *,
    extraction_ms: float | None = None,
    captured_frame_index: int | None = None,
    processed_frame_index: int | None = None,
    capture_fps: float | None = None,
    processing_fps: float | None = None,
) -> dict[str, Any]:
    """Build exact per-frame landmark diagnostics + overlay coordinates without mutating input."""
    pose_pts, pose_nf, pose_oob = _serialize_points(frame.pose, expected=POSE_TOTAL_LANDMARKS)
    lh_pts, lh_nf, lh_oob = _serialize_points(frame.left_hand, expected=HAND_LANDMARKS)
    rh_pts, rh_nf, rh_oob = _serialize_points(frame.right_hand, expected=HAND_LANDMARKS)
    _, face_nf, face_oob = _serialize_points(frame.face, expected=FACE_NONMANUAL_COUNT)

    pose_detected = len(pose_pts)
    lh_detected = len(lh_pts)
    rh_detected = len(rh_pts)
    face_detected = min(len(frame.face), FACE_NONMANUAL_COUNT)

    expected_body_hand = POSE_TOTAL_LANDMARKS + HAND_LANDMARKS + HAND_LANDMARKS  # 75
    detected_body_hand = pose_detected + lh_detected + rh_detected
    missing_pose = max(0, POSE_TOTAL_LANDMARKS - pose_detected)
    missing_lh = max(0, HAND_LANDMARKS - lh_detected)
    missing_rh = max(0, HAND_LANDMARKS - rh_detected)
    missing_total = missing_pose + missing_lh + missing_rh
    completeness_pct = round((detected_body_hand / expected_body_hand) * 100.0, 2)

    pose_vis = [p["visibility"] for p in pose_pts if p["visibility"] is not None]
    low_vis_indices = [
        int(p["index"])
        for p in pose_pts
        if p["visibility"] is not None and float(p["visibility"]) < 0.5
    ]

    non_finite_total = pose_nf + lh_nf + rh_nf + face_nf
    out_of_bounds_total = pose_oob + lh_oob + rh_oob + face_oob

    return {
        "frame_index": int(frame.frame_index),
        "timestamp_ms": int(frame.timestamp_ms),
        "captured_frame_number": captured_frame_index if captured_frame_index is not None else int(frame.frame_index),
        "processed_frame_number": processed_frame_index,
        "capture_fps": round(float(capture_fps), 2) if capture_fps is not None else None,
        "processing_fps": round(float(processing_fps), 2) if processing_fps is not None else None,
        "frame_width": frame.image_width,
        "frame_height": frame.image_height,
        "extraction_ms": round(float(extraction_ms), 2) if extraction_ms is not None else None,
        "counts": {
            "pose_detected": pose_detected,
            "pose_expected": POSE_TOTAL_LANDMARKS,
            "left_hand_detected": lh_detected,
            "right_hand_detected": rh_detected,
            "hand_expected_each": HAND_LANDMARKS,
            "face_nonmanual_detected": face_detected,
            "face_nonmanual_expected": FACE_NONMANUAL_COUNT,
            "missing_pose": missing_pose,
            "missing_left_hand": missing_lh,
            "missing_right_hand": missing_rh,
            "missing_total_body_hands": missing_total,
            "completeness_pct": completeness_pct,
        },
        "tracking_status": {
            "pose": _tracking_status(pose_detected, POSE_TOTAL_LANDMARKS),
            "left_hand": _tracking_status(lh_detected, HAND_LANDMARKS),
            "right_hand": _tracking_status(rh_detected, HAND_LANDMARKS),
        },
        "validity": {
            "non_finite_coordinate_count": non_finite_total,
            "out_of_frame_point_count": out_of_bounds_total,
            "pose_visibility_available": bool(pose_vis),
            "mean_pose_visibility": round(float(sum(pose_vis) / len(pose_vis)), 4) if pose_vis else None,
            "min_pose_visibility": round(float(min(pose_vis)), 4) if pose_vis else None,
            "low_visibility_pose_indices": low_vis_indices,
            "hand_visibility_supported": False,
            "presence_score_supported": False,
        },
        "overlay": {
            "pose": pose_pts,
            "left_hand": lh_pts,
            "right_hand": rh_pts,
        },
    }


def inspect_feature_pipeline(
    raw_seq: RawLandmarkSequence,
    *,
    target_fps: float | None = None,
    buffer_depth: int | None = None,
    window_size: int = 16,
    max_buffer_frames: int = 60,
    frame_sample_index: int = -1,
) -> dict[str, Any]:
    """Inspect real Cedalion (T,654) and OpenHands (2,T,27) preprocessing tensors cleanly."""
    n_frames = int(len(raw_seq.timestamps_ms))
    if n_frames == 0:
        return {
            "sequence_length": 0,
            "temporal_window": {
                "buffer_depth": int(buffer_depth or 0),
                "window_size": int(window_size),
                "max_buffer_frames": int(max_buffer_frames),
                "window_fill_pct": 0.0,
            },
            "error": "Empty landmark sequence (0 frames).",
        }

    # Evaluate exact pipeline functions read-only
    ctc_feats, ctc_valid = build_temporal_features(raw_seq, include_velocity=True, target_fps=target_fps)
    oh_75 = raw_sequence_to_openhands_75(raw_seq)
    oh_27 = select_and_normalize_openhands_27(oh_75, num_frames=None)

    ctc_finite = np.isfinite(ctc_feats)
    ctc_nan = int(np.isnan(ctc_feats).sum())
    ctc_inf = int(np.isinf(ctc_feats).sum())
    ctc_nonzero = int(np.count_nonzero(ctc_feats))
    ctc_total = max(1, int(ctc_feats.size))

    oh_finite = np.isfinite(oh_27)
    oh_nan = int(np.isnan(oh_27).sum())
    oh_inf = int(np.isinf(oh_27).sum())
    oh_nonzero = int(np.count_nonzero(oh_27))
    oh_total = max(1, int(oh_27.size))

    t_ctc = int(ctc_feats.shape[0])
    t_oh = int(oh_27.shape[1])
    s_idx_ctc = (t_ctc - 1) if frame_sample_index < 0 else max(0, min(frame_sample_index, max(0, t_ctc - 1)))
    s_idx_oh = (t_oh - 1) if frame_sample_index < 0 else max(0, min(frame_sample_index, max(0, t_oh - 1)))

    lh_valid_frames = int(raw_seq.valid_mask[:, 1].sum())
    rh_valid_frames = int(raw_seq.valid_mask[:, 2].sum())
    both_missing_frames = int(np.logical_and(~raw_seq.valid_mask[:, 1], ~raw_seq.valid_mask[:, 2]).sum())
    pose_valid_frames = int(raw_seq.valid_mask[:, 0].sum())

    depth = int(buffer_depth if buffer_depth is not None else n_frames)
    fill_pct = round(min(100.0, (depth / max(1, window_size)) * 100.0), 2)

    ctc_sample_row = ctc_feats[s_idx_ctc] if t_ctc > 0 else np.zeros((UNIFIED_FEAT_DIM,), dtype=np.float32)
    oh_sample_slice = oh_27[:, s_idx_oh, :] if t_oh > 0 else np.zeros((2, 27), dtype=np.float32)

    def _safe_slice(arr: np.ndarray) -> list[float | None]:
        return [round(float(v), 4) if math.isfinite(float(v)) else None for v in arr]

    return {
        "sequence_length": n_frames,
        "duration_ms": int(raw_seq.timestamps_ms[-1] - raw_seq.timestamps_ms[0]) if n_frames > 1 else 0,
        "temporal_window": {
            "buffer_depth": depth,
            "window_size": int(window_size),
            "max_buffer_frames": int(max_buffer_frames),
            "window_fill_pct": fill_pct,
        },
        "missing_modality_frames": {
            "pose_valid_frames": pose_valid_frames,
            "left_hand_valid_frames": lh_valid_frames,
            "right_hand_valid_frames": rh_valid_frames,
            "missing_left_hand_frames": n_frames - lh_valid_frames,
            "missing_right_hand_frames": n_frames - rh_valid_frames,
            "both_hands_missing_frames": both_missing_frames,
        },
        "openhands_slgcn": {
            "active_in_live_demo": True,
            "raw_shape": list(oh_75.shape),
            "model_input_shape": list(oh_27.shape),
            "temporal_policy": "native_variable_T (num_frames=None, no 120-frame forced resampling)",
            "coordinate_dims": "x, y normalized image coordinates only (z and face excluded)",
            "normalization_method": (
                "PoseSelect(minimal_27: 7 pose + 10 left hand + 10 right hand) -> clip-level "
                "CenterAndScaleNormalize using Pose shoulders (idx 11, 12) midpoint and mean Euclidean shoulder width"
            ),
            "note_on_missing_hands": (
                "Missing hands start zero-filled (0,0) in raw_sequence_to_openhands_75, then CenterAndScaleNormalize "
                "translates them to (-center/shoulder_dist) rather than zero."
            ),
            "selected_indices_75": list(OPENHANDS_MINIMAL_27_INDICES),
            "shoulder_pair_in_27": list(OPENHANDS_SHOULDER_PAIR),
            "has_valid_nonzero_input": bool(oh_nonzero > 0 and oh_nan == 0 and oh_inf == 0),
            "nonzero_fraction": round(oh_nonzero / oh_total, 4),
            "nan_count": oh_nan,
            "inf_count": oh_inf,
            "min_value": round(float(oh_27[oh_finite].min()), 4) if oh_finite.any() else None,
            "max_value": round(float(oh_27[oh_finite].max()), 4) if oh_finite.any() else None,
            "sampled_frame_index": s_idx_oh,
            "sampled_frame_keypoint_preview": {
                "nose_0": _safe_slice(oh_sample_slice[:, 0]),
                "left_shoulder_3": _safe_slice(oh_sample_slice[:, 3]),
                "right_shoulder_4": _safe_slice(oh_sample_slice[:, 4]),
                "left_wrist_7": _safe_slice(oh_sample_slice[:, 7]),
                "right_wrist_17": _safe_slice(oh_sample_slice[:, 17]),
            },
        },
        "cedalion_ctc": {
            "active_in_live_demo": False,
            "tensor_shape": list(ctc_feats.shape),
            "expected_feature_dim": UNIFIED_FEAT_DIM,
            "feature_ordering": [
                {"name": "pose_upper_25", "slice": f"0:{POSE_FEAT_DIM}", "dim": POSE_FEAT_DIM, "count": POSE_UPPER_BODY_COUNT},
                {"name": "left_hand_21", "slice": f"{POSE_FEAT_DIM}:{POSE_FEAT_DIM + HAND_FEAT_DIM}", "dim": HAND_FEAT_DIM},
                {"name": "right_hand_21", "slice": f"{POSE_FEAT_DIM + HAND_FEAT_DIM}:{POSE_FEAT_DIM + 2 * HAND_FEAT_DIM}", "dim": HAND_FEAT_DIM},
                {"name": "face_nonmanual_40", "slice": f"{POSE_FEAT_DIM + 2 * HAND_FEAT_DIM}:{SPATIAL_FEAT_DIM}", "dim": FACE_FEAT_DIM},
                {"name": "validity_flags_4", "slice": f"{SPATIAL_FEAT_DIM}:{SPATIAL_FEAT_DIM + 4}", "dim": 4},
                {"name": "aux_nonmanual_8", "slice": f"{SPATIAL_FEAT_DIM + 4}:{STATIC_FEAT_DIM}", "dim": AUX_NONMANUAL_DIM - 4},
                {"name": "temporal_velocity", "slice": f"{STATIC_FEAT_DIM}:{UNIFIED_FEAT_DIM}", "dim": SPATIAL_FEAT_DIM},
            ],
            "normalization_method": (
                "Per-frame canonical part normalization: Pose centered on shoulder/hip midpoint & shoulder width "
                "(z scaled similarly); Hands centered on wrist (0) & scaled by MCP-9 distance; "
                "Face centered on nose tip & scaled by eye/temple span; short-gap interpolation <= 5 frames; "
                "first-order temporal diff velocity masked on invalid transitions."
            ),
            "clipping_applied": False,
            "outliers_abs_gt_10_count": int(np.sum(np.abs(ctc_feats[ctc_finite]) > 10.0)) if ctc_finite.any() else 0,
            "zero_padded_modality_frames": {
                "pose": int((~ctc_valid[:, 0]).sum()) if t_ctc else 0,
                "left_hand": int((~ctc_valid[:, 1]).sum()) if t_ctc else 0,
                "right_hand": int((~ctc_valid[:, 2]).sum()) if t_ctc else 0,
                "face": int((~ctc_valid[:, 3]).sum()) if t_ctc else 0,
            },
            "has_valid_nonzero_input": bool(ctc_nonzero > 0 and ctc_nan == 0 and ctc_inf == 0),
            "nonzero_fraction": round(ctc_nonzero / ctc_total, 4),
            "nan_count": ctc_nan,
            "inf_count": ctc_inf,
            "min_value": round(float(ctc_feats[ctc_finite].min()), 4) if ctc_finite.any() else None,
            "max_value": round(float(ctc_feats[ctc_finite].max()), 4) if ctc_finite.any() else None,
            "sampled_frame_index": s_idx_ctc,
            "sampled_frame_slices": {
                "pose_head_6": _safe_slice(ctc_sample_row[:6]),
                "left_hand_head_6": _safe_slice(ctc_sample_row[POSE_FEAT_DIM : POSE_FEAT_DIM + 6]),
                "right_hand_head_6": _safe_slice(ctc_sample_row[POSE_FEAT_DIM + HAND_FEAT_DIM : POSE_FEAT_DIM + HAND_FEAT_DIM + 6]),
                "validity_flags_4": _safe_slice(ctc_sample_row[SPATIAL_FEAT_DIM : SPATIAL_FEAT_DIM + 4]),
                "aux_nonmanual_8": _safe_slice(ctc_sample_row[SPATIAL_FEAT_DIM + 4 : STATIC_FEAT_DIM]),
                "velocity_pose_head_6": _safe_slice(ctc_sample_row[STATIC_FEAT_DIM : STATIC_FEAT_DIM + 6]),
            },
        },
    }

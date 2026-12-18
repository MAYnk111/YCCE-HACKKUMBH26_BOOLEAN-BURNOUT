"""Coordinate normalization and linguistic non-manual feature computation."""

from __future__ import annotations

import numpy as np

from cedalion.vision.constants import (
    EPS_SCALE,
    FACE_INDEX_TO_LOCAL,
    FACE_NONMANUAL_COUNT,
    HAND_LANDMARKS,
    HAND_MIDDLE_MCP_IDX,
    HAND_WRIST_IDX,
    POSE_LEFT_HIP_IDX,
    POSE_LEFT_SHOULDER_IDX,
    POSE_RIGHT_HIP_IDX,
    POSE_RIGHT_SHOULDER_IDX,
    POSE_UPPER_BODY_COUNT,
)


def _safe_norm(vec: np.ndarray, fallback: float) -> float:
    val = float(np.linalg.norm(vec))
    return val if val >= EPS_SCALE else fallback


def normalize_pose_frame(pose_xyzv: np.ndarray) -> np.ndarray:
    """Normalize upper-body pose landmarks relative to shoulder midpoint & shoulder width.

    Args:
        pose_xyzv: Array of shape (33, 4) or (33, 3) with normalized image coords.
    Returns:
        Normalized upper-body coordinates of shape (25, 3) float32.
    """
    if pose_xyzv.size == 0:
        return np.zeros((POSE_UPPER_BODY_COUNT, 3), dtype=np.float32)

    pts = np.asarray(pose_xyzv[:POSE_UPPER_BODY_COUNT, :3], dtype=np.float32)
    l_sh = pts[POSE_LEFT_SHOULDER_IDX]
    r_sh = pts[POSE_RIGHT_SHOULDER_IDX]

    if np.any(l_sh[:2] != 0) and np.any(r_sh[:2] != 0):
        origin = 0.5 * (l_sh + r_sh)
        scale = _safe_norm(l_sh[:2] - r_sh[:2], fallback=0.2)
    else:
        l_hip = pts[POSE_LEFT_HIP_IDX]
        r_hip = pts[POSE_RIGHT_HIP_IDX]
        if np.any(l_hip[:2] != 0) and np.any(r_hip[:2] != 0):
            origin = 0.5 * (l_hip + r_hip)
            scale = _safe_norm(l_hip[:2] - r_hip[:2], fallback=0.2)
        else:
            origin = np.array([0.5, 0.5, 0.0], dtype=np.float32)
            scale = 0.25

    normed = (pts - origin) / scale
    return normed.astype(np.float32)


def normalize_hand_frame(hand_xyz: np.ndarray) -> np.ndarray:
    """Normalize 21 hand landmarks relative to wrist (idx 0) and palm scale (0->9).

    Args:
        hand_xyz: Array of shape (21, 3) or empty.
    Returns:
        Normalized hand coordinates of shape (21, 3) float32.
    """
    if hand_xyz.size == 0:
        return np.zeros((HAND_LANDMARKS, 3), dtype=np.float32)

    pts = np.asarray(hand_xyz[:HAND_LANDMARKS, :3], dtype=np.float32)
    wrist = pts[HAND_WRIST_IDX]
    mid_mcp = pts[HAND_MIDDLE_MCP_IDX]
    scale = _safe_norm(mid_mcp - wrist, fallback=0.08)
    return ((pts - wrist) / scale).astype(np.float32)


def normalize_face_nonmanual(face_xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Normalize the 40 linguistic non-manual facial keypoints and extract 8 geometric scalars.

    Returns:
        (normalized_face (40, 3) float32, aux_scalars (8,) float32)
        aux_scalars = [l_brow_h, r_brow_h, l_eye_open, r_eye_open, mouth_open, yaw, pitch, roll]
    """
    if face_xyz.size == 0:
        return (
            np.zeros((FACE_NONMANUAL_COUNT, 3), dtype=np.float32),
            np.zeros(8, dtype=np.float32),
        )

    pts = np.asarray(face_xyz[:FACE_NONMANUAL_COUNT, :3], dtype=np.float32)
    nose_idx = FACE_INDEX_TO_LOCAL[1]
    l_temple_idx = FACE_INDEX_TO_LOCAL[234]
    r_temple_idx = FACE_INDEX_TO_LOCAL[454]

    origin = pts[nose_idx]
    face_scale = _safe_norm(pts[r_temple_idx, :2] - pts[l_temple_idx, :2], fallback=0.12)
    normed = ((pts - origin) / face_scale).astype(np.float32)

    # Geometric linguistic non-manual cues (in normalized face units)
    l_eye_top = normed[FACE_INDEX_TO_LOCAL[159]] if 159 in FACE_INDEX_TO_LOCAL else normed[FACE_INDEX_TO_LOCAL[160]]
    l_eye_bot = normed[FACE_INDEX_TO_LOCAL[144]]
    l_eye_in = normed[FACE_INDEX_TO_LOCAL[133]]
    l_eye_out = normed[FACE_INDEX_TO_LOCAL[33]]

    r_eye_top = normed[FACE_INDEX_TO_LOCAL[385]]
    r_eye_bot = normed[FACE_INDEX_TO_LOCAL[380]]
    r_eye_in = normed[FACE_INDEX_TO_LOCAL[362]]
    r_eye_out = normed[FACE_INDEX_TO_LOCAL[263]]

    l_brow_mid = normed[FACE_INDEX_TO_LOCAL[105]]
    r_brow_mid = normed[FACE_INDEX_TO_LOCAL[334]]

    mouth_top = normed[FACE_INDEX_TO_LOCAL[13]]
    mouth_bot = normed[FACE_INDEX_TO_LOCAL[14]]
    mouth_l = normed[FACE_INDEX_TO_LOCAL[61]]
    mouth_r = normed[FACE_INDEX_TO_LOCAL[291]]

    l_eye_center_y = 0.5 * (l_eye_top[1] + l_eye_bot[1])
    r_eye_center_y = 0.5 * (r_eye_top[1] + r_eye_bot[1])

    l_brow_h = float(l_eye_center_y - l_brow_mid[1])
    r_brow_h = float(r_eye_center_y - r_brow_mid[1])
    l_eye_open = float(abs(l_eye_top[1] - l_eye_bot[1]) / _safe_norm(l_eye_in[:2] - l_eye_out[:2], 0.2))
    r_eye_open = float(abs(r_eye_top[1] - r_eye_bot[1]) / _safe_norm(r_eye_in[:2] - r_eye_out[:2], 0.2))
    mouth_open = float(abs(mouth_bot[1] - mouth_top[1]) / _safe_norm(mouth_r[:2] - mouth_l[:2], 0.3))

    # Head orientation proxies (yaw from temple depth/x asymmetry, pitch from brow-chin, roll from eye line)
    l_temple = normed[l_temple_idx]
    r_temple = normed[r_temple_idx]
    glabella = normed[FACE_INDEX_TO_LOCAL[168]]
    chin = normed[FACE_INDEX_TO_LOCAL[152]]

    yaw_proxy = float((abs(r_temple[0]) - abs(l_temple[0])) + (r_temple[2] - l_temple[2]))
    pitch_proxy = float(glabella[2] - chin[2])
    roll_proxy = float(r_eye_out[1] - l_eye_out[1])

    aux = np.array(
        [l_brow_h, r_brow_h, l_eye_open, r_eye_open, mouth_open, yaw_proxy, pitch_proxy, roll_proxy],
        dtype=np.float32,
    )
    return normed, aux

"""Unified temporal feature builder, missing-landmark handler, padding, and .npz serialization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.constants import (
    DEFAULT_TARGET_FPS,
    FACE_NONMANUAL_COUNT,
    FACE_NONMANUAL_INDICES,
    HAND_LANDMARKS,
    POSE_TOTAL_LANDMARKS,
    SPATIAL_FEAT_DIM,
    STATIC_FEAT_DIM,
    UNIFIED_FEAT_DIM,
)
from cedalion.vision.normalization import (
    normalize_face_nonmanual,
    normalize_hand_frame,
    normalize_pose_frame,
)


@dataclass
class RawLandmarkSequence:
    """Compact raw landmark sequence matching DATA_PREPROCESSING_SPEC.md (.npz schema)."""

    pose: np.ndarray  # (T, 33, 4) float16/float32
    left_hand: np.ndarray  # (T, 21, 3)
    right_hand: np.ndarray  # (T, 21, 3)
    face_nonmanual: np.ndarray  # (T, 40, 3)
    valid_mask: np.ndarray  # (T, 4) bool [pose, left_hand, right_hand, face]
    timestamps_ms: np.ndarray  # (T,) int32

    def save_npz(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            pose=self.pose.astype(np.float16),
            left_hand=self.left_hand.astype(np.float16),
            right_hand=self.right_hand.astype(np.float16),
            face_nonmanual=self.face_nonmanual.astype(np.float16),
            valid_mask=self.valid_mask.astype(bool),
            timestamps_ms=self.timestamps_ms.astype(np.int32),
        )

    @classmethod
    def load_npz(cls, path: Path) -> "RawLandmarkSequence":
        with np.load(path, allow_pickle=False) as data:
            return cls(
                pose=data["pose"].astype(np.float32),
                left_hand=data["left_hand"].astype(np.float32),
                right_hand=data["right_hand"].astype(np.float32),
                face_nonmanual=data["face_nonmanual"].astype(np.float32),
                valid_mask=data["valid_mask"].astype(bool),
                timestamps_ms=data["timestamps_ms"].astype(np.int32),
            )


def frames_to_raw_sequence(frames: list[LandmarkFrame]) -> RawLandmarkSequence:
    """Convert a list of LandmarkFrame schemas into a RawLandmarkSequence."""
    t_len = len(frames)
    pose = np.zeros((t_len, POSE_TOTAL_LANDMARKS, 4), dtype=np.float32)
    lh = np.zeros((t_len, HAND_LANDMARKS, 3), dtype=np.float32)
    rh = np.zeros((t_len, HAND_LANDMARKS, 3), dtype=np.float32)
    face = np.zeros((t_len, FACE_NONMANUAL_COUNT, 3), dtype=np.float32)
    valid = np.zeros((t_len, 4), dtype=bool)
    ts = np.zeros((t_len,), dtype=np.int32)

    for i, frame in enumerate(frames):
        ts[i] = frame.timestamp_ms
        if len(frame.pose) > 0:
            valid[i, 0] = True
            for j, pt in enumerate(frame.pose[:POSE_TOTAL_LANDMARKS]):
                pose[i, j] = [pt.x, pt.y, pt.z, pt.visibility if pt.visibility is not None else 1.0]
        if len(frame.left_hand) == HAND_LANDMARKS:
            valid[i, 1] = True
            for j, pt in enumerate(frame.left_hand):
                lh[i, j] = [pt.x, pt.y, pt.z]
        if len(frame.right_hand) == HAND_LANDMARKS:
            valid[i, 2] = True
            for j, pt in enumerate(frame.right_hand):
                rh[i, j] = [pt.x, pt.y, pt.z]
        if len(frame.face) > 0:
            valid[i, 3] = True
            if len(frame.face) == FACE_NONMANUAL_COUNT:
                for j, pt in enumerate(frame.face):
                    face[i, j] = [pt.x, pt.y, pt.z]
            else:
                for j, orig_idx in enumerate(FACE_NONMANUAL_INDICES):
                    if orig_idx < len(frame.face):
                        pt = frame.face[orig_idx]
                        face[i, j] = [pt.x, pt.y, pt.z]

    return RawLandmarkSequence(
        pose=pose,
        left_hand=lh,
        right_hand=rh,
        face_nonmanual=face,
        valid_mask=valid,
        timestamps_ms=ts,
    )


def interpolate_short_gaps(
    arr: np.ndarray,
    valid_col: np.ndarray,
    *,
    max_gap_frames: int = 5,
) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate missing landmark frames only across short gaps (<= max_gap_frames).

    Long absences stay zeroed and marked invalid so occluded hands are never hallucinated.
    """
    out = arr.copy()
    mask = valid_col.copy()
    n = len(mask)
    if n == 0 or not np.any(mask):
        return out, mask

    valid_idx = np.flatnonzero(mask)
    for k in range(len(valid_idx) - 1):
        start, end = int(valid_idx[k]), int(valid_idx[k + 1])
        gap = end - start - 1
        if 1 <= gap <= max_gap_frames:
            for step in range(1, gap + 1):
                alpha = step / (gap + 1)
                out[start + step] = (1.0 - alpha) * out[start] + alpha * out[end]
                mask[start + step] = True
    return out, mask


def resample_sequence_indices(timestamps_ms: np.ndarray, target_fps: float = DEFAULT_TARGET_FPS) -> np.ndarray:
    """Compute uniform temporal sampling indices at target_fps without duplicating short clips unnecessarily."""
    n = len(timestamps_ms)
    if n <= 1:
        return np.arange(n, dtype=np.int64)
    duration_ms = int(timestamps_ms[-1] - timestamps_ms[0])
    if duration_ms <= 0:
        return np.arange(n, dtype=np.int64)

    expected_frames = max(1, int(round((duration_ms / 1000.0) * target_fps)) + 1)
    if expected_frames >= n:
        return np.arange(n, dtype=np.int64)
    return np.unique(np.linspace(0, n - 1, num=expected_frames).round().astype(np.int64))


def build_temporal_features(
    seq: RawLandmarkSequence,
    *,
    include_velocity: bool = True,
    max_gap_frames: int = 5,
    target_fps: float | None = DEFAULT_TARGET_FPS,
) -> tuple[np.ndarray, np.ndarray]:
    """Convert RawLandmarkSequence into normalized (T, D) features for the CTC-Transformer.

    Returns:
        features: (T', D) float32 where D=654 (if include_velocity) else 333.
        valid_mask: (T', 4) bool after resampling and short-gap interpolation.
    """
    t_orig = len(seq.timestamps_ms)
    out_dim = UNIFIED_FEAT_DIM if include_velocity else STATIC_FEAT_DIM
    if t_orig == 0:
        return np.zeros((0, out_dim), dtype=np.float32), np.zeros((0, 4), dtype=bool)

    idx = (
        resample_sequence_indices(seq.timestamps_ms, target_fps=target_fps)
        if target_fps is not None
        else np.arange(t_orig, dtype=np.int64)
    )

    pose = seq.pose[idx].astype(np.float32)
    lh = seq.left_hand[idx].astype(np.float32)
    rh = seq.right_hand[idx].astype(np.float32)
    face = seq.face_nonmanual[idx].astype(np.float32)
    valid = seq.valid_mask[idx].copy()

    pose, valid[:, 0] = interpolate_short_gaps(pose, valid[:, 0], max_gap_frames=max_gap_frames)
    lh, valid[:, 1] = interpolate_short_gaps(lh, valid[:, 1], max_gap_frames=max_gap_frames)
    rh, valid[:, 2] = interpolate_short_gaps(rh, valid[:, 2], max_gap_frames=max_gap_frames)
    face, valid[:, 3] = interpolate_short_gaps(face, valid[:, 3], max_gap_frames=max_gap_frames)

    t_len = len(idx)
    static_feats = np.zeros((t_len, STATIC_FEAT_DIM), dtype=np.float32)

    for t in range(t_len):
        p_norm = normalize_pose_frame(pose[t]) if valid[t, 0] else np.zeros((25, 3), dtype=np.float32)
        lh_norm = normalize_hand_frame(lh[t]) if valid[t, 1] else np.zeros((21, 3), dtype=np.float32)
        rh_norm = normalize_hand_frame(rh[t]) if valid[t, 2] else np.zeros((21, 3), dtype=np.float32)
        if valid[t, 3]:
            f_norm, f_aux = normalize_face_nonmanual(face[t])
        else:
            f_norm = np.zeros((FACE_NONMANUAL_COUNT, 3), dtype=np.float32)
            f_aux = np.zeros(8, dtype=np.float32)

        spatial_vec = np.concatenate(
            [p_norm.reshape(-1), lh_norm.reshape(-1), rh_norm.reshape(-1), f_norm.reshape(-1)]
        )
        flags_vec = valid[t].astype(np.float32)
        static_feats[t, :SPATIAL_FEAT_DIM] = spatial_vec
        static_feats[t, SPATIAL_FEAT_DIM : SPATIAL_FEAT_DIM + 4] = flags_vec
        static_feats[t, SPATIAL_FEAT_DIM + 4 :] = f_aux

    if not include_velocity:
        return static_feats, valid

    vel = compute_spatial_velocity(static_feats[:, :SPATIAL_FEAT_DIM], valid)
    return np.concatenate([static_feats, vel], axis=-1), valid


def compute_spatial_velocity(spatial_feats: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Compute first-order temporal differences while zeroing invalid stream transitions."""
    t_len = len(spatial_feats)
    vel = np.zeros((t_len, SPATIAL_FEAT_DIM), dtype=np.float32)
    if t_len > 1:
        vel[1:] = spatial_feats[1:, :SPATIAL_FEAT_DIM] - spatial_feats[:-1, :SPATIAL_FEAT_DIM]
        both_pose = valid[1:, 0] & valid[:-1, 0]
        both_lh = valid[1:, 1] & valid[:-1, 1]
        both_rh = valid[1:, 2] & valid[:-1, 2]
        both_face = valid[1:, 3] & valid[:-1, 3]
        vel[1:, :75] *= both_pose[:, None]
        vel[1:, 75:138] *= both_lh[:, None]
        vel[1:, 138:201] *= both_rh[:, None]
        vel[1:, 201:321] *= both_face[:, None]
    return vel


def pad_and_mask_batch(
    sequences: list[np.ndarray],
    *,
    max_len: int | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pad variable-length (T_i, D) sequences for CTC-Transformer batching.

    Returns:
        padded: (B, T_max, D) float32
        attention_mask: (B, T_max) bool (True = valid frame, False = padded)
        lengths: (B,) int64
    """
    if not sequences:
        raise ValueError("sequences must be non-empty.")
    feat_dim = sequences[0].shape[1]
    lengths_list = [min(len(s), max_len) if max_len else len(s) for s in sequences]
    t_max = max_len if max_len is not None else max(lengths_list)
    batch_size = len(sequences)

    padded = np.zeros((batch_size, t_max, feat_dim), dtype=np.float32)
    mask = np.zeros((batch_size, t_max), dtype=bool)
    for i, seq in enumerate(sequences):
        cur_len = lengths_list[i]
        if cur_len > 0:
            padded[i, :cur_len] = seq[:cur_len]
            mask[i, :cur_len] = True

    return padded, mask, np.array(lengths_list, dtype=np.int64)

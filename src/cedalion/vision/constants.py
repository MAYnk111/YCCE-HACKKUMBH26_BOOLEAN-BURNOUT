"""Constants and landmark index mappings for Cedalion Phase 3 CV & CTC-Transformer."""

from __future__ import annotations

# Pose: MediaPipe Pose has 33 landmarks; upper-body 0..24 covers face anchors,
# shoulders (11, 12), elbows (13, 14), wrists (15, 16), hands, and hips (23, 24).
POSE_TOTAL_LANDMARKS = 33
POSE_UPPER_BODY_COUNT = 25  # indices 0..24
POSE_LEFT_SHOULDER_IDX = 11
POSE_RIGHT_SHOULDER_IDX = 12
POSE_LEFT_WRIST_IDX = 15
POSE_RIGHT_WRIST_IDX = 16
POSE_LEFT_HIP_IDX = 23
POSE_RIGHT_HIP_IDX = 24

# Hands: 21 landmarks per hand; wrist=0, middle_finger_mcp=9
HAND_LANDMARKS = 21
HAND_WRIST_IDX = 0
HAND_MIDDLE_MCP_IDX = 9

# Linguistic non-manual facial keypoints (40 indices from MediaPipe 468/478 FaceMesh).
# Strictly for ISL non-manual cues (brow raise/furrow, eye aperture, mouthing, head pose).
# Never used for emotion inference or clinical diagnosis.
FACE_LEFT_EYEBROW = (70, 63, 105, 66, 107)
FACE_RIGHT_EYEBROW = (336, 296, 334, 293, 300)
FACE_LEFT_EYE = (33, 160, 158, 133, 153, 144)
FACE_RIGHT_EYE = (362, 385, 387, 263, 373, 380)
FACE_MOUTH_CONTOUR = (61, 291, 0, 17, 13, 14, 78, 308, 37, 267, 84, 314)
FACE_HEAD_ANCHORS = (1, 4, 152, 168, 234, 454)

FACE_NONMANUAL_INDICES: tuple[int, ...] = (
    FACE_LEFT_EYEBROW
    + FACE_RIGHT_EYEBROW
    + FACE_LEFT_EYE
    + FACE_RIGHT_EYE
    + FACE_MOUTH_CONTOUR
    + FACE_HEAD_ANCHORS
)
FACE_NONMANUAL_COUNT = len(FACE_NONMANUAL_INDICES)  # 40

# Map original FaceMesh indices to local positions within the 40-point face_nonmanual array
FACE_INDEX_TO_LOCAL: dict[int, int] = {
    orig_idx: local_idx for local_idx, orig_idx in enumerate(FACE_NONMANUAL_INDICES)
}

# Feature dimensions for the shared Cedalion CTC-Transformer
POSE_FEAT_DIM = POSE_UPPER_BODY_COUNT * 3  # 75
HAND_FEAT_DIM = HAND_LANDMARKS * 3  # 63
FACE_FEAT_DIM = FACE_NONMANUAL_COUNT * 3  # 120
SPATIAL_FEAT_DIM = POSE_FEAT_DIM + HAND_FEAT_DIM + HAND_FEAT_DIM + FACE_FEAT_DIM  # 321
AUX_NONMANUAL_DIM = 12  # 4 modality presence flags + 5 non-manual scalars + 3 head orientation proxies
STATIC_FEAT_DIM = SPATIAL_FEAT_DIM + AUX_NONMANUAL_DIM  # 333
UNIFIED_FEAT_DIM = STATIC_FEAT_DIM + SPATIAL_FEAT_DIM  # 654 (static + temporal velocity)

EPS_SCALE = 1e-4
DEFAULT_TARGET_FPS = 25.0

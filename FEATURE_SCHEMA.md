# Cedalion (MED-04) — Phase 3 Unified Feature Schema & Coordinate Conventions

Defined in [constants.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/constants.py), [normalization.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/normalization.py), and [features.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/features.py).

---

## 1. Compact Disk Storage Format (`.npz`)
Each video clip (isolated or continuous) is saved as one compressed `.npz` file (`RawLandmarkSequence`):

| Key | Shape | Dtype | Description |
|---|---|---|---|
| `pose` | `(T, 33, 4)` | `float16` | MediaPipe Pose `(x, y, z, visibility)` in normalized image coords |
| `left_hand` | `(T, 21, 3)` | `float16` | MediaPipe Left Hand `(x, y, z)` |
| `right_hand` | `(T, 21, 3)` | `float16` | MediaPipe Right Hand `(x, y, z)` |
| `face_nonmanual` | `(T, 40, 3)` | `float16` | `40` linguistic non-manual FaceMesh keypoints |
| `valid_mask` | `(T, 4)` | `bool` | Presence flags `[pose, left_hand, right_hand, face]` |
| `timestamps_ms` | `(T,)` | `int32` | Monotonic frame timestamps in milliseconds |

### Selected `40` Facial Non-Manual Keypoints (`FACE_NONMANUAL_INDICES`)
Strictly for ISL non-manual grammatical cues (never for emotion or medical diagnosis):
- **Left Eyebrow (`5`):** `70, 63, 105, 66, 107`
- **Right Eyebrow (`5`):** `336, 296, 334, 293, 300`
- **Left Eye Aperture (`6`):** `33, 160, 158, 133, 153, 144`
- **Right Eye Aperture (`6`):** `362, 385, 387, 263, 373, 380`
- **Mouth Linguistic Contour (`12`):** `61, 291, 0, 17, 13, 14, 78, 308, 37, 267, 84, 314`
- **Head Anchors (`6`):** `1` (nose tip), `4`, `152` (chin), `168` (glabella), `234` (left temple), `454` (right temple)

---

## 2. Coordinate Normalization Conventions
1. **Upper-Body Pose (`0..24`, 25 joints):** Centered at shoulder midpoint `(pose[11] + pose[12]) / 2` (fallback: hip midpoint `(pose[23] + pose[24]) / 2`, then `(0.5, 0.5, 0.0)`) and scaled by 2D shoulder width `||pose[11,:2] - pose[12,:2]||_2` (clamped `>= 1e-4`). Lower-body joints `25..32` are omitted from Transformer features because webcam telehealth framing focuses on upper body/hands.
2. **Left & Right Hands (21 joints each):** Each hand is centered at its own wrist (`landmark[0]`) and scaled by palm size `||landmark[9] - landmark[0]||_2` (clamped `>= 1e-4`). Global hand position relative to torso/face remains represented via pose wrist landmarks `15` and `16`.
3. **Facial Non-Manual (40 keypoints):** Centered at nose tip (`FaceMesh 1`) and scaled by inter-temple width `||face[454,:2] - face[234,:2]||_2` (clamped `>= 1e-4`).

---

## 3. Shared CTC-Transformer Temporal Tensor `(T, 654)`
Both isolated signs (INCLUDE/INCLUDE-50) and continuous streams (ISL-CSLTR, clinical phrases, live webcam) produce `float32` tensors of shape `(T, 654)` (`STATIC_FEAT_DIM=333` when `include_velocity=False`):

| Slice | Width | Content |
|---|---|---|
| `[0:75]` | `75` | Normalized upper-body pose (`25 × 3`) |
| `[75:138]` | `63` | Normalized left hand (`21 × 3`) |
| `[138:201]` | `63` | Normalized right hand (`21 × 3`) |
| `[201:321]` | `120` | Normalized facial non-manual keypoints (`40 × 3`) |
| `[321:325]` | `4` | Modality presence flags `[pose, left_hand, right_hand, face]` |
| `[325:330]` | `5` | Geometric non-manual cues `[l_brow_h, r_brow_h, l_eye_open, r_eye_open, mouth_open]` |
| `[330:333]` | `3` | Head orientation proxies `[yaw_proxy, pitch_proxy, roll_proxy]` |
| `[333:654]` | `321` | First-order temporal velocity $\Delta x_t = x_t - x_{t-1}$ over `[0:321]` (zeroed on missing-landmark transitions) |

---

## 4. Temporal Resampling, Missing Landmarks, Padding & Masks
- **Target FPS (`25.0 fps`):** Clips sampled faster than `target_fps` are downsampled uniformly via `resample_sequence_indices()`; shorter clips are preserved without artificial frame duplication.
- **Short-Gap Interpolation (`max_gap_frames = 5`):** Linearly interpolates transient detection dropouts (`<= 5` frames = `<= 200 ms` at `25 fps`); longer absences remain zeroed with `valid_mask=False` so occluded hands are never hallucinated.
- **Batch Collation (`pad_and_mask_batch()`):** Emits `padded: (B, T_max, 654)` (`float32`), `attention_mask: (B, T_max)` (`bool`, `True` = valid frame), and `lengths: (B,)` (`int64`).

# Cedalion (MED-04) — Data Preprocessing Specification (Pre-Phase 3)

This document defines the hardware-safe preprocessing contracts connecting Phase 2 datasets to Phase 3 (MediaPipe landmark extraction) and Phase 4 (PyTorch temporal recognition). **No MediaPipe extraction or model training is executed in Phase 2.**

---

## 1. Hardware Constraints & Streaming Design
- **Host:** Intel i5-13420H, ~`13.70 GB` total RAM (`~2.6 GB` available under normal desktop load), RTX 4050 Laptop (`6 GB` VRAM).
- **Mandatory Rules:**
  - Never preload full video datasets or decoded RGB frame tensors into system RAM.
  - Stream videos one clip at a time via OpenCV (`cv2.VideoCapture`), immediately releasing frames after landmark extraction.
  - Process archives and feature extraction in small configurable batches (e.g. `batch_size=16` clips or per-category zip) with incremental disk-backed checkpoints (`resume` by skipping existing `.npz` outputs).
  - Verify large archives with 4 MB chunked streaming (`verify_file_checksum()`).

---

## 2. Video Validation & Temporal Normalization Rules
1. **Readable Check:** Open via OpenCV/FFmpeg; flag unreadable or `0`-frame videos as corrupt in audit logs without crashing batch jobs.
2. **Frame Rate Target:** Normalize sampling to `25–30 fps` (downsampling higher-fps clips uniformly rather than duplicating frames unnecessarily).
3. **Label Normalization:**
   - **INCLUDE / INCLUDE-50:** Strip category/index prefix (`"51. Good Morning"` → `"goodmorning"`, `"Second (Number)"` → `"secondnumber"`) matching `normalize_include_label()` and `label_map_include.json`.
   - **ISL-CSLTR:** Preserve sentence-level gloss/word sequence and time-boundary annotations once extracted; map shared words to uppercase canonical gloss tokens.

---

## 3. Phase 3 Compact Landmark Storage Format
Instead of storing raw video frames or bloated JSONs, Phase 3 will write one compressed `.npz` per video clip under `CEDALION_DATA_DIR/<dataset>/landmarks/<split>/<sample_id>.npz`:

| Array Key | Shape | Dtype | Description |
|---|---|---|---|
| `pose` | `(T, 33, 4)` | `float16` | MediaPipe Pose `(x, y, z, visibility)` normalized to torso/shoulder scale |
| `left_hand` | `(T, 21, 3)` | `float16` | MediaPipe Left Hand `(x, y, z)` wrist-centered & hand-scale normalized |
| `right_hand` | `(T, 21, 3)` | `float16` | MediaPipe Right Hand `(x, y, z)` wrist-centered & hand-scale normalized |
| `face_nonmanual` | `(T, K, 3)` | `float16` | Selected linguistic non-manual facial keypoints (brows, eyelids, mouth contour; `K` finalized in Phase 3) |
| `valid_mask` | `(T, 4)` | `bool` | Presence flags `[pose, left_hand, right_hand, face]` per frame for missing-landmark interpolation |
| `timestamps_ms` | `(T,)` | `int32` | Frame timestamps in milliseconds |

*Estimated storage:* ~`100–250 KB` per clip (vs. `10–25 MB` raw `.MOV`), fitting comfortably in system RAM and 6 GB GPU VRAM during Phase 4 training.

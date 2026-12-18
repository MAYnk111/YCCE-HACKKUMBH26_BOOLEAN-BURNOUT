# Data Quality & Dual-Pipeline Preprocessing Report (Phase 4C.2)

**Manifest Audited:** [`ISL_DATASET_MANIFEST.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/ISL_DATASET_MANIFEST.json)  
**Source Evaluation Telemetry:** [`data/audits/phase4b_real_eval.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4b_real_eval.json)

---

## 1. Real Video Quality Summary (Currently on Disk)

| Corpus | Videos Discovered | Readable / Decoded | Corrupt / Failed | Resolution | Extracted Frames | Pose Valid | Face Non-Manual Valid | Left Hand Valid | Right Hand Valid | Content Duplicates |
|---|---:|---:|---:|---|---|---|---|---|---|---:|
| **INCLUDE Test Subset (`Electronics_2of2.zip`)** | `15` | **`15` (`100%`)** | `0` | `1920x1080` | `863` total (`47–75` / clip) | `863 / 863` (`100.0%`) | `863 / 863` (`100.0%`) | `662 / 863` (`76.7%`) | `661 / 863` (`76.6%`) | `0` |
| **INCLUDE Clinical Train/Val** | `0` | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A |
| **ISL-CSLTR Continuous** | `0` | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A |
| **Own Clinical Recordings** | `0` | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A |

- **Observation on missing-hand frames:** Across the `15` real `Electronics` clips, `~23%` of frames lacked a tracked left/right hand bounding box (mostly neutral hand rest/exit frames at clip boundaries, e.g. `MVI_4563.MOV` `25/55` left-hand valid). Both pipelines preserve finite outputs (`0` NaNs/Infs).

---

## 2. Dual Input Pipeline Separation Verification

1. **OpenHands Isolated-Sign Representation (`openhands_adapter.py`):**
   - Constructed directly from raw `(pose: 33, left_hand: 21, right_hand: 21)` xy coordinates (`raw_sequence_to_openhands_75` -> `(2, T, 75)`).
   - Filtered via `PoseSelect('mediapipe_holistic_minimal_27')` -> `(2, T, 27)`.
   - Uses native clip temporal length `num_frames=None` (per Phase 4B ablation showing `86.67%` vs `33.33%` Top-1 degradation under uniform `120`-frame stretching) and clip-level shoulder normalization `CenterAndScaleNormalize('shoulder_mediapipe_holistic_minimal_27', scale=1)`.
2. **Cedalion Continuous Sequence Representation (`vision/features.py`):**
   - `(T, 654)` unified feature vector: normalized upper-body pose, both wrist-normalized hand skeletons, `40` linguistic non-manual face cues + mouth/brow/head aux features, and `1st`-order temporal velocity deltas (`build_temporal_features`), downsampled `2x` by `TemporalConvFrontend` inside `CedalionCTCTransformer`.
3. **Invariant enforced:** The `654`-dim continuous representation and `75/27`-keypoint OpenHands tensor are **never** reshaped or cast into one another.

---

## 3. Quality, Duplicate & Leakage Checks

- **Archive integrity (`Electronics_2of2.zip` test subset):** All `15` extracted videos verified exact `ZIP CRC-32` against Zenodo `record_4010759.json`.
- **Hugging Face mirror guard:** `ai4bharat/INCLUDE` parquets remain permanently excluded from training/val/test assignments due to `969` duplicate paths (`1,962` rows), `47` conflicting labels, and `277` HF train/test overlaps found in Phase 2 (`DATASET_AUDIT_REPORT.md`).
- **SHA-256 content duplicate detection & label validation:** Automated via [`cedalion.data.splitting.detect_content_duplicates`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py) and [`validate_clinical_sample_labels`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/clinical_coverage.py).

# Phase 4G — Landmark Extraction & Feature Validation Report

**Extraction Status:** **`COMPLETE` (`679 / 679` Usable Clips Extracted cleanly)**  
**Extractor Used:** [`scripts/extract_phase4g_internal_landmarks.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/extract_phase4g_internal_landmarks.py) (`MediaPipeHolisticExtractor`, CPU XNNPACK delegate, `DEFAULT_TARGET_FPS = 15.0`)  
**Extraction CSV Log:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\landmarks\extraction_manifest.csv`  
**Validation Audit JSON:** [`data/audits/phase4g_landmark_and_readiness.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_landmark_and_readiness.json)

---

## 1. Extraction Throughput & Resource Footprint
- **Extracted Clips:** **`679 / 679`** (`100%` success, `0` failed, `0` corrupt, `0` skipped errors)
- **Wall-Clock Extraction Time:** `1776.7 s` (`29.6 min`, 2-worker CPU pool keeping `0 MiB` GPU VRAM contention against live demo `127.0.0.1:8767`)
- **Total `.npz` Disk Footprint:** **`33.06 MiB`** (raw compressed pose/hands/40 face keypoints + validity masks + timestamps)

---

## 2. `(T, 654)` Feature Quality, Normalization & CTC Feasibility
Validated via `validate_ctc_feature_manifest(subsample=2)` across all `679` extracted clips:
- **Sequence Lengths (`15.0 fps`):** `min = 25`, `mean = 95.94`, `max = 1500` frames
- **Detection Validity Rates:**
  - Pose valid rate (mean): **`1.0000`** (`100.0%`)
  - Either hand valid rate (mean): **`0.7649`** (`76.49%`; **`0`** clips with zero hands detected)
  - Non-manual face valid rate (mean): **`0.9929`** (`99.29%`)
  - Photometric `quality_ok_ratio`: `mean = 0.9330`, `min = 0.0625`
- **Finite & Shape Verification:** `679 / 679` `.npz` sequences produce finite `(T, 654)` (`UNIFIED_FEAT_DIM = 654`) normalized tensors with `0` `NaN`/`Inf` values and `0` CTC alignment length violations (`T_out = floor((T + 1) / 2) >= target_len` across all `679` clips).
- **Live Demo Status Post-Extraction:** `http://127.0.0.1:8767/api/v1/ai/health` → `ok` (`NVIDIA GeForce RTX 4050 Laptop GPU`: `5920 MiB` free / `6141 MiB` total).

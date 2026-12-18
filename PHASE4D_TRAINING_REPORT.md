# Phase 4D — Training Preparation & Validation Report

**Real Continuous ISL-CSLTR Training Status:** **BLOCKED / NOT STARTED** — Mendeley "Download All" file `C:\Users\ADMIN\OneDrive\Desktop\kcmpdxky7p-1.zip` (`8,905,445,444` bytes, SHA-256 `d4fb1f9f899f7204b6608da5ffb2b40a44953942f6fbafc33a4e177f8e688f33`) failed stream decompression (`zlib error -3` / `bsdtar error -3`) when unpacking `ISL_CSLRT_Corpus.zip`, so `0` valid ISL-CSLTR videos or extracted `.npz` landmarks exist on disk. Per strict readiness and scientific integrity rules, real model training was NOT started and OpenHands SL-GCN weights were NOT touched.

---

## 1. Machine Baseline & Infrastructure Built
- **GPU:** `NVIDIA GeForce RTX 4050 Laptop GPU` (`6141 MiB` total VRAM; `478 MiB` idle used / `5443 MiB` free at baseline).
- **System Memory & Storage:** `13.70 GiB` total RAM (`2.02 GiB` available under live browser + server load), `176.55 GiB` free on `C:\`.
- **Isolated Experiment Output Path Created:** `C:\Users\ADMIN\cedalion_data\experiments\phase4d\` (kept strictly separate from production model caches and live demo backend).
- **Training Pipeline Enhancements ([`trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py) & [`train_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py)):**
  - Added `--resume` checkpoint resumption (restoring model, optimizer, LR scheduler, AMP scaler, epoch index, best loss, and early-stopping counter from `last.pt`).
  - Added `--save-every` periodic checkpointing (`epoch_N.pt`) plus `experiment_config.json` and `training_history.json` persistence.
  - Added `--min-free-vram-mb` VRAM isolation guard (`query_cuda_vram_mb()`, defaulting to `1500 MiB` free headroom in `train_isl.py`) so training steps fall back or abort cleanly instead of starving the co-resident OpenHands demo.
  - Wired `validate_ctc_feature_manifest()` before `--dataset manifest` training runs.

---

## 2. Pipeline Sanity Check Results (`SYNTHETIC_SANITY_CHECK_ONLY`)
Executed [`scripts/verify_phase4d_isolation_and_sanity.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/verify_phase4d_isolation_and_sanity.py) against tiny synthetic `(T=32, 654)` tensors on CUDA solely to verify gradient flow, checkpoint save/resume, validation loop, greedy CTC decoding, GER/WER computation, and VRAM headroom (`data/audits/phase4d_sanity_and_isolation.json`):
- **Artifact Folder:** `C:\Users\ADMIN\cedalion_data\experiments\phase4d\pipeline_sanity_check\` (`SYNTHETIC_SANITY_CHECK_ONLY` — not an ISL model).
- **Manifest Validation:** `2/2` valid, `0` issues, `passed=true`.
- **CUDA Device Used:** `cuda` (`vram_before_mb: 5080.0 MiB free`, `vram_during_after_mb: 5012.0 MiB free` -> `+68.0 MiB` delta).
- **Epochs & CTC Loss Trajectory:**
  - `epoch 1` `train_loss`: **`14.5328`**
  - `epoch 12` `train_loss`: **`1.6228`** (periodic `epoch_6.pt`, `epoch_12.pt`, `best.pt`, `last.pt` saved)
  - Resumed `epoch 13..18` from `last.pt` (`epoch 18` `train_loss`: **`1.6263`**, `epoch_18.pt` saved)
- **Checkpoints Verified:** `best.pt`, `last.pt`, `epoch_6.pt`, `epoch_12.pt`, `epoch_18.pt` loaded cleanly for validation (`decode_ctc_with_timestamps` + `compute_gloss_error_rate`).
- *(Note: Synthetic unit-test overfit validation is strictly software/gradient verification, NOT continuous ISL recognition accuracy.)*

---

## 3. Automated Unit Tests (`tests/test_phase4d_training_pipeline.py`)
- **`3 passed`:**
  1. `test_audit_and_split_isl_csltr_signer_independent_and_held_out_guard` (PASS)
  2. `test_validate_ctc_feature_manifest_catches_bad_length_and_nan` (PASS)
  3. `test_phase4d_overfit_sanity_resume_and_vram_guard` (PASS — monotonic synthetic CTC overfit loss drop, resume continuity, periodic checkpoint files, and simulated `min_free_vram_mb=999999` CPU fallback).

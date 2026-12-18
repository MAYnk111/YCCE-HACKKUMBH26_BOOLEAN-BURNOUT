# Phase 4G — Internal Baseline CTC Training Report

**Protocol:** **`internal_split_unverified_signers`** (`seed = 20261219`)  
**Model:** `CedalionCTCTransformer` (`2,758,485` parameters, all trainable; `input_dim=654`, `num_classes=170`, `d_model=256`, `nhead=4`, `num_layers=4`, `dim_feedforward=512`, `dropout=0.2`, `temporal_subsample=2`)  
**Manifest:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json` (`679` valid clips: `train = 482`, `val = 99`, `test = 98`; `0` overlaps; `0` INCLUDE overlap)  
**Experiment & Checkpoint Directory (kept external to Git):** `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc\`  
**Training Status:** **`COMPLETED (EARLY STOPPED CLEANLY AT EPOCH 28; BEST EPOCH = 13)`**

---

## 1. Pre-Training Verification & Sequence-Length Handling
1. **Manifest & Vocabulary Verification (`validate_ctc_feature_manifest(subsample=2)`):**
   - `679 / 679` valid `.npz` landmark sequences, `0` issues, `vocab_size = 170` (`<BLANK>=0`, `<UNK>=1`, `168` gloss tokens), `0` path/SHA-256 overlaps across splits.
2. **Untruncated Sequence-Length Handling (`1,500`-Frame Validation Clip):**
   - Validation sample `isl_csltr:i do not like it/i do not like it (2).mp4` has **`1,500` frames** (`ts_ms = 0..59960`), with valid hand detections across both `0..299` (`300 / 300`) and `300..1499` (`1,193 / 1,200`).
   - All other `678` clips across `train`, `val`, and `test` have `<= 192` frames (`train` max `= 192`, `test` max `= 186`).
   - **Code fix applied cleanly:** Updated [`NPZLandmarkDataset`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/dataset.py) to accept `max_frames: int | None`, added an explicit sequence-length bounds guard in [`SinusoidalPositionalEncoding`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py) (`max_len = 2048`; with `temporal_subsample = 2`, `1,500` frames → `750 <= 2048`), and exposed `--max-frames 0` (`None` = no truncation) + `--val-batch-size 1` in [`train_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py) and [`eval_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_isl.py). Using `--val-batch-size 1` ensures zero truncation of the `1,500`-frame sequence without padding any shorter validation clip to `1,500` frames.
3. **Protections Verified:**
   - Pretrained AI4Bharat OpenHands SL-GCN weights untouched.
   - `15` held-out INCLUDE test clips untouched (`0` used in train/val).
   - Existing Phase 4D sanity checkpoints (`experiments/phase4d/pipeline_sanity_check/`) untouched.
   - Live demo server at `http://127.0.0.1:8767` (`task-1311`) remained `RUNNING` and `health: ok` before, during, and after training.

---

## 2. Training Configuration & Trainer Safety Enhancements
Updated [`trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py) to log per-epoch `learning_rate`, `epoch_duration_s`, `peak_gpu_memory_mb`, and `vram_free_mb`, preserve `best_epoch` / `best_metrics` on resume, and stop safely on consecutive/total non-finite losses, `torch.cuda.OutOfMemoryError`, or data/IO errors.

* **Device & Precision:** `cuda` (`NVIDIA GeForce RTX 4050 Laptop GPU`, `6140.5 MiB` total), AMP enabled (`torch.amp.autocast("cuda")` with `float32` CTC `log_softmax`), `grad_clip = 1.0`.
* **Batching & Optimization:** `batch_size = 4`, `grad_accum_steps = 4` (effective batch `16`), `val_batch_size = 1`, `AdamW(lr = 5e-4, weight_decay = 1e-4)`, `CosineAnnealingLR(T_max = 80)`.
* **Checkpointing & Stopping:** `epochs = 80`, `early_stopping(patience = 15, min_delta = 1e-4)` on validation CTC loss, `save_every_epochs = 10`, `min_free_vram_mb = 1500` (with safe CPU fallback guard).

---

## 3. Training Run Trajectory & Resource Usage
Training completed **`28` epochs** in **`196.66 s` cumulative epoch time** (~`7.0 s/epoch`, `3m 30s` total process wall time) and triggered `early_stopped` cleanly (`patience = 15` after best epoch `13`, `0` non-finite batches, `0` OOM events):

| Epoch | LR | Train Loss | Val CTC Loss | Val GER (Pipeline) | Val SER | Duration (s) | Peak PyTorch VRAM (MB) |
|---|---|---|---|---|---|---|---|
| `1` | `0.000500` | `19.6768` | `6.2405` | `1.0000` | `1.0000` | `9.20` | `86.93` |
| `5` | `0.000497` | `4.3178` | `4.6155` | `0.9915` | `1.0000` | `6.85` | `86.96` |
| `10` | `0.000485` | `2.5237` | `3.5111` | `0.9011` | `0.9899` | `6.68` | `87.04` |
| **`13` (Best Val)** | `0.000473` | **`1.6871`** | **`3.2665`** | `0.8051` | `0.9899` | `6.82` | `86.89` |
| `15` | `0.000463` | `1.3783` | `3.4109` | `0.7768` | `0.9596` | `7.09` | `86.99` |
| `20` | `0.000434` | `0.8430` | `3.6177` | `0.7881` | `0.9596` | `6.74` | `86.22` |
| `25` | `0.000397` | `0.5358` | `4.0262` | `0.7260` | `0.9495` | `7.12` | `87.05` |
| `28` (Early Stop) | `0.000372` | `0.3894` | `4.2501` | `0.7034` | `0.9394` | `7.09` | `86.87` |

* **Memory Footprint:** Max PyTorch tensor allocation **`87.64 MB`** (`epoch 11`). System free GPU VRAM stayed between **`5080.0 MB`** (before) and **`4906.0 MB`** (minimum/after), preserving >`4.9 GB` free VRAM for the live demo throughout training.
* **Generated Checkpoints (not committed to Git):** `best.pt` (`31.298 MB`, epoch `13`), `last.pt` (`31.301 MB`, epoch `28`), `epoch_10.pt` (`31.309 MB`), `epoch_20.pt` (`31.311 MB`), plus `experiment_config.json`, `training_history.json`, and `train_summary.json`.

---

## 4. Training Diagnostics & Explicit Limitations
1. **Validation Loss vs. Validation GER Divergence:** With only `482` training videos across `99` sentences (`168` unique glosses), validation CTC loss minimized at **epoch `13` (`3.2665`)** before rising to `4.2501` by epoch `28` as training loss dropped to `0.3894` (over-confident logits on held-out errors), even though validation GER continued decreasing from `0.8051` to `0.7034`. Per strict model-selection rules, **`best.pt` (epoch `13`)** was selected prior to touching the test split.
2. **Unverified Signer Identity Disclaimer:** Under `internal_split_unverified_signers`, signer IDs are unknown (`UNKNOWN_SIGNER`); signer overlap across `train`/`val`/`test` cannot be ruled out. Neither training nor validation numbers demonstrate unseen-signer generalization or clinical validity.

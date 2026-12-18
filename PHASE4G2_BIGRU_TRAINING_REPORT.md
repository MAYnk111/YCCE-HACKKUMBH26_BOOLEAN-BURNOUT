# Phase 4G.2 — Controlled BiGRU Training Report

**Experiment ID:** `phase4g_internal_ctc_v2`  
**External Experiment Directory:** `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc_v2\` (untouched baseline kept in `phase4g_internal_ctc\`)  
**Protocol:** `internal_split_unverified_signers` (`seed = 20261219`, **not** signer-independent, **not** clinically validated)  
**Manifest & Vocabulary:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json` (`train = 482`, `val = 99`, `test = 98`, `vocab_size = 170`)  
**Training Status:** **`COMPLETED (`30` epochs; `best.pt` selected at Epoch `28` via `val_ger` + secondary `val_loss`)`**

---

## 1. Pre-Execution Verification & Implementation Changes
1. **Model & Shapes (`TCNBiGRURecognizer` in [`models.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py#L155-L190)):**
   - Verified `1,243,477` trainable parameters (`input_dim=654`, `num_classes=170`, `d_model=256`, `num_layers=4` → 2 BiGRU layers, `dropout=0.2`, `temporal_subsample=2`, `pack_padded_sequence` length masking).
2. **Validation Metric Selection & Raw Greedy Decoding ([`trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py), [`train_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py)):**
   - Added `--early-stop-metric val_ger` with validation CTC loss (`val_loss`) as deterministic secondary tie-breaker (`val_loss < best_val_loss - 1e-4`), keeping `val_loss` default behavior untouched for existing callers.
   - Added `--eval-smooth-kernel 1` and `--eval-min-conf 0.0` so validation selection uses unsmoothed raw greedy CTC decoding.
3. **Training-Only Safe Landmark Augmentation ([`dataset.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/dataset.py), [`features.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/features.py)):**
   - Implemented in-memory-only augmentation (`augment=True` on `train_ds` only; `val` and `test` unmodified; `.npz` files on disk untouched):
     - **Temporal speed variation (`0.9–1.1x`):** Resamples `RawLandmarkSequence` frames cleanly via nearest valid frame indices, updates `timestamps_ms` consistently, clamps `new_T >= max(2, 2 * len(target_ids) - 1)` to preserve `2x`-subsampled CTC feasibility, and passes `target_fps=None` to `build_temporal_features`.
     - **Gaussian landmark jitter (`sigma = 0.01`, `probability = 0.5`):** Adds `N(0, 0.01)` strictly to **valid** normalized spatial landmark coordinates while keeping occluded/missing streams (`valid_mask == False`) strictly `0.0`, then recomputes temporal velocity via shared [`compute_spatial_velocity`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/features.py#L216-L228).
4. **Protections Verified:**
   - Live demo server at `http://127.0.0.1:8767` (`task-1311`) stayed `RUNNING` and `health: ok` throughout; OpenHands active weights and `15` held-out INCLUDE clips untouched.

---

## 2. Experimental Hyperparameters
* **Architecture:** `bigru` (`TCNBiGRURecognizer`)
* **Schedule & Optimization:** `epochs = 30`, `patience = 8` (on `val_ger`), `batch_size = 4`, `grad_accum = 4` (effective `16`), `val_batch_size = 1`, `max_frames = None` (zero truncation including the `1,500`-frame `val` sample), `AdamW(lr = 5e-4, weight_decay = 1e-4)`, `CosineAnnealingLR(T_max = 30)`, AMP enabled, `min_free_vram_mb = 1500`, `seed = 20261219`.

---

## 3. Training Curve & Resource Summary

| Epoch | LR | Train Loss | Val CTC Loss | Val Raw GER | Val Raw SER | Duration (s) | Peak PyTorch VRAM (MB) | Note |
|---|---|---|---|---|---|---|---|---|
| `1` | `0.000500` | `15.6566` | `5.1659` | `1.0000` | `1.0000` | `9.20` | `82.1` | `[BEST]` |
| `5` | `0.000478` | `4.4658` | `4.4131` | `0.9011` | `1.0000` | `7.82` | `81.5` | `[BEST]` |
| `8` | `0.000436` | `4.1152` | `4.1620` | `0.8390` | `1.0000` | `9.43` | `81.9` | `[BEST]` |
| `12` | `0.000352` | `3.5608` | `3.8668` | `0.8277` | `1.0000` | `9.78` | `82.6` | `[BEST]` |
| `15` | `0.000276` | `3.1028` | `3.6247` | `0.8051` | `1.0000` | `8.96` | `81.3` | `[BEST]` |
| `19` | `0.000173` | `2.5584` | `3.3011` | `0.7938` | `1.0000` | `7.86` | `82.9` | `[BEST]` |
| `22` | `0.000103` | `2.2339` | `3.1902` | `0.7712` | `0.9899` | `7.71` | `81.7` | `[BEST]` |
| `23` | `0.000083` | `2.1612` | `3.1490` | `0.7712` | `0.9899` | `7.82` | `81.8` | `[BEST]` (tie-break) |
| **`28`** | `0.000012` | `1.9509` | **`3.1334`** | **`0.7712`** | `0.9899` | `7.85` | `81.6` | **`[BEST]` Selected** |
| `30` | `0.000001` | `1.9305` | `3.1384` | `0.7797` | `0.9899` | `7.62` | `82.2` | Completed (`4m 23s`) |

* **Optimization & Regularization Contrast vs. Baseline Transformer:** Unlike the Transformer baseline (`train_loss = 0.3894`, `val_loss` diverging to `4.2501` after epoch `13`), `TCNBiGRURecognizer` + landmark augmentation showed **zero `val_loss` overfitting divergence** through epoch `30`, reaching a lower minimum `val_loss` of **`3.1334`** (vs `3.2665`).
* **VRAM Guard Status:** Peak PyTorch allocation stayed at **`82.9 MB`**, leaving **`4,844.0 MB`** free system VRAM on the RTX 4050 (`5,080.0 MB` before training).

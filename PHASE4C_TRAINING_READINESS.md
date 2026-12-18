# Phase 4C.1 — Clinical Vocabulary Fine-Tuning Readiness Assessment

**Project:** Cedalion Telehealth ISL Bridge (MED-04)  
**Branch:** `aiml` (`6b6b7d8` baseline)  
**Readiness Decision:** **`BLOCKED`** — Do **not** start Phase 4D fine-tuning until mandatory data, signer-metadata, and signer-independent split blockers below are resolved.

---

## 1. Current State Summary (Verified on Disk)

- **Authentic training videos on disk (`include/videos`, `isl_csltr/raw`, `clinical_eval/recordings`):** **`0`**
- **Authentic validation videos on disk:** **`0`**
- **Authentic held-out test videos on disk:** **`15`** (`Electronics_2of2.zip` from `test_include.csv` — strictly excluded from training)
- **Target clinical vocabulary (`CLINICAL_LEXICON`):** **`89`** canonical glosses (`18` aliases) + **`15`** held-out clinical phrases (`40` unique glosses)
- **INCLUDE semantic coverage:** **`27 / 89` (`30.3%`)** semantically equivalent, **`3`** needing visual clip verification, **`6`** semantic mismatches excluded, **`53 / 89` (`59.6%`)** completely missing
- **Existing checkpoints on disk:**
  - OpenHands `include_slgcn`: `epoch=112-step=12203.ckpt` (`4,706,545` params; `13/15` Top-1, `15/15` Top-3 on 5 Electronics classes)
  - OpenHands `include_bert`: `epoch=328-step=18094.ckpt` (`3,826,439` params; `forward()` incompatible with `transformers 5.17.0`)
  - `CedalionCTCTransformer`: **`0` trained `.pt` checkpoints on disk**

---

## 2. Fine-Tuning Architecture Plan (When Unblocked)

Two complementary tasks require distinct models; isolated-sign classification must never be passed off as continuous recognition:

### Track A — OpenHands `include_slgcn` (Isolated Clinical Signs Only)
- **Appropriate scope:** Isolated word verification / fallback classifier for single-sign clinical dictionary items (`(C=2, T_native, V=27)` xy landmarks normalized with shoulder center & scale).
- **Pretraining & Head:** Freeze early Decoupled-GCN spatial blocks initially or fine-tune with low LR (`1e-4`), replacing the `263`-class linear head while warm-starting overlapping weights for the `27` verified INCLUDE clinical glosses + adding heads for new clinical signs.
- **Limitation:** Excludes all `40` facial non-manual landmarks and does **not** perform unsegmented continuous CTC recognition or boundary transition handling.

### Track B — `CedalionCTCTransformer` (Primary Continuous Clinical Sequence Model)
- **Appropriate scope:** Continuous multi-sign telehealth recognition (`3–5+` chained signs with inter-sign transition frames, negation, severity, body location, duration, and non-manual facial cues).
- **Input representation:** Existing `(B, T, 654)` unified MediaPipe Holistic feature vector (`pose + left_hand + right_hand + 40 face non-manual keypoints + 1st-order temporal velocity`) with `temporal_subsample=2` (`Conv1d` stride-2 frontend, no architecture modification needed).
- **Label vocabulary & loss:** Clinical `SignVocabulary` (`<BLANK>=0`, `<UNK>=1`, canonical clinical + continuous glosses); `CTCLoss(blank=0, zero_infinity=True)` for continuous utterances plus optional auxiliary isolated classification loss during multi-task pretraining on INCLUDE + ISL-CSLTR.
- **Sampling, imbalance & augmentation:** Class-balanced / inverse-sqrt frequency sampling (mitigating `6–17` clip INCLUDE skew vs newly recorded clinical signs); temporal speed jitter (`0.85x–1.15x`), mild coordinate Gaussian noise (`std=0.01`), horizontal mirror awareness only when handedness labels are swapped consistently, and spatial scale jitter (`±10%`).
- **Confidence calibration, early stopping & reproducibility:** Temperature scaling on validation CTC frame probabilities to align with Phase 5 `GlossReconstructor` confidence confirmation gates (`0.75` / `0.50` thresholds); `EarlyStopping(patience=7, min_delta=1e-4)` saving best validation loss/GER checkpoint; fixed seed (`42`), deterministic cuDNN config, `torch AMP` fp16 fitting comfortably inside `RTX 4050` (`6140.5 MB` VRAM; estimated `< 2 GB` at `batch_size=16`).

---

## 3. Mandatory Data Splits & Leakage Prevention Plan

- **Hard rule:** Disjoint signer partitions across `train`, `val`, and `test` signers using [`cedalion.data.splitting.build_signer_independent_splits`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py) + [`check_leakage`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py) + `detect_content_duplicates`.
- **INCLUDE signer gap:** Official INCLUDE/INCLUDE-50 releases have **no signer IDs**. INCLUDE data therefore can support auxiliary isolated pretraining/internal development, **not** a claim of signer-independent clinical evaluation.
- **Required signer-independent partition (once multi-signer clinical data / ISL-CSLTR are acquired):**
  - `train_signers` (~65% of signers)
  - `val_signers` (~15% of signers, early stopping + temperature calibration)
  - `test_signers` (~20% of signers + strictly held-out `CLIN-01..CLIN-15` continuous phrases)
- **`signer_split_plan.json` status:** Deferred (`not generated`), because `0` datasets with real signer-ID videos are on disk.

---

## 4. Training Readiness Gate Checklist

| Gate Item | Status | Observed Evidence |
|---|---|---|
| Sufficient authentic labelled training recordings | **FAIL (BLOCKED)** | `0` training videos / `0` training `.npz` files on disk (`Electronics_2of2.zip` has `15` test-only clips) |
| Target clinical vocabulary has documented coverage | **PASS** | [`CLINICAL_VOCABULARY_COVERAGE.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/CLINICAL_VOCABULARY_COVERAGE.md), [`clinical_vocabulary_coverage.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/clinical_vocabulary_coverage.json) |
| Label mapping reviewed (no blind string matching) | **PASS** | `27` equivalent, `3` pending visual verification, `6` mismatches separated, `53` missing documented |
| Signer metadata available | **FAIL (BLOCKED)** | INCLUDE lacks signer IDs; ISL-CSLTR (`7` signers) and `clinical_eval/recordings/` have `0` videos on disk |
| Signer-independent val and test splits exist | **FAIL (BLOCKED)** | Cannot partition `0` signer-tagged videos into train/val/test without leakage or fabrication |
| No test-set leakage | **PASS** | `15` Phase 4B `test_include.csv` videos isolated under `test/`; `0` train/test overlaps |
| Landmark extraction reproducible | **PASS** | `15/15` finite `.npz` extractions verified in Phase 4B (`extractor.py`, `pipeline.py`, `openhands_adapter.py`) |
| Class distribution documented | **PASS** | `include_class_counts.csv` + per-category counts in `clinical_vocabulary_coverage.json` |
| GPU memory requirements estimated | **PASS** | Observed `22.32 MB` (`CedalionCTCTransformer`, `B=1`) and `40.98 MB` (`include_slgcn`, `B=1`) on `6140.5 MB` RTX 4050 |
| Training & evaluation scripts tested | **PASS** | `train_isl.py`, `eval_isl.py`, `eval_phase4b_real_data.py`, and dataset/split validators covered by `pytest` |

---

## 5. Exact Next Actions to Reach `READY`

1. Acquire `ISL_CSLRT_Corpus.zip` manually in browser into `CEDALION_DATA_DIR/isl_csltr/zips/` and run `scripts/prepare_isl_csltr.py --extract` to unlock continuous 7-signer ISL sentences.
2. Fetch ONLY `train` + `val` clips for the `27` verified INCLUDE clinical glosses (`434` metadata train clips across `8` categories, excluding `test_include.csv`) and visually verify `PATIENT`, `GOOD`, and `BAD`.
3. Record consented multi-signer clips (`>= 5` distinct signers using `SIGNER_01..SIGNER_N`) covering the **`53` missing + `6` mismatched clinical glosses** and **`CLIN-01`..`CLIN-15`**.
4. Extract `(T, 654)` & `(2, T, 27)` landmarks, run `detect_content_duplicates()` + `build_signer_independent_splits()` + `check_leakage()`, verify `0` blockers, and commit `signer_split_plan.json` before starting Phase 4D training.

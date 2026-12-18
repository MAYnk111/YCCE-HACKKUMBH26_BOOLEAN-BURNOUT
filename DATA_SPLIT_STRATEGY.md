# Cedalion (MED-04) — Data Split Strategy & Leakage Prevention

Implemented and enforced in [splitting.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py).

---

## 1. Dataset-Specific Split Rules

1. **AI4Bharat INCLUDE (263 classes, `4,292` videos):**
   - Preserve official GitHub `train_test_paths/include_{train,val,test}.txt` (`3,127 / 348 / 817`).
   - **Never** use the Hugging Face `ai4bharat/INCLUDE` parquet splits directly (audited with `277` train/test overlapping paths and `47` conflicting-label duplicates).
   - *Limitation:* Official INCLUDE files contain no signer metadata; signer independence cannot be verified from metadata.

2. **AI4Bharat INCLUDE-50 (50 classes, `958` videos):**
   - Preserve official GitHub `train_test_paths/include50_{train,val,test}.txt` (`689 / 77 / 192`).
   - **Isolation Rule:** Never evaluate a model trained on full INCLUDE `include_train.txt` against `include50_test.txt` (`145` videos in `include50_test.txt` appear in `include_train.txt`, and `133` videos in `include50_train.txt` appear in `include_test.txt`). Always report INCLUDE and INCLUDE-50 from cleanly separated runs.

3. **ISL-CSLTR (Continuous Sequences, `7` signers):**
   - Must use **signer-independent splitting** via `build_signer_independent_splits()` once extracted.
   - All recordings from held-out test signer(s) (e.g. `1–2` signers out of `7`) are strictly isolated in `test`, `1` signer in `val`, and remaining signers in `train` (`0` signer overlap allowed).

4. **Held-Out 15-Phrase Clinical Vocabulary Evaluation Set:**
   - **Zero-Training Rule:** Strictly `held_out_eval` only. Never included in `train` or `val` splits, hyperparameter tuning, or few-shot training. `check_leakage()` verifies `held_out_clinical_overlap == 0`.

---

## 2. Automated Leakage Gates
Every training/evaluation manifest must pass `check_leakage()` with:
- `internal_duplicate_paths == 0`
- `conflicting_label_paths == 0`
- `train_val_path_overlap == 0`, `train_test_path_overlap == 0`, `val_test_path_overlap == 0`
- `held_out_clinical_overlap == 0`
- `train_test_signer_overlap == 0` (whenever signer IDs exist)

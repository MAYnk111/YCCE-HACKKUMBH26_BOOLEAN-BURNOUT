# Phase 4D — Signer-Independent Split & Leakage Report

**Status:** Splitting implementation verified by unit tests; **real ISL-CSLTR splits BLOCKED** (manual `kcmpdxky7p-1.zip` archive failed integrity/decompression `-3` before extraction, so `0` videos/signers exist on disk).

---

## 1. Signer-Independent Splitting Rules Enforced
Implemented in [`phase4d_prep.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/phase4d_prep.py) atop [`splitting.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py):
1. **Whole-Video Signer Grouping:** Videos are grouped strictly by `signer_id`; frames from a single video are never split across `train`, `val`, or `test`.
2. **Mandatory Held-Out Evaluation Signer:** Uses `build_signer_independent_splits(val_ratio=0.15, test_ratio=0.20)`, requiring at least `3` distinct verified signers so at least `1` complete signer is held out for evaluation (`test`), `1+` signer for `val`, and remaining signers for `train`.
3. **Refusal to Fabricate Splits:** If any usable video lacks `signer_id` metadata or `< 3` unique signers exist, `split_status` stays `"blocked"` rather than silently falling back to random clip splitting.
4. **Leakage Checks:** Runs `check_leakage()` verifying zero internal duplicate relative paths, zero `train`/`val`/`test` video overlap, zero `train`/`test` signer overlap, and zero overlap against the `15` held-out INCLUDE Electronics test clips.

---

## 2. CTC Feature Manifest Pre-Flight Validation
`validate_ctc_feature_manifest()` in [`phase4d_prep.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/phase4d_prep.py) enforces prior to any CTC training run:
- Feature shape `(T, 654)` (`UNIFIED_FEAT_DIM == 654`) matching `CedalionCTCTransformer` + `TemporalConvFrontend` (`include_velocity=True`, MediaPipe hands + pose + `40` face non-manual cues).
- Zero `NaN` / `Inf` values in normalized temporal features.
- Non-empty gloss targets with zero `<BLANK>` (`id=0`) target pollution.
- **CTC Temporal Alignment Feasibility:** Enforces `T_out = floor((T + 1) / 2) >= len(target_ids)` when `TemporalConvFrontend(subsample=2)` is used (caught synthetically via `ctc_length_too_short` in tests).

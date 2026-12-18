# Phase 4G — Internal Benchmark & Training Readiness Report

**Protocol Name:** **`internal_split_unverified_signers`**  
**Random Seed:** `20261219`  
**Training Readiness Status:** **`READY FOR INTERNAL BENCHMARK TRAINING ONLY`** (Model training **NOT** started yet in this task)  
**Scripts & Artifacts:**  
- Builder: [`scripts/prepare_phase4g_internal_benchmark.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_phase4g_internal_benchmark.py)
- Duplicate Audit JSON: [`data/audits/phase4g_duplicate_audit.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_duplicate_audit.json)
- Split Manifest Summary: [`data/audits/phase4g_internal_split_manifest.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_internal_split_manifest.json)
- Full Feature & CTC Validation JSON: [`data/audits/phase4g_landmark_and_readiness.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_landmark_and_readiness.json)
- External Manifest (`CEDALION_DATA_DIR`): `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json`

---

## 1. Explicit Signer-Identity & Generalization Disclaimer
- **Signer Identities Unknown (`UNKNOWN_SIGNER`):** As verified in [`PHASE4G_SIGNER_QUICK_CHECK.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4G_SIGNER_QUICK_CHECK.md), the official released `ISL_CSLRT_Corpus` lacks per-video `signer_id` labels (`MAPPING_NOT_AVAILABLE`).
- **No Unseen-Signer Generalization Claim:** Under `internal_split_unverified_signers`, **signer leakage between `train`, `val`, and `test` cannot be ruled out**. All accuracy / GER / WER metrics produced on this benchmark must be reported strictly as **closed internal baseline numbers**, never as unseen-signer or clinical performance.
- **Preserved Held-Out Assets:** All `15` held-out INCLUDE Electronics test clips (`0` overlap), pretrained OpenHands SL-GCN weights, original extracted videos, and the running live demo on `127.0.0.1:8767` (`health: ok`) remain untouched.

---

## 2. Exact SHA-256 Duplicate Audit (`5` Pairs Across `687` Videos)
Original files preserved on disk (`0` deletions). Audited all `687` videos (`682` unique SHA-256 hashes, `5` duplicate pairs):
1. **Excluded `4` Conflicting-Label Pairs (`8` files removed from supervised splits until manual verification):**
   - `are you hiding something/MVI_6817.MP4` (`YOU HIDE SOMETHING`) vs `do you need something/something (2).MP4` (`DO YOU NEED SOMETHING`)
   - `do not worry/worry.MP4` (`DO NOT WORRY`) vs `No need to worry dont worry/MVI_6496.MP4` (`NO NEED WORRY DONT WORRY`)
   - `i do not agree/agree.MP4` (`I DONOT AGREE`) vs `i dont agree/MVI_6494.MP4` (`I DONT AGREE`)
   - `now onwards he will never hurt you/never hurt.MP4` (`NOW ONWARDS HE NEVER HURT YOU`) vs `what have you planned for your career/MVI_6499.MP4` (`WHAT HAVE YOU PLAN YOUR CAREER`)
2. **Retained & Split-Locked Same-Label Pair (`1` pair = `2` files):**
   - `i like you i love you/love.MP4` == `i like you i love you/MVI_6814.MP4` (`I LIKE YOU I LOVE YOU`) — grouped strictly by `content_sha256` into a single split (`train`), guaranteeing **`0` cross-split content byte leakage**.
3. **Folder Spelling Normalization (`1` folder):** `which collegeschool are you from` → `which college school are you from` matching `ISL Corpus sign glosses.csv`.

---

## 3. Deterministic Split Distribution (`seed = 20261219`)

| Split | Video Count | Unique Sentence Classes | Cross-Split SHA-256 Overlap | Held-Out INCLUDE Overlap |
|---|---|---|---|---|
| **`train`** | `482` | `99` | `0` | `0` |
| **`val`** | `99` | `98` | `0` | `0` |
| **`test`** | `98` | `98` | `0` | `0` |
| **`excluded` (conflicting duplicates)** | `8` | `8` | Excluded | `0` |
| **Total Audited** | **`687`** (`679` usable) | `101` folders | **`0`** | **`0`** |

*(Exact per-sentence counts across all `101` rows are persisted in [`data/audits/phase4g_internal_split_manifest.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_internal_split_manifest.json).)*

---

## 4. Training Readiness Check (`PASS` for Internal Benchmark)
- **Vocabulary:** `170` total classes (`<BLANK>=0`, `<UNK>=1`, `168` canonical ISL gloss tokens from `SIGN GLOSSES`).
- **CTC Manifest Validation (`validate_ctc_feature_manifest`, `subsample=2`):**
  - `679 / 679` valid `(T, 654)` `.npz` sequences (`0` `NaN`/`Inf`, `0` missing `.npz`, `0` short CTC violations `T_out < target_len`).
- **Resource & Memory Estimate for Planned Stage:**
  - RTX 4050 VRAM free: `5920 MiB` (`0 %` util; live demo unaffected); Disk free: `121.03 GiB`; Available RAM after extraction: `0.93 GiB` (out of `13.70 GiB` total).
  - Recommended safe training budget: `batch_size = 4`, `grad_accum_steps = 4` (effective batch `16`), `num_workers = 0`, `min_free_vram_mb = 1500`, `d_model = 256, num_layers = 4` (`~3–5 s/epoch`, `~3–5 min` for `40` epochs, `< 400 MB` RAM & `< 900 MB` GPU VRAM).

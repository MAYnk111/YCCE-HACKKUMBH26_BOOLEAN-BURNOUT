# Data Split & Signer Leakage Validation Report (Phase 4C.2)

**Manifest Source:** [`ISL_DATASET_MANIFEST.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/ISL_DATASET_MANIFEST.json)  
**Split Validator:** [`src/cedalion/data/splitting.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py)

---

## 1. Current Verified Split Counts on Disk

| Dataset Source | Granularity | `train` on Disk | `val` on Disk | `test` on Disk | Signer Metadata Available? | Signer-Independent Eval Eligible? |
|---|---|---:|---:|---:|---|---|
| **INCLUDE (`Electronics_2of2.zip` subset)** | Isolated | `0` | `0` | **`15`** | **No** (`signer_id=None`) | **No** (unsuitable for signer-independent claims; kept strictly as held-out Phase 4B smoke test) |
| **INCLUDE Clinical Train/Val** | Isolated | `0` | `0` | `0` (held out in GitHub `include_test.txt`) | **No** | **No** |
| **ISL-CSLTR** | Continuous | `0` | `0` | `0` | Metadata states `7` signers (`0` extracted) | Pending manual archive extraction |
| **Own Clinical Recordings** | Both | `0` | `0` | `0` | Protocol mandates `>= 5` (`SIGNER_01..SIGNER_05+`) | Pending collection |

---

## 2. Leakage & Boundary Enforcement Checks

- **`held_out_leakage_count`:** **`0`** (none of the `15` official `test_include.csv` videos appear in any `train` or `val` split).
- **`duplicate_content_groups`:** **`0`** across audited records.
- **INCLUDE Unsuitability Disclosure:** Because AI4Bharat INCLUDE filenames (`MVI_XXXX.MOV`) carry no signer IDs, any random or video-level split of INCLUDE risks same-signer train/test overlap. Therefore INCLUDE clips are designated strictly as auxiliary isolated-sign training/validation or legacy benchmark reference — **never** as proof of signer-independent clinical generalization.
- **Signer-Independent Enforcer (`build_signer_independent_splits`):** Verified via `pytest` to raise `ValueError` whenever `signer_id` is missing or fewer than `3` distinct signers exist, preventing accidental fallback to random video splits once `ISL-CSLTR` or multi-signer clinical data is extracted.

# Clinical Dataset Acquisition & Signer Strategy (Phase 4C.1)

**Workspace Data Root (`CEDALION_DATA_DIR`):** `C:\Users\ADMIN\cedalion_data`  
**Audit Date:** 2026-12-18

---

## 1. Current On-Disk Inventory (Verified)

| Source | Train Clips | Val Clips | Test Clips | Signer IDs Available? | Current Status |
|---|---:|---:|---:|---|---|
| **A. INCLUDE (`include_train` / `val`)** | `0` | `0` | — | **No** (`signer_id=None`, `MVI_XXXX.MOV` only) | Not downloaded |
| **B. INCLUDE (`test_include.csv` Phase 4B)** | `0` | `0` | **`15`** | **No** | **`15` `Electronics_2of2.zip` clips strictly held out under `include/videos/Electronics/`** |
| **C. User-Provided Clinical Recordings** | `0` | `0` | `0` | N/A | Directory empty (`clinical_eval/recordings/`) |
| **D. ISL-CSLTR (`ISL_CSLRT_Corpus.zip`)** | `0` | `0` | `0` | **Yes** (`7` signers per Mendeley metadata; unverified on disk) | Blocked by Mendeley `HTTP 403` Cloudflare challenge |
| **E. New Consented Clinical ISL Recordings** | `0` | `0` | `0` | Protocol ready | Pending collection with qualified ISL signers |

---

## 2. Licensing, Provenance & Ethical Restrictions

- **AI4Bharat INCLUDE / INCLUDE-50:** `CC-BY-4.0`, official Zenodo record `4010759`. Single-stream Zenodo throttling observed at `59.8–326.6 KB/s` (`52.85 GB` full dataset). Official GitHub `train_test_paths/*.txt` must be used (Hugging Face mirror rejected due to `277` train/test duplicates and `47` conflicting labels).
- **ISL-CSLTR (Mendeley):** `CC-BY-4.0`, `8.29 GiB` (`ISL_CSLRT_Corpus.zip`, SHA-256 `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`). Manual authenticated browser download required.
- **New Consented Clinical Recordings:** Requires written informed consent from adult qualified ISL signers permitting non-commercial medical/telehealth research landmark processing; store raw videos strictly outside Git/OneDrive in `CEDALION_DATA_DIR/clinical_eval/` using anonymized signer IDs (`SIGNER_01`, `SIGNER_02`, ...) — no names, faces-in-logs, or PII.
- **No synthetic training substitution:** Synthetic landmark fixtures and Sign Kit animations must **never** be treated as authentic human ISL training samples.

---

## 3. Smallest Practical Acquisition Priority Plan

1. **Preserve Phase 4B Held-Out Test Set:** Never move, copy, or use the `15` downloaded `Electronics_2of2.zip` clips (nor any `test_include.csv` entry) in training or checkpoint selection.
2. **Targeted Clinical-Overlap INCLUDE Subset (Priority 1 — Isolated General Vocabulary):**
   - Instead of downloading `52.85 GB`, use HTTP `Range` extraction (`scripts/download_include_test_subset.py` pattern, adapted for `train` + `val` splits only) across the **`8` clinical-relevant INCLUDE categories**:
     - `Days and Time`: `145` train clips (`Morning`, `Afternoon`, `Evening`, `Night`, `Today`, `Tomorrow`, `Yesterday`, `Hour`, `Week`, `Month`, `Year`)
     - `Pronouns`: `85` train clips (`I`, `YOU`, `HE`, `SHE`, `WE`)
     - `Adjectives`: `74` train clips (`SICK`, `HEALTHY`, `WEAK`, plus `GOOD`/`BAD` after visual clip audit)
     - `People`: `64` train clips (`BABY`, `CHILD`, `MOTHER`, `FATHER`)
     - `Jobs`: `22` train clips (`DOCTOR`, plus `PATIENT` after visual clip audit)
     - `Greetings`: `17` train clips (`THANKYOU`)
     - `Places`: `16` train clips (`HOSPITAL`)
     - `Society`: `11` train clips (`MEDICINE`)
   - **Total:** `434` training clips (plus matching `include_val.txt` clips, `~4.5–5.5 GB` compressed vs `52.85 GB`). Note: INCLUDE alone **still cannot guarantee signer independence** because official metadata lacks signer IDs.
3. **Continuous Sequence Backbone Source (Priority 2 — ISL-CSLTR):**
   - Download `ISL_CSLRT_Corpus.zip` manually in browser into `CEDALION_DATA_DIR/isl_csltr/zips/` and verify SHA-256 via `scripts/prepare_isl_csltr.py`. Unlocks **`7` labelled signers** and `700` multi-sign continuous sentence videos for signer-independent CTC sequence training.
4. **Missing Clinical Glosses & 15-Phrase Evaluation Collection (Priority 3 — New Recordings):**
   - Collect authentic multi-signer recordings for the **`53` missing `CLINICAL_LEXICON` glosses** + **`6` clinically mismatched glosses** (`COLD`, `HARD`, `HIGH`, `LOW`, `FAST`, `SLOW`) + verified **`3` clips** (`GOOD`, `BAD`, `PATIENT`), AND separate multi-signer recordings for **`CLIN-01`..`CLIN-15` (`15` clinical phrases)**.
   - Minimum recommended signer design for valid signer-independent evaluation: **`>= 5` distinct signers** (`3` train signers, `1` validation signer, `1+` strictly held-out test signer, with held-out clinical phrase signers disjoint from training signers whenever clinically evaluated).

---

## 4. Signer Metadata & Split Status (`signer_split_plan.json` Deferred)

- Because **zero** datasets on disk currently contain real videos with verified signer IDs (`INCLUDE` omits signer metadata; `ISL-CSLTR` and `clinical_eval/recordings` have `0` files on disk), **`signer_split_plan.json` is intentionally omitted** rather than fabricated.
- Once multi-signer recordings or `ISL-CSLTR` files exist on disk, run [`cedalion.data.splitting.build_signer_independent_splits()`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/splitting.py) and `check_leakage()` + `detect_content_duplicates()` to lock the disjoint signer partition before Phase 4D training begins.

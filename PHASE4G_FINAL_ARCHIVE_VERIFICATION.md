# Phase 4G — Final ISL-CSLTR Archive Verification Report

**Verdict:** **`VERIFIED`**  
**Verified Archive:** `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus (1).zip` (preserved untouched; zero extraction performed)  
**Branch:** `phase4g-ctc-training`  
**Diagnostic Tool:** [`scripts/diagnose_isl_csltr_zip.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/diagnose_isl_csltr_zip.py) (`1 MiB` streaming buffer, read-only)  
**Machine Output JSON:** [`data/audits/phase4g_final_verified_zip.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_final_verified_zip.json)

---

## 1. Byte Size & SHA-256 Verification

| Check | Expected (Mendeley Metadata) | Actual Measured | Status |
|---|---|---|---|
| **File Exists** | `True` | `True` | **PASS** |
| **Byte Size** | `8,905,822,924` bytes | `8,905,822,924` bytes | **PASS** (`size_match: True`) |
| **SHA-256** | `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686` | `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686` | **PASS** (`hash_match: True`) |

---

## 2. Streaming Decompression & CRC-32 Verification (All Entries)
Every member inside the archive was streamed individually through `zlib` decompression and CRC-32 verification:
- **Total Central Directory Entries:** `22,073`
- **Directory Entries:** `999`
- **File Entries Tested:** `21,074` (all method `8` / `DEFLATE`)
- **Passed Files:** **`21,074`** (`100%`)
- **Failed Files:** **`0`**
- **Errors Recorded:** `{}` (`None`)

---

## 3. Compliance & Live Demo Preservation Check
- Source file `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus (1).zip` was not modified, moved, deleted, or extracted.
- No training was started and no model checkpoints or held-out INCLUDE test clips were touched.
- Live standalone demo at `http://127.0.0.1:8767` confirmed healthy (`GET /api/v1/ai/health` -> `ok`).

---

## 4. Ready Next Step
Archive verification is **100% PASSED**. Ready on your go-ahead to copy cleanly to `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip`, safely extract (`prepare_isl_csltr.py --extract`), run the Phase 4D/4G audit + signer-independent splits, extract CPU landmarks, and train `CedalionCTCTransformer`.

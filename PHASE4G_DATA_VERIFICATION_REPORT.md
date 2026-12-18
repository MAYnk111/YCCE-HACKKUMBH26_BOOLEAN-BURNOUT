# Phase 4G — ISL-CSLTR Data Verification Report

**Branch:** `phase4g-ctc-training`  
**Step 1 & Step 2 Verdict:** **`PASS (VERIFIED & SAFELY EXTRACTED)`**

---

## 1. Step 1 — Safe Copy & Destination Hash Verification
- **Source Archive (Preserved Untouched):** `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus (1).zip` (`8,905,822,924` bytes)
- **Destination Copy:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip` (`copy_sec = 26.75 s`)
- **Destination Size:** `8,905,822,924` bytes (`exact_match: true`)
- **Destination SHA-256:** `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686` (`exact_match: true`)

---

## 2. Step 2 — Safe Extraction Verification
- **Extraction Target:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\raw\` (via `safe_extract_zip()`, Zip-Slip & SHA-256 guarded, `extract_sec = 253.53 s`)
- **Verified Files Unpacked:** **`21,074` / `21,074`** (`100%` match to verified ZIP manifest; `.extraction_complete.json` marker created)
- **Live Demo & Held-Out Assets Untouched:** `15` INCLUDE test clips, OpenHands checkpoint, and `127.0.0.1:8767` untouched.

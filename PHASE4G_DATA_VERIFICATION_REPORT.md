# Phase 4G — ISL-CSLTR Data Verification Report

**Branch:** `phase4g-ctc-training` (branched from `phase4f-realtime-integration` at `3037935`)  
**Verification Verdict:** **FAILED / BLOCKED (`STOP` Triggered Safely)**

---

## 1. Source Archive Verification (`C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus.zip`)

| Check | Expected (Mendeley `mendeley_files.json`) | Actual Measured | Result |
|---|---|---|---|
| **File Exists** | `True` | `True` | PASS |
| **Byte Size** | `8,905,822,924` bytes | `8,905,822,924` bytes | PASS |
| **SHA-256** | `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686` | `b7e1c6583ef11201f3bd9851e6be79e2c5adcab07da8eb5c93d6e75e95eee21d` | **MISMATCH (`STOP`)** |
| **Read-Only `zipfile.testzip()`** | Clean CRC-32 across all entries | `entry_cnt=22073`, **`Error -3 while decompressing data: invalid stored block lengths`** | **CORRUPT STREAM** |

---

## 2. Actions Enforced
- **No Copy Performed:** Following Step 1 & Step 2 rules (*if SHA-256 does not match, STOP; copy if and only if both size and SHA-256 match*), `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus.zip` was **not** copied to `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip`.
- **No Extraction / No Training:** Zero files were unpacked into `raw/`, and no model training or synthetic fallback was triggered.
- **Original Untouched:** `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus.zip` remains untouched on disk.
- **Isolation Preserved:** Existing `15` held-out INCLUDE test clips, pretrained OpenHands weights, and the live server at `127.0.0.1:8767` (`health: ok`) remain untouched.

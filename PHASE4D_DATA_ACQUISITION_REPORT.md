# Phase 4D — Data Acquisition Report (ISL-CSLTR)

**Date:** 2026-12-18  
**Branch:** `aiml` (`base commit 8092089`)  
**Target Storage Outside Repository:** `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\` (plus existing `C:\Users\ADMIN\cedalion_data\isl_csltr\`)

---

## 1. Official Source & Verified Metadata
- **Source URL:** `https://data.mendeley.com/datasets/kcmpdxky7p/1`
- **DOI:** `10.17632/kcmpdxky7p.1` (Version 1, published `2021-01-22`)
- **Licence:** Creative Commons Attribution 4.0 International (`CC BY 4.0`)
- **Official Archive Name:** `ISL_CSLRT_Corpus.zip`
- **Expected Size:** `8,905,822,924` bytes (`~8.29 GiB`)
- **Expected SHA-256 (`mendeley_files.json`):** `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`
- **Official Corpus Scope (per `mendeley_dataset.json`):** `700` annotated videos, `100` spoken sentences, `7` signers (`2` native deaf signers + `4` student volunteers + instructor/corpus signers), `18,863` sentence-level frames, and `1,036` word-level images.

---

## 2. Acquisition Verification & Exact Blocker
- Checked disk directories outside the repository:
  - `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\` — `0` archives present (directory created for Phase 4D).
  - `C:\Users\ADMIN\cedalion_data\isl_csltr\zips\` — `0` archives present (only Mendeley API metadata files `mendeley_dataset.json` and `mendeley_files.json` exist in `metadata/`).
  - `C:\Users\ADMIN\cedalion_data\include\videos\` — contains strictly the `15` held-out Electronics test videos (`Electronics_2of2.zip`); zero overlap with ISL-CSLTR.
- Direct HTTP check against Mendeley public file URL `https://data.mendeley.com/public-files/datasets/kcmpdxky7p/files/c14c8953-be53-4c7a-85d5-5bcd7e79d86e/file_downloaded`:
  - **Result:** `HTTP 403 Forbidden`
  - **Observed Headers:** `server: cloudflare`, `cf_mitigated: challenge`, `cf-ray: a6bea3dd1f729a9c-NAG`
- Executing `python scripts/prepare_isl_csltr.py --extract` cleanly exited with status `1`, refusing to bypass Cloudflare anti-bot challenges or substitute synthetic data.

---

## 3. Manual Browser Download Instructions (When Operator Completes Cloudflare Challenge)
1. Open `https://data.mendeley.com/datasets/kcmpdxky7p/1` in a regular desktop browser and complete Mendeley's Cloudflare human check.
2. Download `ISL_CSLRT_Corpus.zip` (`8.29 GiB`) and place it at:
   `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip`
3. Verify integrity, unpack safely (Zip-Slip protected), audit, and generate signer-independent splits without touching the live demo on port `8767`:
   ```powershell
   $env:PYTHONPATH = "src"
   $env:CEDALION_DATA_DIR = "C:\Users\ADMIN\cedalion_data"
   python scripts/prepare_isl_csltr.py --extract
   ```
4. **Storage Check:** `C:\` currently has `176.55 GiB` free out of `475.44 GiB`, comfortably accommodating the `8.29 GiB` zip, extracted raw videos, and `.npz` landmarks.

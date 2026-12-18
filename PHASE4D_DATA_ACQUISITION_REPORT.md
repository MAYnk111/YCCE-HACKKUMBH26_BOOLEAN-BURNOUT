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

### Attempt A — Direct Mendeley API / Public File URL
- Probing `https://data.mendeley.com/public-files/datasets/kcmpdxky7p/files/c14c8953-be53-4c7a-85d5-5bcd7e79d86e/file_downloaded` returned **`HTTP 403 Forbidden`** (`server: cloudflare`, `cf_mitigated: challenge`, `cf-ray: a6bea3dd1f729a9c-NAG`).

### Attempt B — Manual Browser Container (`C:\Users\ADMIN\OneDrive\Desktop\kcmpdxky7p-1.zip`)
1. Verified source exists and remains preserved untouched: `C:\Users\ADMIN\OneDrive\Desktop\kcmpdxky7p-1.zip`.
2. **Outer Archive Size & SHA-256 Mismatch vs Official File Metadata:**
   - Actual size: `8,905,445,444` bytes (expected `ISL_CSLRT_Corpus.zip`: `8,905,822,924` bytes).
   - Actual outer SHA-256: `d4fb1f9f899f7204b6608da5ffb2b40a44953942f6fbafc33a4e177f8e688f33` (expected `ISL_CSLRT_Corpus.zip` SHA-256: `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`).
   - Inspection (`zipfile.ZipFile.infolist()`) showed `kcmpdxky7p-1.zip` is Mendeley's "Download All" wrapper container holding `1` entry: `ISL_CSLRT_Corpus.zip` (`file_size=8,905,822,924`, `compress_size=8,905,445,186`, `compress_type=8`, `CRC=0xb4ab63ae`).
3. **Stream Integrity Failure on Unpacking Inner Archive (`BLOCKED` — Safe STOP Triggered):**
   - Python `zipfile` halted at byte **`2,961,178,624`** (`~2.76 GiB`) with:
     `zlib.error: Error -3 while decompressing data: invalid stored block lengths`
   - Verification with Windows native `bsdtar` (`tar -xvf`) also failed with exit code `1`:
     `x ISL_CSLRT_Corpus.zip: ZIP decompression failed (-3): Unknown error`
   - Following the strict verification rule (*if size/hash or integrity fails, STOP; do not extract corpus or train*), extraction of `ISL_CSLRT_Corpus.zip` contents was aborted, partial staging output in `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\` was deleted, and `kcmpdxky7p-1.zip` on Desktop was preserved intact.
- **Included Datasets Isolation Verified:** `C:\Users\ADMIN\cedalion_data\include\videos\Electronics` contains only the `15` held-out test videos (`0` overlap).

---

## 3. Recommended Exact Next Action (Clean Individual-File Download)
Mendeley's **"Download All"** button re-wraps `ISL_CSLRT_Corpus.zip` into a dynamic `kcmpdxky7p-1.zip` deflate stream whose compressed payload is corrupted around `2.76 GiB`. Instead:
1. Open `https://data.mendeley.com/datasets/kcmpdxky7p/1` in a desktop browser.
2. In the **Files** table on that page, click the download button directly on the **individual file row `ISL_CSLRT_Corpus.zip`** (`8.91 GB`) rather than **"Download All"**, and save directly to:
   `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip`
3. Re-run hash verification, safe Zip-Slip-checked extraction, audit, and signer-independent split generation (while keeping the live demo on `127.0.0.1:8767` untouched):
   ```powershell
   $env:PYTHONPATH = "src"
   $env:CEDALION_DATA_DIR = "C:\Users\ADMIN\cedalion_data"
   python scripts/prepare_isl_csltr.py --extract
   ```
4. Once `prepare_isl_csltr.py --extract` passes SHA-256 `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`, extract landmarks on CPU (`python scripts/extract_landmarks.py --dataset isl_csltr`), validate CTC features, and launch training separately.
- **Storage & Headroom Check:** `C:\` has `156.87 GiB` free, RAM has `13.70 GiB` total (`2.10 GiB` currently available), and RTX 4050 VRAM has `5443 MiB` free out of `6141 MiB`.

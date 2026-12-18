# Phase 4G — Controlled Single-Stream ISL-CSLTR Download Report

**Status:** **`BLOCKED`** (Cloudflare Anti-Bot Challenge `HTTP 403`)  
**Branch:** `phase4g-ctc-training`  
**Downloader Script:** [`scripts/download_isl_csltr_single_stream.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/download_isl_csltr_single_stream.py)  
**Machine Telemetry:** [`data/audits/phase4g_download_attempt.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_download_attempt.json)

---

## 1. Download Source & Method
- **Official Dataset Page:** `https://data.mendeley.com/datasets/kcmpdxky7p/1`
- **Public Metadata API Verified:** `https://data.mendeley.com/public-api/datasets/kcmpdxky7p/files?folder_id=root&version=1` (`metadata_size_matches = true`, `metadata_sha256_matches = true`)
- **Official Individual File URL:**
  `https://data.mendeley.com/public-files/datasets/kcmpdxky7p/files/c14c8953-be53-4c7a-85d5-5bcd7e79d86e/file_downloaded`
- **Transfer Mode Attempted:** Strictly **single-stream HTTP `GET`** (`single_stream_only = true`, `range_headers_used = false`, `resume_used = false`, `.part` temporary target in `C:\Users\ADMIN\cedalion_data\downloads`).
- **Disk Space Before Attempt:** `148.51 GiB` free on `C:\`.

---

## 2. HTTP Status & Transfer Details
- **HTTP Status:** **`403 Forbidden`**
- **Elapsed Time:** `0.127 s`
- **Observed Headers:**
  - `server: cloudflare`
  - `cf-mitigated: challenge`
  - `cf-ray: a6bfbca3fa7affa3-BOM`
  - `content-type: text/html; charset=UTF-8`
  - `content-length: 5379`
- **Bytes Transferred / Final File Size:** `0` bytes saved to destination (`ISL_CSLRT_Corpus_antigravity.zip` does not exist; no `.part` file left behind).
- **Cloudflare Policy Enforcement:** Stopped immediately on `HTTP 403`; zero challenge bypass or browser-cookie extraction attempted.

---

## 3. Checksum & ZIP Diagnostic Results
- **Expected Size:** `8,905,822,924` bytes
- **Actual File Size at Destination:** Not created (`0` bytes; transfer blocked before binary stream)
- **Expected SHA-256:** `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`
- **Actual SHA-256 at Destination:** Not computed (blocked by HTTP `403` challenge)
- **ZIP Diagnostic (`diagnose_isl_csltr_zip.py`):** Not run (only runs after verified hash match)
- **Preserved State:** Both existing archives untouched, zero extraction, zero training, live demo at `127.0.0.1:8767` untouched.

---

## 4. Permission Request / Next Step
Because automated single-stream HTTP clients are blocked at Cloudflare (`cf-mitigated: challenge`), a user-completed browser challenge is required. We request your permission to proceed via **an interactive browser-based download (single-stream Chrome/Edge with `Parallel downloading` set to `Disabled`, saving directly to `C:\Users\ADMIN\cedalion_data\downloads\ISL_CSLRT_Corpus_antigravity.zip`)** — where you complete Cloudflare's interactive check once in the visible browser window — followed immediately by SHA-256 verification and `diagnose_isl_csltr_zip.py`.

# Phase 4G — Download Reliability & Recovery Plan

**Recommended Method:** **Fresh Single-Stream Browser Download (Parallel/Multi-Connection Downloading Disabled) to a New Filename**, followed by mandatory SHA-256 verification.

---

## 1. Decision Summary: Why Single-Stream Only
- **Segmented Range Downloading (`Rejected`):** `Range: bytes=0-1023` is blocked by Cloudflare (`HTTP 403`, `cf-mitigated: challenge`), meaning `HTTP 206`, `Accept-Ranges`, and strong cross-request `ETag` consistency are **unproven**. Moreover, both failed archives showed exact `~1/3` (`2.968 GB`) and `~2/3` (`5.937 GB`) splice corruption characteristic of 3-connection browser/manager chunk stitching.
- **Resuming Partial Files (`Rejected`):** Must not resume or append to `Desktop\kcmpdxky7p-1.zip` or `Downloads\ISL_CSLRT_Corpus.zip`.
- **Selected Safe Method (`Fresh Single-Stream`):** Disable multi-connection/parallel chunking in the browser (`chrome://flags/#enable-parallel-downloading` or `edge://flags/#enable-parallel-downloading` -> **Disabled**) so the browser opens **one continuous TCP/TLS stream** without splitting at `1/3` / `2/3` offsets, OR check Mendeley author / institutional mirror documentation if the browser connection drops before completion.

---

## 2. Step-by-Step Recovery Procedure (For Operator)
1. **Do not delete** existing files yet until verified, OR save to a brand-new filename:
   `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus_single_stream.zip`
2. Open Chrome or Edge, temporarily set **`Parallel downloading` = `Disabled`** in `chrome://flags/#enable-parallel-downloading` (or `edge://flags/#enable-parallel-downloading`), and relaunch browser.
3. Visit `https://data.mendeley.com/datasets/kcmpdxky7p/1`, click the **individual file download button for `ISL_CSLRT_Corpus.zip`** (not *Download All*), and wait for the single uninterrupted stream to complete (`8,905,822,924` bytes) — **do not pause/resume**.
4. Verify size + SHA-256 **before** touching `cedalion_data`:
   ```powershell
   Get-Item C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus_single_stream.zip | Select-Object Name, Length
   (Get-FileHash C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus_single_stream.zip -Algorithm SHA256).Hash
   ```
   Required output:
   - `Length`: `8905822924`
   - `Hash`: `1A849C89C1D53B7E9CE43DC24F6D4F0AFD95E707BF256FEBC26716782B736686`
5. Optionally run our non-destructive CRC check first:
   ```powershell
   python scripts/diagnose_isl_csltr_zip.py C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus_single_stream.zip
   ```
   Confirm `failed_entries: 0` (`21074 / 21074` passed) BEFORE copying to `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\zips\ISL_CSLRT_Corpus.zip` and running Phase 4G extraction/training.

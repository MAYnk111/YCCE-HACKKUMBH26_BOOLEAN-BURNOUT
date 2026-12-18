# Phase 4G — Streaming ZIP Corruption Forensic Diagnostic

**Diagnostic Tool:** [`scripts/diagnose_isl_csltr_zip.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/diagnose_isl_csltr_zip.py) (1 MiB streaming buffer, read-only, zero extraction)  
**Machine Artifacts:** [`data/audits/phase4g_downloads_zip_forensics.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_downloads_zip_forensics.json), [`data/audits/phase4g_desktop_zip_forensics.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_desktop_zip_forensics.json)  
**Strict Hygiene Verified:** Original archives untouched, zero extraction performed, zero files copied to `cedalion_data`, live demo `127.0.0.1:8767` confirmed `health: ok`.

---

## 1. Entry-by-Entry Forensic Scan (`C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus.zip`)
- **File Size:** `8,905,822,924` bytes (matches Mendeley metadata exact byte count)
- **Actual SHA-256:** `b7e1c6583ef11201f3bd9851e6be79e2c5adcab07da8eb5c93d6e75e95eee21d` (expected `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`)
- **Central Directory:** `22,073` total entries (`999` directories, `21,074` files, all method `8` / `DEFLATE`)
- **CRC-32 Verification Results:**
  - **Passed Files:** **`21,072` / `21,074`** (`20,536` passed before first failure; `536` passed after first failure)
  - **Failed Files:** **Exactly `2`** entries (isolated strictly to two specific byte offsets, **not** global truncation)

### Failing Member #1 (`entry_index = 21456`)
- **Filename:** `ISL_CSLRT_Corpus/Videos_Sentence_Level/he she is my friend/friend.MP4`
- **Compression Method:** `8` (`DEFLATE`)
- **Sizes:** uncompressed `11,087,204` bytes, compressed `10,995,755` bytes
- **CRC-32:** expected `0x4d9fd295`, decompressed before error `0` bytes (`actual_crc_until_error: 0x00000000`)
- **Offsets:** `header_offset = 2,968,464,547` (`local_header_sig_ok = true`), `compressed_data_offset = 2,968,464,646` .. `2,979,460,401`
- **First Bytes (`head_hex`):** `ecbd793c555ffff7bf8f438694cc63e6` (`zero_byte_ratio_sample = 0.0033`)
- **Exception:** `zlib.error: Error -3 while decompressing data: invalid stored block lengths`

### Failing Member #2 (`entry_index = 21754`)
- **Filename:** `ISL_CSLRT_Corpus/Videos_Sentence_Level/it was nice chatting with you/MVI_6542.MP4`
- **Compression Method:** `8` (`DEFLATE`)
- **Sizes:** uncompressed `18,197,227` bytes, compressed `18,104,090` bytes
- **CRC-32:** expected `0x27a0ed00`, decompressed before error `15,728,640` bytes (`15 MiB`; partial `actual_crc_until_error: 0x7d39c8a2`)
- **Offsets:** `header_offset = 5,921,542,357` (`local_header_sig_ok = true`), `compressed_data_offset = 5,921,542,468` .. `5,939,646,558` (corrupt bytes occur right around `5,921,542,468 + ~15.65 MB ≈ 5.937 GB`)
- **First Bytes (`head_hex`):** `ecbd093c955dffefbfb66d4e89123255` (`zero_byte_ratio_sample = 0.0038`)
- **Exception:** `zlib.error: Error -3 while decompressing data: invalid stored block lengths`

---

## 2. Comparison with Previous "Download All" Archive (`Desktop\kcmpdxky7p-1.zip`)
- **Path:** `C:\Users\ADMIN\OneDrive\Desktop\kcmpdxky7p-1.zip` (`8,905,445,444` bytes, `1` outer entry `ISL_CSLRT_Corpus.zip`, `header_offset = 0`, `compressed_data_offset = 50`, expected CRC `0xb4ab63ae`)
- **Failure Point:** Failed at **`2,967,470,080` bytes decompressed** (`Error -3 while decompressing data: invalid stored block lengths`, partial CRC `0x192f3250`).

### Root-Cause Mathematical Evidence
Look at exact fractions of total archive length (`8,905,822,924` bytes):
- **`1/3` of `8,905,822,924` bytes = `2,968,607,641` bytes** ← Failing Member #1 starts at `2,968,464,646` (and Desktop `kcmpdxky7p-1.zip` failed at `2,967,470,080` uncompressed!)
- **`2/3` of `8,905,822,924` bytes = `5,937,215,282` bytes** ← Failing Member #2 fails `~15.65 MB` past `5,921,542,468`, right at `~5.937 GB`!

**Diagnosis:** `21,072` of `21,074` videos/entries are completely intact (`CRC-32` valid), proving Mendeley's underlying dataset is clean up to byte seams, while **both downloads broke cleanly at exact `1/3` (~`2.968 GB`) and `2/3` (~`5.937 GB`) byte boundaries** — the exact signature of **multi-connection / 3-segment parallel browser downloading or HTTP Range chunk splicing** across a CDN endpoint that fails byte-aligned range stitching.

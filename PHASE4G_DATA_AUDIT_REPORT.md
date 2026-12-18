# Phase 4G — ISL-CSLTR Data Audit Report

**Status:** **BLOCKED (Not Executed — Archive Verification Failed)**

- Because `C:\Users\ADMIN\Downloads\ISL_CSLRT_Corpus.zip` failed SHA-256 (`b7e1c6583ef11201f3bd9851e6be79e2c5adcab07da8eb5c93d6e75e95eee21d` != `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`) and read-only `zipfile.testzip()` failed with `zlib Error -3: invalid stored block lengths` (across `22,073` central-directory entries), extraction was blocked safely.
- **Valid Extracted ISL-CSLTR Videos on Disk:** `0`
- **Verified Signers on Disk:** `0`
- **Corrupt Archive Left Isolated:** Not copied into `cedalion_data` and not extracted; `15` held-out INCLUDE test clips remain untouched.

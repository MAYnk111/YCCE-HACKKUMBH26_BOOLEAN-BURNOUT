# Phase 4D — ISL-CSLTR Dataset Audit Report

**Status:** **BLOCKED — CORRUPT OUTER CONTAINER STREAM** (`C:\Users\ADMIN\OneDrive\Desktop\kcmpdxky7p-1.zip` failed zlib/bsdtar `-3` decompression before inner `ISL_CSLRT_Corpus.zip` could pass SHA-256 verification; `0` extracted ISL-CSLTR videos or annotations on disk)  
**Audit Tooling Ready:** [`src/cedalion/ml/phase4d_prep.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/phase4d_prep.py), [`scripts/prepare_isl_csltr.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_isl_csltr.py), [`tests/test_phase4d_training_pipeline.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4d_training_pipeline.py)

---

## 1. Real On-Disk Audit Findings
- **ISL-CSLTR usable video count on disk:** **`0`** (raw zip blocked by Mendeley Cloudflare `HTTP 403`).
- **Word-level image count on disk:** **`0`**.
- **Held-out INCLUDE test videos on disk (`C:\Users\ADMIN\cedalion_data\include\videos\Electronics`):** `15` test clips (`5` non-clinical Electronics classes), verified isolated and excluded from training.

---

## 2. Automated Pre-Training Audit Pipeline Built in Phase 4D
Rather than assuming ISL-CSLTR CSV/XLSX schemas or word-level timestamps exist before seeing the extracted files, `audit_and_split_isl_csltr()` in [`phase4d_prep.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/phase4d_prep.py) inspects the actual unpacked corpus dynamically when `prepare_isl_csltr.py --extract` runs:
1. **Annotation Tables (`.csv`, `.xlsx`, `.xls`):** Extracts column schemas, row counts, and explicitly reports whether timestamp/boundary columns (`start`, `end`, `timestamp`, `time`, `duration`) are present (`has_word_timestamps`) instead of assuming frame-level word alignments exist.
2. **Video Stream Validation:** Runs `validate_video_readable()` (OpenCV decode check, `frame_count`, `fps`, `width x height`) to separate usable clips from missing or corrupt files.
3. **Distribution Summaries:** Computes per-sentence counts (`sentence_distribution`), per-signer counts (`signer_distribution`), duplicate SHA-256 content hashes (`duplicate_hashes`), and word-level image counts (`word_image_count`, `word_image_classes`).
4. **Unit-Tested Schema Verification:** Verified in [`test_phase4d_training_pipeline.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4d_training_pipeline.py) on controlled multi-signer AVI + corrupt stream + PNG + CSV fixtures (`4` usable videos, `1` corrupt clip caught, `1` word image counted, `has_word_timestamps=False`).

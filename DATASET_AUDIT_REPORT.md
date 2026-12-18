# Cedalion (MED-04) — Dataset Audit Report

**Audit Script:** [audit_datasets.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/audit_datasets.py)  
**Machine-Readable Outputs:** [DATASET_METADATA.json](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/DATASET_METADATA.json), [include_class_counts.csv](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/include_class_counts.csv), [include50_class_counts.csv](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/include50_class_counts.csv)

---

## 1. AI4Bharat INCLUDE & INCLUDE-50 Audit

### 1.1 Split & Sample Counts (GitHub Authoritative `train_test_paths/*.txt`)
- **INCLUDE (263 classes, 15 categories):**
  - `train`: `3,127` | `val`: `348` | `test`: `817` → **Total: `4,292` unique `.MOV` video paths**
  - Min samples/class: `4` (`nice`, `thin`) | Max: `25` (`bird`) | Mean: `16.32` | Imbalance ratio: `6.25`
  - Category counts: `Adjectives (791)`, `People (513)`, `Places (399)`, `Home (379)`, `Society (324)`, `Days_and_Time (306)`, `Jobs (225)`, `Colours (222)`, `Clothes (198)`, `Greetings (190)`, `Means_of_Transportation (186)`, `Pronouns (168)`, `Animals (166)`, `Electronics (140)`, `Seasons (85)`.
- **INCLUDE-50 (50 classes):**
  - `train`: `689` | `val`: `77` | `test`: `192` → **Total: `958` unique `.MOV` video paths**
  - Min samples/class: `14` (`cellphone`, `death`, `election`, `monday`, `pen`) | Max: `25` (`bird`) | Mean: `19.16` | Imbalance ratio: `1.79`

### 1.2 Critical Data Quality Finding: Hugging Face Mirror vs. GitHub Splits
Auditing the official `ai4bharat/INCLUDE` Hugging Face parquet files (`5,250` rows total: `3,816` train / `425` val / `1,009` test) uncovered severe mirror corruption that would invalidate evaluations if used naively:
- **Duplicate `video_path` entries:** `969` paths appear multiple times (`1,962` duplicate rows total) because `include_50=True` (`958` rows) and `include_50=False` (`4,292` rows) were concatenated into the same splits.
- **Conflicting / corrupted labels:** `47` `video_path` values are mapped to **two conflicting labels** in the HF parquets (e.g., `Adjectives/2. quiet/MVI_9453.MOV` labeled both `2. quiet` and `Second (Number)`).
- **Severe cross-split leakage in HF mirror:** **`277`** video paths appear in BOTH HF `train` and `test`, **`120`** in BOTH `train` and `val`, and **`27`** in BOTH `val` and `test`.
- **Extension mismatch:** HF lists `698` `.MP4` paths (`605` absent from GitHub's `.MOV`-only lists), while GitHub `train_test_paths` lists `4,292` `.MOV` paths with `0` duplicates.
- **Decision:** Cedalion **rejects** the HF parquet split assignments and uses the **GitHub `train_test_paths/*.txt`** (verified `0` internal duplicates and `0` cross-split overlaps within each benchmark), extracting ground-truth `(parent_category, label)` directly from the directory path (`Category/NN. Label/MVI_XXXX.MOV`).

### 1.3 Signer Metadata & Video Clip Limitations
- **Signer Metadata:** Official INCLUDE / INCLUDE-50 releases do **not** provide signer identifiers (`MVI_XXXX.MOV` filenames reflect sequential camera clip IDs). Therefore, signer-independent evaluation cannot be verified for INCLUDE from metadata alone.
- **Video-Level Metrics (fps, duration, corrupt frames):** Pending raw video extraction from Zenodo (`4010759`, `52.85 GB`, `44` zip files). Resumable MD5-verified downloader implemented in [download_include.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/download_include.py).

---

## 2. ISL-CSLTR Audit
- **Verified via Mendeley Public API:** `ISL_CSLRT_Corpus.zip` (`8,905,822,924` bytes / `8.29 GiB`, SHA-256 `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`, `CC-BY-4.0`).
- **Author-reported corpus scope (not yet independently verified on disk):** `700` sentence-level videos, `18,863` frames, `1,036` word-level images, `100` spoken sentences across `7` signers with signer variants and time boundaries.
- **Current Disk Status:** `0` raw videos on disk because Mendeley's direct file download endpoint returned `HTTP 403` (Cloudflare browser challenge). Verification & extraction script ready in [prepare_isl_csltr.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_isl_csltr.py).

---

## 3. Cross-Dataset Vocabulary Overlap & Clinical Gaps
Computed via [audit_datasets.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/audit_datasets.py):
- **INCLUDE (`263` glosses) vs. Clinical Eval Set (`40` unique glosses):**
  - **Shared (`12` glosses, Jaccard `0.0412`):** `doctor`, `fast`, `good`, `hard`, `high`, `hospital`, `i`, `medicine`, `morning`, `night`, `today`, `yesterday`
  - **Missing from INCLUDE (`28` clinical glosses):** `allergy`, `breathe`, `call`, `chest`, `cough`, `day`, `dizzy`, `eat`, `feel`, `fever`, `finish`, `food`, `have`, `head`, `help`, `my`, `need`, `no`, `not`, `pain`, `please`, `sleep`, `stomach`, `tablet`, `take`, `this`, `three`, `when`
- **INCLUDE-50 (`50` glosses) vs. Clinical Eval Set (`40` glosses):**
  - **Shared (`2` glosses, Jaccard `0.0227`):** `good`, `i`
- **Conclusion:** INCLUDE provides a strong isolated-sign baseline for general ISL and 12 key clinical/time words, **but cannot cover core clinical symptoms (`pain`, `fever`, `cough`, `stomach`, `chest`, `dizzy`, `breathe`) or negation (`no`, `not`)**. ISL-CSLTR and clinical lexicon adaptation (Phases 4–5) are essential.

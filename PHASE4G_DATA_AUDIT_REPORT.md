# Phase 4G — ISL-CSLTR Dataset Audit Report

**Step 3 Verdict:** **`COMPLETE`**  
**Machine Audit Artifact:** [`data/audits/phase4g_isl_csltr_audit.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_isl_csltr_audit.json)

---

## 1. Real On-Disk Corpus Inventory (`C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\raw\ISL_CSLRT_Corpus`)
- **Total Video Files (`Videos_Sentence_Level/`):** **`687`** (paper/description states `700`; `13` clips absent across sparse sentence folders)
  - **`492` `.MP4` (`1920x1080`, `25.0 fps`)** — matching `492` valid rows in `ISL_CSLRT_Corpus details.xlsx` (`1` stray `'>>>\xa0'` row; `0` missing on disk)
  - **`195` `.mp4` (`240x320`, `25.0 fps`)** — absent from `details.xlsx`
  - **OpenCV Decode Health:** **`687 / 687` readable** (`0` unreadable/corrupt streams)
- **Sentence Folders:** **`101`** unique folders (distribution of videos/folder: `1:2`, `3:1`, `6:12`, `7:79`, `8:6`, `9:1`)
- **Annotations & Frame Tables (`corpus_csv_files/`):**
  - `ISL Corpus sign glosses.csv`: `101` rows, columns `['Sentence', 'SIGN GLOSSES']`, `0` nulls (`1` folder spelling discrepancy: folder `which collegeschool are you from` vs CSV `which college school are you from`).
  - `ISL_CSLRT_Corpus details.xlsx`: `493` rows (`492` valid paths + `1` `'>>>\xa0'` marker), columns `['Sentences', 'File location']`.
  - `ISL_CSLRT_Corpus_frame_details.xlsx`: `18,863` rows, columns `['Sentence', 'Frames path']`.
  - `ISL_CSLRT_Corpus_word_details.xlsx`: `1,036` rows, columns `['Word', 'Frames path']`.
  - **Word-Level Timestamps:** **`0`** (`has_word_timestamps: false`).
- **JPG Frame Inventory:** `18,863` sentence-level frames (`Frames_Sentence_Level/`) + `1,036` word-level images (`Frames_Word_Level/`) = `19,899` `.jpg` files across `121` parent image dirs.

---

## 2. Exact Duplicate & Conflicting-Label Videos Found (`5` SHA-256 Duplicate Groups)
Never silently discarded:
1. `are you hiding something\MVI_6817.MP4` == `do you need something\something (2).MP4` *(conflicting sentence labels)*
2. `now onwards he will never hurt you\never hurt.MP4` == `what have you planned for your career\MVI_6499.MP4` *(conflicting sentence labels)*
3. `do not worry\worry.MP4` == `No need to worry dont worry\MVI_6496.MP4` *(duplicate across synonym folders)*
4. `i do not agree\agree.MP4` == `i dont agree\MVI_6494.MP4` *(duplicate across synonym folders)*
5. `i like you i love you\love.MP4` == `i like you i love you\MVI_6814.MP4` *(within-folder exact duplicate)*

---

## 3. Signer Metadata Audit Finding (`CRITICAL BLOCKER FOR STEP 4`)
- **Official `signer_id` distribution per corpus spreadsheets & filenames:** `{"UNKNOWN_SIGNER": 687}` (`0` explicit signer ID columns in any CSV/XLSX table; filenames use patterns like `free (2).MP4`, `MVI_6209.MP4`, `bring water for me (1).MP4` without signer IDs; MP4 headers contain no signer tags).
- Although `Frames_Sentence_Level` has subfolders `'1'..'7'` across `97` sentences (`666` frame folders, missing `4` sentence classes), BGR frame-mean comparisons confirm folders `'3'..'7'` (`1920x1080`) do **not** map consistently to the same person across sentences (`MVI_6209.MP4` matches `'7'` in `are you hiding something` but `'3'`-style framing elsewhere; `'7'` in `bring water for me` is a distinct dark-scene recording). Only `240x320` (`195` clips, 2 native signers) vs `1920x1080` (`492` clips, 5 student volunteers) can be separated by resolution — **insufficient for verified 3+ way individual `train`/`val`/`test` signer-independent splits**.

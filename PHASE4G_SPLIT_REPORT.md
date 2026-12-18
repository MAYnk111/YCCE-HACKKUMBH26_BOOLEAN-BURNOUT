# Phase 4G — Signer-Independent Split Report

**Step 4 Verdict:** **`BLOCKED` (Mandatory Stop Executed — Signer Metadata Insufficient)**

---

## 1. Gate Check Result (`audit_and_split_isl_csltr()`)
- `split_status`: **`"blocked"`**
- `split_reason`: **`"687 usable video(s) lack verified signer_id metadata."`**
- **Observed Signers in Official Metadata:** `0` verified per-video `signer_id` tags across all `4` spreadsheets (`ISL Corpus sign glosses.csv`, `ISL_CSLRT_Corpus details.xlsx`, `ISL_CSLRT_Corpus_frame_details.xlsx`, `ISL_CSLRT_Corpus_word_details.xlsx`), `Videos_Sentence_Level/` filenames, and MP4 container headers.
- **Why Inference from Resolution / Subfolders Was Refused:**
  - Separating `240x320` (`195` videos, 2 native signers) from `1920x1080` (`492` videos, 5 student volunteers) only distinguishes **2 cohorts**, whereas signer-independent `train` / `val` / `test` splitting requires verified signer identities across at least `3` distinct signers (otherwise `val` vs `train` inside the `492` `1920x1080` videos cannot prevent signer overlap).
  - Numbered `Frames_Sentence_Level/{1..7}` folders cover only `97/101` classes (`666` folders vs `687` videos) and do not maintain consistent individual signer identity mappings across sentence folders (`3..7`).
- Per strict Phase 4G rules (*"If signer metadata is insufficient, STOP and report the blocker. Do not use random fallback if signer IDs are missing or unreliable"*), **split generation stopped safely** without fabricating signer labels or falling back to random video splitting. All `15` held-out INCLUDE test clips remain untouched.

---

## 2. How to Unblock Step 4 Safely
1. **Option A (Preferred Scientifically):** Manually verify and review-label per-video `signer_id` (`SIGNER_1..SIGNER_7` / anonymized cohort IDs `S01..S07`) into a reviewed lookup CSV for the `687` extracted videos (while also resolving/dropping the `2` conflicting-label SHA-256 duplicate pairs `MVI_6817.MP4`/`something (2).MP4` and `never hurt.MP4`/`MVI_6499.MP4` plus unifying the `which collegeschool are you from` spelling mismatch).
2. **Option B (Explicit Cohort Split if Only 2-Cohort Validation Desired):** Explicitly authorize using `240x320` (`195` clips, 2 native signers) as a held-out cross-cohort evaluation set while keeping `1920x1080` split strictly with acknowledged within-cohort limitation — **only if explicitly approved**.

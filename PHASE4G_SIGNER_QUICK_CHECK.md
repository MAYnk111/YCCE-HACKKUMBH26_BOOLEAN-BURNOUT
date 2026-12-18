# Phase 4G — Quick Signer Metadata Check (`ISL-CSLTR`)

**Conclusion:** **`MAPPING_NOT_AVAILABLE`**  
**Branch:** `phase4g-ctc-training`  
**Audit Scope:** Strictly read-only inspection of extracted spreadsheets, corpus text, directory structures, Mendeley metadata, and prior project audit docs (`0` videos altered, `0` splits created, `0` landmarks/training started, `127.0.0.1:8767` demo untouched).

---

## 1. Metadata & Documentation Inspected

| Source File | Schema / Scope | Explicit `signer_id` Field? |
|---|---|---|
| `ISL Corpus sign glosses.csv` | `101` rows (`['Sentence', 'SIGN GLOSSES']`, `0` nulls) | **No** |
| `ISL_CSLRT_Corpus details.xlsx` | `493` rows (`['Sentences', 'File location']` — covers `492` `1920x1080` `.MP4`s + `1` `'>>>\xa0'` row; omits `195` `240x320` `.mp4`s) | **No** |
| `ISL_CSLRT_Corpus_frame_details.xlsx` | `18,863` rows (`['Sentence', 'Frames path']`) | **No** |
| `ISL_CSLRT_Corpus_word_details.xlsx` | `1,036` rows (`['Word', 'Frames path']`) | **No** |
| `ISL_CSLRT.txt` & `mendeley_dataset.json` | Text summary citing `7` signers (`2` Navajeevan + `4`/`5` SASTRA volunteers, `100` sentences) without per-file IDs | **No** |

---

## 2. Frame-Folder Numbering Consistency Check (`Frames_Sentence_Level/{sentence}/{1..7}`)
Checked against all extracted directories and sample BGR statistics across multiple sentences:
1. **Incomplete Coverage:** `Frames_Sentence_Level/` contains `666` clip folders across **`97 / 101`** sentence classes (missing `No need to worry dont worry`, `he would be coming today`, `i dont agree`, `now onwards he will never hurt you`), compared to **`687`** videos in `Videos_Sentence_Level/` across all `101` folders.
2. **Globally Inconsistent Numbering (`3..7`):** Across `are you free today`, `are you hiding something`, `bring water for me`, and `can i help you`:
   - Folder `7` in `bring water for me` has mean BGR `(96, 107, 140)` (matching `bring water for me (8).MP4`), whereas folder `7` in `are you hiding something` has mean BGR `(154, 166, 192)` (`MVI_6209.MP4`, matching folder `3`-style framing `(152, 167, 194)` / `(151, 166, 197)` in other sentences).
   - Thus subfolders `3..7` are **per-sentence enumeration indices**, not a globally verified signer ID table.

---

## 3. Existing Project Reports & Author Attribution
- **Prior Reports Checked:** [`DATASET_AUDIT_REPORT.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/DATASET_AUDIT_REPORT.md), [`DATA_SPLIT_STRATEGY.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/DATA_SPLIT_STRATEGY.md), [`PHASE4C_TRAINING_READINESS.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4C_TRAINING_READINESS.md), and [`PHASE4C2_DATA_ACQUISITION.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4C2_DATA_ACQUISITION.md) only quoted Mendeley's high-level description (*"7 signers"*) before the raw ZIP was extracted on disk; zero per-video signer mappings were ever present locally.
- **Authors Who Would Need to Supply Upstream Mapping (`mendeley_dataset.json`):**
  - **Elakkiya R** (`ORCID: 0000-0002-2257-0640`), Shanmugha Arts Science Technology and Research Academy (SASTRA) School of Computing
  - **Natarajan B**, SASTRA School of Computing

---

## 4. Fastest Scientifically Defensible Next Step
Since `MAPPING_NOT_AVAILABLE` in the official release (and we must never invent signer IDs or falsely claim signer independence):
1. **Option 1 (Fastest Self-Contained Scientific Unblock):** Train `CedalionCTCTransformer` internally using explicit non-signer-independent splits of cleaned ISL-CSLTR (`682` deduplicated videos after resolving the `5` SHA-256 duplicate pairs) **explicitly labeled `internal_split_unverified_signers`**, and collect a small **consented multi-signer held-out test set (`>= 2–3` fresh signers outside ISL-CSLTR)** for genuine unseen-signer evaluation — zero false signer-independence claims!
2. **Option 2 (Upstream Metadata Request):** Simultaneously contact **Elakkiya R** (`ORCID: 0000-0002-2257-0640`) / **Natarajan B** requesting their unpublished signer-to-video CSV (`7` signer variants referenced in `ISL_CSLRT.txt`) if available for retrospective signer-independent re-splitting.

# Clinical ISL Recording Collection & Consent Protocol (Phase 4C.2)

**Target Scope:** `53` missing `CLINICAL_LEXICON` glosses + `6` clinically mismatched glosses (`COLD`, `HARD`, `HIGH`, `LOW`, `FAST`, `SLOW`) + `3` visually unverified candidates (`PATIENT`, `GOOD`, `BAD`) + `15` held-out multi-sign phrases (`CLIN-01`..`CLIN-15`).

---

## 1. Signer Cohort & Anonymized Identity Rules

- **Minimum signer count:** **`>= 5` distinct consenting adult ISL signers** (fluent/native deaf signers and certified interpreters preferred).
- **Signer identifiers:** Assign non-identifying IDs strictly in format `SIGNER_01`, `SIGNER_02`, ..., `SIGNER_05+` in metadata/manifests. **Never** store full names, phone numbers, medical records, or raw faces inside Git or application logs.
- **Disjoint evaluation holdout:** At least `1–2` signers (`SIGNER_04`, `SIGNER_05`) must be held out exclusively for validation/test, with **`CLIN-01`..`CLIN-15` continuous phrases recorded by signers strictly unseen during training**.

---

## 2. Ethical Consent & Permitted Use

Each contributor must sign an informed consent record stored outside Git (`CEDALION_DATA_DIR/clinical_eval/manifests/consent_log.csv` with anonymized ID + timestamp + boolean confirmation only):
1. Confirms voluntary adult participation in Indian Sign Language telehealth AI research (`MED-04` hackathon & academic evaluation).
2. Grants permission for local OpenCV/MediaPipe landmark extraction (`(T, 654)` and `(2, T, 27)`) without cloud transmission of raw video frames.
3. Confirms right to withdraw recordings prior to freeze/evaluation.
4. Forbids treating synthetic videos, avatar renders, or mirrored copies as new authentic signer recordings.

---

## 3. Recording Technical Specifications

- **Resolution & FPS:** `>= 1280x720` (prefer `1920x1080`), constant `25–30 fps`, uncompressed/standard `.mp4` or `.mov`.
- **Framing & Lighting:** Upper torso + waist + full arm extension + head clearly visible (`>= 10%` headroom above crown and margin below elbows); even front diffuse lighting avoiding backlighting or strong shadows; plain neutral background.
- **Repetitions & Granularity:**
  - **Isolated vocabulary (`62` target glosses):** `>= 5` natural repetitions per gloss per signer (`>= 25` authentic clips/gloss total across `5` signers), lowering hands to neutral rest between takes so transition endpoints are clean.
  - **Continuous phrases (`CLIN-01`..`CLIN-15`):** `>= 3` continuous repetitions per phrase per signer with natural inter-sign transitions (`0.15–0.40s` natural transition frames preserved, no artificial freeze-cuts).
- **Mandatory Non-Manual Cues:**
  - `NO` / `NOT` / `NEVER` / `NONE`: natural side-to-side head shake synchronized with the negated clause (`head_shake`).
  - `WHEN` / `WHERE` / `WHAT` / `HOW` / `WHY`: brow furrow WH-question posture; polar medical questions (`DOCTOR I HOSPITAL NEED`) use eyebrow raise.
  - `PAIN HIGH` / `BREATHE HARD` / `FAST PLEASE`: natural grimace/brow effort/urgency pacing (never diagnosed medically from face).

---

## 4. Qualified ISL Reviewer Verification Gate

Before any recording enters `"split": "train"|"val"|"test"`:
1. Qualified ISL reviewer checks sign accuracy, dialectal consistency, lexical correctness (`COLD` = illness vs thermal, `HARD` = breathing difficulty vs solid), and non-manual cue fidelity.
2. Reviewer sets `"reviewer_verification_status": "verified_by_isl_reviewer"` and `"consent_status": "signed_research_consent"`. Unverified clips stay excluded (`"rejected"` or `"pending_review"`).
3. Run SHA-256 content duplicate check (`detect_content_duplicates`) + `validate_video_readable` + `extract_video_to_npz` finite check + `check_leakage()`.

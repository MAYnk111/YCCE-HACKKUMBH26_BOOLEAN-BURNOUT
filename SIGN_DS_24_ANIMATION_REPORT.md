# Cedalion — 24-Keyword `sign_ds` ISL Animation Audit & Validation Report

**Branch:** `aiml`  
**Audit Date:** 2026-12-29  
**Source Vocabulary:** `sign_ds_isolated_p1_to_p2.pt` / `kSignDsVocab` (24 exact keywords)  
**Machine-Readable Manifest:** `src/cedalion/signkit/sign_ds_24_manifest.json`  
**API Endpoint:** `GET /api/v1/ai/assistant/isl-24-manifest`

## Executive Summary (Honest Status)
- **Existing Sign-Kit word animations on disk (`external/Sign-Kit/client/src/Animations/Words/`):** `4` (`HOME.js`, `PERSON.js`, `TIME.js`, `YOU.js`).
- **Overlap with the 24 `sign_ds` keywords:** **`0 / 24`**.
- **Verified ISL word animations for the 24 keywords:** **`0 / 24`**.
- **Invented / fabricated handshapes added:** **`0`** (strictly prohibited by project safety rules).
- **Current active fallback:** All 24 keywords cleanly fall back to **A–Z Sign-Kit fingerspelling** (`26/26` letter assets loaded; legacy unverified) via `SignKitAdapter.build_hybrid_isl_plan()`, with subtitles always available.
- **Rig limitation:** Mixamo `xbot.glb` and `ybot.glb` contain 67 skeletal joints and **0 facial morph targets**; non-manual cues (eyebrow raise, head shake, pain expression) are indicated via subtitles only.

## Per-Keyword Validation Table (All 24 Keywords)

| # | Keyword | Animation Asset Filename | Reference Source | Status | Fingerspelling Fallback Required? | Non-Manual Cue |
| :-: | :--- | :--- | :--- | :--- | :-: | :-: |
| 1 | `cold` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 2 | `cough` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 3 | `doctor` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 4 | `fever` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 5 | `food` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 6 | `head` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 7 | `headache` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 8 | `hello` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 9 | `high` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 10 | `low` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 11 | `no` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 12 | `pain` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 13 | `repeat` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 14 | `sleep` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 15 | `sorry` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 16 | `stomach_ache` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 17 | `stop` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 18 | `thank_you` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 19 | `today` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 20 | `tomorrow` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 21 | `vomiting` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 22 | `water` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |
| 23 | `yes` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | Yes |
| 24 | `yesterday` | `null` (not available) | ISLRTC / fluent ISL signer required | Awaiting reference & validation | Yes (A–Z) | No |

## Next Steps to Promote Keywords to Verified Word Animations
1. Author or license genuine ISL keyframe animations matching ISLRTC reference videos for each keyword (confirming handshape, palm orientation, movement, location, and one- vs. two-handed execution).
2. Have a competent/fluent ISL signer review and sign off each animation, especially safety-critical negation (`no`), affirmation (`yes`), and medical terms (`fever`, `pain`, `headache`, `stomach_ache`, `vomiting`).
3. Register the verified `.js` animation file in `Sign-Kit` (`external/Sign-Kit/client/src/Animations/Words/<KEYWORD>.js`) and update `src/cedalion/signkit/sign_ds_24_manifest.json` (`asset_filename`, `isl_verified: true`, `fallback_mode: "word_anim"`).
4. `SignKitAdapter.build_hybrid_isl_plan()` automatically uses the word animation once present and keeps A–Z fingerspelling for all remaining words.

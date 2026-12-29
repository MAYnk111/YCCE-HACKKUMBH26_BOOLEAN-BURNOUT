# Cedalion — 24-Keyword `sign_ds` ISL Avatar Animation Generation Report

**Branch:** `aiml`  
**Generated:** 2026-12-29  
**Pipeline:** `scripts/retarget_sign_ds_to_signkit.py` (MediaPipe Holistic 3D Pose + Both Hands → Anatomically Clamped Mixamo `ybot.glb` Keyframe Phases)  
**Output Directory:** `src/cedalion/signkit/generated_words/` (`24/24` `.js` clips)  
**Manifest:** `src/cedalion/signkit/sign_ds_24_manifest.json`  
**API Endpoint:** `GET /api/v1/ai/assistant/isl-24-manifest`

## Summary
- **Authentic source videos retargeted:** **`24 / 24`** (`0` failed, `0` missing, `0` invented/ASL substitutions).
- **Existing Sign-Kit word assets preserved:** `4` (`HOME`, `PERSON`, `TIME`, `YOU`).
- **A–Z fingerspelling fallback preserved:** Active whenever a word has no clip or when `include_provisional_words=False`.
- **Verification status:** All 24 generated animations are **PROVISIONAL (`isl_verified: false`)** and **require fluent ISL signer review** side-by-side against their original source video before clinical use.
- **Facial / non-manual limitation:** Mixamo `ybot.glb` / `xbot.glb` rigs have 67 skeletal joints and **0 facial morph targets**; non-manual cues (eyebrows, head shake for `no`, pain intensity for `headache`/`pain`/`stomach_ache`/`vomiting`) remain conveyed via subtitles.

## Complete 24-Keyword Mapping & Tracking Table

| # | Keyword | Generated File | Authentic Source Video | Hand Tracking (Valid/Sampled) | Phases | Status |
| :-: | :--- | :--- | :--- | :-: | :-: | :--- |
| 1 | `cold` | `generated_words/COLD.js` | `cold/person 2/cold_p2_left.mp4` | 116 / 198 | 6 | Provisional — needs signer review |
| 2 | `cough` | `generated_words/COUGH.js` | `cough/person 2/cough_p2_left.mp4` | 116 / 217 | 6 | Provisional — needs signer review |
| 3 | `doctor` | `generated_words/DOCTOR.js` | `doctor/person 2/doctor_p2.mp4` | 138 / 212 | 6 | Provisional — needs signer review |
| 4 | `fever` | `generated_words/FEVER.js` | `Fever/person 2/fever_p2_left.mp4` | 123 / 229 | 6 | Provisional — needs signer review |
| 5 | `food` | `generated_words/FOOD.js` | `food/person 2/food_p2.mp4` | 101 / 211 | 6 | Provisional — needs signer review |
| 6 | `head` | `generated_words/HEAD.js` | `head/person 2/head_p2.mp4` | 145 / 240 | 6 | Provisional — needs signer review |
| 7 | `headache` | `generated_words/HEADACHE.js` | `headache/person 2/headache_p2_left.mp4` | 79 / 227 | 6 | Provisional — needs signer review |
| 8 | `hello` | `generated_words/HELLO.js` | `Hello/person 2/hello_p2_right.mp4` | 107 / 187 | 6 | Provisional — needs signer review |
| 9 | `high` | `generated_words/HIGH.js` | `high/person 2/high_p2.mp4` | 145 / 239 | 6 | Provisional — needs signer review |
| 10 | `low` | `generated_words/LOW.js` | `low/person 2/low_p2_left.mp4` | 109 / 196 | 6 | Provisional — needs signer review |
| 11 | `no` | `generated_words/NO.js` | `No/person 2/no_p2_left.mp4` | 138 / 220 | 6 | Provisional — needs signer review |
| 12 | `pain` | `generated_words/PAIN.js` | `pain/person 2/pain_p2_left.mp4` | 103 / 188 | 6 | Provisional — needs signer review |
| 13 | `repeat` | `generated_words/REPEAT.js` | `Repeat/person 2/repeat_p2_left.mp4` | 108 / 203 | 6 | Provisional — needs signer review |
| 14 | `sleep` | `generated_words/SLEEP.js` | `sleep/person 2/sleep_p2.mp4` | 109 / 196 | 6 | Provisional — needs signer review |
| 15 | `sorry` | `generated_words/SORRY.js` | `Sorry/person 2/sorry_p2-right.mp4` | 159 / 240 | 6 | Provisional — needs signer review |
| 16 | `stomach_ache` | `generated_words/STOMACH_ACHE.js` | `stomach ache/person 2/stomachache_p2.mp4` | 165 / 240 | 6 | Provisional — needs signer review |
| 17 | `stop` | `generated_words/STOP.js` | `Stop/person 2/stop_p2.mp4` | 102 / 181 | 6 | Provisional — needs signer review |
| 18 | `thank_you` | `generated_words/THANK_YOU.js` | `Thank You/person 2/thankyou_p2_left.mp4` | 119 / 198 | 6 | Provisional — needs signer review |
| 19 | `today` | `generated_words/TODAY.js` | `today/person 2/today_p2_left.mp4` | 110 / 193 | 6 | Provisional — needs signer review |
| 20 | `tomorrow` | `generated_words/TOMORROW.js` | `tomorrow/person 2/tomorrow_p2_left.mp4` | 76 / 149 | 6 | Provisional — needs signer review |
| 21 | `vomiting` | `generated_words/VOMITING.js` | `vomiting/person 2/vomit_p2.mp4` | 77 / 155 | 6 | Provisional — needs signer review |
| 22 | `water` | `generated_words/WATER.js` | `water/person 2/water_p2.mp4` | 80 / 149 | 6 | Provisional — needs signer review |
| 23 | `yes` | `generated_words/YES.js` | `Yes/person 2/yes_p2_left.mp4` | 133 / 225 | 6 | Provisional — needs signer review |
| 24 | `yesterday` | `generated_words/YESTERDAY.js` | `yesterday/person 2/yesterday_p2_left.mp4` | 66 / 127 | 6 | Provisional — needs signer review |

## All 24 Require Fluent ISL Signer Review
Automated extraction and retargeting completed cleanly (`24/24`), and every clip preserves the exact source video reference. However, automated 2D→3D monocular retargeting onto a 0-morph Mixamo rig can introduce depth/orientation artifacts (especially on fine finger contacts like `fever`, `headache`, `no`, `yes`, and `stomach_ache`). Every clip remains flagged `isl_verified: false` until reviewed side-by-side by a competent ISL signer.

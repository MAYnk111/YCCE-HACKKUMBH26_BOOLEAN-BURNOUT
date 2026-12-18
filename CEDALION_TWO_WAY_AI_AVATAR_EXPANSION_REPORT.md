# CEDALION — TWO-WAY AI & 3D ISL AVATAR EXPANSION REPORT

**Date:** 2026-12-19  
**Branch:** `phase4g-ctc-training` (HEAD `5d27593`, uncommitted changes preserved, zero commits/pushes)  
**Active Recognition Baseline:** OpenHands SL-GCN (`openhands_slgcn`, unchanged)  
**Experimental Models:** Cedalion CTC Transformer & TCN-BiGRU (Mentoring-comparison-only; disabled in clinical sessions)  
**Live Demo Integrity:** `127.0.0.1:8767` (`task-1311`) verified healthy before (`[200, 126]`) and after (`[200, 126]`) without restart or modification.

### Status Key
`PASS` | `FAIL` | `PARTIAL` | `NOT TESTED` | `PENDING APPROVAL` | `BLOCKED`

---

## 1. Existing Functionality Preserved (`PASS`)
All prior capabilities remain intact and backward-compatible:
- Three-model comparison inside [`patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html) (`#chk-compare-all`) and [`model_comparison.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/model_comparison.py) (`113` held-out test clips indexed; sequential GPU evaluation; isolated from `ConsultationHub` clinical history).
- Checkpoints unchanged (`phase4g_internal_ctc/best.pt` epoch 13 & `phase4g_internal_ctc_v2/best.pt` epoch 28).
- `DEF-01` (negative imperative check in `text_to_isl.py`), `DEF-02` (`valid_hand_frames` & `unconfirmed_candidate` consistency), and `DEF-03` (`doctor.html` DOM `textContent`) fixes preserved and tested.
- Patient/Doctor live WebSockets, Faster-Whisper `base.en` STT, Sign-Kit `ybot.glb`/`xbot.glb` playback (`HOME`, `PERSON`, `TIME`, `YOU`, `A`–`Z`), and Phase 4J.1 metadata/full-skeleton reset all preserved.

---

## 2. Milestone Status Overview

| Milestone | Scope Summary | Status | Blocking / Pending Factors |
| --- | --- | --- | --- |
| **Milestone A** — Mentoring AI & Two-Way Explanations | Model cards, pipeline flows, actual benchmark distinctions, & two-way diagrams added inside [`patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html#L190-L265) (`#understand-ai-section`). | **PASS** | None (software & documentation complete). |
| **Milestone B** — Avatar & Vocabulary Audit | Structured `60`-item `10`-category expansion catalog built in [`vocabulary_expansion.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/vocabulary_expansion.py) + `/api/v1/ai/demo/mentoring/vocabulary-plan` + UI drawer (`#vocab-rig-audit-box`). | **PASS** (Audit) / **BLOCKED** (Licensing & Expert Sign-Off) | Sign-Kit repo has `0` `LICENSE` files; Mixamo GLBs lack morph targets; certified Deaf ISL expert review pending. |
| **Milestone C** — Non-Blocked Avatar Playback Improvements | Live speed/pause sliders (`#pat-speed-range`, `#pat-pause-range`), Animation Coverage readout (`#anim-coverage-banner`, `#preview-coverage`), opt-in A–Z fingerspelling endpoint (`/signkit/fingerspell`) + UI button, `<video>` playback preview in Demo A (`/mentoring/clip-video`), and Demo B presets in [`doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html). | **PASS** (Software & Node JS) / **PENDING HARDWARE** (Browser GPU render) | No facial morph synthesis added (`0` morph targets on `xbot`/`ybot`). |
| **Milestone D** — New Authentic Clinical ISL Animations | `60`-sign prioritized clinical vocabulary table documented across 10 categories; `0` new unvalidated signs added. | **BLOCKED / PENDING APPROVAL** | Requires confirmed open asset licensing, morph-capable GLB rig, native signer capture, and qualified ISL expert validation. |

---

## 3. Understand Cedalion's AI Models (Added to Mentoring Demo UI — Milestone A)

Added inside expandable `<details id="understand-ai-section">` in [`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html):

### 3.1 OpenHands SL-GCN (**Active Baseline**)
- **Visual Pipeline:** Patient Video -> MediaPipe Holistic -> `75 -> 27` Normalized Body/Hand Keypoints (`native T`) -> Spatial Graph Convolution + Temporal Graph Convolution -> `263` INCLUDE Class Logits -> Confidence & Uncertainty Gate -> Recognized Gloss.
- **Actual Benchmarks:** `13 / 15` (`86.67%` Top-1, `100%` Top-3) across `5` `Electronics` classes (Phase 4B smoke eval). On held-out mentoring runs (`127.0.0.1:18769`), `MVI_5400.MOV` predicted `['LAPTOP']` (`100.0%`, `53.96 ms` warm), whereas `MVI_9120.MP4` (`RADIO`) mispredicted `['SHIRT']` (`79.43%`), and OOD continuous `ISL-CSLTR` clips yielded high-confidence wrong isolated predictions (`86.98%` `TRAINTICKET` on `"i am hungry"`, `99.51%` `GRANDMOTHER` on `"what is your phone number"`).
- **Limitation:** Isolated single-sign baseline (`263` INCLUDE classes); **NOT** continuous ISL translation.

### 3.2 Cedalion CTC Transformer (**Experimental — Disabled in Clinical Sessions**)
- **Visual Pipeline:** `(T, 654)` Temporal + Velocity Landmarks -> `TemporalConvFrontend` (`stride=2`, `d_model=256`) -> `SinusoidalPositionalEncoding` -> `4`-Layer `TransformerEncoder` (`nhead=4`, `ff=512`, `norm_first=True`) -> `ctc_head` (`170` classes incl. `<BLANK>=0`, `<UNK>=1`) -> Greedy CTC Decode (`smooth_kernel=1`).
- **Actual Benchmarks & Limits:** Internal `ISL-CSLTR` `test` split (`n=98`, `internal_split_unverified_signers`): `GER = 0.8017`, `SER = 0.9592` (`4/98` exact), `191/193` spikes at clip edges, `Macro F1 = 0.1039`. In mentoring runs, predicted `['YOU', 'ME']` (`39.56%`, `92.86% <BLANK>`, `7.82 ms`) on `MVI_5400.MOV`, `['I', 'YOU']` (`41.99%`, `96.0% <BLANK>`) on `"i am hungry"`. Suffers severe boundary collapse, overfitting, and unknown signer leakage.

### 3.3 TCN-BiGRU (**Experimental — Disabled in Clinical Sessions**)
- **Visual Pipeline:** `(T, 654)` Temporal + Velocity Landmarks -> `TemporalConvFrontend` (`stride=2`, `d_model=256`) -> `2`-Layer Bidirectional `GRU` (`hidden=128x2`) + `LayerNorm` -> `ctc_head` (`170` classes) -> Greedy CTC Decode.
- **Actual Benchmarks & Limits:** Internal `test`: `GER = 0.7931`, `SER = 0.9694` (`3/98` exact), `Macro F1 = 0.0534`, `235/236` boundary-collapsed spikes. In mentoring runs, achieved exact match `['I', 'HUNGRY']` (`49.30%`, `96.0% <BLANK>`, `8.38 ms`) on `i am hungry (6).MP4`, `['WHAT', 'YOU']` (`45.01%`, `95.95% <BLANK>`, `GER=0.75`) on `what is your phone number (1).MP4`, and `['YOU', 'WITH', 'OUTSIDE']` (`10.07%`, `89.29% <BLANK>`) on `MVI_5400.MOV`. Fails on rare lexical classes and unseen signers.

### 3.4 Why Metrics Must Not Be Conflated
OpenHands reports *single-class softmax Top-1/Top-3* on segmented signs; CTC models score *sequence alignment edit distance (`GER`/`SER`) and frame `<BLANK>` argmax density*. Comparing OpenHands' `86.67%` 5-class isolated score directly against CTC's `20%` exact/token sequence score on 101 multi-sign sentences is scientifically invalid.

---

## 4. Two-Way System Visual Architecture (Rendered in UI — Milestone A)

- **Patient -> Doctor Diagram (`#diagram-patient-to-doctor`):** Patient Webcam/Video -> MediaPipe Holistic (`33` pose + `21x2` hands + face) -> Active **OpenHands SL-GCN** (or Mentoring Compare Mode branching sequentially to CTC Transformer & TCN-BiGRU isolated from clinical delivery) -> Uncertainty/Confirmation Gate -> Clinical English / Subtitles -> Doctor Dashboard.
- **Doctor -> Patient Diagram (`#diagram-doctor-to-patient`):** Doctor Mic OR Typed Text -> **Faster-Whisper `base.en`** *(explicitly skipped when Doctor types)* -> Editable English Transcript -> **`TextToISLConverter`** *(rule/SOV heuristic software component, NOT trained neural MT & NOT clinically fluent)* -> Sign-Kit Registry (`4` unverified words + `26` alphabets) -> 3D Avatar + High-Contrast Caption Fallback.

---

## 5. Current Animation Inventory, Rig Limitations & Expansion Plan (Milestone B & D)

### 5.1 Verified Current Inventory
- **Word Animations (`4`):** `HOME`, `PERSON`, `TIME`, `YOU` (`1 / 89` = `1.1%` overlap with `CLINICAL_LEXICON`; `0 / 40` overlap with `phrases_manifest.json`).
- **Alphabet Animations (`26`):** `A`–`Z` (`signkit:alphabet:{A..Z}`; `23` bimanual, `3` right-hand `C`/`L`/`V`). Verified via `POST /api/v1/ai/signkit/fingerspell` (`"ABCDEFGHIJKLMNOPQRSTUVWXYZ"` -> `26/26` steps). **Not counted as clinical vocabulary signs.**
- **Caption Fallback Coverage:** Currently covers **`88 / 89` (`98.9%`)** of `CLINICAL_LEXICON` word signs and all unmatched clinical/dosage/numeric words (`fallback_mode="caption_and_clarification"`).

### 5.2 Clinical Vocabulary Expansion Proposal (`60` Priority Signs, 10 Categories)
Implemented in [`src/cedalion/signkit/vocabulary_expansion.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/vocabulary_expansion.py) (`GET /api/v1/ai/demo/mentoring/vocabulary-plan`):
- **Categories (10):** `Patient and people` (`6`), `Body parts` (`7`), `Symptoms` (`7`), `Pain and severity` (`6`, replacing spatial `HIGH`/`LOW` mismatches with `MILD`/`SEVERE`), `Time and duration` (`7`), `Medicine and dosage` (`6`), `Medical instructions` (`7`), `Questions and answers` (`5`), `Emergency communication` (`4`, excluding `FAST` velocity mismatch), `Negation and warning concepts` (`5`).
- **Approval & New Signs Integrated:** **`0`** new ISL animations created or integrated (`isl_expert_approved_count = 0`; `status = "blocked_needs_expert_and_asset"` on `58` missing signs, `"unverified_external"` on `YOU`/`TIME`).
- **Rig Limitations & Future Morph Plan:** Both `ybot.glb` (`2,233,440 B`) and `xbot.glb` (`2,233,444 B`) contain `67` Mixamo joints and **`0` facial morph targets / eyebrow / jaw / lip / eyelid bones**. Future Phase 4J.3 expansion requires migrating to an **open-license (`CC0`/`CC-BY`) Blender glTF 2.0 avatar** supporting ARKit/FACS facial blendshapes (`browInnerUp`, `browDownLeft/Right`, `eyeSquintLeft/Right`, `jawOpen`, `mouth*`) driven concurrently alongside hand/arm channels via `THREE.AnimationMixer`.
- **Licensing Status:** `external/Sign-Kit` has **0 `LICENSE` files** (`UNSPECIFIED_DEFAULT_COPYRIGHT`), and bundled Mixamo models prohibit standalone asset redistribution. Permission or clean replacement is required before Phase 4K deployment.

---

## 6. Demo B Clinical Sentence & Coverage Results (`127.0.0.1:18769`)

| Demo B Realistic Sentence | Generated `isl_glosses` | `mapped_asset_count` (Sign-Kit Unverified) | `expert_validated_animated_count` | Animation Coverage | Caption-Only Glosses (`missing_glosses`) |
| --- | --- | --- | --- | --- | --- |
| `"You have time at home"` | `['YOU', 'TIME', 'AT', 'HOME']` | `3 / 4` (`YOU, TIME, HOME`) | `0 / 4` | `75.0%` | `['AT']` |
| `"Do not take 500 mg tablet for 3 days"` | `['500', 'MG', 'TABLET', '3', 'DAY', 'TAKE', 'NOT']` | `0 / 7` | `0 / 7` | `0.0%` | All `7` (dosage + `NOT` negation + `head_shake` cue preserved) |
| `"When should you eat food and wait?"` | `['YOU', 'SHOULD', 'FOOD', 'AND', 'EAT', 'WAIT', 'WHEN']` | `1 / 7` (`YOU`) | `0 / 7` | `14.29%` | `6` (`SHOULD, FOOD, AND, EAT, WAIT, WHEN`) + WH cue |

---

## 7. Test Results, Remaining Defects & Hardware Status

| Check | Exact Result | Status |
| --- | --- | --- |
| Complete `pytest` Suite (`$env:PYTHONPATH='src'; python -m pytest -q`) | **`114 passed, 0 failed, 0 skipped, 10 warnings in 81.26s`** (`7/7` in `test_mentoring_model_comparison.py`, `11/11` in `test_signkit_integration.py`) | **PASS** |
| Frontend JS & DOM Integrity (`check_frontend.py`, `node --check`) | `patient.html`: `exit=0` (`63` IDs, `missing=[]`); `player.html`: `exit=0` (`30` IDs, `missing=[]`); `doctor.html`: `exit=0` (`31` IDs, `missing=[]`) | **PASS** |
| Isolated `127.0.0.1:18769` API Probe (`verify_phase4j_exp_18769.py`) | `/mentoring/vocabulary-plan` (`200`, `60` proposed items / `10` categories), `/mentoring/clip-video` (`200`, `8.33 MB`), `/signkit/fingerspell` (`200`, `8` steps), Demo B plans (`200`), `18769` freed cleanly | **PASS** |
| Live Demo (`127.0.0.1:8767`, `task-1311`) | `[200, 126]` before and after; completely untouched | **PASS** |
| Real Webcam, Mic, Browser WebGL GPU Visual Check & Two-Machine LAN | Deferred per Phase 4I (headless verification only) | **PENDING HARDWARE** |
| Authentic Clinical Sign Expansion & Morph Rig Integration (Milestone D) | Blocked on CC0/CC-BY avatar/clip licensing, native signer recording & qualified ISL expert validation | **BLOCKED / PENDING APPROVAL** |

### Remaining Non-Critical Engineering Items
- `tests/conftest.py` still inherits outer `CEDALION_DATA_DIR` if exported globally during `pytest`.
- `RealtimeBridgeManager` runs synchronous MediaPipe extraction & OpenHands calls inside `_mp_lock` on the asyncio thread (safe for 1:1 hackathon demo, refactorable to `asyncio.to_thread` later).
- Live interactive Chrome WebGL visual verification and physical mic/webcam runs remain scheduled under [`PHASE4I_HARDWARE_VALIDATION_PLAN.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4I_HARDWARE_VALIDATION_PLAN.md).

---

## 8. Next Recommended Milestones (Awaiting Explicit Approval)
1. **Hardware Validation Gate:** Execute physical webcam/microphone/WebGL visual verification on isolated server per `PHASE4I_HARDWARE_VALIDATION_PLAN.md`.
2. **Licensing & Rig Decision (Approval Required):** Confirm Sign-Kit replacement with an open-license (`CC0`/`CC-BY`) Blender/Mixamo morph-capable glTF 2.0 avatar (Phase 4J.3) and approve a qualified ISL linguist / Deaf signer recording pipeline for Tier-1 clinical glosses (`PAIN`, `FEVER`, `BREATHE`, `MEDICINE`, `TABLET`, `NO`, `NOT`, `HELP`, `HOSPITAL`, `ALLERGY`, `CHEST`, `HEAD`, `STOMACH`) (Phase 4J.4).
3. **Rule Grammar Refinement (`Phase 4J.2`):** Clean up `TextToISLConverter` multi-clause scoping and English preposition (`AT`, `IN`, `ON`, `SHOULD`, `AND`) filtering with ISL linguist review.

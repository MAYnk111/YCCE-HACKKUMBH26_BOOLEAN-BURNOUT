# CEDALION — MENTORING ALL-MODELS COMPARISON REPORT

**Date:** 2026-12-19  
**Branch:** `phase4g-ctc-training` (HEAD `5d27593`, uncommitted changes preserved)  
**Active Baseline Recognizer:** OpenHands SL-GCN (`openhands_slgcn`, unchanged)  
**Experimental CTC Models in Live Patient Sessions:** **Disabled** (`cedalion_ctc_trained: false` in active runtime; loaded lazily **only** when mentoring comparison endpoints are invoked)  
**Live Demo Preservation:** `127.0.0.1:8767` (`task-1311`) verified healthy before (`[200, 126]`) and after (`[200, 126]`) without modification or restart.

---

## 1. Architecture & Existing Demo Integration Summary

All three recognition models are integrated cleanly into the existing mentoring patient interface ([`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html)) rather than a separate comparison application:

1. **Mentoring Toggle (`#chk-compare-all` — "Compare All Recognition Models (Mentoring Only)"):**
   - **Default (`unchecked`):** Webcam capture, video upload, and live streaming invoke only OpenHands SL-GCN (`/api/v1/ai/recognize/video` and `ws_consultation_room`). Experimental checkpoints are never loaded or executed.
   - **When Checked:** Captures one webcam/uploaded video ONCE (or selects an existing held-out test clip from read-only manifests), extracts landmarks in a single OpenCV + MediaPipe Holistic pass (`extract_video_landmarks_once`), and runs all three models **sequentially** on the same extracted `RawLandmarkSequence`:
     - **OpenHands SL-GCN:** `75 -> 27` keypoints, native temporal length `T`, `263` INCLUDE classes (`CUDA`/Worker).
     - **Cedalion CTC Transformer:** `(1, T, 654)` temporal + velocity features, `stride=2`, `170` vocab (`phase4g_internal_ctc/best.pt`).
     - **TCN-BiGRU:** same `(1, T, 654)` tensor, `stride=2`, `170` vocab (`phase4g_internal_ctc_v2/best.pt`).
2. **Result Panels & Clinical Pipeline Isolation:**
   - Three model result panels (`#compare-cards-grid`) + Combined Comparison Summary (`#compare-summary`) render directly below `#recog-card` inside [`patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html) using safe DOM text nodes (`document.createTextNode` / `.textContent`).
   - Only `openhands_clinical_payload` (from OpenHands SL-GCN) can pass into clinical card/broadcast flows; **Transformer & TCN-BiGRU predictions never enter `ConsultationHub`, `doctor.html`, or patient clinical history**.
3. **Backend Modules & Routes Created/Updated:**
   - [`src/cedalion/ml/model_comparison.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/model_comparison.py) (`ModelComparisonService`, `extract_video_landmarks_once`, sequential inference, `blank_ratio`, Levenshtein GER/SER alignment, pairwise agreement, missing/incompatible checkpoint fallback).
   - [`src/cedalion/api/deps.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/deps.py) (attaches `model_comparison: ModelComparisonService` without loading CTC weights at startup).
   - [`src/cedalion/api/v1/demo.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/demo.py):
     - `GET /api/v1/ai/demo/mentoring/models-status`
     - `POST /api/v1/ai/demo/mentoring/compare-models/video`
     - `POST /api/v1/ai/demo/mentoring/compare-models/test-clip`

---

## 2. Model Availability & Checkpoint Verification

Verified against actual checkpoints on `C:\Users\ADMIN\cedalion_data` and validated with unit tests for missing/corrupt checkpoints:

| Model | Role | Checkpoint Location | Verified Details | Loading Status |
| --- | --- | --- | --- | --- |
| **OpenHands SL-GCN** | Active Baseline | `C:\Users\ADMIN\cedalion_data\models\openhands\include_slgcn` | `263` INCLUDE classes, native-`T`, isolated worker | **Available (`CUDA`/Worker)** |
| **Cedalion CTC Transformer** | Experimental | `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc\best.pt` | `arch='transformer'`, `input_dim=654`, `num_classes=170`, `epoch=13`, `val_loss=3.2665`, `temporal_subsample=2` | **Available (`CUDA`, Mentoring Lazy Load)** |
| **TCN-BiGRU** | Experimental | `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc_v2\best.pt` | `arch='bigru'`, `input_dim=654`, `num_classes=170`, `epoch=28`, `val_loss=3.1334`, `temporal_subsample=2` | **Available (`CUDA`, Mentoring Lazy Load)** |

- **Missing / Incompatible Handling Verified:** Tested via `test_model_comparison_handles_missing_and_incompatible_checkpoints` — nonexistent files or mismatched `arch`/`input_dim=128` return **`"Unavailable — checkpoint missing/incompatible"`** without crashing or substituting OpenHands output.
- **Held-Out Test Clip Catalog (`GET /mentoring/models-status`):** Indexed **`113`** local held-out test clips (`15` `include` + `98` `isl_csltr` `test` split) read-only directly from existing manifests, preserving the mandatory **`internal_split_unverified_signers`** disclosure.

---

## 3. Actual Multi-Model Comparison Outputs (`127.0.0.1:18769`)

Evaluated on the isolated port `18769` server (`CEDALION_RECOGNIZER_BACKEND=openhands_slgcn`, `CEDALION_DEVICE=cuda`) using single-pass MediaPipe extraction followed by sequential 3-model inference:

### Run 1 — Held-Out INCLUDE Clip: `include::Electronics/60. Radio/MVI_9120.MP4`
* **Frames / Valid Hands:** `55` frames / `38` valid hands | **Ground Truth:** `['RADIO']` (`held_out_include_test_subset`)
* **OpenHands SL-GCN:** `['SHIRT']` | Conf: `79.43%` | Latency: `14,170.62 ms` *(first-call cold worker spawn)* | `GER=1.0`, `SER=1.0`, `Exact=False`
* **Cedalion CTC Transformer:** `['YOU', 'WELCOME']` | Conf: `40.49%` | Blank Ratio: `92.86%` | Latency: `358.93 ms` *(cold CUDA warmup)* | `GER=2.0`, `SER=1.0`, `Exact=False`
* **TCN-BiGRU:** `['WEAR', 'SHIRT']` | Conf: `10.63%` | Blank Ratio: `92.86%` | Latency: `74.83 ms` *(cold warmup)* | `GER=2.0`, `SER=1.0`, `Exact=False`
* **Agreement:** `0` agreeing pairs (`all_available_agree=False`); fastest `TCN-BiGRU (74.83 ms)`, slowest cold `OpenHands SL-GCN (14,170.62 ms)`.

### Run 2 — Held-Out ISL-CSLTR Clip: `isl_csltr:i am hungry/i am hungry   (6).MP4`
* **Frames / Valid Hands:** `100` frames / `66` valid hands | **Ground Truth:** `['I', 'HUNGRY']` (`internal_split_unverified_signers`)
* **OpenHands SL-GCN:** `['TRAINTICKET']` | Conf: `86.98%` | Latency: `55.18 ms` (warm) | `GER=1.0`, `SER=1.0`, `Exact=False` *(continuous clip outside INCLUDE domain — demonstrates high-confidence wrong prediction risk on OOD continuous video)*
* **Cedalion CTC Transformer:** `['I', 'YOU']` | Conf: `41.99%` | Blank Ratio: `96.00%` | Latency: `8.04 ms` | `GER=0.5`, `SER=1.0`, `Exact=False`
* **TCN-BiGRU:** **`['I', 'HUNGRY']`** | Conf: `49.30%` | Blank Ratio: `96.00%` | Latency: `8.38 ms` | **`GER=0.0`, `SER=0.0`, `Exact=True`**
* **Agreement:** All pairs differed (`TRAINTICKET` vs `I YOU` vs `I HUNGRY`); fastest `Cedalion CTC Transformer (8.04 ms)`, total comparison `76.39 ms`.

### Run 3 — Held-Out ISL-CSLTR Clip: `isl_csltr:what is your phone number/what is your phone number (1).MP4`
* **Frames / Valid Hands:** `147` frames / `112` valid hands | **Ground Truth:** `['WHAT', 'YOUR', 'PHONE', 'NUMBER']` (`internal_split_unverified_signers`)
* **OpenHands SL-GCN:** `['GRANDMOTHER']` | Conf: `99.51%` | Latency: `133.86 ms` | `GER=1.0`, `SER=1.0`, `Exact=False`
* **Cedalion CTC Transformer:** `['HOW', 'YOU']` | Conf: `37.59%` | Blank Ratio: `97.30%` | Latency: `10.55 ms` | `GER=1.0`, `SER=1.0`, `Exact=False`
* **TCN-BiGRU:** `['WHAT', 'YOU']` | Conf: `45.01%` | Blank Ratio: `95.95%` | Latency: `22.02 ms` | `GER=0.75`, `SER=1.0`, `Exact=False`
* **Agreement:** None agreed; fastest `Cedalion CTC Transformer (10.55 ms)`, total `175.01 ms`.

### Run 4 — Single Video Upload Simulation (`POST /mentoring/compare-models/video`): `MVI_5400.MOV`
* **Frames / Valid Hands:** `55` frames / `53` valid hands | **Ground Truth:** `None` (unlabelled upload path)
* **OpenHands SL-GCN:** **`['LAPTOP']`** | Conf: `100.0%` (`1.0`) | Latency: `53.96 ms`
* **Cedalion CTC Transformer:** `['YOU', 'ME']` | Conf: `39.56%` | Blank Ratio: `92.86%` | Latency: `7.82 ms`
* **TCN-BiGRU:** `['YOU', 'WITH', 'OUTSIDE']` | Conf: `10.07%` | Blank Ratio: `89.29%` | Latency: `18.16 ms`
* **Isolation Check After All 4 Runs:** `GET /api/v1/ai/demo/consultation/mentor-3m-01/state` verified `history: []`, `openhands_slgcn_ready: true`, `cedalion_ctc_trained: false`.

---

## 4. Existing Mentoring Defects Fixed (DEF-01, DEF-02, DEF-03)

1. **DEF-01 (`src/cedalion/language/text_to_isl.py`):** Added negative-imperative check (`raw_tokens[0] == "do"` and `raw_tokens[1] in _NEGATION_TOKENS` without `"?"`) so `"Do not take 500mg amoxicillin twice daily"` now classifies cleanly as `sentence_type="statement"` (`head_shake` only, NO false-positive `eyebrow_raise_yes_no_question`), while `"Do I need rest?"` and `"Do not take tablets?"` remain `yes_no_question`. *(Applied per explicit user confirmation during this task.)*
2. **DEF-02 (`src/cedalion/api/realtime_bridge.py` & `src/cedalion/ml/streaming_recognizer.py`):**
   - Replaced hardcoded `valid_hand_frames=0` in `finalize_patient_stream()` with accurate per-frame `state.valid_hand_frames` tracking (`has_left_hand or has_right_hand`).
   - Added `last_candidate_gloss`, `last_candidate_top_k`, `"unconfirmed_candidate"` `clinical_mapping_status`, and clear non-contradictory clarification text when isolated streaming windows raise an unconfirmed candidate (`recognized_sign=None`, `raw_label='HARD'`).
3. **DEF-03 (`src/cedalion/signkit/doctor.html`):** Rewrote `appendHistoryItem()` using `document.createElement` and `.textContent` / `document.createTextNode`, removing `div.innerHTML` template interpolation.

---

## 5. Verification Results

| Check | Command | Result |
| --- | --- | --- |
| Complete Regression Suite | `$env:PYTHONPATH = 'src'; python -m pytest -q` | **`112 passed, 0 failed, 0 skipped, 10 warnings in 93.34s`** |
| New Mentoring Comparison & Defect Tests | `$env:PYTHONPATH = 'src'; python -m pytest -v tests\test_mentoring_model_comparison.py` | **`5 passed, 2 warnings in 18.70s`** |
| Frontend JS & DOM Check | `check_frontend.py` (`node --check` + `getElementById`) | **`patient.html`: `exit=0`, `42` IDs, `missing=[]`**; **`player.html`: `exit=0`, `30` IDs, `missing=[]`**; **`doctor.html`: `exit=0`, `30` IDs, `missing=[]`** |
| Isolated `18769` E2E Comparison Run | `verify_all_models_18769.py` | **PASS** (`4` real videos compared across all 3 models; `room_state.history == []`; `port_18769_free_after=True`) |
| Live Demo Integrity | `http://127.0.0.1:8767/api/v1/ai/health` (`task-1311`) | **`HTTP 200` (`126 bytes`) before and after**, untouched |

---

## 6. Limitations & Strict Compliance Confirmation
- CTC Transformer and TCN-BiGRU remain **experimental** with `89%–97%` framewise `<BLANK>` argmax ratios and `internal_split_unverified_signers` caveats; no signer-independent, continuous fluency, or clinical validation is claimed.
- Live browser webcam `MediaRecorder` interactive clicking inside Chrome remains hardware-dependent; UI HTML, JS syntax (`node --check`), DOM bindings, and backend multipart upload were all verified.
- Active recognizer remains `openhands_slgcn`; Sign-Kit assets untouched; checkpoints & datasets untouched; no Git commits or pushes made.

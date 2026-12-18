# CEDALION — PHASE 4K: MEDIAPIPE JOINT & RECOGNITION VISUAL DEBUGGER REPORT

## 1. Executive Summary
Phase 4K added an opt-in, toggleable **Recognition Debug Mode** (disabled by default) to the Cedalion patient mentoring interface (`src/cedalion/signkit/patient.html`), backed by read-only landmark/feature/stream diagnostics in `src/cedalion/vision/diagnostics.py`, opt-in WebSocket telemetry in `src/cedalion/api/realtime_bridge.py` and `src/cedalion/api/v1/websockets.py`, and isolated mentoring replay endpoints in `src/cedalion/api/v1/demo.py`.

Zero model weights, preprocessing mathematics, or active recognizer selections were altered. Zero debug records are persisted to disk or written into clinical `ConsultationHub` room history.

Using the new debugger on real held-out INCLUDE videos streamed at the live frontend's `320x240` capture scale cleanly isolated **four real, evidence-backed causes** of unstable/wrong live predictions.

---

## 2. Architecture & Files Added/Modified

| File | Role |
|---|---|
| `src/cedalion/vision/diagnostics.py` | Authoritative MediaPipe Pose (33 joints, 35 connections) and Hand (21 joints, 21 connections) schema, JSON-safe `inspect_landmark_frame()`, and read-only `inspect_feature_pipeline()` inspecting OpenHands `(2, T, 27)` / `(2, T, 75)` and Cedalion CTC `(T, 654)` tensors. |
| `src/cedalion/ml/streaming_recognizer.py` | Expanded `OpenHandsIsolatedStreamingBackend.predict_window` to `top_k=5` and added read-only `PatientStreamingPipeline.get_buffered_frames()` and `debug_snapshot()` (rolling window consensus, buffer fill %, latency, suppressed duplicates, and timeline tail). |
| `src/cedalion/api/realtime_bridge.py` | Added opt-in `debug: bool = False` and `capture_fps` handling on `process_patient_video_frame_b64()` and `process_patient_landmark_frame()`, plus `create_isolated_debug_pipeline()` for isolated replay. |
| `src/cedalion/api/v1/websockets.py` | Forwarded optional `debug` and `capture_fps` fields from patient `video_frame` / `landmark_frame` WebSocket events. |
| `src/cedalion/api/v1/demo.py` | Added `/api/v1/ai/demo/mentoring/debug/schema`, `/api/v1/ai/demo/mentoring/debug/inspect-sequence`, and `/api/v1/ai/demo/mentoring/debug/replay` (isolated from `ConsultationHub` history and never writing video to disk). |
| `src/cedalion/signkit/patient.html` | Added toggleable **Recognition Debug Mode** (unchecked by default): synchronized `<canvas id="landmark-overlay">` aligned over `#webcam-preview` (`object-fit: contain` when debugging), pose/hand indices (`0-32`, `0-20`), tracking/visibility badges, Frame Diagnostics, Feature Pipeline Inspector, Top-5 & calibration readout, rolling timeline, and local-memory Record / Replay / Delete Diagnostic Data controls. |
| `tests/test_phase4k_recognition_debugger.py` | Added 6 Phase 4K automated unit and integration tests covering MediaPipe topology, missing hands, non-finite coordinates, `(T,654)`/`(2,T,27)` feature inspection, UI default-off state, WebSocket debug telemetry, low-confidence handling, ClinicalRecognitionPipeline replay serialization, and zero clinical room leakage. |

---

## 3. Exact Verified Schema & Preprocessing Inspection

From `src/cedalion/vision/constants.py`, `src/cedalion/vision/normalization.py`, `src/cedalion/vision/features.py`, `src/cedalion/vision/extractor.py`, and `src/cedalion/ml/openhands_adapter.py`:
- **MediaPipe Landmarks:** 33 Pose points (pose `visibility` populated; `presence` not exposed), 21 Left Hand points (`visibility=None`), 21 Right Hand points (`visibility=None`), and 40 Face non-manual points (`visibility=None`).
- **Active Live Model Input (OpenHands SL-GCN):** `raw_sequence_to_openhands_75` builds `(2, T, 75)` using `x, y` normalized coordinates only (`z` and face excluded); `select_and_normalize_openhands_27(..., num_frames=None)` retains native variable `T` and selects `27` indices (`0,2,5,11,12,13,14` pose + `10` left hand + `10` right hand), then applies clip-level `CenterAndScaleNormalize` centered at Pose shoulders `(11, 12)` and scaled by mean Euclidean shoulder width.
- **Inactive CTC Tensor Format:** `(T, 654)` = `pose (75) + left_hand (63) + right_hand (63) + face (120) + validity_flags (4) + aux_nonmanual (8) + temporal_velocity (321)` with no coordinate clipping applied.
- **Streaming Parameters (`RealtimeBridgeManager`):** `max_buffer_frames=60`, `window_size=16`, `stride=8`, `stability_count=2`, `slow_inference_budget_ms=450.0`.

---

## 4. Measured Diagnostic Findings on Real Held-Out INCLUDE Videos (`127.0.0.1:18769`)

Two real held-out INCLUDE videos were decoded, resized to `patient.html`'s exact `320x240` JPEG capture resolution (`q=0.65`), streamed over WebSocket (`debug=true`), and replayed through `/api/v1/ai/demo/mentoring/debug/replay` against the live isolated server on port `18769`:

1. **`MVI_9120.MP4` (Expected INCLUDE class: `60. Radio`, 55 frames):**
   - **Landmark Completeness:** `48.07%` mean across pose+hands; Left Hand missing on `50/55` frames; Right Hand missing on `52/55` frames (only `8/55` frames had either hand detected); Mean MediaPipe extraction = `25.82 ms/frame`.
   - **Streaming 16-Frame Windows (`window_size=16, stride=8`):** Predicted `TRAIN (0.8338) -> TRAIN (0.2264) -> MOUSE (0.3089) -> MOUSE (0.2982) -> GUN (0.4395)`; stability consensus never stabilized high-confidence, finalizing as `[]` with manual confirmation requested.
   - **Full 55-Frame Replay:** Top-1 `BOAT (0.3224)`, Top-2 `TRAIN (0.2804)`, warnings cleanly emitted for low hand coverage (`8/55` frames) and narrow Top-1/Top-2 margin (`0.04`).
   - **Latency Note:** First-ever inference spawned `.venv_openhands` + CUDA checkpoint in `14,137.0 ms`; subsequent windows ran in `22.5 – 33.7 ms`.
   - **Live vs Replay Parity:** `exact_window_parity = true`; clinical `history` length remained `0`.

2. **`MVI_9112.MP4` (Expected INCLUDE class: `57. Screen`, 63 frames):**
   - **Landmark Completeness:** `52.0%` mean across pose+hands; Left Hand missing on `55/63` frames; Right Hand missing on `53/63` frames (only `14/63` frames had hands tracked); Mean MediaPipe extraction = `23.83 ms/frame`.
   - **Streaming 16-Frame Windows (`window_size=16, stride=8`):** Predicted `TRAIN (0.9973) -> BICYCLE (0.3501) -> DEEP (0.9841) -> DEEP (0.8566) [STABLE] -> TRAIN (0.9791) -> MOUSE (0.5969)`, finalizing **`DEEP`** (`0.8566`).
   - **Full 63-Frame Replay:** Top-1 **`SCREEN`** (`57.Screen`, `0.4787`), Top-2 `PAINT (0.4237)`, Top-3 `DEEP (0.056)` — full-clip OpenHands ranked the true label Top-1 even with low confidence (`0.4787 < 0.55` threshold due to `14/63` hand frames), whereas 16-frame sliding windows misclassified the partial motion as stable `DEEP` (`0.9841 / 0.8566`).
   - **Live vs Replay Parity:** `exact_window_parity = true`; clinical `history` length remained `0`.

### Evidence-Backed Root Causes of Wrong / Unstable Live Predictions
1. **Severe hand-landmark dropout at `320x240` (`patient.html` WebSocket capture size):** Resized `320x240` JPEG frames caused `84%–95%` missing-hand frames on both real test clips (`8/55` and `14/63` frames with tracked hands), degrading both MediaPipe Holistic confidence and OpenHands SL-GCN input signal.
2. **Short 16-frame sliding windows vs full-clip isolated training distribution:** OpenHands SL-GCN was trained on whole isolated signs (~50–70 frames). Feeding 16-frame fragments (`stride=8`) flips predictions wildly per step (`TRAIN -> BICYCLE -> DEEP -> TRAIN -> MOUSE`) and even falsely satisfies the `2/2` stability rule (`DEEP` at `0.9841 / 0.8566`) even though full-clip inference on the exact same landmark sequence ranked `57.Screen` Top-1.
3. **Closed-set 263-class forced softmax + uncalibrated scores:** OpenHands SL-GCN has no `NO_SIGN / IDLE / TRANSITION` class. Absent-hand `(0, 0)` frames are shifted to `(-center / shoulder_width)` by `CenterAndScaleNormalize` and still force a 263-way softmax distribution, producing `0.83–0.99` uncalibrated softmax spikes on idle or transition windows (`TRAIN`).
4. **Domain / vocabulary mismatch:** Pretrained OpenHands outputs mostly non-clinical INCLUDE words (`TRAIN`, `MOUSE`, `GUN`, `BOAT`, `SCREEN`, `DEEP`), which clinical safety rules suppress or flag as needing manual confirmation.
5. **Cold-start first-window latency spike (`14.1s`) + camera FOV mismatch (`object-fit: cover` when debug mode is off):** First window worker boot stalls ~14s while subsequent GPU inferences run in ~19–34 ms; default CSS `object-fit: cover` crops video edges visually unless `object-fit: contain` is active in Debug Mode.

---

## 5. Verification Summary

- **Frontend Checks (`patient.html`, `doctor.html`, `player.html`):** `node --check` exit code `0`, `missing_dom_ids: []` across all 3 pages.
- **Full `pytest` Suite (`$env:PYTHONPATH = 'src'; python -m pytest -q`):** Ran after all final code edits — **`120 passed, 0 failed, 0 skipped`** (`10 warnings`).
- **Live Browser Check (`http://127.0.0.1:18769/api/v1/ai/demo/patient`):** HTTP `200`, `0` console/page errors, `ybot.glb` initialized (`99 ms`), WebSocket `Connected`, `#chk-debug-mode` unchecked & overlay/panel hidden by default, verified toggle ON/OFF visibility and `#landmark-overlay` alignment inside `#webcam-stage`.
- **Port Protection:** Production/demo server on `127.0.0.1:8767` (`task-1311`) verified healthy (`"ok"`) and never modified or restarted.

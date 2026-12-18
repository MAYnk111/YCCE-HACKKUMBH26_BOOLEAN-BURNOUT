# Phase 4C.4 — End-to-End Validation & Latency Report

**Test Host & Hardware:** Windows 11, Intel i5-13420H (~14 GB RAM), NVIDIA GeForce RTX 4050 Laptop GPU (`6140.5 MB` VRAM), Python `3.12.10`  
**Automated Test Suites:** [`tests/test_phase4c4_two_sided_demo.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4c4_two_sided_demo.py) + full pytest regression suite  
**Latency Benchmark Script:** [`scripts/benchmark_phase4c4_e2e.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/benchmark_phase4c4_e2e.py) -> [`data/audits/phase4c4_e2e_latency.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4c4_e2e_latency.json)

---

## 1. Scenarios Validated (A–H)

| Scenario | How Tested | Outcome |
|---|---|---|
| **A. Patient camera/landmarks -> Doctor** | Automated WS+REST E2E (`test_scenario_a_c_d...`) + live headless Chromium two-tab check on `127.0.0.1:8767` | **PASS** — Doctor tab receives recognized gloss, confidence, clinical English, and history item cleanly |
| **B. Patient video upload -> Doctor** | Live `POST /recognize/video` using held-out `MVI_5400.MOV` (`55` frames, `1920x1080`) + MediaPipe Holistic + `PersistentOpenHandsWorker` -> `POST /patient-recognition` | **PASS** (`LAPTOP`, `1.0` conf, delivered over WS to Doctor tab) |
| **C. Doctor mic/WAV -> editable STT -> ISL -> Patient** | `POST /api/v1/ai/speech/transcribe` (Faster-Whisper `base.en` CUDA on `1.5s` WAV) + live browser check of editable `#doc-text` -> `doctor-response` | **PASS** |
| **D. Doctor typed message -> ISL -> Patient avatar** | Live browser two-tab test (`"You do not take 500 mg tablet at home for 3 days"`) + pytest | **PASS** — Preserves `NOT`, `500`, `MG`, `TABLET`, `HOME`, `3`, `DAY`, `TAKE`; animates `YOU`/`HOME` and renders caption-only fallback badges |
| **E. Unsupported / mismatched sign clarification** | Automated `ambiguous_cold` prepared sample + UI clarification box check | **PASS** — Flagged `semantic_mismatch` + explicit clarification banner; `[SAMPLE]` disclosure visible |
| **F. Backend disconnect / invalid payloads** | Pytest invalid WS role (`1008`), invalid `consultation_id` (`422`), bad JSON (`error` frame), plus JS WS auto-reconnect banner (`2.5s` retry) | **PASS** |
| **G. Two isolated sessions (`room-alpha` vs `room-beta`)** | Concurrent WS connections across two consultation IDs | **PASS** — `0` cross-session messages leaked |
| **H. Refresh/reconnect & reset deduplication** | Repeated `message_id` POST + fresh WS `room_sync` + coordinated `POST /reset` verified in pytest and two-tab Chromium | **PASS** — `deduplicated=True`, `0` duplicate history entries, both tabs clear on reset |

---

## 2. Measured Latencies (Distinct Stages — Not Conflated)

| Stage / Measurement Condition | Measured Time |
|---|---|
| **Full patient video upload -> response (Cold 1st request, includes MediaPipe init + SL-GCN `.venv_openhands` startup on `55`-frame `1920x1080` `MVI_5400.MOV`)** | `15351.95 ms` (`15.35 s`) |
| **Full patient video upload -> response (Warm `PersistentOpenHandsWorker`, `55`-frame OpenCV + MediaPipe CPU extraction + GPU SL-GCN)** | **`4081.69 ms` (`4.08 s`)** |
| **Post-landmark inference + safety NLP inside warm `POST /recognize/video`** | `25.82 ms` |
| **Patient -> Doctor consultation WebSocket message delivery** | **`7.05 ms`** |
| **Doctor `1.5s` WAV audio -> Faster-Whisper `/speech/transcribe` HTTP roundtrip (`whisper_inference_ms = 1179.43 ms`)** | **`1185.71 ms`** |
| **Doctor editable English -> ISL conversion + Sign-Kit plan + WS delivery to Patient** | **`3.56 ms`** |
| **Browser Three.js `ybot.glb` Sign-Kit avatar initialization (measured live in Chromium `#avatar-status`)** | **`61 ms`** |

---

## 3. Physical Camera & Microphone Hardware Disclosure

- Automated headless Chromium verification on `http://127.0.0.1:8767` confirmed DOM controls, Three.js WebGL `ybot.glb` loading (`0` JS console errors), WebSocket two-tab routing, prepared samples, and reset sync.
- Physical webcam (`getUserMedia({video: true})`) and physical microphone (`getUserMedia({audio: true})`) capture inside Chromium could not be triggered physically by the headless test environment; their JS handlers include explicit device/permission error catching + **Upload Video Clip** (`MVI_5400.MOV` verified live) and **Upload Doctor Audio / Typed Fallback** (`WAV` verified live with Faster-Whisper).

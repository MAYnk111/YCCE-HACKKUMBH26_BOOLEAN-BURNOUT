# CEDALION — PHASE 4I SOFTWARE READINESS REPORT

**Date:** 2026-12-19  
**Branch:** `phase4g-ctc-training` (HEAD `5d27593`, local changes uncommitted as requested)  
**Verdict:** **READY FOR HARDWARE TESTING**  
**Live Demo Preservation:** `127.0.0.1:8767` (`task-1311`) verified healthy before and after checks (`HTTP 200`, `126 bytes`) without interruption or restart.  
**Physical Hardware Status:** **NOT TESTED** (software-only verification; no physical webcam, physical microphone, audio feedback loop, browser permission prompt, or LAN hardware device was exercised in this phase).

---

## 1. Executive Decision

Cedalion's Phase 4H software stack passes regression testing (**104 passed, 9 warnings**), frontend JS/DOM checks (**0 syntax errors, 0 missing DOM IDs**), dependency readiness checks (OpenHands SL-GCN active isolated baseline, MediaPipe `holistic_landmarker.task`, Faster-Whisper `base.en` CUDA/float16, Sign-Kit `xbot`/`ybot`), and an isolated end-to-end HTTP + WebSocket smoke test on port `18769`. Three minor software defects found during Phase 4I inspection were fixed and re-tested.

The system is **READY FOR HARDWARE TESTING** following [`PHASE4I_HARDWARE_VALIDATION_PLAN.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4I_HARDWARE_VALIDATION_PLAN.md). No physical camera or microphone verification is claimed here.

---

## 2. Tests Executed & Exact Results

| Check | Command / Environment | Exact Result | Notes |
| --- | --- | --- | --- |
| Complete Regression Suite (final post-edit) | `$env:PYTHONPATH = 'src'; python -m pytest -q` (unsandboxed host access, default `CEDALION_DATA_DIR`) | **104 passed, 0 failed, 0 skipped, 9 warnings in 61.44s** | Covers Phases 1–7 and 4A–4H including real cached OpenHands & Whisper tests (`C:\Users\ADMIN\cedalion_data`). |
| Complete Regression Suite (with global `CEDALION_DATA_DIR` set) | `$env:PYTHONPATH = 'src'; $env:CEDALION_DATA_DIR = 'C:\Users\ADMIN\cedalion_data'; python -m pytest -q` | **101 passed, 3 failed, 0 skipped, 9 warnings in 68.46s** | Documented test-fixture env sensitivity: `tests/conftest.py` `test_settings` inherits `CEDALION_DATA_DIR`, making `stt_ready=True` inside 3 Phase 1/7 tests that explicitly assert unloaded STT (`speech_recognition == "not_loaded"`, `stt_ready is False`). |
| Complete Regression Suite (sandboxed pre-bypass check) | Same command inside standard terminal sandbox | **97 passed, 1 failed, 6 skipped, 9 warnings in 16.27s** | Sandbox blocks filesystem access to `C:\Users\ADMIN\cedalion_data` (`PermissionError`), causing 6 skips and 1 Whisper load failure. |
| Frontend JS & DOM Integrity Check (post-edit) | `node --check` via `C:\Program Files\nodejs\node.EXE` + HTML `id` vs `document.getElementById` audit | **`patient.html`: `node --check exit=0`, `1` inline script, `33` IDs, `32` referenced IDs, `missing_dom_ids=[]`**; **`doctor.html`: `node --check exit=0`, `1` inline script, `30` IDs, `29` referenced IDs, `missing_dom_ids=[]`** | Zero syntax errors or broken DOM element bindings after final HTML edits. |
| Isolated Server Smoke Test (port `18769`, post-edit) | Python `uvicorn cedalion.main:app --host 127.0.0.1 --port 18769` (`CEDALION_RECOGNIZER_BACKEND=openhands_slgcn`, `CEDALION_DEVICE=cuda`, `CEDALION_AUTH_MODE=disabled`) | **Startup `6.07s`; all 8 HTTP probes `HTTP 200`; all WS checks passed; port `18769` freed cleanly on shutdown** | Measured `127.0.0.1:8767` unchanged before (`[200, 126]`) and after (`[200, 126]`). |

### Pytest Warnings Summary (Observed in 104-pass run)
1. `starlette/testclient.py:45`: `DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated` (1 occurrence).
2. `torch/nn/modules/transformer.py:379`: `UserWarning: enable_nested_tensor is True, but self.use_nested_tensor is False because encoder_layer.norm_first was True` (8 occurrences during Phase 3/4/4D/4E/4G.3 Transformer unit tests).

---

## 3. Defects Found & Minimal Readiness Fixes Applied

### Fix 1 — Patient Webcam / MediaRecorder vs Live Stream Mutual Exclusion
- **File:** [`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html#L531-L548)
- **Defect:** Starting clip recording (`btnCamStart` using `MediaRecorder`) left `btnLiveStart` enabled, allowing concurrent access attempts to the same camera/stream path or conflicting UI states if clicked together.
- **Fix:** Disabled `btnLiveStart.disabled = true` when `btnCamStart` begins recording, and restored `btnLiveStart.disabled = false` alongside clean button state resets in `recorder.onstop` and the `catch` error handler.

### Fix 2 — Doctor Microphone Mutual Exclusion & Suspended `AudioContext` Guard
- **File:** [`src/cedalion/signkit/doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html#L391-L406) and [`doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html#L453-L457)
- **Defect:**
  1. Starting clip recording (`btnMicStart`) left `btnLiveMicStart` clickable concurrently.
  2. Browser autoplay policies can instantiate `AudioContext` in `"suspended"` state before `ScriptProcessorNode` captures PCM frames, causing silent no-op audio capture on some hardware browsers.
- **Fix:** Added mutual exclusion disabling `btnLiveMicStart.disabled = true` during `btnMicStart` recording with full cleanup in `onstop` and `catch`; added `if (liveAudioCtx.state === "suspended") await liveAudioCtx.resume();` before wiring `MediaStreamAudioSourceNode`.

### Fix 3 — Bounded Deduplication History in `ConsultationRoom`
- **File:** [`src/cedalion/api/consultation_hub.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/consultation_hub.py)
- **Defect:** `ConsultationRoom.seen_message_ids: set[str]` had no eviction bound over long sessions.
- **Fix:** Paired `seen_message_ids` with `seen_message_order: deque[str]` and `max_seen_ids: int = 1000` (FIFO eviction once `seen_message_ids` exceeds 1,000 IDs, plus `.clear()` inside `reset_room()`).

### Non-blocking Finding (Unchanged by Design)
- **Test Fixture Sensitivity (`tests/conftest.py`):** Because `test_settings` builds `Settings(...)` directly without pinning an empty temporary `whisper_download_dir`, setting `CEDALION_DATA_DIR=C:\Users\ADMIN\cedalion_data` in the outer shell causes `client`-based tests that expect unloaded STT to see cached Faster-Whisper `base.en`. Running `pytest` without overriding `CEDALION_DATA_DIR` keeps those unit fixtures isolated while asset-aware tests still probe `C:\Users\ADMIN\cedalion_data` directly (`104 passed`). Left untouched to keep runtime changes minimal.

---

## 4. Backend, Frontend & Dependency Verification

### Backend & Isolated Smoke Probe (`127.0.0.1:18769`)
Verified live responses from the isolated uvicorn instance configured identically to the live demo (`CEDALION_RECOGNIZER_BACKEND=openhands_slgcn`, `CEDALION_DEVICE=cuda`, `CEDALION_AUTH_MODE=disabled`):
- `GET /api/v1/ai/health` -> `HTTP 200` (`status: "ok"`, `env: "dev"`)
- `GET /api/v1/ai/readiness` -> `HTTP 200` (`1,414 bytes`):
  - `landmark_processor`: `ready` (`MediaPipe HolisticLandmarker` at `C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task`)
  - `sign_recognition`: `ready` (`OpenHands isolated SL-GCN clinical backend active`, `263 INCLUDE classes`, `native-T preprocessing`)
  - `gloss_reconstruction`: `ready` (Phase 5 SOV reconstructor, deterministic mode)
  - `speech_recognition`: `ready` (`Faster-Whisper (base.en) ready on cuda/float16`)
  - `signkit_adapter`: `ready` (`4 words, 26 alphabets, avatars=['xbot', 'ybot']`)
  - `clinical_safety`: `ready` (`high>=0.80, confirm>=0.55`)
  - `clinical_rag`: `not_loaded` (Phase 8 scope)
  - `langgraph_agents`: `baseline_only` (Phase 8 scope)
- `GET /api/v1/ai/demo` -> `HTTP 200` (`3,244 bytes`)
- `GET /api/v1/ai/demo/patient?session=p4i-smoke` -> `HTTP 200` (`33,856 bytes`)
- `GET /api/v1/ai/demo/doctor?session=p4i-smoke` -> `HTTP 200` (`28,849 bytes`)
- `GET /api/v1/ai/demo/consultation/p4i-smoke/state` -> `HTTP 200` (`737 bytes`), reporting `openhands_slgcn_ready: true`, `mediapipe_ready: true`, `whisper_stt_ready: true`, `signkit_ready: true`, **`cedalion_ctc_trained: false`**.
- `GET /api/v1/ai/signkit/assets/ybot.glb` -> `HTTP 200` (`2,233,440 bytes`)
- `GET /api/v1/ai/signkit/vendor/three.min.js` -> `HTTP 200` (`617,600 bytes`)
- `POST /api/v1/ai/demo/consultation/p4i-smoke/reset` -> `HTTP 200` (`type: "consultation_reset"`, `room_event_seq: 7`, `cleared_messages: 2`)

### WebSocket Protocol Verification (`/api/v1/ai/ws/consultation/p4i-smoke`)
Verified on the isolated `18769` instance:
- Connection & initial sync: `room_sync` + `presence_update` delivered cleanly to both `patient` and `doctor` roles.
- Heartbeat: `ping` -> `pong` in **`0.61 ms`**.
- Role separation: `doctor` sending `video_frame` rejected cleanly with `{"type": "error", "message": "Only patient role may stream video_frame."}`.
- Payload cap: >262,144-byte (`256 KB`) message rejected cleanly with `{"type": "error", "message": "Message payload exceeds 256 KB limit."}`.
- Doctor-to-patient text + negation/dosage + Sign-Kit caption fallback: `"Do not take 2 tablets now"` produced `consultation_message` (`isl_glosses=["2","TABLET","NOW","TAKE","NOT"]`, `dosages=["2 TABLET"]`, `negated=true`, `non_manual_cues=["head_shake","eyebrow_raise_yes_no_question"]`, `missing_glosses=["2","TABLET","NOW","TAKE","NOT"]`, `fallback_mode="caption_and_clarification"`, neck rotation fallback keyframes + high-contrast caption warnings) and arrived on the patient WebSocket; `doctor_text_send` internal `delivery_latency_ms` was `0.61 ms`.
- Patient landmark stream & stop: Empty hand `landmark_frame` acknowledged safely (`patient_frame_ack`) and `patient_stream_stop` emitted finalized `consultation_message` without crashing on zero hand landmarks.

### Frontend Controls Audited
- [`patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html): Webcam `MediaRecorder` + live `320x240` JPEG `q=0.65` frame capture (`125 ms` interval, `liveInFlight` client gate), camera permission/device error handling, file upload fallback, prepared sample trigger, partial/uncertainty/confidence UI + Repeat Sign button, `2500 ms` WebSocket auto-reconnect stopping live capture on close, Sign-Kit 3D canvas playback/pause/resume/replay + caption-only step display.
- [`doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html): Mic `MediaRecorder` + live `AudioContext` `ScriptProcessorNode(4096,1,1)` PCM chunking (`btnLiveMicStart`, `btnLiveMicInterrupt`, `Auto-send`), editable transcript + typed-message fallback (`Send to Patient`), incoming patient gloss/confidence/warning/clarification log, audio file upload fallback, `2500 ms` WS auto-reconnect stopping active live mic capture on close.

---

## 5. Performance, Reliability, Security & Safety Findings

### Performance & Memory Limits (Code-Verified)
- **WebSocket Frame Limit:** `262,144` bytes (`256 KB`) enforced per inbound message in [`src/cedalion/api/v1/websockets.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py#L474-L476).
- **Patient Sliding Buffer & Backpressure:** Bounded `PatientStreamingPipeline` (`max_buffer_frames=60`, `window_size=16`, `stride=8`, `stability_count=2`, `slow_inference_budget_ms=450.0`) paired with `state.patient_busy` busy-drop accounting (`frames_dropped_busy`) and `liveInFlight` client gating.
- **Doctor Audio Buffer Cap:** `DoctorStreamingSession` bounds buffered audio to `max_audio_seconds=30.0` (`480,000` float32 samples at `16 kHz`) by slicing to the trailing window (`[-self._max_samples:]`).
- **Room History & Dedup Bounds:** `ConsultationRoom.seen_message_ids` now capped at `1,000` entries via FIFO `deque`.
- **Concurrency Note for Load Beyond 1 Patient:** `RealtimeBridgeManager.process_patient_video_frame_b64` and `process_patient_landmark_frame` run MediaPipe `extractor.process_bgr_frame(...)` (guarded by `self._mp_lock`) and `push_frames(...)` inline in the event loop rather than `asyncio.to_thread`. This is safe for a single active 1:1 hackathon patient demo with `liveInFlight` + `patient_busy` gating, but heavy simultaneous multi-room load would serialize across `self._mp_lock` and add event-loop jitter.

### Security & Safety Configuration
- **Demo Auth Mode:** Currently runs with `CEDALION_AUTH_MODE=disabled`, explicitly flagged in `/api/v1/ai/readiness` and `/api/v1/ai/demo/consultation/{id}/state` (`auth_notice: "DEMO ONLY: Authentication is disabled..."`). When `auth_mode="required"`, WebSocket handlers reject unauthenticated connections with WS close code `1008` (verified in `tests/test_security.py` and `tests/test_websockets.py`).
- **Clinical & Recognizer Guards:** Experimental Phase 4G CTC models (`CedalionCTCTransformer`, `TCNBiGRURecognizer`) remain **disabled** (`cedalion_ctc_trained: false`). Active `openhands_slgcn` remains clearly labelled as a 263-class isolated-sign baseline evaluated only on the 15-video held-out Electronics subset. Sign-Kit strictly restricts animations to verified assets (`HOME`, `PERSON`, `TIME`, `YOU`, `A–Z`) with caption fallback for unsupported glosses.
- **Audio & WebM Decoding:** `ffmpeg` is available on the host for `webm`/`opus` fallback in [`src/cedalion/speech/audio_utils.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/speech/audio_utils.py), while live browser streaming sends `pcm_s16le` directly.

---

## 6. Software-Verified vs Hardware-Pending Scope

| Verified in Software (This Report) | Hardware-Pending (Requires Physical Phase 4I Tests) |
| --- | --- |
| FastAPI REST + WebSocket routes, role guards, `256 KB` payload cap, reset/reconnect logic | Real physical browser webcam capture, actual camera FPS, and resolution stability under CPU/GPU load |
| `patient.html` & `doctor.html` JS syntax (`node --check`), DOM bindings, mutual exclusion, `AudioContext.resume()` guard | Browser `getUserMedia` camera/mic permission prompts, denial/recovery flows, and hot-switching USB/built-in devices |
| Cached OpenHands SL-GCN + MediaPipe + Faster-Whisper `base.en` readiness (`104 passed`) and isolated `18769` roundtrip | Live patient continuous signing latency, GPU contention when MediaPipe + OpenHands + Faster-Whisper + WebGL run simultaneously |
| `TextToISLConverter` slot preservation (negation, dosage, questions) and Sign-Kit caption-only fallback for missing glosses | Live microphone speech transcription quality, acoustic echo/feedback in two-way demo, and patient-side WebGL avatar frame rate |
| Non-interference with running live demo (`127.0.0.1:8767`, `task-1311`) | Full two-machine LAN HTTP/WS access (`0.0.0.0` binding, Windows Firewall rules, non-localhost `getUserMedia` HTTPS/secure-origin requirements) |

---

## 7. Remaining Blockers / Risks Before Hardware Testing
1. **Browser Secure-Context Requirement on LAN:** Modern Chrome/Edge browsers block `navigator.mediaDevices.getUserMedia` on non-`localhost` plain HTTP origins unless opened on `127.0.0.1`/`localhost`, served over HTTPS, or explicitly allowlisted in browser flags (`unsafely-treat-insecure-origin-as-secure`) during LAN testing.
2. **Legacy ScriptProcessorNode Deprecation Warning:** `doctor.html` uses `AudioContext.createScriptProcessor(4096, 1, 1)` for raw PCM streaming; supported in Chromium/Edge for live demos, though browsers log a deprecation console notice (non-fatal). Hardware check should verify console output during live mic streaming.
3. **Vocabulary Coverage Limitations (By Design):** Patient OpenHands SL-GCN supports 263 isolated INCLUDE classes (53/89 clinical glosses uncollected); Sign-Kit supports 4 word animations + 26 letters + captions. Must continue presenting honestly to judges.

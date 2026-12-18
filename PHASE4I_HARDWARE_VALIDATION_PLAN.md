# Phase 4I — Physical Hardware & Two-Machine LAN Validation Plan

**Scope:** Browser physical webcam, microphone, full-duplex WebSocket streaming, avatar/subtitle sync, and two-machine LAN validation against an **isolated** Phase 4H development server (`port 18769`).  
**Current Execution Status:** **NOT EXECUTED YET** (`0` physical webcam/microphone hardware tests claimed as passed until executed in Phase 4I).  
**Live Service Safety:** Never stop, restart, or overwrite the running hackathon demo on `127.0.0.1:8767`.

---

## 1. Browser Implementation Audit Findings (`patient.html` & `doctor.html`)

Audited [`patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html) and [`doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html):

* **Implemented Hardware & Fallback Paths:**
  - **Patient Webcam:** Supports both `Start Webcam Sign` (`MediaRecorder` `video/webm` upload to `POST /api/v1/ai/recognize/video`) and `Start Live Stream` (offscreen `320x240` `<canvas>`, JPEG `q=0.65`, `125 ms` interval = up to `8 fps`, client-side `liveInFlight` backpressure lock sending `{ type: "video_frame" }` over Consultation WS + `patient_stream_stop` finalization). Includes `Upload Video Clip` fallback and explicit permission/device error banner (`#cam-error`).
  - **Doctor Microphone:** Supports `Start Mic` (`MediaRecorder` upload to `POST /api/v1/ai/speech/transcribe`) and `Live Stream Mic` (`AudioContext` + `ScriptProcessorNode(4096, 1, 1)` downsampled every `>= 0.5 s` to `16 kHz` `pcm_s16le` base64 chunks over WS `doctor_audio_chunk`), `Interrupt Mic` (`doctor_audio_interrupt`), `Auto-send` toggle (`chk-auto-send`), `Upload Doctor Audio`, editable transcript textarea, and typed fallback.
  - **Audio/Video Host Dependencies Verified:** Host `ffmpeg.EXE` is installed for `webm`/`opus` decoding; Faster-Whisper `base.en` (`cuda/float16`), MediaPipe `holistic_landmarker.task`, and OpenHands `include_slgcn` are ready in `C:\Users\ADMIN\cedalion_data`.

* **Audit Gaps / Unresolved Browser Risks to Validate or Mitigate:**
  1. **No In-App Device Picker (`enumerateDevices` absent):** Neither page enumerates devices or constrains `{ deviceId }`. Device switching must currently use Chrome/Edge's per-site media icon selector (`Camera` / `Microphone` dropdown in address bar) or OS default audio/video settings followed by `Stop` → `Start`.
  2. **LAN Plain-HTTP `getUserMedia` Restriction:** Remote machines accessing `http://<SERVER-LAN-IP>:18769` are treated as **insecure origins** by Chromium/Firefox, disabling `navigator.mediaDevices`. Two-device LAN testing requires either TLS (`https://`), an SSH local port forward (`ssh -L 18769:127.0.0.1:18769 ...`), or enabling `chrome://flags/#unsafely-treat-insecure-origin-as-secure` on the remote client browser.
  3. **Browser Downsampling Aliasing & `ScriptProcessorNode` Deprecation:** `doctor.html` uses nearest-neighbor floor indexing (`downsampleFloat32ToInt16Base64`) from hardware sample rate (`44.1/48 kHz`) to `16 kHz` and `ScriptProcessorNode` (functional in current Chrome/Edge, though deprecated in favor of `AudioWorklet`). Needs real acoustic verification against ambient speech.
  4. **Webcam Frame Rate vs. Inference Backpressure:** Because `liveInFlight` holds the next frame until `patient_frame_ack` returns (`MediaPipe` + sliding-window `OpenHands`), effective live FPS equals `min(8.0, 1000 / server_frame_ms)`.
  5. **Persistent Permission Denial:** Browser-level permission denial remains cached across clicks until the user resets site permissions in the browser address bar.

---

## 2. Isolated Environment Prerequisites & Launch Commands

Run Phase 4I tests on a **separate isolated port (`18769`)** so `127.0.0.1:8767` stays completely undisturbed:

```powershell
# Isolated local test instance (localhost webcam/mic testing)
$env:PYTHONPATH = "src"
$env:CEDALION_DATA_DIR = "C:\Users\ADMIN\cedalion_data"
$env:CEDALION_AUTH_MODE = "disabled"
$env:CEDALION_RECOGNIZER_BACKEND = "openhands_slgcn"
$env:CEDALION_DEVICE = "cuda"
python -m uvicorn cedalion.main:app --host 127.0.0.1 --port 18769
```

* **Local Test URLs:**
  - Launcher: `http://127.0.0.1:18769/api/v1/ai/demo`
  - Patient: `http://127.0.0.1:18769/api/v1/ai/demo/patient?session=phase4i-hw-01`
  - Doctor: `http://127.0.0.1:18769/api/v1/ai/demo/doctor?session=phase4i-hw-01`
* **Two-Machine LAN Prerequisites (separate command when testing across 2 devices):**
  - Launch with `--host 0.0.0.0 --port 18769` (Windows Firewall inbound TCP `18769` permitted) and configure secure context on the second device (HTTPS reverse proxy, SSH `localhost` tunnel, or `chrome://flags/#unsafely-treat-insecure-origin-as-secure` with `http://<SERVER_LAN_IP>:18769`).
* **Pre-Flight Health & GPU Verification Command:**
  ```powershell
  python -c "import json, urllib.request; print(json.loads(urllib.request.urlopen('http://127.0.0.1:18769/api/v1/ai/health').read())); print(json.loads(urllib.request.urlopen('http://127.0.0.1:8767/api/v1/ai/health').read()))"
  nvidia-smi --query-gpu=name,memory.used,memory.free,utilization.gpu --format=csv,noheader
  ```

---

## 3. Prioritized Physical Hardware Test Plan

### Priority 1 (P0) — Core Single-Machine Hardware Capture
1. **Patient Browser Webcam Capture (`patient.html`):**
   - **Test:** Click `Start Live Stream` → sign a single supported INCLUDE sign (e.g., `Doctor` / `Laptop` / `Shirt`) for `3–5 s` → click `Stop Live Stream`. Repeat once with `Start Webcam Sign` → `Stop & Recognize`.
   - **Expected Outcome:** Live video preview renders; `Cam: live WS` badge turns green; server logs `video_frame` → `patient_frame_ack`; sliding-window `partial_recognition` and final `patient_recognition` appear on Doctor dashboard marked `isolated` + `needs_confirmation=true`.
2. **Doctor Browser Microphone Capture (`doctor.html`):**
   - **Test A (`Live Stream Mic`, `Auto-send` OFF):** Click `Live Stream Mic` → speak `"Do not take 500 mg tablet for 3 days"` → click `Stop & Transcribe` → verify editable textarea → click `Send Signed Response to Patient`.
   - **Test B (`Start Mic` `MediaRecorder`):** Record `3 s` speech → stop → confirm `/speech/transcribe` populates textarea cleanly.
   - **Expected Outcome:** Live `doctor_audio_ack` updates partial text every `>= 0.5 s` without duplicate floods; Patient sees partial captions live; final Doctor send preserves `NOT`, `500`, `MG`, `3`, `DAY`, `HOME` (where used).

### Priority 2 (P1) — Error Recovery, Interruptions & Latency
3. **Permission Denial & Recovery:**
   - **Test:** Deny camera on Patient tab (then mic on Doctor tab) → verify `#cam-error` / `#stt-status` displays clear error and fallback (`Upload Video Clip` / typed box stays usable) → reset permission to Allow in browser site lock icon → re-click Start.
   - **Expected Outcome:** Zero uncaught JS exceptions; UI recovers without breaking WebSocket room state.
4. **Camera / Microphone Device Switching:**
   - **Test:** Stop capture → switch active default camera (integrated vs external USB/virtual cam) and mic (headset vs array mic) via browser address-bar media icon / OS default → re-start capture.
   - **Expected Outcome:** New physical device stream attaches cleanly; AudioContext re-initializes without stale tracks. *(Limitation: mid-stream hot-swap without Stop/Start is unsupported without an in-app device selector.)*
5. **Measured FPS, Latency & Backpressure:**
   - **Test:** Record `10 s` continuous live patient stream (`patient_frame_ack` count / `10 s`) and speak `5 s` utterance recording `stt_inference_ms` and avatar delivery latency.
   - **Expected Outcome:** Measure actual client-delivered FPS (`<= 8 fps`), OpenHands window inference latency (`ms`), GPU VRAM headroom (`> 1500 MB` free), zero OOM, zero dropped WebSocket heartbeats.
6. **Interruptions (`Interrupt Mic` & `Stop` mid-utterance):**
   - **Test:** Start `Live Stream Mic`, speak 2 words, click `Interrupt Mic` mid-sentence; verify `Auto-send` does not transmit unverified half-sentence to Patient avatar.
   - **Expected Outcome:** Patient displays `INTERRUPTED` notice cleanly; Doctor buffer resets cleanly for next utterance.

### Priority 3 (P2) — Resilience, Sync & Two-Device LAN
7. **Subtitle & 3D Avatar Synchronization:**
   - **Test:** Send `"You go home not tomorrow"` (`HOME` & `YOU` supported; `GO`, `NOT`, `TOMORROW` caption-only). Test `Pause`, `Resume`, `Replay`, `Reset Consultation`.
   - **Expected Outcome:** `ybot.glb`/`xbot.glb` animates ONLY verified glosses while highlighting active pill `[Step i]`; unsupported glosses display `(caption only)` without fake animations; `Reset` cancels active playback and returns joints cleanly to neutral pose.
8. **WebSocket Disconnect & Reconnect:**
   - **Test:** Restart/drop network or close tab/WS mid-stream (`Stop` server or DevTools Offline for `4 s` → restore).
   - **Expected Outcome:** Live camera/mic streams stop safely on `ws.onclose`; client auto-reconnects every `2.5 s`; `room_sync` restores exact room history without duplicate messages.
9. **Full-Duplex Interaction & Two-Device LAN Validation:**
   - **Test:** Machine A (Laptop, Doctor) + Machine B (Second laptop/phone, Patient) connected to `session=phase4i-lan-01` via secure-context origin (`https://` or SSH tunnel / browser flag). Sign while Doctor previews & sends simultaneously.
   - **Expected Outcome:** Presence badges show `Patient: online` / `Doctor: online` on both devices; bidirectional messages arrive cleanly with `< 2 s` end-to-end delivery.

---

## 4. Recommended Commit Grouping (Not Committed Yet)

Keep `phase4g-ctc-training` history clean with **three logical commits** (zero datasets, zero `.pt` checkpoints, zero secrets):

1. **Commit 1 — Phase 4G.1–4G.3 CTC Error Analysis, BiGRU Ablation & Synthetic Alignment Audit:**
   - Reports: `PHASE4G_CTC_ERROR_ANALYSIS_REPORT.md`, `PHASE4G2_BIGRU_TRAINING_REPORT.md`, `PHASE4G2_BIGRU_EVALUATION_REPORT.md`, `PHASE4G3_CTC_ALIGNMENT_INVESTIGATION.md`
   - Audits & Plots: `data/audits/phase4g_ctc_error_analysis.json`, `data/audits/phase4g2_bigru_eval_test.json`, `data/audits/phase4g2_bigru_comparison.json`, `data/audits/phase4g3_alignment_investigation.json`, `data/audits/plots/*.png`
   - Scripts & Training/Test Code: `scripts/analyze_phase4g_ctc_errors.py`, `scripts/investigate_phase4g3_ctc_alignment.py`, `scripts/train_isl.py`, `src/cedalion/ml/dataset.py`, `src/cedalion/ml/trainer.py`, `src/cedalion/vision/features.py`, `tests/test_phase4d_training_pipeline.py`, `tests/test_phase4g3_ctc_alignment.py`
2. **Commit 2 — Phase 4H Real-Time Bridge Integration:**
   - Code & UI: `src/cedalion/api/realtime_bridge.py`, `src/cedalion/api/deps.py`, `src/cedalion/main.py`, `src/cedalion/api/v1/demo.py`, `src/cedalion/api/v1/websockets.py`, `src/cedalion/signkit/patient.html`, `src/cedalion/signkit/doctor.html`
   - Tests & Report: `tests/test_phase4h_realtime_bridge.py`, `PHASE4H_REALTIME_INTEGRATION_REPORT.md`
3. **Commit 3 — Phase 4I Hardware Validation Plan:**
   - Document: `PHASE4I_HARDWARE_VALIDATION_PLAN.md`

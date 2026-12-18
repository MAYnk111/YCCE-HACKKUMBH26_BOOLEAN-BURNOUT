# Phase 4C.4 — Two-Sided Hackathon Demo Audit

**Audited Commit:** `fd1455a` (`aiml` branch, clean working tree)  
**Audit Date:** 2026-12-18

---

## 1. Existing Component Inventory

| Component | File(s) | Current Status | Demo Readiness Gap |
|---|---|---|---|
| Clinical OpenHands Pipeline | [`clinical_recognition.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/clinical_recognition.py), [`openhands_adapter.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/openhands_adapter.py) | Working (`PersistentOpenHandsWorker`, `89`-gloss safety audit, semantic-mismatch guards, `86.67%` Top-1 / `100%` Top-3 on 15 Electronics test clips) | Activated only when `CEDALION_RECOGNIZER_BACKEND=openhands_slgcn`; missing browser-facing patient UI & consultation broadcast |
| Recognition Engine & Container | [`sign_recognizer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/sign_recognizer.py), [`deps.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/deps.py) | Working (CTC engine cleanly `not_loaded`; OpenHands pipeline attaches lazily/at startup) | Missing shared `ConsultationHub` for room-scoped two-way session state |
| Patient Recognition API | [`recognition.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/recognition.py) | Working (`POST /recognize/landmarks`, `/recognize/video`) | Results stay local to HTTP caller; not routed into a shared doctor dashboard |
| Doctor Speech -> ISL -> Sign Kit | [`speech.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/speech.py), [`text_to_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py), [`adapter.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/adapter.py) | Working (`faster-whisper`, negation/dosage/duration slots, `ybot.glb`/`xbot.glb` Three.js `0.136.0`) | `/transcribe-to-isl` bundles STT+ISL immediately; lacks a standalone STT endpoint for **editable transcript before sending** |
| WebSocket Infrastructure | [`ws_manager.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/ws_manager.py), [`websockets.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py) | Working single-stream (`/ws/sign-recognition`, `/ws/speech`) | No multi-role (`patient`/`doctor`) consultation room broadcast, history sync, deduplication, or reset |
| Frontend Player | [`player.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/player.html) | Single-tab developer player at `/api/v1/ai/signkit/player` | Both doctor & patient controls are mixed on one local page without real two-screen Patient / Doctor separation or Judge Demo Mode |

---

## 2. Prioritized Implementation Plan (Preserving All Phase 1–7 APIs)

1. **Shared Consultation Room Hub & Protocol (`src/cedalion/api/consultation_hub.py`, `schemas/consultation_live.py`, `api/v1/websockets.py`, `api/v1/demo.py`):**
   - Consultation-scoped room store (`consultation_id`, `patient` and `doctor` connections, chronological transcript history, `seen_message_ids` deduplication, payload length bounds, `reset` action, strict cross-session isolation).
   - `WS /api/v1/ai/ws/consultation/{consultation_id}?role=patient|doctor&client_id=...` + REST helpers (`POST /consultation-session/{id}/patient-recognition`, `POST /consultation-session/{id}/doctor-response`, `POST /consultation-session/{id}/reset`, `GET /consultation-session/{id}/state`, `POST /speech/transcribe`).
2. **Focused Two-Sided Interfaces (`src/cedalion/signkit/patient.html`, `src/cedalion/signkit/doctor.html`):**
   - **Patient (`/api/v1/ai/demo/patient`):** Webcam sign capture/upload -> `/recognize/video` -> broadcasts validated recognition + confidence + clinical English + clarification to Doctor, AND receives Doctor responses in real time to drive the Sign-Kit Three.js `ybot`/`xbot` avatar + high-contrast captions + Play/Pause/Replay + missing-sign notes.
   - **Doctor (`/api/v1/ai/demo/doctor`):** Live incoming Patient recognition stream (gloss, Clinical English, model confidence + disclaimer, warnings/clarification), shared consultation transcript, Doctor Mic -> editable transcript (`/speech/transcribe`) + typed fallback -> `TextToISLConverter` + `SignKitAdapter` preview -> sends signed plan to Patient.
   - **Judge Demo Mode (`/api/v1/ai/demo` launcher + built-in controls on Patient/Doctor views):** Explicit `[PREPARED SAMPLE — NOT LIVE RECOGNITION]` triggers, `Reset Consultation`, and honest live service-readiness indicators (`Cedalion CTC = untrained`, `OpenHands = isolated 263-class`, `Sign-Kit = 4 word signs + non-manual cues`).
3. **Comprehensive E2E Validation & Judge Runbook:**
   - Test all scenarios A–H (`tests/test_phase4c4_two_sided_demo.py`), run live headless Playwright/browser & latency probe if supported, verify complete pytest suite, and author `PHASE4C4_IMPLEMENTATION.md`, `PHASE4C4_E2E_TEST_REPORT.md`, and `JUDGE_DEMO_RUNBOOK.md`.

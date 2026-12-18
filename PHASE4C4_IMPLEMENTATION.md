# Phase 4C.4 — Two-Sided Demo Implementation Summary

**Project:** Cedalion Two-Way Indian Sign Language Telehealth Bridge (MED-04)  
**Branch:** `aiml`  
**Demo Entry URLs:** Launcher `/api/v1/ai/demo`, Patient `/api/v1/ai/demo/patient`, Doctor `/api/v1/ai/demo/doctor`, Legacy Single-Tab Player `/api/v1/ai/signkit/player`

---

## 1. Two-Sided Architecture Overview

```text
[Patient Browser: /demo/patient]                      [Doctor Browser: /demo/doctor]
  Webcam / Video Upload                                 Live Patient Recognition Card
     │ POST /api/v1/ai/recognize/video                     ▲
     ▼                                                     │ WS consultation_message
  MediaPipe + OpenHands SL-GCN + Safety Audit              │
     │ POST /demo/consultation/{id}/patient-recognition    │
     └──────────────▶ [ConsultationHub Room] ◀─────────────┘
                        (room_sync, dedup,
                         reset, presence)
                            │         ▲
  Sign-Kit 3D Avatar        │         │ POST /demo/consultation/{id}/doctor-response
  + High-Contrast Captions  ▼         │   (TextToISLConverter + SignKitAdapter)
  (ybot/xbot + Play/Pause/Replay)  [Editable English Transcript]
                                      ▲
                                      │ POST /api/v1/ai/speech/transcribe
                                 Doctor Microphone (Faster-Whisper STT) / Typed Fallback
```

---

## 2. Implemented Files

| Component | Path | Responsibility |
|---|---|---|
| Live consultation schemas | [`src/cedalion/schemas/consultation_live.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/schemas/consultation_live.py) | Regex-validated `consultation_id`, bounded payloads, `is_prepared_sample` markers, deduplicated `message_id` records |
| Consultation room hub | [`src/cedalion/api/consultation_hub.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/consultation_hub.py) | Isolated `consultation_id` rooms, `seen_message_ids` dedup, presence tracking, history sync, coordinated room reset |
| Demo REST & UI routes | [`src/cedalion/api/v1/demo.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/demo.py) | Launcher, Patient/Doctor pages, `state`, `patient-recognition`, `doctor-response`, `sample` (Judge Demo Mode), `reset` |
| Editable STT endpoint | [`src/cedalion/api/v1/speech.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/speech.py) | Added `POST /api/v1/ai/speech/transcribe` so doctor reviews & edits speech text before sending ISL (preserves `/transcribe-to-isl`) |
| Consultation WebSocket | [`src/cedalion/api/v1/websockets.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py) | Added `WS /api/v1/ai/ws/consultation/{consultation_id}?role=patient\|doctor` with initial `room_sync`, `ping/pong`, and 64 KB cap |
| Patient web UI | [`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html) | Webcam capture/error handling, upload fallback, confidence + medical disclaimer, Sign-Kit Three.js player, Judge Demo controls |
| Doctor dashboard UI | [`src/cedalion/signkit/doctor.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/doctor.html) | Live incoming patient card, consultation transcript history, mic -> editable transcript -> preview/send, Judge Demo controls |
| Wiring & router | [`src/cedalion/api/deps.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/deps.py), [`src/cedalion/api/v1/router.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/router.py) | Shared `ConsultationHub` registered cleanly on `AppContainer` and mounted under `/api/v1/ai/demo` |

---

## 3. Demo Security & Clinical Limitations

- **Demo Authentication Notice:** Hackathon demo runs with `CEDALION_AUTH_MODE=disabled` so judges can open local browser tabs directly; production deployments must enable `CEDALION_AUTH_MODE=required` with Firebase Bearer tokens and WebSocket tokens.
- **Model Scope Preserved:** OpenHands `include_slgcn` is an isolated-sign baseline evaluated on `15` held-out `Electronics` clips (`86.67%` Top-1 / `100%` Top-3); `CedalionCTCTransformer` has `0` trained checkpoints; clinical vocabulary coverage is partial (`53/89` missing from INCLUDE); unsupported or mismatched signs (`COLD`, `HARD`, `HIGH`, `LOW`, `FAST`, `SLOW`) always trigger clarification and caption preservation without fabricating animations or diagnoses.

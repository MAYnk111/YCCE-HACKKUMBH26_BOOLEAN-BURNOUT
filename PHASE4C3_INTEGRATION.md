# Phase 4C.3 — Clinical Recognition Integration Architecture

**Project:** Cedalion Telehealth ISL Bridge (MED-04)  
**Branch:** `aiml`  
**Phase Status:** Integrated isolated OpenHands SL-GCN recognition + verified clinical vocabulary safety + SOV reconstruction across REST, WebSocket, and web UI while keeping `CedalionCTCTransformer` (`654`-dim) untouched for future multi-sign training.

---

## 1. End-to-End Integration Architecture

```text
Patient Webcam / Video Upload
  └─▶ OpenCV Decode + MediaPipe HolisticLandmarker (`LandmarkProcessor`)
        └─▶ OpenHands Landmark Adapter (`raw_sequence_to_openhands_75` -> `(2, T_native, 27)`)
              [Strictly preserves native variable T; never 120-frame forced; never reshapes 654-dim]
              └─▶ Persistent OpenHands SL-GCN Worker (`PersistentOpenHandsWorker` in `.venv_openhands`)
                    └─▶ Top-K Gloss Probabilities (263 INCLUDE classes)
                          └─▶ Clinical Safety Mapping (`classify_clinical_gloss_mapping`)
                                ├─ `verified_equivalent` -> Clinical SOV Parser -> Clinical English
                                ├─ `semantic_mismatch` (COLD/HARD/HIGH/LOW/FAST/SLOW) -> Confirmation + Clarification
                                ├─ `needs_clip_verification` (PATIENT/GOOD/BAD) -> Confirmation + Clarification
                                └─ `general_include_non_clinical` / `low_confidence` -> Suppressed/Flagged Clarification
```

---

## 2. Implemented Components

| Component | Path | Purpose |
|---|---|---|
| Persistent SL-GCN worker & path resolver | [`src/cedalion/ml/openhands_adapter.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/openhands_adapter.py) | Keeps `.venv_openhands` SL-GCN warm after 1-time load; avoids `8s` reload per call |
| Clinical safety mapping & pipeline | [`src/cedalion/ml/clinical_recognition.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/clinical_recognition.py) | `89`-gloss safety audit, invalid/NaN/zero-hand handling, confidence gating, clarification generation, SOV reconstruction |
| Dual-backend engine integration | [`src/cedalion/ml/sign_recognizer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/sign_recognizer.py) | Attaches `ClinicalRecognitionPipeline` when `recognizer_backend="openhands_slgcn"`, preserving CTC defaults |
| App container wiring & lazy init | [`src/cedalion/api/deps.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/deps.py), [`src/cedalion/main.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/main.py) | Initializes `clinical_recognizer` cleanly without breaking `ready_for_full_inference` defaults; closes worker on shutdown |
| Patient recognition REST API | [`src/cedalion/api/v1/recognition.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/recognition.py), [`src/cedalion/api/v1/router.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/router.py) | `POST /api/v1/ai/recognize/landmarks` and `POST /api/v1/ai/recognize/video` with safe HTTP `422`/`503` handling |
| Live Sign-Recognition WebSocket | [`src/cedalion/api/v1/websockets.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py) | `/api/v1/ai/ws/sign-recognition` dispatches `end_of_utterance` to OpenHands clinical pipeline when configured |
| Patient Sign UI Panel | [`src/cedalion/signkit/player.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/player.html) | Adds webcam record + video upload, displaying recognized sign, top predictions, confidence, clinical English, clarification, and warnings |

---

## 3. Clinical Safety Boundaries

- **Verified equivalents (`27` INCLUDE glosses):** Realized through `GlossReconstructor.reconstruct_clinical` while checking `ClinicalSafetyGuard` (`>= 0.80` high confidence vs confirmation prompt).
- **Blocked ambiguous English collisions (`6` glosses):** `COLD`, `HARD`, `HIGH`, `LOW`, `FAST`, `SLOW` from INCLUDE are **never** emitted as affirmative clinical statements without clarification (`clinical_mapping_status="semantic_mismatch"`, `needs_confirmation=True`).
- **Pending verification (`3` glosses):** `PATIENT`, `GOOD`, `BAD` trigger confirmation notes.
- **Unrecognized / low-confidence (`< 0.55`):** Suppresses clinical translation completely and emits clarification prompt; **0** fabricated diagnoses or prescriptions.
- **Honest limitations:** `CedalionCTCTransformer` remains untrained (`0` checkpoints on disk); `include_slgcn` recognizes isolated INCLUDE signs (not continuous multi-sign telehealth sentences or the `53` missing clinical glosses).

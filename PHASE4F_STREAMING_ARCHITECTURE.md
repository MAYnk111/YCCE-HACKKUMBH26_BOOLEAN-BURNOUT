# Phase 4F — Real-Time Streaming Architecture

**Branch:** `phase4f-realtime-integration` (branched cleanly from `aiml` at `f0dd437`)  
**Prototype Safety Notice:** Development prototype for MED-04 hackathon demonstration — **not clinically validated**. Untrained `CedalionCTCTransformer` weights remain disabled in live service.

---

## 1. End-to-End Two-Way Streaming Data Flow

```text
PATIENT SIDE                                  SHARED SESSION ROOM                        DOCTOR SIDE
------------                                  -------------------                        -----------
Webcam Capture                                ConsultationHub                            Doctor Mic / Upload
 -> Bounded Frame Ring Buffer (max 60)         (isolated consultation_id rooms,           -> Bounded Audio Buffer
 -> MediaPipe Landmarks (T, 654)                monotonic room_event_seq,                 -> Faster-Whisper base.en
 -> StreamingRecognizerBackend                  seen_message_ids dedup)                   -> DoctorStreamingSession
     ├─ MockStreamingRecognizer (tests)         │                                             ├─ Partial dedup
     ├─ OpenHandsIsolatedStreamingBackend ──────┼── WS /ws/consultation/{id} ───────────────▶ └─ Typed fallback
     │   (isolated baseline only; flagged)      │     ├─ partial_recognition              -> TextToISLConverter
     └─ CedalionCTCStreamingBackend (GATED)     │     ├─ consultation_message                 (decimals, dosages,
 -> UncertaintyConfirmationEvent / Finalized    │     ├─ doctor_transcript                    negation, duration)
                                                │     ├─ subtitle_update
Sign-Kit Three.js Player (patient.html)         │     └─ avatar_playback_state
 -> AvatarSyncController (generationId) ◀───────┘
 -> ybot.glb/xbot.glb (HOME, PERSON, TIME, YOU)
 -> Caption-only fallback + neutral reset
```

---

## 2. Live Server Preservation
- The standalone server running at `127.0.0.1:8767` (`cedalion-demo-01`, `OpenHands SL-GCN`, `Faster-Whisper base.en`) was **kept running untouched** throughout Phase 4F.
- Checked HTTP `200 OK` live endpoints after Phase 4F updates: `/health`, `/readiness`, `/demo`, `/demo/patient?session=cedalion-demo-01`, `/demo/doctor?session=cedalion-demo-01`.

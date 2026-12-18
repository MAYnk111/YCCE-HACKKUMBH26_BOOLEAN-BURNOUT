# Phase 4F — Versioned Integration Event Schema (`1.0.0`)

**Source Schema Module:** [`src/cedalion/schemas/realtime_events.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/schemas/realtime_events.py)  
**WebSocket Hub & Endpoint:** [`src/cedalion/api/consultation_hub.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/consultation_hub.py), [`src/cedalion/api/v1/websockets.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/api/v1/websockets.py)

---

## 1. Common Envelope Fields
All versioned events inherit `_RealtimeBaseEvent`:
- `schema_version`: `"1.0.0"`
- `event_id`: unique `evt-<12-hex>` identifier
- `sequence_id`: per-producer sequence counter
- `consultation_id`: isolated room key (`[a-zA-Z0-9_-]{3,48}`)
- `timestamp_utc`: ISO-8601 UTC timestamp
- Hub broadcasts also attach `room_event_seq` (monotonic per-room counter).

---

## 2. Defined Event Schemas

| `type` | Class | Direction | Purpose |
|---|---|---|---|
| `landmark_batch` | `LandmarkBatchEvent` | Patient -> Backend | Bounded MediaPipe frame batch, capture FPS, dropped frame count |
| `partial_recognition` | `PartialRecognitionEvent` | Backend/Patient -> Room | Overlapping window gloss candidate, stability flag, `model_mode`, inference ms |
| `finalized_gloss_sequence` | `FinalizedGlossEvent` | Backend/Patient -> Doctor | Finalized gloss sequence, English output, `needs_confirmation`, `is_isolated_baseline` |
| `doctor_transcript` | `DoctorTranscriptEvent` | Doctor -> Room | Partial or final STT transcript, `source_mode`, `stt_confidence`, interruption flag |
| `translated_isl_glosses` | `TranslatedISLEvent` | Doctor/Backend -> Patient | Ordered SOV ISL glosses, `clinical_slots`, verified `SignKitPlaybackPlan`, warnings |
| `avatar_playback_state` | `AvatarPlaybackStateEvent` | Patient/Queue | `generation_id`-guarded state (`queued`/`playing`/`paused`/`resumed`/`completed`/`cancelled`/`reset`) |
| `subtitle_update` | `SubtitleUpdateEvent` | Synchronizer | Synchronized high-contrast caption, `active_gloss`, `gloss_index`, animation availability |
| `connection_status` | `ConnectionStatusEvent` | Hub <-> Clients | Connected/reconnected/disconnected role state, peer counts, `room_event_seq` |
| `uncertainty_confirmation` | `UncertaintyConfirmationEvent` | Safety Gate | Explicit clarification request whenever confidence/margin/coverage requires confirmation |

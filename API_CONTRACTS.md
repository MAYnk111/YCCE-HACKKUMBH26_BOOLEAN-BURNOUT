# Cedalion (MED-04) — AI Backend API & WebSocket Contracts

**Base Prefix:** `/api/v1/ai`  
**Interactive OpenAPI Docs:** `/api/v1/ai/docs` (`openapi.json` at `/api/v1/ai/openapi.json`)  
**Target Consumers:** Flutter Client Team, Firebase Auth Team, WebRTC Transport Team

---

## 1. Authentication & Headers
- **HTTP Header:** `Authorization: Bearer <Firebase_ID_Token>`
- **WebSocket Auth:** `Authorization: Bearer <Firebase_ID_Token>` header or `?token=<Firebase_ID_Token>` query parameter.
- **Auth Modes (`CEDALION_AUTH_MODE`):**
  - `disabled` (local dev default): assigns `role="dev_bypass"`, `authenticated=false`.
  - `optional`: accepts valid Bearer tokens; falls back to `guest` when omitted.
  - `required`: rejects missing or invalid Firebase ID tokens (`401` on REST, `1008` policy violation on WS).
- **Correlation Header:** `X-Request-ID` is echoed on all HTTP responses.

---

## 2. Standard Error Response
All `4xx` / `5xx` REST errors return:
```json
{
  "error_code": "REQUEST_VALIDATION_ERROR",
  "message": "Request payload failed validation.",
  "details": {},
  "request_id": "a1b2c3d4e5f67890",
  "timestamp": "2026-12-18T07:15:00+00:00"
}
```

---

## 3. REST Endpoints

### 3.1 `GET /api/v1/ai/health`
Liveness check.
- **Response (`200 OK`):**
```json
{
  "status": "ok",
  "service": "Cedalion MED-04 AI Backend",
  "version": "0.1.0",
  "env": "dev",
  "timestamp": "2026-12-18T07:15:00+00:00"
}
```

### 3.2 `GET /api/v1/ai/readiness`
Reports exact component readiness across CV, ISL ML, Speech STT, Sign Kit, RAG, Safety, and LangGraph workflows.
- **Response (`200 OK`):**
```json
{
  "ready_for_core_api": true,
  "ready_for_full_inference": false,
  "auth_mode": "disabled",
  "device": "cuda",
  "components": [
    {
      "name": "sign_recognition",
      "status": "not_loaded",
      "phase": "Phase 4",
      "detail": "No trained ISL checkpoint loaded in checkpoints; scheduled for Phase 4."
    }
  ],
  "timestamp": "2026-12-18T07:15:00+00:00"
}
```

### 3.3 `POST /api/v1/ai/translate-to-isl`
Converts doctor English text into normalized SOV-ordered ISL glosses, verified Sign Kit animation steps (or caption fallback), and high-contrast captions.
- **Request:**
```json
{
  "text": "Do you have chest pain?",
  "session_id": "consult-123",
  "preserve_clinical_terms": true
}
```
- **Response (`200 OK`):**
```json
{
  "source_text": "Do you have chest pain?",
  "isl_glosses": ["YOU", "CHEST", "PAIN"],
  "sov_structure": {
    "subject": ["YOU"],
    "object_modifiers": ["CHEST"],
    "verb": ["PAIN"],
    "negation": []
  },
  "animations": [
    {
      "gloss": "YOU",
      "animation_id": null,
      "available": false,
      "duration_ms": 900,
      "fallback_mode": "caption_and_clarification"
    }
  ],
  "coverage_ratio": 0.0,
  "signkit_ready": false,
  "high_contrast_caption": "Do you have chest pain?",
  "warnings": [
    "Sign Kit animation manifest is not loaded yet; high-contrast captions and fallback flags are returned."
  ]
}
```

### 3.4 `POST /api/v1/ai/validate-translation`
Applies clinical confidence thresholds (`CEDALION_CONFIDENCE_HIGH=0.80`, `CEDALION_CONFIDENCE_CONFIRM=0.55`), safety checks, and patient confirmation/correction.
- **Request:**
```json
{
  "session_id": "consult-123",
  "gloss_sequence": ["HEAD", "PAIN", "TWO", "DAY"],
  "candidate_english": "I have had a headache for two days.",
  "confidence": 0.68,
  "patient_confirmed": null,
  "patient_correction": null
}
```
- **Response (`200 OK`):**
```json
{
  "session_id": "consult-123",
  "approved": false,
  "status": "needs_confirmation",
  "confidence_level": "medium",
  "final_english": "I have had a headache for two days.",
  "clarification_prompt": "Confidence (0.68) is below high-confidence threshold (0.80). Please confirm glosses: HEAD, PAIN, TWO, DAY.",
  "safety_warnings": []
}
```

### 3.5 `POST /api/v1/ai/consultation/summary`
Generates a consent-checked consultation summary and confirmation-gated care task proposals (`requires_confirmation: true`, `confirmed: false`).
- **Request:**
```json
{
  "session_id": "consult-123",
  "turns": [
    {
      "speaker": "patient",
      "text": "I have had chest pain since yesterday.",
      "glosses": ["YESTERDAY", "CHEST", "PAIN"],
      "confidence": 0.86,
      "confirmed": true
    }
  ],
  "verified_doctor_instructions": ["Monitor temperature twice daily."],
  "patient_consent_for_summary": true
}
```

---

## 4. WebSocket Contracts

### 4.1 `WS /api/v1/ai/ws/sign-recognition`
Query parameter optional: `?session_id=<id>` (and `?token=<id_token>` if auth enabled).

**Client → Server Events (`SignRecognitionWSClientEvent`):**
- `session_start`: `{"type": "session_start", "sequence_id": 1}`
- `landmark_frame`:
```json
{
  "type": "landmark_frame",
  "sequence_id": 2,
  "frame": {
    "frame_index": 0,
    "timestamp_ms": 1000,
    "left_hand": [],
    "right_hand": [{"x": 0.5, "y": 0.4, "z": 0.0}],
    "pose": [],
    "face": []
  }
}
```
*(Note: `left_hand` and `right_hand` must have exactly `0` or `21` points; `pose` up to `33`; `face` up to `478`.)*
- `end_of_utterance`: `{"type": "end_of_utterance", "sequence_id": 3}`
- `ping`: `{"type": "ping", "sequence_id": 4}`

**Server → Client Events (`SignRecognitionWSServerEvent`):**
- `session_ack`, `frame_ack`, `partial_gloss`, `final_translation`, `clarification_required`, `pong`, `error`.

### 4.2 `WS /api/v1/ai/ws/speech`
Query parameter optional: `?session_id=<id>`.

**Client → Server Events (`SpeechWSClientEvent`):**
- `session_start` / `audio_config`: `{"type": "audio_config", "sample_rate_hz": 16000, "encoding": "pcm_s16le", "sequence_id": 1}`
- `audio_chunk`: `{"type": "audio_chunk", "audio_b64": "<base64>", "sample_rate_hz": 16000, "sequence_id": 2}`
- `transcript_input`: `{"type": "transcript_input", "text": "Drink water regularly", "sequence_id": 3}`
- `end_of_speech`: `{"type": "end_of_speech", "sequence_id": 4}`
- `ping`: `{"type": "ping", "sequence_id": 5}`

**Server → Client Events (`SpeechWSServerEvent`):**
- `session_ack`, `stt_partial`, `stt_final`, `patient_signed_output` (includes `caption_text`, `isl_glosses`, and `animations`), `pong`, `error`.

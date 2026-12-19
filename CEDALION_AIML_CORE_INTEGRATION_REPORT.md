# Cedalion AIML + Core Branch Integration Report

**Target Integration Branch:** `aiml`  
**Merged Sources:**
- Local AIML Phases 4F–4N work (`backup/aiml-phase4n-work`, commit `adc9a6f`, preserving `phase4g-ctc-training` backup `backup/pre-integration-phase4g-5d27593` at `5d27593`) merged cleanly into `aiml` (`11a86f2`).
- Core Flutter + Supabase + WebRTC branch (`origin/core-app`, commit `78fbccf`) merged into `aiml` via `--allow-unrelated-histories` (`7a0d1fb`), resolving only `.gitignore` and `.env.example` cleanly.

---

## 1. Repository Audit Summary
- **Pre-merge branch audit:** Documented in `CEDALION_PHASE1_BRANCH_COMPARISON_REPORT.md`.
- **Conflict resolution:** `origin/core-app` carried an orphan commit root; code modules had zero filename collisions (`lib/`, `supabase/`, `test/` from Core vs `src/`, `scripts/`, `tests/` from AIML). Only `.gitignore` and `.env.example` required manual 2-way combination.
- **Safety protections maintained:**
  - Zero edits pushed to `core-app` or `master`.
  - No datasets, `.pt`/`.ckpt` weights, `.env`, or TURN credentials staged.
  - Existing live FastAPI demo server on `127.0.0.1:8767` (`task-1311`) left running untouched (`HTTP 200 ok`).

---

## 2. Authentication & Security Changes
- **Config (`src/cedalion/core/config.py`, `.env.example`):**
  - Added `supabase_url`, `supabase_anon_key`, `supabase_jwt_secret`, `turn_server_url`, `turn_username`, `turn_credential`.
  - Widened `cors_origins` and added `cors_origin_regex` (`^https?://(localhost|127\.0\.0\.1)(:\d+)?$`) so Flutter Web dev servers and `8767`/`18769` work cleanly (`src/cedalion/main.py`).
- **Auth Verifier (`src/cedalion/core/security.py`, `pyproject.toml`):**
  - Extended `FirebaseAuthVerifier.verify_bearer_token` with Supabase HS256 JWT validation via `PyJWT>=2.8.0` and fallback `/auth/v1/user` verification via `httpx`.
  - Extracted role context cleanly (`cedalion_role` / `user_metadata.role` / `app_metadata.role`).
  - Updated `authenticate_websocket` to reuse `app.state.container.auth_verifier`.
- **Role Enforcement (`src/cedalion/api/v1/websockets.py`):**
  - When `CEDALION_AUTH_MODE=required`, `/ws/consultation/{consultation_id}` rejects connections whose authenticated JWT role does not match the requested `?role=patient|doctor` query parameter (`WS_1008_POLICY_VIOLATION`, unless `admin`).

---

## 3. Architecture of Integrated System
- **Unified Consultation Room (`consultation_id`):**
  - Core's Supabase `call_sessions.id` (36-char UUID) satisfies `validate_consultation_id()` (`^[a-zA-Z0-9_-]{3,48}$`) directly.
  - Core's `LiveConsultationScreen` (`lib/features/consultation/live_consultation_screen.dart`) connects both Supabase Realtime (`consultation_transcripts`, `webrtc_signal`) and FastAPI `WS /api/v1/ai/ws/consultation/{session.id}`.
- **Two-Layer Compatibility:**
  - Flutter Core UI keeps Supabase P2P `flutter_webrtc` signaling + `consultation_transcripts` persistence AND integrates FastAPI Sign-Kit avatar embed + phrase-fingerspelling + Doctor confirmation broadcast + SL-GCN recognition events.
  - Standalone FastAPI HTML UIs (`doctor.html`, `patient.html`) share `webrtc_peer.js` over `/ws/consultation/{id}` + `/api/v1/ai/webrtc/ice-config`.

---

## 4. WebRTC Video & Audio Calling Setup
- **Backend ICE Config Endpoint (`src/cedalion/api/v1/webrtc.py`):**
  - `GET /api/v1/ai/webrtc/ice-config` serves Google STUN (`stun.l.google.com:19302`, `stun1.l.google.com:19302`) and appends TURN (`turn_server_url`, `turn_username`, `turn_credential`) strictly from environment settings (`CEDALION_TURN_*` or `TURN_*`) with no hardcoded secrets.
- **Consultation Room Signaling Relay (`src/cedalion/api/consultation_hub.py`, `src/cedalion/api/v1/websockets.py`):**
  - Added `ConsultationHub.relay_ephemeral_signal()` supporting `webrtc_ready`, `webrtc_offer`, `webrtc_answer`, `webrtc_ice`, `webrtc_hangup`, and `media_state`.
  - Enforces strict `consultation_id` room scoping, suppresses self-echo (`cid != sender_connection_id`), and keeps WebRTC SDP/ICE strictly ephemeral (never stored in `room.history`, preventing stale SDP replay on page refresh).
- **Flutter & Browser WebRTC Controllers:**
  - `WebRtcCallController` (`lib/core/services/webrtc_call_service.dart`): accepts `extraIceServers`, broadcasts `'media_state'` on `toggleMic()`/`toggleCamera()`, syncs `remoteMicEnabled`/`remoteCameraEnabled`, and preserves buffered ICE/restart/timeout recovery.
  - `CedalionWebRtcPeer` (`src/cedalion/signkit/webrtc_peer.js`, served at `GET /api/v1/ai/signkit/webrtc-peer.js`): shared by `doctor.html` and `patient.html`.

---

## 5. Role-Dependent Consultation Views (`LiveConsultationScreen`)
- **UI Layout Preserved:** Kept Core's existing `LiveConsultationScreen` header, remote viewport, 2-column split row (`You` + right split pane), action strip (`Captions`, `Smart Memo`, `Pain Map`/`Records`), `consultation_transcripts` list + composer, and bottom call bar untouched in visual design.
- **Patient Role (`!isDoctor`):**
  - Remote video + Doctor speech/confirmed high-contrast subtitles (`Captions` toggle).
  - Right split pane embeds `SignKitAvatarPanel` (`lib/features/consultation/widgets/signkit_avatar_panel.dart` + conditional Web `HtmlElementView` / Android & iOS `WebViewWidget` / desktop fallback) showing Doctor signed/fingerspelled output + speed control (`0.75x / 1.0x / 1.25x / 1.5x`).
- **Doctor Role (`isDoctor`):**
  - Remote video + Patient ISL-to-English subtitles + remote mute status.
  - Right split pane (`Patient Sign → Text`) displays live Patient recognition + confidence % + **`Confirm`** / **`Clarify`** actions whenever `needsConfirmation == true` (never auto-commits uncertain signs).
  - Doctor composer enforces explicit **`Confirm & Sign`** review gate before writing to `consultation_transcripts` and calling `/api/v1/ai/demo/consultation/{id}/doctor-response`.

---

## 6. Doctor Speech/Text-to-ISL & Sign-Kit Integration
- **`FastApiAiGateway` (`lib/core/services/ai_backend_interfaces.dart`):**
  - Fixed `isConfigured` bug that rejected `localhost`.
  - Connected `connect()` / `disconnect()` via platform-conditional `CedalionWsChannel` (`ws_transport_io.dart` / `ws_transport_web.dart` using `web: ^1.1.1`).
  - Wired `synthesizeSigningGloss()` to `POST /api/v1/ai/signkit/phrase-fingerspell` (`Priority 1` word anim `HOME`/`PERSON`/`TIME`/`YOU` -> `Priority 2` sequential `A`–`Z` **English Fingerspelling** -> `Priority 3` caption fallback; zero generic head-nod fallbacks).
  - Wired `confirmAndBroadcastDoctorResponse()`, `transcribeDoctorAudio()`, and `fetchIceConfig()`.
- **Embeddable Sign-Kit Avatar (`src/cedalion/signkit/avatar_embed.html`, `GET /api/v1/ai/signkit/avatar-embed`):**
  - Responsive Three.js `ybot.glb`/`xbot.glb` embed with `ResizeObserver`, Mixamo bone-map full neutral reset, clear `Sign-Kit Word` / `English Fingerspelling` / `Caption Only` badges, and `postMessage` playback control.

---

## 7. Verification Scope & Honest Hardware Limits
- **Python Automated Suite (`pytest`):** **138 passed, 10 warnings, 0 failed, 0 skipped** (`$env:PYTHONPATH = 'src'; python -m pytest -q`), including new `tests/test_core_aiml_integration.py` covering Supabase JWT auth, role-enforced WS rejection, `webrtc/ice-config`, WebRTC signaling isolation/no-echo/ephemeral refresh, and Sign-Kit embed routes.
- **Flutter Static & Widget Tests:**
  - `flutter analyze`: **No issues found!**
  - `flutter test`: **5 passed, 0 failed** (`test/widget_test.dart`, verifying AuthScreen, Doctor portal gate, `FastApiAiGateway` localhost + URL generation, `LiveConsultationScreen` fallback layout at `390x844`, and `SignKitAvatarPanel` `"English Fingerspelling"` label + speed toggle).
  - `flutter build web --no-pub`: **Built `build\web` cleanly** (exit code 0), confirming conditional Web/IO imports compile for Web + Wasm dry run.
- **JS Syntax & DOM Integrity:** `node --check` passed on `webrtc_peer.js` and extracted `<script>` blocks of `doctor.html`, `patient.html`, `player.html`, and `avatar_embed.html`; duplicate DOM IDs: `0` across all 4 HTML files.
- **Live Browser E2E Verification on `http://127.0.0.1:18769` (`doctor`, `patient`, `avatar-embed`):**
  - Verified HTTP 200, Doctor `Match & Preview` (`"You have fever today"` -> `YOU` word anim + `HAVE`/`FEVER`/`TODAY` A–Z steps), `Confirm & Send` broadcast to Patient, synchronized `English Fingerspelling` animation progression, Sample Patient `DOCTOR` (`93%`) synced into Doctor card & history, `avatar-embed` playback completion on desktop (`1280x800`) and mobile (`390x844` with zero horizontal overflow), and zero JS console errors.
- **Real Two-Device Camera/Mic WebRTC Limitation:** Physical multi-device webcam/microphone & STUN/TURN media NAT traversal calls were **not** executed in this headless sandbox (verified WebRTC UI panels, ICE config API, signaling isolation/reconnect, and Flutter/Web compilation; live physical two-device LAN/WAN media call requires human testing on physical phones/laptops with `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `FASTAPI_BASE_URL`, and `TURN_SERVER_URL` set in `.env`).

---

## 8. Known Limitations & Safety Disclosures
1. OpenHands SL-GCN remains an isolated-sign baseline (263 INCLUDE classes, small non-clinical smoke evaluation only); Phases 4G experimental CTC models remain disabled in clinical consultations.
2. Sign-Kit currently provides 4 word animations (`HOME`, `PERSON`, `TIME`, `YOU`) plus `A`–`Z` alphabet animations; fallback is explicitly badged **English Fingerspelling**, not fluent ISL grammar translation.
3. No physical microphone / dual-device camera media packets were traversed over external STUN/TURN relays during automated verification.

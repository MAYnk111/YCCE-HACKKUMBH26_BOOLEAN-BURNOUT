# CEDALION — PHASE 1 BRANCH COMPARISON & INTEGRATION PLAN

**Audit Timestamp:** 2026-12-19  
**Remote:** `origin` (`https://github.com/MAYnk111/YCCE-HACKKUMBH26_BOOLEAN-BURNOUT.git`)

---

## 1. Branch Inventory & History Topology

| Branch / Ref | Tip Commit | Framework / Scope | Relationship |
|---|---|---|---|
| `origin/aiml` / local `aiml` | `f0dd437` | Python FastAPI AIML backend + Sign-Kit Phases 0–7, 4A–4E | Ancestor of `phase4g-ctc-training`. |
| local `phase4g-ctc-training` + working tree | `5d27593` + uncommitted Phases 4G.1–4N | Complete AIML backend (`realtime_bridge`, OpenHands SL-GCN, CTC Transformer, TCN-BiGRU, Faster-Whisper STT, Sign-Kit `Words/4` + `Alphabets/26`, `clinical_expressions.py` 15 phrases, `diagnostics.py`, full-phrase A–Z fallback, `134` passing pytest tests) | Ahead of `origin/aiml` by Phases 4F–4G + uncommitted Phases 4G.1–4N. |
| `origin/core-app` | `78fbccf` | Flutter `3.41.2` / Dart `3.11.0` cross-platform app (`lib/`, `web/`, `android/`, `windows/`, `supabase/`, `pubspec.yaml`) with Supabase Auth, `call_sessions`, `LiveConsultationScreen`, `WebRtcCallController` (`flutter_webrtc` + Supabase Realtime broadcast + STUN/TURN), Smart Memo, Pain Map | **Orphan root history** (`git merge-base` with `origin/aiml` and `HEAD` is empty). |
| `origin/agents` | `0a3cb4c` | LangGraph/Gemini agent branch off `origin/aiml` (`src/cedalion/agents/`) | Out of `aiml + core-app` integration scope unless needed later. |

---

## 2. Capabilities by Branch

| Capability | `origin/core-app` (`78fbccf`) | Latest AIML (`5d27593` + Phase 4N working tree) |
|---|---|---|
| Authentication & Roles | Supabase Auth (`doctor`, `patient`, `HACKATHON_DEMO_MODE`, RLS SQL) | Firebase/optional/disabled auth (`src/cedalion/core/security.py`); needs Supabase JWT verification for unified auth |
| Consultation Rooms | Supabase `call_sessions`, `appointments`, `consultation_transcripts` | In-memory `ConsultationHub` (`src/cedalion/api/consultation_hub.py`) keyed by `consultation_id` (`[a-zA-Z0-9_-]{3,48}`, accepts UUIDs) |
| WebRTC Audio/Video | Genuine `flutter_webrtc` P2P (`WebRtcCallController`) + Supabase Realtime broadcast SDP/ICE + STUN + `.env` TURN | WebSocket patient frames & doctor audio (`ws/consultation/{cid}`), now adding dual WebRTC STUN/TURN + WS signaling |
| Patient → Doctor Recognition | Stubbed (`FastApiAiGateway` points to unimplemented `/ws/sign-translate`) | Active MediaPipe Holistic + OpenHands SL-GCN isolated baseline + safety gating + Phase 4K visual debugger |
| Doctor → Patient Avatar & Signing | Static `"3D Signing Avatar"` text card placeholder + `FastApiAiGateway` pointing to unimplemented `/api/v1/sign/gloss` | Faster-Whisper `base.en` STT, `TextToISLConverter`, 15 clinical expressions registry, Three.js Sign-Kit avatar (`HOME`/`PERSON`/`TIME`/`YOU` + full-phrase `A`–`Z` English fingerspelling, zero generic head movement) |
| Consultation UI | Complete Flutter `LiveConsultationScreen` (Consultation header, remote video, local video, split AI/Avatar card, Captions, Smart Memo, Pain Map/Records, transcript stream, mic/cam/switch/end-call) | Standalone demo pages (`doctor.html`, `patient.html`, `player.html`) |

---

## 3. Overlap, Conflicts & Environment Findings

- **Overlapping File Paths (`origin/core-app` vs `HEAD`):** Only `.gitignore` and `.env.example` overlap across the entire repository; zero source code filename collisions exist (`lib/`+`supabase/` vs `src/`+`tests/`).
- **Local Toolchain Verified:** `C:\flutter\bin\flutter.bat` & `C:\src\flutter\bin\flutter.bat` (`Flutter 3.41.2 • Dart 3.11.0`) and Python `3.12.10` (`pytest 134 passed`) + Node `node --check` are installed.
- **Key Integration Bugs Identified:**
  1. `FastApiAiGateway.isConfigured` in `origin/core-app` rejects `localhost` URLs (`!_httpBaseUrl.contains('localhost')`), preventing local FastAPI connection.
  2. `FastApiAiGateway` routes (`/ws/sign-translate`, `/api/v1/sign/gloss`) do not match AIML routes (`/api/v1/ai/ws/consultation/{cid}`, `/api/v1/ai/signkit/phrase-fingerspell`, `/api/v1/ai/speech/transcribe`).
  3. `src/cedalion/core/security.py` verifies Firebase tokens only; needs Supabase JWT/session verification alongside `disabled`/`optional`/`required` modes.

---

## 4. Safety Backup & Merge Strategy

1. Create recoverable Git backup references before switching or merging:
   - `backup/pre-integration-phase4g-5d27593` at `5d27593`.
   - Snapshot branch `backup/aiml-phase4n-work` committing all Phases 4G.1–4N modifications and new reports/tests cleanly (verifying zero datasets, checkpoints, or `.env` secrets are staged).
2. Checkout `aiml` (`f0dd437`), fast-forward/merge `backup/aiml-phase4n-work` into `aiml` (`--no-ff`).
3. Merge `origin/core-app` into `aiml` (`git merge --allow-unrelated-histories --no-ff origin/core-app`), resolving `.gitignore` and `.env.example` cleanly by combining both ecosystems' entries.
4. Implement Phase 2–8 unified Auth, Consultation WebRTC + Role-Based Avatar & Subtitles integration across Python FastAPI and Flutter `LiveConsultationScreen` (preserving existing Core UI hierarchy and Smart Memo / Pain Map), run full Python + Flutter + Browser tests, and push `aiml` safely.

# Cedalion MED-04 — Two-Way Indian Sign Language (ISL) Telehealth Bridge

Cedalion is a full-stack inclusive telehealth platform enabling real-time bidirectional communication between Deaf/hard-of-hearing patients (using Indian Sign Language and touch-based pain mapping) and clinicians (using speech/text, 3D Sign-Kit avatar playback, and an AI Clinical Assistant).

---

## Core Capabilities

- **Live WebRTC Audio/Video Consultation** (Flutter Web + Android + FastAPI WebSocket signaling + Supabase Realtime).
- **Patient → Doctor (Sign-to-Text):**
  - MediaPipe Holistic + standalone `HandLandmarker` fallback for tight/portrait mobile frames.
  - OpenHands SL-GCN isolated-sign recognition baseline (`263` INCLUDE classes) with confidence & stability gating.
  - Opt-in **Developer Diagnostics** (Doctor-only live skeleton overlay, L/R hand & pose landmark counts, FPS, latency, Top-5 predictions).
  - Temporary **Demo Recognition Mode** (`CEDALION_DEMO_RECOGNITION`) for fallback demo phrases without touching clinical records.
- **Doctor → Patient (Speech/Text-to-ISL Avatar):**
  - Faster-Whisper (`base.en`) speech-to-text + editable clinician confirmation gate.
  - Clinical SOV gloss reconstruction + Sign-Kit 3D WebGL avatar (`ybot` / `xbot`) with A–Z English fingerspelling fallback and synchronized subtitles.
- **Interactive Touch Pain Map:**
  - Patient-facing Front/Back multi-region body selector with per-region intensity, symptom, duration, and note.
  - Real-time Doctor-side highlighted body map (`DoctorPainReportCard`) and consultation state hydration.
- **Transcript-Driven AI Clinical Assistant (`agents` integration):**
  - Triggered on confirmed Doctor transcript segments (`POST /api/v1/agents/process-consultation`).
  - LangGraph orchestration with Gemini LLM, patient-scoped FAISS RAG, APScheduler reminders, follow-ups, clarification prompts, and Smart Memo drafts (all clinical actions gated behind explicit clinician approval).

---

## Quick Start

### 1. Environment Setup

Copy `.env.example` to `.env` and configure your credentials (never commit `.env`):

```bash
cp .env.example .env
```

Key variables:
- `CEDALION_DATA_DIR` — Path to local MediaPipe/OpenHands/Whisper model assets.
- `CEDALION_AUTH_MODE` — `disabled` (local demo) or `required` (Supabase JWT).
- `CEDALION_DEMO_RECOGNITION` — `true` or `false` (temporary demo recognition fallback).
- `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` — Supabase project config.
- `LLM_PROVIDER`, `LLM_MODEL`, `GOOGLE_API_KEY` — Gemini configuration for the AI Clinical Assistant.

### 2. Run the FastAPI Backend (`18769`)

```powershell
$env:PYTHONPATH = 'src'
$env:CEDALION_DATA_DIR = 'C:\Users\ADMIN\cedalion_data'
$env:CEDALION_AUTH_MODE = 'disabled'
$env:CEDALION_RECOGNIZER_BACKEND = 'openhands_slgcn'
$env:CEDALION_DEVICE = 'cuda'
python -m uvicorn cedalion.main:app --host 0.0.0.0 --port 18769
```

### 3. Run Flutter Web (Chrome)

```powershell
flutter run -d chrome --web-port=8080 `
  --dart-define=SUPABASE_URL=<YOUR_SUPABASE_URL> `
  --dart-define=SUPABASE_PUBLISHABLE_KEY=<YOUR_SUPABASE_KEY> `
  --dart-define=HACKATHON_DEMO_MODE=true `
  --dart-define=FASTAPI_BASE_URL=http://127.0.0.1:18769 `
  --dart-define=FASTAPI_WS_URL=ws://127.0.0.1:18769/api/v1/ai/ws
```

### 4. Run Flutter Android (Physical Device via ADB)

```powershell
adb reverse tcp:18769 tcp:18769
flutter run -d <ANDROID_DEVICE_ID> `
  --dart-define=SUPABASE_URL=<YOUR_SUPABASE_URL> `
  --dart-define=SUPABASE_PUBLISHABLE_KEY=<YOUR_SUPABASE_KEY> `
  --dart-define=HACKATHON_DEMO_MODE=true `
  --dart-define=FASTAPI_BASE_URL=http://127.0.0.1:18769 `
  --dart-define=FASTAPI_WS_URL=ws://127.0.0.1:18769/api/v1/ai/ws
```

---

## Verification & Tests

```powershell
# Python full test suite
$env:PYTHONPATH = 'src'
python -m pytest -q

# Flutter static analysis, unit/widget tests, and web build
flutter analyze --no-pub
flutter test --no-pub
flutter build web --no-pub
```

# Cedalion MED-04 — Post-Consultation Agentic AI Integration Report

## 1. Git Branch & Commits

- **Branch:** `agents` (remote `https://github.com/MAYnk111/YCCE-HACKKUMBH26_BOOLEAN-BURNOUT.git`)
- **Base Commit:** `3037935` (`origin/phase4f-realtime-integration`)
- **Milestone Commits on `agents`:**
  - `b1e4464` `feat(agents): initialize token-efficient LLM foundation`
  - `1fbaf52` `feat(agents): implement reminder followup and memo agents`
  - `9ea62bb` `feat(rag): add patient-scoped FAISS retrieval`
  - `4c37e0d` `feat(orchestration): add LangGraph approval workflow`
  - `8d951cc` `feat(api): integrate agent endpoints and scheduler`
  - `db32f2d` `test(agents): validate consultation automation`
  - Docs commit (`AI_AGENTS_INTEGRATION.md`) pushed on top of `db32f2d`
- Other branches (`aiml`, `core-app`, `phase4f-realtime-integration`, `phase4g-ctc-training`, default branch) were left completely untouched.

## 2. Implemented Agents

1. **Smart Reminder Agent** (`src/cedalion/agents/services.py`, `src/cedalion/agents/scheduler.py`)
   - Supports `medication`, `exercise`, `hydration`, and `test` reminders with `one_time` and `recurring` schedules in `APP_TIMEZONE` (`Asia/Kolkata`).
   - Preserves decimal dosages, units, frequency, duration, and clinical negation (`negated=True` blocks dose scheduling and preserves a safety alert).
   - Flags missing/ambiguous times (`needs_confirmation=True`) until doctor confirmation or `reminder_time_overrides`.
   - Deduplicates within a consultation (`seen_keys`) and in SQLite (`UNIQUE(patient_id, dedupe_key)`).
   - Supports acknowledge, snooze, cancel, synthetic test trigger, and APScheduler SQLite restart recovery.
2. **Follow-up Agent** (`src/cedalion/agents/services.py`)
   - Resolves relative date expressions (`tomorrow`, `in N days`, `next week`, weekdays) in `Asia/Kolkata`.
   - Tracks `pending`, `confirmed`, `completed`, `cancelled` states and `is_overdue`.
   - Supports patient progress check-ins generating doctor-facing review summaries without automatically altering prescriptions or treatments.
   - Leaves `booking_confirmed=False` unless explicitly confirmed.
3. **Medical Memo Agent** (`src/cedalion/agents/services.py`)
   - Formats 7-section structured patient memos (symptoms, doctor observations, doctor-stated diagnosis if present, medications, tests/care, follow-up requirements, warnings) with source segment IDs.
   - Allows doctor edits (`memo_edits`) before approval and produces ISL glosses + accessible text via Cedalion's existing `TextToISLConverter`.

## 3. LLM Configuration, Calls & Token Consumption

- **Configured Model:** `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite` (alternative configurable via `LLM_MODEL=gemini-3.1-flash-lite`, `LLM_TEMPERATURE=0`, `LLM_MAX_OUTPUT_TOKENS=1024`, `LLM_MAX_RETRIES=1`, minimum thinking budget `0`).
- **Credentials Status on Test Machine:** Neither `GOOGLE_API_KEY` nor `GEMINI_API_KEY` is configured in the environment. Therefore:
  - **Live Gemini API calls:** `0` (`test_live_gemini_single_call_extraction` cleanly skipped).
  - **Mocked unit verification (`SpyExtractor`):** Verified **strictly 1 structured extraction call per normal consultation** (`llm_calls=1`), `0` additional calls on cache hit (keyed by `patient_id`, `consultation_id`, `transcript_version`, `content_hash`), and rejection on truncated `MAX_TOKENS` output (`TruncatedExtractionError`).
  - **Live port `8768` demo fallback verification (`allow_demo_fallback=True`):** Explicit deterministic local demo fallback (`provider=local_demo_fallback`, `model=deterministic-demo-extractor`, `llm_calls=0`, `input_tokens=0`, `output_tokens=0`, `latency_ms=0.24`).

## 4. Patient-Scoped FAISS Vector RAG Results

- **Backend:** `faiss-cpu` (`IndexFlatIP`) with local `sentence-transformers/all-MiniLM-L6-v2` (384-dim normalized embeddings, `local_files_only=True` cache-first loading).
- **Isolation & Safety:** Separate disk directory + FAISS index per `sha256(patient_id)[:24]`; `authorize_patient_access` enforces ownership before retrieval; rejects unapproved indexing; `RAG_TOP_K=3`; `should_retrieve_rag` skips RAG when historical cue words are absent.
- **Verified Integration Results:**
  - `test_real_sentence_transformers_and_faiss_patient_rag`: Indexed `1` approved synthetic memo for `patient-minilm-A`, persisted to disk, reloaded cleanly, and retrieved `1` matching hit for `"cough syrup bedtime dosage"` (`score > 0.25`).
  - Live port `8768` HTTP probe: Approved consultation indexed **2 documents** (`approved_memo` + `approved_followup`); `POST /api/v1/agents/memos/search` returned `200` with `2` hits (`top score = 0.6729`).
  - Cross-patient isolation test verified `AuthorizationError` when `patient-B` attempts to query `patient-A`.

## 5. LangGraph & LangSmith Status

- **LangGraph (`src/cedalion/agents/graph.py`):** Compiled `StateGraph` with `MemorySaver` checkpointer and `interrupt_before=["persist_approved"]`:
  - `START -> validate_input -> optional_rag_retrieval -> extract_structured -> [reminder_agent, followup_agent, memo_agent] -> consolidate_outputs -> safety_validation -> (doctor approval interrupt) -> persist_approved -> activate_schedules -> END`
  - Unapproved runs never persist approved records, never schedule APScheduler jobs, and never index into FAISS.
  - Restart recovery in `approve_run()` reconstructs approval state cleanly from SQLite (`cedalion_agents.db`).
- **LangSmith (`src/cedalion/agents/config.py`):** Telemetry hooks configured with `LANGSMITH_TRACING=false` and `LANGSMITH_RAW_PATIENT_DATA=false` by default (redacted patient refs only). Live LangSmith tracing was **not exercised** because `LANGSMITH_API_KEY` is unset.

## 6. Scheduler & Notification Adapter Results

- **Engine:** APScheduler `BackgroundScheduler` + `SQLAlchemyJobStore` persisted in SQLite (`cedalion_agents.db`).
- **Adapter:** Local SQLite notification adapter (`local_notification_adapter`; Firebase Cloud Messaging skipped because Firebase credentials and device tokens are not configured).
- **Verified Firing Results:**
  - `test_real_apscheduler_synthetic_reminder_fires_and_writes_local_notification`: Real scheduled job fired (`2s` test delay) and recorded `status="delivered_local"`.
  - Live port `8768` HTTP probe: `POST /api/v1/agents/reminders/test-trigger` (`delay_seconds=5`) fired within ~5s and `GET /api/v1/agents/notifications` returned `1` `delivered_local` notification.
  - Restart recovery verified with two sequential `AgentsSQLiteStore` + `PersistentReminderScheduler` instances sharing `restart.db`.

## 7. API Contracts (`/api/v1/agents`)

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/agents/health` | LLM, LangGraph, RAG, Scheduler, and LangSmith readiness |
| `GET` | `/api/v1/agents/demo` | Browser demo UI |
| `POST` | `/api/v1/agents/process-consultation` | Run extraction + 3 agents up to doctor approval gate |
| `GET` | `/api/v1/agents/runs/{run_id}` | Inspect run state & agent proposals |
| `POST` | `/api/v1/agents/runs/{run_id}/approve` | Doctor review/edit & approval to persist, schedule, index RAG |
| `GET` | `/api/v1/agents/reminders` | List reminders (`patient_id`, `status`, `approved_only`) |
| `POST` | `/api/v1/agents/reminders/test-trigger` | Schedule synthetic test notification (5–120s) |
| `POST` | `/api/v1/agents/reminders/{id}/acknowledge` | Acknowledge approved reminder |
| `POST` | `/api/v1/agents/reminders/{id}/snooze` | Snooze approved reminder (`{"minutes": 15}`) |
| `POST` | `/api/v1/agents/reminders/{id}/cancel` | Cancel reminder & remove scheduled job |
| `GET` | `/api/v1/agents/followups` | List follow-ups |
| `POST` | `/api/v1/agents/followups/{id}/checkin` | Record patient progress check-in |
| `GET` | `/api/v1/agents/memos` | List approved medical memos |
| `POST` | `/api/v1/agents/memos/search` | Search patient-scoped approved memos via FAISS RAG |
| `GET` | `/api/v1/agents/notifications` | List local delivered reminder notifications |

Example `POST /api/v1/agents/process-consultation` payload:
```json
{
  "consultation_id": "consult-demo-01",
  "patient_id": "patient-demo-01",
  "doctor_id": "doctor-demo-01",
  "transcript_version": 1,
  "use_rag": true,
  "allow_demo_fallback": false,
  "segments": [
    {"segment_id": "seg-1", "speaker": "doctor", "text": "Take Amoxicillin 0.5 mg at 08:00 for 5 days.", "confirmed": true},
    {"segment_id": "seg-2", "speaker": "doctor", "text": "Do not take Ibuprofen 400 mg. Follow up in 5 days.", "confirmed": true}
  ]
}
```

## 8. Test Results

- **Mocked & Unit Suite (`python -m pytest tests/test_agents_mocked.py -v`):**
  - `8 passed` (`test_single_llm_call_extraction_dosage_negation_timezone_and_approval_enforcement`, `test_safety_validator_enforces_negation_and_flags_dose_mismatch`, `test_duplicate_prevention_scheduler_restart_recovery_and_overdue_checkins`, `test_cross_patient_rag_isolation_and_unauthorized_requests`, `test_prompt_injection_and_truncated_or_failed_llm_output`, `test_gemini_extractor_rejects_max_tokens_truncation`, `test_end_to_end_fastapi_endpoints_with_auth_and_actions`, `test_required_auth_blocks_unauthenticated_agent_endpoints`).
- **Integration Suite (`python -m pytest tests/test_agents_integration.py -v`):**
  - `2 passed, 1 skipped` (`test_real_apscheduler_synthetic_reminder_fires_and_writes_local_notification` PASSED; `test_real_sentence_transformers_and_faiss_patient_rag` PASSED; `test_live_gemini_single_call_extraction` SKIPPED due to unset `GOOGLE_API_KEY`).
- **Baseline Regression Check (`tests/test_health_and_config.py`, `tests/test_translation_and_safety.py`, `tests/test_phase4f_realtime_integration.py`):**
  - `12 passed, 3 failed` — the 3 failures are pre-existing environment skips/assertions expecting `./external/Sign-Kit` assets (`signkit_adapter == not_loaded`), which is gitignored (`external/`).

## 9. Demo URL & Run Commands

- **Demo URL:** `http://127.0.0.1:8768/api/v1/agents/demo` (preserves existing ML/Sign-Kit demo on port `8767`)
- **Launch via PowerShell:**
  ```powershell
  .\scripts\run_agents_demo.ps1
  ```
- **Or direct Uvicorn command:**
  ```powershell
  $env:PYTHONPATH="src"
  python -m uvicorn cedalion.main:app --host 127.0.0.1 --port 8768
  ```

## 10. Core Integration Instructions

- Send confirmed transcript segments emitted by the core ASR / ISL consultation pipeline to `POST /api/v1/agents/process-consultation`.
- Present `proposed_reminders`, `proposed_followups`, `proposed_memo`, `clarifications`, and `safety_warnings` in the Doctor Portal review UI.
- Only commit clinical activation by calling `POST /api/v1/agents/runs/{run_id}/approve` from an authenticated doctor context.
- Consume `proposed_memo.accessible_isl_text` / `isl_glosses` directly for Sign Kit patient playback.
- Existing recognition (`cedalion/ml`, `vision`), speech (`cedalion/speech`), avatar (`cedalion/signkit`), and SOV translation (`cedalion/language`) modules were not modified.

## 11. Remaining Blockers

1. **Live Gemini API Key Missing:** Set `GOOGLE_API_KEY` and test `test_live_gemini_single_call_extraction` against `gemini-3.5-flash-lite` (or `gemini-3.1-flash-lite`) to verify real provider schema compatibility and live token counts.
2. **LangSmith Credentials Missing:** Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` to verify remote synthetic trace ingestion.
3. **FCM / Push Device Tokens Missing:** Reminder delivery currently uses `local_notification_adapter` in SQLite; wire FCM device tokens when Flutter push registration is connected.

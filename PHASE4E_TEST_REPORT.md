# Phase 4E — Verification, Test & Live Demo Health Report

**Branch:** `aiml`  
**Verification Date:** 2026-12-18

---

## 1. Automated Test Results (Executed After All Phase 4E Code Edits)
- **Command (`BypassSandbox: true`, full access to `C:\Users\ADMIN\cedalion_data`):** `pytest -q`
- **Result:** **`93 passed, 8 warnings in 50.78s`** (`0` failed, `0` skipped), including all `5` new tests in [`tests/test_phase4e_improvements.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4e_improvements.py) and all Phase 1–7, 4A–4D regression tests.
- **Sandboxed Run (restricted `cedalion_data` read):** `87 passed, 5 skipped, 1 failed in 8.18s` (expected sandbox `PermissionError` in `test_end_to_end_real_whisper_audio_to_isl_when_model_cached`).

---

## 2. Live Demo Verification (`127.0.0.1:8767`, Session `cedalion-demo-01`)
- **Daemon Status:** Kept running continuously (`uvicorn` untouched; OpenHands SL-GCN weights untouched; Faster-Whisper `base.en` active).
- **Verified HTTP Probes (Concurrent / Post Phase 4E):**
  - `GET /api/v1/ai/health` → `200 OK` (`{"status": "ok"}`)
  - `GET /api/v1/ai/readiness` → `200 OK` (`['auth_mode', 'components', 'device', 'ready_for_core_api', 'ready_for_full_inference', 'timestamp']`)

---

## 3. Clear Separation of Results
1. **Implemented Improvements:**
   - Valid-shoulder masking in `openhands_adapter.py`; Top-1/Top-2 margin, zero-hand, and short-clip safety guards in `clinical_recognition.py`; neutral bone reset `resetAvatarToNeutral()` + queue/timer cleanup in `patient.html`; decimal dosage, attached unit splitting, symptom preservation, and expanded contraction negation in `text_to_isl.py`; sequence length clamping + `grad_accum_steps` + zero-step scheduler / non-finite val-loss safety in `models.py` / `trainer.py` / `train_isl.py`.
2. **Tested Improvements:** All `93` unit & integration tests passing with zero failures/skips.
3. **Synthetic-Only Results:** `test_recognition_models_length_clamp_and_grad_accum_engineering` (`transformer`, `bigru`, `bilstm` tensor length clamping and synthetic `grad_accum_steps=2` CTC run) — verifies engineering stability ONLY, not ISL accuracy.
4. **Real-Data Evaluation Results:** `15` held-out AI4Bharat INCLUDE Electronics test clips (`0.8667` Top-1, `1.0000` Top-3, `0.9000` Macro F1, `15/15` confirmation-gated) — non-clinical `5`-class evaluation only using untouched pretrained SL-GCN weights.
5. **Remaining Blockers:** Valid continuous ISL-CSLTR training (`CedalionCTCTransformer`) remains blocked until an uncorrupted single-file `ISL_CSLRT_Corpus.zip` (`1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`) is downloaded from Mendeley.

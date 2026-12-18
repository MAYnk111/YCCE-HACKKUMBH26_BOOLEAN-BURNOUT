# Phase 4F — Patient-to-Doctor Streaming Pipeline Report

**Implementation:** [`src/cedalion/ml/streaming_recognizer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/streaming_recognizer.py)  
**Browser Handler:** [`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html)

---

## 1. Architecture & Streaming Safeguards
- **Bounded Ring Buffer (`PatientStreamingPipeline`):** `collections.deque(maxlen=max_buffer_frames)` bounds memory growth strictly during long sessions.
- **Sliding Window & Overlap Deduplication:** Configurable `window_size` and `stride` require `stability_count` consecutive matching predictions above `0.55` confidence before committing a token; overlapping windows covering the same timestamp interval increment `duplicate_glosses_suppressed` instead of repeating words.
- **Camera Gaps & Backpressure:** Gaps > `500 ms` between frames reset the stability streak (`frames_dropped_camera_gap`); inference calls exceeding `slow_inference_budget_ms` skip intermediate windows (`frames_dropped_backpressure`) instead of accumulating queue lag.
- **Backend Abstraction:**
  - `MockStreamingRecognizer` (deterministic integration testing only).
  - `OpenHandsIsolatedStreamingBackend` (wraps pretrained SL-GCN; strictly sets `is_isolated_baseline=True`, `needs_confirmation=True`, never converts isolated outputs into continuous ISL sentences).
  - `CedalionCTCStreamingBackend` (gated `is_ready=False` because 0 real continuous ISL checkpoints exist).

---

## 2. Verification Status
- **Automated Integration Tests ([`test_phase4f_realtime_integration.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4f_realtime_integration.py)):** Verified bounded depth `20`, overlap duplicate suppression, backpressure frame dropping (`>0`), `>500 ms` camera gap recovery, `UncertaintyConfirmationEvent` gating, isolated OpenHands guardrail, and untrained CTC lockout (mock/synthetic streams only).
- **Physical Webcam:** Hardware capture was **not** run in automated tests; manual browser verification checklist is included in [`PHASE4F_END_TO_END_TEST_REPORT.md`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/PHASE4F_END_TO_END_TEST_REPORT.md).

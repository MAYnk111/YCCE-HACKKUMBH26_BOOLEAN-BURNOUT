# Phase 4F — Measured Performance & Reliability Report

**Measurement Artifact:** [`data/audits/phase4f_performance.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4f_performance.json)  
**Benchmark Script:** [`scripts/benchmark_phase4f_realtime.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/benchmark_phase4f_realtime.py)  
**Hardware:** NVIDIA GeForce RTX 4050 Laptop GPU (`CUDA`, `stt_ready=true`)

---

## 1. Observed Latency & Reliability Measurements

| Stage / Metric | Measured Result | Scope / Backend Condition |
|---|---|---|
| **Patient `20`-frame capture -> partial events** | `0.929 ms` | `MockStreamingRecognizer` (streaming harness + ring buffer + overlap dedup overhead only) |
| **Patient peak mock window inference** | `0.015 ms` | `MockStreamingRecognizer` |
| **Real OpenHands `15`-clip post-extraction inference mean** | `719.64 ms` | Measured in [`data/audits/phase4e_15clips_eval.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4e_15clips_eval.json) on real `15` held-out Electronics clips |
| **Doctor `1.5s` WAV Whisper CUDA STT** | `56.35 ms` | Real `faster-whisper base.en` on RTX 4050 CUDA (`DoctorStreamingSession.finalize_audio()`) |
| **Doctor `TextToISLConverter` + `SignKitAdapter` plan** | `0.463 ms` | Deterministic clinical SOV + Sign-Kit animation lookup (`You do not take 2.5 ml at home for 3 days.`) |
| **Avatar queue scheduling (`AvatarSyncController`)** | `0.142 ms` | Builds `generation_id`-guarded steps + `SubtitleUpdateEvent` pairs |
| **WebSocket ephemeral partial room delivery** | `0.38 ms` | Patient -> Hub -> Doctor WS roundtrip on isolated room `bench-4f` |
| **Ring buffer depth / overlap dup suppression / backpressure drops** | `max_depth=20`, `dups_suppressed=1`, `backpressure_dropped=21` | `max_buffer_frames=24`, `window_size=8`, `stride=4`, simulated slow `120 ms > 50 ms` budget |

---

## 2. Explicit Scope Notes
- Mock capture timings measure pipeline orchestration, buffering, deduplication, and serialization latency — **not** neural inference or webcam codec latency.
- Full continuous multi-sign streaming latency will depend on trained `CedalionCTCTransformer` inference once valid `ISL-CSLTR` data is acquired.

# Continuous ISL Model Comparison Report

| Criterion | A. `CedalionCTCTransformer` (Existing) | B. `Sid-V5/isl-translator` (External) | C. `OpenHands SL-GCN` (Active Baseline) |
| :--- | :--- | :--- | :--- |
| **Checkpoint Available** | No (untrained; architecture ready) | **No** (no weights in repo or releases) | **Yes** (263 INCLUDE classes) |
| **Continuous CTC Support** | Yes (CTC + isolated dual head) | Yes (ST-GCN + Transformer + CTC) | No (isolated-word only) |
| **Input Schema** | `(B, T, 654)` Cedalion Phase 3 | `(B, T, 543, 2)` MediaPipe Holistic | `(2, T, 27)` normalized xy pose |
| **RTX 4050 (6.44 GB) Fit** | **Yes** — `22.61 MB` peak VRAM | No (`>= 8 GB VRAM` specified) | **Yes** (runs on CUDA/CPU) |
| **Measured Latency (GPU)** | **5.01 ms** (`T=120`, FP32) | N/A (no checkpoint) | Subprocess isolated inference |
| **License** | Project-internal | MIT | Apache-2.0 / MIT |

## Recommendation
1. **Selected Architecture for Continuous ISL:** **`CedalionCTCTransformer`** (`2.81M` params, `5.01 ms` latency, `22.61 MB` VRAM on RTX 4050) — natively compatible with Cedalion's `(T, 654)` Phase 3 features and `BoundedStreamingSession`.
2. **Blocker Before Claiming Continuous Accuracy:** No pretrained continuous ISL CTC checkpoint is available (neither in Cedalion nor in `Sid-V5/isl-translator`). Next step is training `CedalionCTCTransformer` on continuous ISL data (e.g., `ISL-CSLTR` / `ISLTranslate` in `C:\Users\ADMIN\cedalion_data`) while keeping `OpenHands SL-GCN` as the active isolated-sign fallback.

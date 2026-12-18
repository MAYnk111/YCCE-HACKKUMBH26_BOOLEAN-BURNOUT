# Phase 4D — Live Demo Isolation & VRAM Impact Report

**Standalone Demo Host:** `http://127.0.0.1:8767` (Session `cedalion-demo-01`, `CEDALION_RECOGNIZER_BACKEND=openhands_slgcn`, `CUDA`)  
**Isolation Measurement Source:** [`data/audits/phase4d_sanity_and_isolation.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4d_sanity_and_isolation.json)

---

## 1. Live Demo Preservation Guarantees
- **Process Status:** The standalone `uvicorn` server on port `8767` (`task-1311`) was **never stopped, restarted, modified, or reloaded** during Phase 4D work.
- **Weight & Backend Isolation:** `OpenHands SL-GCN` + `Faster-Whisper base.en` + `Sign-Kit` remain unchanged and active. Zero training artifacts or checkpoints were written to `C:\Users\ADMIN\cedalion_data\models\` or `./checkpoints`.
- **VRAM Guard Active:** `train_isl.py` checks `query_cuda_vram_mb()` against `--min-free-vram-mb 1500` before touching CUDA so future real training steps cannot OOM the live demo worker.

---

## 2. Measured Live Demo Accessibility & Latency During GPU Sanity Check
Using [`scripts/verify_phase4d_isolation_and_sanity.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/verify_phase4d_isolation_and_sanity.py):

| Probe Phase | `/api/v1/ai/health` | `/api/v1/ai/readiness` | `/demo/consultation/cedalion-demo-01/state` | Free / Used VRAM (`6140.5 MiB` total) |
|---|---|---|---|---|
| **Before CUDA Sanity Run** | `200 OK` (`47.33 ms`) | `200 OK` (`25.62 ms`) | `200 OK` (`6.05 ms`) | `5080.0 MiB` free / `1060.5 MiB` used |
| **During/Post Epoch 12 CUDA Run** | `200 OK` (`3.43 ms`) | `200 OK` (`12.84 ms`) | `200 OK` (`15.47 ms`) | `5012.0 MiB` free / `1128.5 MiB` used (`+68.0 MiB`) |
| **After Full Sanity + Resume + Eval** | `200 OK` (`19.57 ms`) | `200 OK` (`2.14 ms`) | `200 OK` (`3.06 ms`) | `5012.0 MiB` free / `1128.5 MiB` used |

- **Idle GPU State Confirmed Post-Run (`nvidia-smi`):** `6141 MiB total`, `478 MiB used`, `5443 MiB free`, `0 %` utilization after the separate training process exited and released its `~68 MiB` allocation.
- **Limitation Disclosure:** Measuring simultaneous heavy real `700`-video CTC training throughput alongside continuous live MediaPipe + SL-GCN video uploads remains to be measured once `ISL_CSLRT_Corpus.zip` is acquired and full training begins (only lightweight `68 MiB` CUDA sanity allocation ran concurrently here).

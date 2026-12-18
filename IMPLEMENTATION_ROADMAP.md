# Cedalion (MED-04) — Implementation Roadmap

This roadmap sequences Phases 0–15 strictly in order. Each phase ends with tests, verification steps, and an explicit approval gate before starting the next phase.

---

## Execution Order & Dependencies

```
Phase 0 (Audit & Plan)
  └─▶ Phase 1 (FastAPI Backend & API Contracts)
        ├─▶ Phase 2 (Dataset Audit & Data Pipelines: INCLUDE, INCLUDE-50, ISL-CSLTR, Clinical Set)
        │     └─▶ Phase 3 (CV & MediaPipe Landmark Extraction)
        │           └─▶ Phase 4 (ISL Models: Isolated Baseline -> Continuous Sequence Recognition)
        │                 └─▶ Phase 5 (Continuous Gloss -> SOV-Aware Clinical English)
        │                       └─▶ Phase 8 (LangChain, LangGraph & Clinical RAG)
        │                             ├─▶ Phase 9 (Smart Care Memos & Clinical Workflow)
        │                             └─▶ Phase 10 (Pain Location & Accessibility Features)
        └─▶ Phase 6 (Sign Kit Clone, Asset Audit & Avatar Adapter)
              └─▶ Phase 7 (Doctor Speech -> STT -> English-to-ISL -> Sign Kit + Captions)
                    └─▶ Phase 11 (Flutter, Firebase & WebRTC Two-Machine Integration)
                          └─▶ Phase 12 (Testing, Evaluation & Latency Optimization)
                                └─▶ Phase 13 (Security, Privacy & Reliability Hardening)
                                      └─▶ Phase 14 (Live Two-Machine Demonstration)
                                            └─▶ Phase 15 (Final Documentation & Handover)
```

---

## Phase-by-Phase Plan & Exit Criteria

| Phase | Title | Key Deliverables | Primary Exit Gate |
|---|---|---|---|
| **0** | Workspace Audit & Planning | `PROJECT_AUDIT.md`, `IMPLEMENTATION_ROADMAP.md`, `MED04_COMPLIANCE_CHECKLIST.md`, `PROJECT_STRUCTURE.md` | User approval of audit & roadmap |
| **1** | Backend Architecture & API Foundation | Modular FastAPI app (`src/cedalion/`), config/logging, health/readiness endpoints, WS/REST stubs with validated schemas, pytest suite | `pytest` passes; OpenAPI docs & WS echo/contract tests verified |
| **2** | Dataset Acquisition & Data Science | `DATASET_AUDIT.md`, `DATA_PREPROCESSING.md`, dataset loaders, label taxonomy, signer-independent splits, 15-phrase held-out clinical eval set | Split integrity & zero signer/eval leakage tests pass |
| **3** | Computer Vision & Landmark Extraction | OpenCV + MediaPipe Holistic/Tasks (hands, pose, face), normalization, missing-landmark interpolation, frame quality checks, live webcam script | Live webcam landmark extraction tested under realistic lighting |
| **4** | AI/ML Model for ISL Recognition | `MODEL_TRAINING.md`, `MODEL_CARD.md`, isolated baseline (INCLUDE/INCLUDE-50), continuous model + CTC/segmentation (ISL-CSLTR), confidence scoring | Reproducible training & measured Top-1/Top-3 and WER/GER metrics |
| **5** | Continuous ISL & Clinical Language Reconstruction | Temporal segmentation → gloss sequence → SOV-aware clinical English, negation/duration/body-location preservation, uncertainty clarification | Passes evaluation on 15 held-out 3–5 sign clinical phrases |
| **6** | Sign Kit Integration | Cloned `Sign-Kit` (`main` & `api` branches audited), `SIGN_KIT_INTEGRATION.md`, `SIGN_VOCABULARY_COVERAGE.md`, gloss-to-animation adapter + fallback | Real Three.js avatar playback verified for mapped signs & safe fallback |
| **7** | Doctor Speech to Patient Signed Output | Live mic → `faster-whisper` STT → English-to-ISL glosses → Sign Kit animation queue + synchronized high-contrast captions + doctor TTS | End-to-end doctor speech to live avatar + captions verified |
| **8** | LangChain, LangGraph & RAG | Chroma/FAISS clinical vocabulary & education RAG, LangGraph stateful confirmation/clarification/memo workflow, deterministic safety gates | Unit & workflow tests pass; zero hallucinated prescriptions/diagnoses |
| **9** | Smart Care Memos & Clinical Workflow | Consultation summary, instruction extraction, patient-confirmed tasks/reminders/uploads | Confirmation gate enforced for every proposed action |
| **10** | Pain Location & Accessibility Features | Patient-confirmed body-region selector (optional MediaPipe pointing assist), high-contrast captions, confidence warnings, correction UI | Accessible state tests & UI contract verification |
| **11** | Flutter, Firebase & WebRTC Integration | Two-machine integration with external teams' WebRTC/Firebase/Flutter layers, WS session lifecycle, reconnection, latency instrumentation | Two separate machines exchange live bidirectional AI translations |
| **12** | Testing, Evaluation & Optimization | Full benchmarks: INCLUDE Top-1/Top-3, INCLUDE-50, ISL-CSLTR WER/GER, 15 clinical phrases, E2E latency (<1.5s P→D, <1.2s D→P), frame drops | Actual measured benchmarks documented without fabrication |
| **13** | Security, Privacy & Reliability | Firebase auth enforcement, role boundaries, PII-safe logging, consent & retention controls, input validation, graceful degradation | Security/auth & failure-mode tests pass |
| **14** | Live Two-Machine Demonstration | `DEMO_GUIDE.md`, dry-run rehearsal on Machine 1 (Patient) & Machine 2 (Doctor) covering all 9 mandatory live demo steps | Live two-machine demo verified end-to-end |
| **15** | Final Documentation & Handover | `EVAL_REPORT.md`, final `README.md`, updated `MODEL_CARD.md`, `WEBRTC_AI_INTEGRATION.md`, complete compliance checklist | All docs match verified code & measured numbers |

---

## Immediate Pre-Phase 1 Recommendations
1. Initialize Git repository (`git init`) and `.gitignore` (excluding `.venv/`, `data/raw/`, `checkpoints/`, `.env`, credentials).
2. Create an isolated Python virtual environment (`.venv`) and pin `requirements.txt` / `pyproject.toml`.
3. Configure `CEDALION_DATA_DIR` outside `OneDrive` if raw video datasets exceed a few gigabytes.

# Cedalion (MED-04) — Project Structure

## Current State (Phase 4D Data Preparation, Resume Training & Live Demo Isolation Added)
On branch `aiml`, Phase 4D adds ISL-CSLTR audit/signer-independent split & CTC manifest validation ([`ml/phase4d_prep.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/phase4d_prep.py)), checkpoint resume/periodic saving/VRAM headroom guards ([`ml/trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py), [`scripts/prepare_isl_csltr.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_isl_csltr.py), [`scripts/train_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py)), live-demo isolation validation ([`scripts/verify_phase4d_isolation_and_sanity.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/verify_phase4d_isolation_and_sanity.py), `data/audits/phase4d_sanity_and_isolation.json`), [`run_cedalion_demo.ps1`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/run_cedalion_demo.ps1), `tests/test_phase4d_training_pipeline.py`, and the five `PHASE4D_*.md` reports:

```
ycce_aiml/
├── CLINICAL_DATASET_PLAN.md
├── CLINICAL_RECORDING_PROTOCOL.md
├── CLINICAL_VOCABULARY_COVERAGE.md
├── DATA_QUALITY_REPORT.md
├── DATA_SPLIT_REPORT.md
├── ISL_DATASET_MANIFEST.json
├── JUDGE_DEMO_RUNBOOK.md
├── PHASE4A_OPENHANDS_EVALUATION.md
├── PHASE4B_REAL_DATA_EVALUATION.md
├── PHASE4C2_DATA_ACQUISITION.md
├── PHASE4C3_EVALUATION.md
├── PHASE4C3_INTEGRATION.md
├── PHASE4C4_DEMO_AUDIT.md
├── PHASE4C4_E2E_TEST_REPORT.md
├── PHASE4C4_IMPLEMENTATION.md
├── PHASE4C_TRAINING_READINESS.md
├── PHASE7_SPEECH_TO_ISL.md
├── clinical_vocabulary_coverage.json
├── ... (Phase 0-6 docs, manifests, pyproject.toml, .env.example, .gitignore)
├── data/
│   └── audits/
│       ├── phase4b_real_eval.json
│       ├── phase4c3_eval.json
│       └── phase4c4_e2e_latency.json
├── scripts/
│   ├── ...
│   ├── audit_clinical_coverage.py
│   ├── benchmark_phase4c4_e2e.py
│   ├── benchmark_speech_to_isl.py
│   ├── build_dataset_manifest.py
│   ├── download_include_clinical_subset.py
│   ├── download_include_test_subset.py
│   ├── eval_openhands_include.py
│   ├── eval_phase4b_real_data.py
│   └── eval_phase4c3_integration.py
├── src/
│   └── cedalion/
│       ├── api/
│       │   ├── consultation_hub.py  # Isolated Patient <-> Doctor room WS hub
│       │   └── v1/
│       │       ├── demo.py          # /demo, /patient, /doctor, consultation REST & samples
│       │       ├── recognition.py   # POST /recognize/landmarks & /recognize/video
│       │       └── speech.py        # POST /speech/transcribe & /transcribe-to-isl
│       ├── signkit/
│       │   ├── doctor.html          # Dedicated Doctor clinical dashboard
│       │   ├── patient.html         # Dedicated Patient sign + avatar UI
│       │   └── player.html          # Legacy combined Sign-Kit player
│       └── ... (core, schemas, data, vision, ml, language, speech, safety, rag, agents)
└── tests/
    ├── test_openhands_adapter.py
    ├── test_phase4b_eval.py
    ├── test_phase4c2_acquisition.py
    ├── test_phase4c3_integration.py
    ├── test_phase4c4_two_sided_demo.py
    ├── test_phase4c_readiness.py
    ├── test_speech_to_isl.py
    ├── ... (Phase 1-6 test suites)
```

---

## Target Modular Layout (Planned for Phases 1–15)

The following structure will be created incrementally phase-by-phase (no empty placeholder modules will be committed ahead of their phase):

```
ycce_aiml/
├── .env.example                     # Phase 1: Environment variable template
├── .gitignore                       # Phase 1: Ignore .venv, raw data, checkpoints, secrets
├── pyproject.toml                   # Phase 1: Package metadata, dependencies, pytest config
├── README.md                        # Phase 15: Final setup, run, and handover guide
│
├── docs/                            # Phase-by-phase technical & audit docs (or root .md per spec)
├── PROJECT_AUDIT.md                 # Phase 0
├── IMPLEMENTATION_ROADMAP.md        # Phase 0
├── MED04_COMPLIANCE_CHECKLIST.md    # Phase 0 (maintained throughout)
├── PROJECT_STRUCTURE.md             # Phase 0 (maintained throughout)
├── DATASET_AUDIT.md                 # Phase 2
├── DATA_PREPROCESSING.md            # Phase 2
├── MODEL_TRAINING.md                # Phase 4
├── MODEL_CARD.md                    # Phase 4 / 15
├── SIGN_KIT_INTEGRATION.md          # Phase 6
├── SIGN_VOCABULARY_COVERAGE.md      # Phase 6
├── WEBRTC_AI_INTEGRATION.md         # Phase 11 / 15
├── EVAL_REPORT.md                   # Phase 12 / 15
├── DEMO_GUIDE.md                    # Phase 14
│
├── src/
│   └── cedalion/
│       ├── __init__.py
│       ├── main.py                  # Phase 1: FastAPI app entrypoint & lifespan
│       ├── core/
│       │   ├── config.py            # Phase 1: Pydantic settings & env vars
│       │   ├── logging.py           # Phase 1: Structured PII-safe logging
│       │   ├── security.py          # Phase 1 / 13: Firebase auth & RBAC boundaries
│       │   └── exceptions.py        # Phase 1: Standard API error handlers
│       ├── api/
│       │   ├── deps.py              # Phase 1: Shared dependencies & readiness state
│       │   ├── v1/
│       │   │   ├── router.py        # Phase 1: /api/v1/ai router
│       │   │   ├── health.py        # Phase 1: /health & /readiness
│       │   │   ├── translation.py   # Phase 1: /translate-to-isl, /validate-translation
│       │   │   ├── consultation.py  # Phase 1 / 9: /consultation/summary & care memos
│       │   │   └── websockets.py    # Phase 1: /ws/sign-recognition & /ws/speech
│       ├── schemas/                 # Phase 1+: Pydantic request/response & WS event models
│       ├── vision/                  # Phase 3: OpenCV + MediaPipe landmarks & normalization
│       ├── ml/                      # Phase 4: PyTorch models, training, segmentation, inference
│       ├── language/                # Phase 5: SOV-aware gloss-to-clinical-English & lexicon
│       ├── speech/                  # Phase 7: Faster-Whisper STT & doctor TTS
│       ├── signkit/                 # Phase 6: Sign Kit adapter, gloss mapping & fallback
│       ├── rag/                     # Phase 8: Clinical vocab & education RAG (Chroma/FAISS)
│       ├── agents/                  # Phase 8 / 9: LangChain/LangGraph confirmation workflows
│       ├── accessibility/           # Phase 10: Pain region selector & high-contrast helpers
│       └── data/                    # Phase 2: Dataset loaders, splitters & leakage checks
│
├── scripts/                         # Phase 2+: Reproducible dataset prep, training, eval scripts
├── data/                            # Phase 2+: Manifests, label maps, held-out 15 clinical phrases
│                                    # (Large raw videos stored outside OneDrive via CEDALION_DATA_DIR)
├── checkpoints/                     # Phase 4+: Trained model weights (gitignored)
├── external/
│   └── Sign-Kit/                    # Phase 6: Cloned Sign-Kit repository (main/api audit)
└── tests/                           # Phase 1+: Unit, integration, leakage, and E2E tests
```

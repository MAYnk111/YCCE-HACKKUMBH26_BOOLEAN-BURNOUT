# Cedalion (MED-04) — Project Structure

## Current State (Phase 4C.3 Added on Top of Phases 1–7, 4A, 4B, 4C.1, 4C.2-R)
After Phase 4C.3 on branch `aiml`, the workspace includes OpenHands SL-GCN + clinical safety NLP integration (`ml/clinical_recognition.py`, `PersistentOpenHandsWorker` in `openhands_adapter.py`, `SignRecognitionEngine` wiring, `POST /api/v1/ai/recognize/landmarks` & `/video` in `api/v1/recognition.py`, `/ws/sign-recognition` OpenHands dispatch, patient sign UI in `signkit/player.html`), `scripts/eval_phase4c3_integration.py`, `data/audits/phase4c3_eval.json`, `PHASE4C3_INTEGRATION.md`, `PHASE4C3_EVALUATION.md`, and `tests/test_phase4c3_integration.py`:

```
ycce_aiml/
├── CLINICAL_DATASET_PLAN.md
├── CLINICAL_RECORDING_PROTOCOL.md
├── CLINICAL_VOCABULARY_COVERAGE.md
├── DATA_QUALITY_REPORT.md
├── DATA_SPLIT_REPORT.md
├── ISL_DATASET_MANIFEST.json
├── PHASE4A_OPENHANDS_EVALUATION.md
├── PHASE4B_REAL_DATA_EVALUATION.md
├── PHASE4C2_DATA_ACQUISITION.md
├── PHASE4C3_EVALUATION.md
├── PHASE4C3_INTEGRATION.md
├── PHASE4C_TRAINING_READINESS.md
├── PHASE7_SPEECH_TO_ISL.md
├── clinical_vocabulary_coverage.json
├── ... (Phase 0-6 docs, manifests, pyproject.toml, .env.example, .gitignore)
├── data/
│   └── audits/
│       ├── phase4b_real_eval.json
│       └── phase4c3_eval.json
├── scripts/
│   ├── ...
│   ├── audit_clinical_coverage.py
│   ├── benchmark_speech_to_isl.py
│   ├── build_dataset_manifest.py
│   ├── download_include_clinical_subset.py
│   ├── download_include_test_subset.py
│   ├── eval_openhands_include.py
│   ├── eval_phase4b_real_data.py
│   └── eval_phase4c3_integration.py
├── src/
│   └── cedalion/
│       ├── api/v1/recognition.py    # POST /recognize/landmarks & /recognize/video
│       ├── api/v1/speech.py         # POST /speech/transcribe-to-isl
│       ├── data/
│       │   ├── clinical_coverage.py
│       │   ├── isl_csltr.py
│       │   └── splitting.py
│       ├── ml/
│       │   ├── clinical_recognition.py
│       │   ├── metrics.py
│       │   └── openhands_adapter.py # OpenHands 75/27 adapter & persistent worker
│       ├── signkit/
│       │   └── player.html          # Doctor STT->Avatar + Patient Sign->Clinical UI
│       ├── speech/
│       │   ├── __init__.py
│       │   ├── audio_utils.py
│       │   ├── pipeline.py
│       │   └── speech_processor.py
│       └── ... (core, api, schemas, data, vision, ml, language, signkit, safety, rag, agents)
└── tests/
    ├── test_openhands_adapter.py
    ├── test_phase4b_eval.py
    ├── test_phase4c2_acquisition.py
    ├── test_phase4c3_integration.py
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

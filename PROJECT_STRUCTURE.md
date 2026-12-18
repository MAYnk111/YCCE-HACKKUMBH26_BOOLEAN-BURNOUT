# Cedalion (MED-04) — Project Structure

## Current State (Phase 3 Completed)
After Phase 3 completion on branch `aiml`, the workspace includes the Phase 1–2 foundation plus the OpenCV + MediaPipe `HolisticLandmarker` CV extraction, normalization, unified `(T, 654)` CTC-Transformer feature pipeline, batch/streaming scripts, feature schema docs, and 33 pytest checks. MediaPipe `holistic_landmarker.task` (`13.05 MB`) and dataset metadata reside externally at `C:\Users\ADMIN\cedalion_data`:

```
ycce_aiml/
├── FEATURE_SCHEMA.md
├── PHASE3_VALIDATION_REPORT.md
├── ... (Phase 0-2 docs, manifests, pyproject.toml, .env.example, .gitignore)
├── scripts/
│   ├── audit_datasets.py
│   ├── download_include.py
│   ├── download_mediapipe_models.py
│   ├── extract_landmarks.py
│   ├── prepare_isl_csltr.py
│   └── webcam_landmark_preview.py
├── src/
│   └── cedalion/
│       ├── vision/
│       │   ├── __init__.py
│       │   ├── constants.py
│       │   ├── extractor.py
│       │   ├── features.py
│       │   ├── landmark_processor.py
│       │   ├── normalization.py
│       │   └── pipeline.py
│       └── ... (core, api, schemas, data, ml, language, speech, signkit, safety, rag, agents)
└── tests/
    ├── conftest.py
    ├── test_dataset_audit_and_leakage.py
    ├── test_health_and_config.py
    ├── test_security.py
    ├── test_translation_and_safety.py
    ├── test_vision_landmarks.py
    └── test_websockets.py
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

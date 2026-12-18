# Cedalion (MED-04) — Compliance Checklist

**Legend:** `[ ]` Not Started | `[~]` In Progress / Planned | `[x]` Verified Complete | `[!]` Blocked / External Dependency

---

## 1. Core MED-04 Functional Requirements
- [~] Live webcam input (no prerecorded video substitution or static A–Z cheat buttons) — *Streaming CV & WebSocket frame pipeline implemented; live camera hardware verification pending on webcam-equipped patient device*
- [x] Hands, pose, and facial landmark processing (non-manual ISL cues only; no emotion/medical diagnosis from faces) — *MediaPipe `HolisticLandmarker` (`IMAGE`/`VIDEO` modes), 40 non-manual facial keypoints, coordinate normalization, `(T, 654)` CTC-Transformer features verified*
- [~] Continuous ISL recognition including inter-sign transitions — *`CedalionCTCTransformer` + CTC segmentation decoder (`decode_ctc_with_timestamps`) built & verified; real-dataset weights pending INCLUDE/ISL-CSLTR video downloads*
- [~] Multi-sign sequence recognition (beyond isolated single-sign classification) — *Dual-head isolated + CTC sequence architecture (`transformer`/`bigru`/`bilstm`) implemented & tested*
- [x] ISL Subject-Object-Verb (SOV) grammar handling — *Implemented in `src/cedalion/language/sov_parser.py` and `gloss_reconstructor.py`*
- [x] Clinical English reconstruction preserving negation, symptoms, body location, and duration — *Verified `15/15` on held-out clinical phrase manifest (`verify_clinical_fidelity`)*
- [~] Doctor microphone speech recognition (live streaming / low-latency) — *Faster-Whisper `base.en` CUDA/CPU STT (`86.7 ms` mean), audio decoding, noise/silence detection, `/ws/speech`, `/speech/transcribe-to-isl`, and browser `MediaRecorder` mic controls implemented; physical mic test pending mic hardware*
- [x] Doctor-facing transcript and TTS spoken output — *Offline `pyttsx3` WAV TTS (`synthesize_wav`) and STT transcript confidence output implemented*
- [x] Patient-facing synchronized high-contrast captions — *Implemented & browser-verified in `player.html` and `/ws/speech`*
- [x] Patient-facing signed avatar output via Sign Kit (real playback, verified animation IDs only) — *Browser-verified Three.js `0.136.0` playback of `ybot.glb`/`xbot.glb` for `HOME`, `PERSON`, `TIME`, `YOU` with safe fallback*
- [ ] Confidence thresholds and human confirmation/clarification for uncertain clinical translations
- [ ] Live two-machine WebRTC demonstration (Machine 1 Patient ↔ Machine 2 Doctor)

## 2. Mandatory Datasets & Evaluation Hygiene
- [~] AI4Bharat INCLUDE audited (official source, `CC-BY-4.0` licence, `4,292` splits, missing signer metadata documented; metadata on disk, raw `52.85 GB` Zenodo videos pending full download via `scripts/download_include.py`)
- [~] AI4Bharat INCLUDE-50 audited (`958` splits, `50` classes; metadata on disk, videos inside Zenodo `4010759`)
- [~] ISL-CSLTR audited (`CC-BY-4.0`, Mendeley metadata + SHA-256 acquired; `ISL_CSLRT_Corpus.zip` `8.91 GB` blocked by `HTTP 403` Cloudflare challenge requiring manual browser download)
- [~] Separate held-out clinical vocabulary evaluation set protocol & 15-phrase manifest created (`data/clinical_eval/phrases_manifest.json`; `0` recordings collected yet)
- [x] Strict train/val/test separation & HF mirror leakage audit executed (`src/cedalion/data/splitting.py`, caught `277` HF train/test overlaps)
- [x] Duplicate and leakage checks executed and logged (`DATASET_METADATA.json`, `DATASET_AUDIT_REPORT.md`)
- [x] Zero training on the held-out clinical evaluation set
- [x] Zero fabricated samples, metrics, or benchmark results

## 3. Sign Kit Repository Requirements
- [x] `https://github.com/spectre900/Sign-Kit-An-Avatar-based-ISL-Toolkit.git` cloned and audited (`external/Sign-Kit`)
- [x] `main` and `api` branches inspected (plus `hand` branch checked)
- [x] Repository licence and third-party avatar/asset licences documented (`SIGN_KIT_INTEGRATION.md`: no `LICENSE` file in repo; Mixamo `xbot.glb`/`ybot.glb` with `0` morph targets)
- [x] Supported ISL signs and exact animation identifiers inventoried (`4` words: `HOME`, `PERSON`, `TIME`, `YOU`; `26` alphabets `A`–`Z`)
- [x] Gloss-to-animation adapter built without inventing animation IDs (`src/cedalion/signkit/registry.py`, `adapter.py`)
- [x] Unsupported-sign fallback implemented (preserves captions + safe clarification, zero silent substitution)
- [x] Real avatar playback verified end-to-end (`ybot.glb` Three.js `0.136.0` playback, `YOU`/`TIME`/`HOME` bone keyframes, Play/Pause/Resume/Replay, synchronized captions & unsupported-sign warning verified in browser)

## 4. Architecture & AI Safety Guardrails
- [ ] Raw video frames are **never** sent to an LLM for sign recognition (CV + temporal ML only)
- [ ] Controlled LLM usage via LangChain for language reconstruction & structured outputs
- [ ] Stateful confirmation/correction/memo workflows via LangGraph
- [ ] RAG (Chroma or FAISS) grounded in approved clinical vocabulary & verified patient education
- [ ] Deterministic permissions, scheduling, and clinical action gates (patient/clinician confirmation required)
- [ ] Never invent symptoms, diagnoses, prescriptions, dosages, frequencies, or clinical instructions
- [ ] No duplicate WebRTC signalling or Flutter UI infrastructure built inside AI backend

## 5. Performance & Benchmark Targets (To Be Measured in Phase 12)
- [ ] INCLUDE Top-1 & Top-3 accuracy measured
- [ ] INCLUDE-50 metrics reported separately
- [ ] Precision, Recall, F1, and Confusion Matrix generated
- [ ] ISL-CSLTR WER / Gloss Error Rate measured
- [ ] 15 multi-sign clinical phrases evaluated for meaning preservation
- [ ] Patient sign completion → Doctor text/TTS latency measured (Target: `< 1.5 s`)
- [ ] Doctor speech-end → Patient captions/signed avatar measured (Target: `< 1.2 s`)
- [ ] Two-machine WebRTC latency, frame drops, and caption/avatar sync measured

## 6. Security, Privacy & Phase Progress
- [x] **Phase 0:** Workspace audit, hardware inventory, compliance checklist, and roadmap created
- [x] **Phase 1:** Backend architecture & API foundation (`src/cedalion/`, REST + WebSocket contracts, safety/auth core, 18 pytest checks passing)
- [x] **Phase 2:** Dataset acquisition & data science (official metadata acquired & audited, leakage checks, 15-phrase clinical protocol, scripts & docs; raw video downloads pending bandwidth/manual Mendeley browser download)
- [x] **Phase 3:** Computer vision & landmark extraction (`opencv-python 5.1.0`, `mediapipe 1.4.0` `HolisticLandmarker`, `(T, 654)` CTC-Transformer feature pipeline, streaming & batch `.npz` extractors, 33 pytest checks passing)
- [x] **Phase 4:** AI/ML model for ISL recognition (`CedalionCTCTransformer`, `TCNBiGRURecognizer`, `BiLSTMRecognizer`, CTC timestamp/confidence decoder, training/eval scripts, RTX 4050 GPU benchmarked; real-dataset training pending video downloads)
- [~] **Phase 4A:** Official AI4Bharat OpenHands evaluation (`openhands==0.1.4.2` in `.venv_openhands`, `include_slgcn` & `include_bert` inspected, 75/27-keypoint adapter + numerical parity `<1e-5`, hardware/VRAM benchmarked, `PHASE4A_OPENHANDS_EVALUATION.md`, 4 adapter tests passing; real INCLUDE accuracy blocked on Zenodo `.MOV` video downloads)
- [~] **Phase 4B:** Real-data evaluation (`Electronics_2of2.zip` `15/15` test videos downloaded CRC-verified, MediaPipe Holistic extracted `0` failures, OpenHands `include_slgcn` native-T smoke eval: `86.67%` Top-1 / `100.0%` Top-3 / `0.9000` Macro F1 on `5` Electronics classes; full 817-video split & own recordings blocked; Cedalion accuracy pending trained checkpoint; `PHASE4B_REAL_DATA_EVALUATION.md`, 68 pytest checks passing)
- [~] **Phase 4C.1:** Clinical vocabulary fine-tuning readiness (`clinical_vocabulary_coverage.json` auditing all `89` `CLINICAL_LEXICON` glosses: `27` INCLUDE semantic matches, `3` needing visual check, `6` semantic mismatches excluded, `53` missing; `0` authentic clinical train/val recordings & `0` signer IDs on disk — training readiness **`BLOCKED`**; `PHASE4C_TRAINING_READINESS.md`, `CLINICAL_VOCABULARY_COVERAGE.md`, `CLINICAL_DATASET_PLAN.md`)
- [~] **Phase 4C.2 / 4C.2-R:** Authentic ISL dataset discovery & preparation (`PHASE4C2_DATA_ACQUISITION.md` auditing INCLUDE, INCLUDE-50, ISL-CSLTR, iSign, CISLR, ISLVT, INSIGNVID, Bhashini; safe Zip-Slip-protected `src/cedalion/data/isl_csltr.py`, selective `download_include_clinical_subset.py`, `ISL_DATASET_MANIFEST.json`, `CLINICAL_RECORDING_PROTOCOL.md`, `DATA_QUALITY_REPORT.md`, `DATA_SPLIT_REPORT.md`; `0` train/val videos on disk — isolated & continuous fine-tuning still **`BLOCKED`**)
- [x] **Phase 4C.3:** Clinical recognition integration & evaluation (warm `PersistentOpenHandsWorker`, `ClinicalRecognitionPipeline`, `POST /api/v1/ai/recognize/landmarks` & `/video`, `/ws/sign-recognition` dispatch, patient sign UI in `player.html`, `89`-gloss clinical safety checks, 15-video held-out baseline preserved `86.67%` Top-1 / `100.0%` Top-3 / `44.95 ms` post-landmark latency; `PHASE4C3_INTEGRATION.md`, `PHASE4C3_EVALUATION.md`)
- [x] **Phase 4C.4:** Complete two-sided hackathon demo (`ConsultationHub`, `WS /ws/consultation/{id}`, `/demo`, `/demo/patient`, `/demo/doctor`, editable `/speech/transcribe`, Judge Demo prepared samples & coordinated reset, E2E latencies benchmarked on real `MVI_5400.MOV` & Faster-Whisper, two-tab Chromium verified with `0` console errors; `PHASE4C4_DEMO_AUDIT.md`, `PHASE4C4_IMPLEMENTATION.md`, `PHASE4C4_E2E_TEST_REPORT.md`, `JUDGE_DEMO_RUNBOOK.md`)
- [~] **Phase 4D:** Data acquisition, signer-independent prep & isolated CTC training infrastructure (verified `HTTP 403` Cloudflare blocker on Mendeley `ISL_CSLRT_Corpus.zip`; built `phase4d_prep.py` audit/split + CTC manifest validation, `--resume` & periodic checkpointing & `--min-free-vram-mb` demo guard in `trainer.py`/`train_isl.py`, verified CUDA sanity gradient/resume loop & zero downtime on live `127.0.0.1:8767` demo; `PHASE4D_DATA_ACQUISITION_REPORT.md`, `PHASE4D_DATA_AUDIT.md`, `PHASE4D_SPLIT_REPORT.md`, `PHASE4D_TRAINING_REPORT.md`, `PHASE4D_DEMO_ISOLATION_REPORT.md`; real continuous ISL training blocked on manual browser download of `ISL_CSLRT_Corpus.zip`)
- [x] **Phase 5:** Continuous ISL & clinical language reconstruction (controlled clinical lexicon, transition filtering, SOV parser, deterministic + fidelity-checked LLM reconstruction, 15/15 clinical phrase evaluation)
- [x] **Phase 6:** Sign Kit integration (`external/Sign-Kit` audited, `registry.py` + `adapter.py` + Three.js `0.136.0` player with Play/Pause/Resume/Replay + synchronized captions & head/neck cues)
- [x] **Phase 7:** Doctor speech to patient signed output (`faster-whisper` `base.en` CUDA STT, `pyttsx3` TTS, clinical English-to-ISL preserving dosage/duration/negation/questions, `/speech/transcribe-to-isl`, `/ws/speech`, mic controls in `player.html`)
- [ ] **Phase 8:** LangChain, LangGraph & RAG
- [ ] **Phase 9:** Smart Care Memos & clinical workflow
- [ ] **Phase 10:** Pain location & accessibility features
- [ ] **Phase 11:** Flutter, Firebase & WebRTC integration
- [ ] **Phase 12:** Testing, evaluation & optimization
- [ ] **Phase 13:** Security, privacy & reliability
- [ ] **Phase 14:** Live two-machine demonstration
- [ ] **Phase 15:** Final documentation & handover

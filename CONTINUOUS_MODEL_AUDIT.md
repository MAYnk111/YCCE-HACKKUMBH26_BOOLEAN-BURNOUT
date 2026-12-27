# Continuous ISL Model Audit

**Branch:** `aiml`  
**Target Hardware:** Windows 11, Python 3.12, NVIDIA GeForce RTX 4050 Laptop GPU (6.44 GB VRAM), PyTorch 2.5.1+cu121  

## 1. Existing Cedalion Pipeline (Phases 1–6)
- **Feature Schema (Phase 3):** `(T, 654)` unified temporal features (`321` spatial = `75` upper-body pose + `63` left hand + `63` right hand + `120` non-manual face; `12` aux/non-manual flags; `321` temporal velocity).
- **Continuous Model (Phase 4):** `CedalionCTCTransformer` (`src/cedalion/ml/models.py`) — `TemporalConvFrontend` (2x subsample) + 4-layer Transformer (`d_model=256, nhead=4, dim_feedforward=512`) + dual CTC & isolated heads (`2,807,315` params).
- **Isolated Baseline (Phase 4C.3):** `OpenHandsSubprocessRunner` (`openhands_slgcn_isolated`, 263 INCLUDE classes, `(2, T, 27)` normalized xy pose) wrapped in `OpenHandsIsolatedStreamingBackend`.
- **Streaming & Language (Phase 5):** `BoundedStreamingSession` (`src/cedalion/ml/streaming_recognizer.py`) with rolling landmark buffer, overlap deduplication, confidence gating (`high >= 0.80`, `confirm >= 0.55`), and `GlossReconstructor` (deterministic SOV clinical English).
- **Gap:** No continuous CTC checkpoint is currently trained/loaded (`_model_loaded = False` in `SignRecognitionEngine`), so live recognition falls back to the isolated OpenHands baseline.

## 2. External Repository Audit: `Sid-V5/isl-translator`
- **Architecture:** MediaPipe Holistic (543 2D keypoints: 33 pose, 468 face, 42 hand) -> ST-GCN encoder -> Transformer encoder -> CTC head (+ optional IndicTrans2).
- **Reported WER:** `30.77%` on continuous recognition (trained on INCLUDE, fine-tuned on ISL-CSLTR).
- **Pretrained Checkpoint Availability:** **Not available.** Inspected repository root and GitHub Releases (`[]`); no `checkpoints/` directory or downloadable `.pt`/`.pth` weights exist.
- **Hardware Requirement:** README specifies `>= 8 GB VRAM` (tested on RTX 4060), exceeding our RTX 4050 `6.44 GB` VRAM.
- **License:** MIT.
- **Feature Compatibility:** 543 2D keypoints vs. Cedalion `(T, 654)` 3D+velocity schema; not directly compatible without a dedicated adapter and retraining.

## 3. External Dataset Audit: `Exploration-Lab/ISLTranslate`
- **Scope:** ~30k–31k continuous ISL-English sentence/phrase pairs (`ISLTranslate.csv`), hosted on HuggingFace (`Exploration-Lab/iSign`), including extracted MediaPipe Holistic poses (`mediapipe_holistic_poses1..13.tar.gz`).
- **License:** CC-BY-NC (non-commercial research with attribution).
- **Utility:** Suitable as an external continuous ISL-to-English training/evaluation corpus (subject to CC-BY-NC terms and storage outside Git in `C:\Users\ADMIN\cedalion_data`).

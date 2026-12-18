# Model Card — Cedalion Continuous ISL Recognition (`CedalionCTCTransformer`)

## Model Details
- **Model Name:** `CedalionCTCTransformer` (with `TCNBiGRURecognizer` and `BiLSTMRecognizer` baselines)
- **Version:** `0.1.0-architecture` (Phase 4 architecture, training/eval pipeline, and inference engine verified; real-dataset weights pending video acquisition)
- **Task:** Isolated and continuous Indian Sign Language (ISL) gloss sequence recognition with frame-aligned timestamps and confidence scores
- **Input Representation:** `(B, T, 654)` `float32` normalized MediaPipe Holistic landmarks + linguistic non-manual cues + temporal velocity (`25.0 fps`)
- **Output:**
  - `ctc_logits`: `(B, ceil(T/2), V)` frame-wise logits (`<BLANK>=0`, `<UNK>=1`, canonical uppercase glosses)
  - `isolated_logits`: `(B, V)` masked attention-pooled logits
  - Decoded `list[GlossToken(gloss, start_ms, end_ms, confidence)]` + utterance confidence `[0.0, 1.0]`
- **Parameter Count:** `2,807,315` (`d_model=256`, `nhead=4`, `num_layers=4`, `dim_feedforward=512`, `temporal_subsample=2`)

## Intended Use & Clinical Boundaries
- **Intended Use:** Patient-to-doctor Indian Sign Language recognition inside the Cedalion MED-04 telehealth bridge, feeding Phase 5 SOV-aware clinical English reconstruction and `ClinicalSafetyGuard` confirmation checks.
- **Out-of-Scope / Prohibited Use:**
  - Must **not** be used as an autonomous diagnostic or prescribing system.
  - Must **not** infer emotional state or medical diagnoses from facial landmarks.
  - Low-confidence (`< 0.80`) outputs require patient confirmation/clarification.

## Training Data & Evaluation Status
| Benchmark | Split Hygiene | Status | Measured Metrics |
|---|---|---|---|
| **AI4Bharat INCLUDE (263 classes)** | Official GitHub `train_test_paths` (`3,127 / 348 / 817`); HF mirror rejected | Metadata audited; raw `52.85 GB` videos pending download | **Not yet trained** (no fabricated metrics) |
| **AI4Bharat INCLUDE-50 (50 classes)** | Official GitHub `include50_*` (`689 / 77 / 192`); isolated from INCLUDE | Metadata audited; raw videos pending download | **Not yet trained** |
| **ISL-CSLTR (Continuous)** | Signer-independent split across `7` signers | Metadata audited; `8.91 GB` archive blocked by Mendeley `HTTP 403` | **Not yet trained** |
| **Held-Out Clinical Eval (15 phrases)** | Strictly `held_out_eval` only | Protocol defined; `0` signer recordings collected | **Pending collection** |
| **RTX 4050 Synthetic Hardware Test** | Synthetic `(B, 150, 654)` tensors | **Executed** | Train step `16.23 ms`, Infer `2.31 ms`, Peak VRAM `126.91 MB` |

## Limitations & Risks
- Real-world accuracy depends on completing raw video extraction for INCLUDE and ISL-CSLTR and collecting clinical evaluation recordings.
- Official INCLUDE lacks signer IDs; signer-independent generalization must be verified on ISL-CSLTR and held-out clinical signers.
- Without a trained checkpoint at `checkpoints/best.pt`, `SignRecognitionEngine` honestly reports `status="not_loaded"` via `/api/v1/ai/readiness`.

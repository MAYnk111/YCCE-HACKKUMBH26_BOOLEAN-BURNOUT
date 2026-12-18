# Cedalion (MED-04) — Model Training & Architecture Guide

**Branch:** `aiml`  
**Training Script:** [train_isl.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py)  
**Evaluation Script:** [eval_isl.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_isl.py)  
**Hardware Benchmark Script:** [benchmark_ml_architectures.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/benchmark_ml_architectures.py)

---

## 1. Unified Architecture Comparison
All three sequence architectures in [models.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py) ingest the shared `(B, T, 654)` Phase 3 landmark tensor (`25` pose + `21` left hand + `21` right hand + `40` facial non-manual + `12` flags/scalars + `321` temporal velocities), apply a `Conv1d` temporal subsampling frontend (`stride=2`, `25 fps → 12.5 Hz` effective token rate), and expose **both** a frame-wise CTC sequence head `(B, T_out, V)` and a masked attention-pooled isolated head `(B, V)`.

### Measured Hardware Benchmark (RTX 4050 Laptop GPU, 6 GB VRAM, FP16 AMP)
Measured directly via `scripts/benchmark_ml_architectures.py` (`B=16, T=150` train step; `B=1, T=150` inference; `num_classes=265` on synthetic tensors):

| Architecture | Parameters | Train Step (`B=16, T=150`) | Inference (`B=1, T=150`) | Peak VRAM | Selection Role |
|---|---|---|---|---|---|
| `CedalionCTCTransformer` (`transformer`) | `2,807,315` | **`16.23 ms`** | **`2.31 ms`** | `126.91 MB` | **Primary shared model** |
| `TCNBiGRURecognizer` (`bigru`) | `1,292,307` | `26.96 ms` | `11.36 ms` | `105.39 MB` | Recurrent baseline |
| `BiLSTMRecognizer` (`bilstm`) | `1,489,939` | `22.30 ms` | `9.78 ms` | `109.56 MB` | Recurrent baseline |

**Selection Rationale:** `CedalionCTCTransformer` runs `4.9×` faster at inference (`2.31 ms`) and `1.66×` faster per training step (`16.23 ms`) than BiGRU while consuming only `126.91 MB` (~`2.1%` of `6141 MiB` VRAM), leaving ample GPU headroom for Faster-Whisper in Phase 7.

---

## 2. Two-Stage Training Strategy (Reproducible Commands)

### Stage 1: Isolated Sign Pretraining / Baseline (INCLUDE & INCLUDE-50)
Once raw Zenodo zips are downloaded (`scripts/download_include.py`) and extracted (`scripts/extract_landmarks.py`):
```bash
# INCLUDE-50 rapid baseline
python scripts/train_isl.py --dataset include50 --arch transformer --task isolated --epochs 40 --batch-size 16 --checkpoint-dir checkpoints/include50_transformer

# Full INCLUDE (263 classes) isolated baseline
python scripts/train_isl.py --dataset include --arch transformer --task isolated --epochs 50 --batch-size 16 --checkpoint-dir checkpoints/include_transformer
```

### Stage 2: Continuous Sequence Recognition (ISL-CSLTR)
Once `ISL_CSLRT_Corpus.zip` is placed manually (`scripts/prepare_isl_csltr.py --extract`), extracted to `.npz`, and indexed into a signer-independent JSON manifest:
```bash
python scripts/train_isl.py --dataset manifest --manifest C:/Users/ADMIN/cedalion_data/isl_csltr/signer_split_manifest.json --arch transformer --task ctc --epochs 60 --batch-size 8 --checkpoint-dir checkpoints/isl_csltr_ctc
```

### Evaluation
```bash
python scripts/eval_isl.py --checkpoint checkpoints/include_transformer/best.pt --manifest <manifest.json> --split test --task isolated
python scripts/eval_isl.py --checkpoint checkpoints/isl_csltr_ctc/best.pt --manifest <manifest.json> --split test --task ctc
```

---

## 3. Training & Decoding Safeguards
- **Early Stopping & Checkpointing:** Monitors `val_loss` with configurable `patience` and `min_delta`; saves both `best.pt` and `last.pt` alongside `ModelConfig` and `SignVocabulary`.
- **Temporal Smoothing & Sign Segmentation ([decoder.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/decoder.py)):** Moving-average smoothing (`kernel_size=3`) suppresses frame jitter; CTC blank-delimited decoding emits `GlossToken(gloss, start_ms, end_ms, confidence)`.
- **Confidence Calibration:** Utterance confidence combines minimum segment confidence and geometric mean (`0.5 * min + 0.5 * geo_mean`) so weak clinical signs trigger confirmation in `ClinicalSafetyGuard`.
- **Current Dataset Status:** Real-dataset training has **not** run yet because raw INCLUDE (`52.85 GB`) and ISL-CSLTR (`8.91 GB`, `HTTP 403` Cloudflare gate) video archives are pending download. No accuracy metrics are fabricated.

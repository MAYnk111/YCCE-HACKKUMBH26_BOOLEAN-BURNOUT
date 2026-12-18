# Phase 4A — Official AI4Bharat OpenHands Evaluation

**Project:** Cedalion Telehealth ISL Bridge (MED-04)  
**Branch:** `aiml`  
**Phase Status:** Hardware, checkpoint, and preprocessing compatibility verified; **real-data accuracy evaluation BLOCKED** pending download of real INCLUDE test `.MOV` videos from Zenodo (`4010759`). Phase 8 remains on hold.

---

## 1. Environment Inspection & Isolated Setup

| Item | Measured Value |
|---|---|
| Python (main Cedalion env) | `3.12.10` |
| PyTorch | `2.5.1+cu121` |
| CUDA Available | `True` |
| GPU | `NVIDIA GeForce RTX 4050 Laptop GPU` |
| Measured Total GPU VRAM | `6140.5 MB` (~6 GB) |
| PyPI `OpenHands` package check | `openhands-1.16.0` (unrelated software engineering coding agent; **not** installed) |
| Official AI4Bharat OpenHands repo | `https://github.com/AI4Bharat/OpenHands.git` (`b9ccf9eaf2a71301fc4601a64a6af06fdef04c9b`) |
| Local clone path | `C:\Users\ADMIN\cedalion_data\external\OpenHands` |
| Isolated Python venv | `C:\Users\ADMIN\cedalion_data\.venv_openhands` (created with `--system-site-packages`) |
| Installed OpenHands version | `openhands==0.1.4.2` (editable install with `--no-deps --no-build-isolation`) |
| Key dependencies in `.venv_openhands` | `pytorch-lightning 2.6.6`, `omegaconf 2.3.1`, `hydra-core 1.3.8`, `torchmetrics 1.9.0`, `timm 1.0.32`, `albumentations 2.0.8`, `beautifulsoup4 4.15.0`, `pytorchvideo 0.1.5`, `fvcore 0.1.5.post20221221`, `iopath 0.1.10` |

Main Cedalion environment dependencies were left completely untouched.

---

## 2. Official INCLUDE Checkpoints Inspected

Downloaded from `https://github.com/AI4Bharat/OpenHands/releases/download/checkpoints_v1/` into `C:\Users\ADMIN\cedalion_data\models\openhands\`:

| Archive | Archive Size (Bytes) | Extracted Contents | Checkpoint Type & Architecture |
|---|---|---|---|
| `include_metadata.zip` | `47,041` | `Train_Test_Split/{train_include.csv (3475 rows, 263 words), test_include.csv (817 rows, 263 words), train_include50.csv (766 rows, 50 words), test_include50.csv (192 rows, 49 words)}` | Official train/test split metadata & gloss vocabulary |
| `include_slgcn.zip` | `40,608,718` | `include_slgcn\include\sl_gcn\epoch=112-step=12203.ckpt` (`48,518,201` B), `config.yaml` (`5,057` B) | Fine-tuned supervised 263-class `DecoupledGCN(27 nodes)` + `FC(263)` |
| `include_bert.zip` | `41,953,495` | `include_bert\include\bert\epoch=328-step=18094.ckpt` (`46,022,281` B), `config.yaml` (`3,190` B) | Fine-tuned supervised 263-class `PoseFlattener(27)` + 6-layer `BERT(hidden_size=96, num_attention_heads=6, max_position_embeddings=121, cls_token=true)` |

HTTP headers were also inspected for `include_lstm.zip` (`18,777,287` B), `include_stgcn.zip` (`32,294,362` B), and `include_dpc.zip` (`35,639,064` B).

---

## 3. Pose Compatibility & Preprocessing Verification

- **Cedalion existing representation:** `(B, T, 654)` extracted per frame from MediaPipe hands, pose, and facial non-manual cues, used for continuous CTC recognition.
- **OpenHands INCLUDE checkpoint representation:** 75 holistic keypoints `(pose: 33, left_hand: 21, right_hand: 21)` filtered via `PoseSelect('mediapipe_holistic_minimal_27')` to 27 body/hand keypoints, temporally sampled via `PoseUniformSubsampling(120)`, and normalized with `CenterAndScaleNormalize('shoulder_mediapipe_holistic_minimal_27')` using `(x, y)` coordinates.
- **Adapter (`src/cedalion/ml/openhands_adapter.py`):**
  - Preserves proper anatomical mapping via `raw_sequence_to_openhands_75()` and `select_and_normalize_openhands_27()` — never reshapes the 654-dim feature vector into 75 keypoints.
  - Verified numerical parity against OpenHands' own `Compose([PoseSelect('mediapipe_holistic_minimal_27'), PoseUniformSubsampling(120), CenterAndScaleNormalize('shoulder_mediapipe_holistic_minimal_27')])`: `max_diff = 5.960464477539062e-07`, output shape `(2, 120, 27)`.

---

## 4. Real-Data Inference Status (BLOCKER)

- **Real labelled test videos on disk:** `0`
- **Status:** `blocked_no_real_test_videos_on_disk_zenodo_4010759_not_downloaded`
- **Root cause:** Official INCLUDE videos on Zenodo (`https://zenodo.org/records/4010759`, total `52.85 GB`) throttle downloads to `~204–244 KB/s` (~65 minutes for the smallest category zip `Electronics_2of2.zip`, ~62 hours for the full dataset).
- Because zero real labelled INCLUDE `.MOV` videos are present locally, **Top-1 accuracy, Top-3 accuracy, Macro Precision/Recall/F1, and Confusion Matrix are NOT reported and must NEVER be fabricated.**

### Exact Next Action to Unblock Real-Data Evaluation

Download at least one INCLUDE category archive from Zenodo (`4010759`) matching test entries in `include_metadata/Train_Test_Split/test_include.csv` into `$env:CEDALION_DATA_DIR\raw\include`, extract MediaPipe 75-keypoint and 654-dim representations, and re-run `scripts/eval_openhands_include.py` once `>= 10` matching real test videos are on disk.

---

## 5. Measured Hardware & Compatibility Benchmark (`T=120, B=1`, RTX 4050 Laptop GPU)

Executed via `scripts/eval_openhands_include.py`:

| Model | Parameters | Load Time (ms) | Inference Latency `T=120` (ms) | Peak GPU VRAM (MB) | Runtime Status on Current Stack | Continuous CTC | Facial Non-Manual Cues |
|---|---|---|---|---|---|---|---|
| `CedalionCTCTransformer` | `2,807,315` | `70.39` | `2.69` | `22.61` | Runs natively in main env | Yes | Yes |
| `include_slgcn` (OpenHands SL-GCN) | `4,706,545` | `6935.3` | `17.53` | `45.34` | Loads (`missing=[]`, `unexpected=[]`) & runs in `.venv_openhands` | No (isolated 263-class) | No (`27` body/hand nodes) |
| `include_bert` (OpenHands BERT) | `3,826,439` | `403.0` | N/A | N/A | `incompatible_with_transformers_5_x_bert_layer` (`forward()` fails under `transformers 5.17.0`) | No (isolated 263-class) | No (`27` nodes) |

---

## 6. Architectural Recommendation (Provisional Pending Real-Video Accuracy)

- **Provisional Recommendation — Option C (Hybrid / Baseline Retention) & Option A (Retain `CedalionCTCTransformer` for Continuous Clinical Bridge):**
  1. **Retain `CedalionCTCTransformer` as the primary MED-04 recognizer**, because it is `6.5x` faster (`2.69 ms` vs `17.53 ms`), uses half the GPU VRAM (`22.61 MB` vs `45.34 MB`), loads in `70.39 ms` vs `6935.3 ms`, and uniquely supports **continuous CTC multi-sign sequence decoding** and **facial non-manual cues** required by MED-04.
  2. **Keep `openhands_slgcn` (`OpenHandsSubprocessRunner` + `Settings.recognizer_backend="openhands_slgcn"`) integrated** as a clean isolated-sign pretrained baseline for 263 INCLUDE classes once real test `.MOV` videos are downloaded, without breaking Phase 5–7 APIs or polluting main-env dependencies.
  3. Revisit final A vs B vs C selection strictly after measuring real Top-1 / Top-3 / Precision / Recall / F1 on downloaded INCLUDE test videos (`>= 10` samples, ideally full `test_include.csv` coverage).

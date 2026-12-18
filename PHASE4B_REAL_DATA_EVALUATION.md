# Phase 4B — Real-Data Evaluation (AI4Bharat OpenHands vs Cedalion Transformer)

**Project:** Cedalion Telehealth ISL Bridge (MED-04)  
**Branch:** `aiml`  
**Evaluation Date:** 2026-12-18  
**Machine-Readable Report:** [`data/audits/phase4b_real_eval.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4b_real_eval.json)  
**Phase Status:** Real-data **15-video smoke evaluation** complete on `Electronics_2of2.zip` (`test_include.csv`); **full 817-video test split**, **Cedalion accuracy**, and **own-recording evaluation** remain **blocked** (details below). Phase 8 remains on hold.

---

## 1. Synthetic Hardware Benchmark Results (Carried from Phase 4A)

Measured on synthetic tensors (`B=1, T=120`) on `NVIDIA GeForce RTX 4050 Laptop GPU` (`6140.5 MB` VRAM) — **not real-data accuracy**:

| Model | Parameters | Load Time (ms) | Synthetic Inference `T=120` (ms) | Peak VRAM (MB) | Status |
|---|---|---|---|---|---|
| `CedalionCTCTransformer` | `2,807,315` | `70.39` | `2.69` | `22.61` | Runs in main Python `3.12.10` env |
| `include_slgcn` (OpenHands SL-GCN) | `4,706,545` | `6935.3` | `17.53` | `45.34` | Runs in isolated `.venv_openhands` |
| `include_bert` (OpenHands BERT) | `3,826,439` | `403.0` | N/A | N/A | `forward()` fails under `transformers 5.17.0` |

---

## 2. Dataset Acquisition & Real-Video Preprocessing

### 2.1 Zenodo 4010759 Inspection & Smallest Practical Subset
Remote ZIP Central Directory inspection (`record_4010759.json`) over the smallest Zenodo 4010759 archives identified:

| Archive | Total Zip Size (MB) | Zip MD5 (`record_4010759.json`) | Files in Zip | Official `test_include.csv` Hits | Compressed Size of Test Hits (MB) |
|---|---|---|---|---|---|
| `Electronics_2of2.zip` | `785.9` | `md5:2eb262e5e543ed34c654304b78b45b49` | `76` | **`15`** | **`166.2`** |
| `Adjectives_8of8.zip` | `796.3` | `md5:5b0cfd4a2e686d76f691d51fc647091f` | `67` | `12` | `159.2` |
| `Days_and_Time_3of3.zip` | `813.4` | `md5:c452f0e3a4a8584a1cd35782d9dc0776` | `94` | `7` | `68.7` |
| `Home_4of4.zip` | `833.0` | `md5:6cbd32c268c94fc7143c0b710c889187` | `76` | `15` | `178.1` |
| `Electronics_1of2.zip` | `883.4` | `md5:88307ac32a6656d7f20fb236deef7cb2` | `76` | `15` | `182.2` |
| `Seasons_1of1.zip` | `1194.0` | `md5:56e2f91d852574c8995320d6e4d8205c` | `92` | `18` | `244.8` |

`Electronics_2of2.zip` was selected as the smallest archive yielding `>= 10` official test videos (`15` videos across `5` classes: `56. Laptop`, `57. Screen`, `58. Camera`, `59. Television`, `60. Radio`). All `15` test entries were downloaded directly from `https://zenodo.org/records/4010759/files/Electronics_2of2.zip?download=1` via [`scripts/download_include_test_subset.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/download_include_test_subset.py) using HTTP `Range` (`HTTP 206`), verified byte-for-byte with ZIP `CRC-32` into `C:\Users\ADMIN\cedalion_data\include\videos\`, and logged in `C:\Users\ADMIN\cedalion_data\include\metadata\downloaded_test_subset_manifest.json` (`166.16 MB` compressed, observed single-stream Zenodo speeds `59.8–326.6 KB/s`). A partial `Electronics_2of2.zip` test transfer (`1,222,168` B) in `include/zips/` is also preserved.

### 2.2 MediaPipe Extraction & Format Parity
- **Decoded & extracted:** `15 / 15` videos (`0` failed/corrupted, all `1920x1080`, `T = 47–75` extracted frames, all `train_test_overlap_count = 0`).
- **Two parallel non-aliased tensor pipelines:**
  - `CedalionCTCTransformer`: `(T, 654)` extracted via `build_temporal_features(raw)` — all 15 finite.
  - OpenHands `include_slgcn`: `(2, T, 75)` constructed strictly from `pose(33) + left_hand(21) + right_hand(21)` (`raw_sequence_to_openhands_75`), filtered via `PoseSelect('mediapipe_holistic_minimal_27')` and shoulder-normalized via `CenterAndScaleNormalize('shoulder_mediapipe_holistic_minimal_27', scale=1)` — all 15 finite.
- **Label mapping check:** `train_include.csv` (`'60.Radio'`) and `test_include.csv` (`'60. Radio'`) differ only in whitespace after class numbers; after `normalize_include_label()`, all `263` sorted class indices align `263 / 263` (`0` mismatches).

---

## 3. Real INCLUDE Smoke-Test Results (`15` Videos, `5` Classes)

> **Scope Warning:** This is a **15-video smoke evaluation** across `5` non-clinical `Electronics` classes (`3` videos/class), **not** a reliable estimate of overall 263-class accuracy or clinical vocabulary generalization.

### 3.1 Model A — Official OpenHands `include_slgcn` (Native Frame Length per `config.yaml`)
- **Pretrained checkpoint:** `epoch=112-step=12203.ckpt` (`4,706,545` params)
- **Evaluated / Skipped:** `15` evaluated / `0` skipped
- **Overall Smoke Metrics (5 evaluated target classes):**
  - **Top-1 Accuracy:** `0.8667` (`13 / 15`)
  - **Top-3 Accuracy:** `1.0000` (`15 / 15`)
  - **Macro Precision / Recall / F1 (over 5 evaluated classes):** `1.0000` / `0.8667` / `0.9000`
  - **Weighted Precision / Recall / F1 (over 5 evaluated classes):** `1.0000` / `0.8667` / `0.9000`
  - **Strict 263-class denominator Macro P / R / F1 (with 258 unseen classes):** `0.0190` / `0.0165` / `0.0171`

| Class (Normalized) | Class ID | Support | Precision | Recall | F1 | Misclassifications (Top-3 Rank) |
|---|---|---|---|---|---|---|
| `LAPTOP` | `152` | `3` | `1.0000` | `1.0000` | `1.0000` | None (`0.9871–1.0`) |
| `SCREEN` | `155` | `3` | `1.0000` | `1.0000` | `1.0000` | None (`1.0`) |
| `CAMERA` | `156` | `3` | `1.0000` | `1.0000` | `1.0000` | None (`0.9904–1.0`) |
| `TELEVISION` | `159` | `3` | `1.0000` | `1.0000` | `1.0000` | None (`0.8663–0.9988`) |
| `RADIO` | `164` | `3` | `1.0000` | `0.3333` | `0.5000` | `MVI_4563.MOV` -> `MARKET` (`RADIO` Rank #2 at `0.1824`); `MVI_9120.MP4` -> `SHIRT` (`RADIO` Rank #2 at `0.0892`) |

**Compact Confusion Matrix (`rows = true`, `cols = predicted` over `MARKET, SHIRT, LAPTOP, SCREEN, CAMERA, TELEVISION, RADIO`):**
```text
MARKET:     [0, 0, 0, 0, 0, 0, 0]
SHIRT:      [0, 0, 0, 0, 0, 0, 0]
LAPTOP:     [0, 0, 3, 0, 0, 0, 0]
SCREEN:     [0, 0, 0, 3, 0, 0, 0]
CAMERA:     [0, 0, 0, 0, 3, 0, 0]
TELEVISION: [0, 0, 0, 0, 0, 3, 0]
RADIO:      [1, 1, 0, 0, 0, 0, 1]
```

**Preprocessing Ablation Finding (`PoseUniformSubsampling(120)` vs Native `T`):**
- Applying `PoseUniformSubsampling(120)` (stretching `47–75` native frames to `120`) dropped `include_slgcn` accuracy on the exact same `15` videos to **`0.3333` Top-1**, **`0.4667` Top-3**, and **`0.3600` Macro F1**. `include_slgcn/config.yaml` omits `PoseTemporalSubsample` intentionally.

### 3.2 Model B — Existing `CedalionCTCTransformer` (Hardware & Comparability Check)
- **Accuracy Comparison Status:** **`not_comparable_no_trained_cedalion_include_checkpoint_on_disk`** (`0` `.pt` checkpoints exist locally; untrained weights cannot be compared fairly against a 263-class supervised model).
- **Real-Video Telemetry (`(1, T, 654)` on CUDA, `15` videos):** All `15` forward passes produced finite `(1, T//2, 265)` logits.

### 3.3 Real-Video Hardware & Latency Comparison (`CUDA` RTX 4050 `6140.5 MB`)

| Model | Params | Load Time (ms) | Mean Infer Latency (ms) | Max Infer Latency (ms, cold) | Peak VRAM (MB) |
|---|---|---|---|---|---|
| `OpenHands include_slgcn` (`.venv_openhands`) | `4,706,545` | `8021.74` | `44.78` | `275.20` | `40.98` |
| `CedalionCTCTransformer` (main env, untrained) | `2,807,315` | `70.93` | `18.89` | `231.55` | `22.32` |

---

## 4. Full Official Held-Out Test Set (`817` Videos) — BLOCKED

- **Evaluated:** `15 / 817` (`1.84%`)
- **Remaining:** `802 / 817` test videos across `43` unacquired Zenodo archives (`52.85 GB` full dataset)
- **Blocker:** Zenodo `4010759` throttles transfers to `~60–327 KB/s`; acquiring all 817 test videos across 43 archives requires sustained multi-hour / multi-day downloads beyond interactive Phase 4B scope. Signer IDs are absent from INCLUDE metadata, so signer-independent splitting is not supported for INCLUDE regardless.

---

## 5. Own Labelled Recording Evaluation — BLOCKED

- **Recordings found under `C:\Users\ADMIN\cedalion_data\clinical_eval\recordings\`:** `0`
- **Blocker:** `blocked_zero_labelled_user_recordings_on_disk` — no user-recorded or clinician-annotated ISL clips are present. No labels were fabricated.

---

## 6. Unavailable / Blocked Summary & Exact Next Actions
1. **Unblock Full 263-Class OpenHands Benchmark & Clinical Adjectives (`dry`, `sick`, `healthy`):** Download remaining archives in batches via `scripts/download_include_test_subset.py --archives Adjectives_8of8.zip ... --limit 0` (start with `Adjectives_8of8.zip` = `159.2 MB` for 12 clinical test videos), then re-run `scripts/eval_phase4b_real_data.py`.
2. **Unblock `CedalionCTCTransformer` Real Accuracy Comparison:** Acquire full INCLUDE/ISL-CSLTR training zips and train `scripts/train_isl.py` in a future training phase before comparing real test accuracy.
3. **Unblock Own Recordings Evaluation:** Save consented `.mp4`/`.mov` recordings plus a labelled manifest JSON/CSV under `CEDALION_DATA_DIR/clinical_eval/recordings/` with anonymized signer IDs (`SIGNER_01`, ...).

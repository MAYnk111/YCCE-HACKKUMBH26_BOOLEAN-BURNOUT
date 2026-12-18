# Phase 4E — OpenHands & Recognition Engineering Report

**Strict Separation Disclosure:**
- **Pretrained OpenHands SL-GCN weights** (`epoch=112-step=12203.ckpt`) were **not modified, fine-tuned, or overwritten**.
- Real-data metrics below are strictly from a **small, non-clinical `15`-clip held-out INCLUDE Electronics evaluation** (not clinical validation).
- Cedalion CTC / BiGRU / BiLSTM checks are **synthetic-only engineering stability tests**, not real ISL recognition accuracy.

---

## 1. Workstream 1 — OpenHands Reliability & Uncertainty Rejection Improvements
- **Shoulder-Dropout-Safe Normalization ([`openhands_adapter.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/openhands_adapter.py)):**
  - `select_and_normalize_openhands_27()` now filters zero-shoulder frames (`dist <= 1e-5` / non-finite) before computing clip-level shoulder center and distance scale, keeping partial pose dropouts from distorting coordinates while remaining numerically identical on valid clips.
- **Confidence, Margin, Hand-Coverage & Short-Clip Guards ([`clinical_recognition.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/clinical_recognition.py)):**
  - Added `min_top1_top2_margin` (`0.15` default): flags `needs_confirmation=True` and names competing runner-up glosses when `p1 - p2 < 0.15`.
  - Enforced `valid_hand_frames == 0` guard: forces `needs_confirmation=True` even on high softmax confidence if zero hand landmarks were detected.
  - Added `< 4`-frame temporal warning + configurable `min_valid_frames` suppression (tested with `min_valid_frames=4`; default `1` preserved for Phase 4C.3 single-frame WebSocket backward compatibility).

---

## 2. Real-Data Held-Out Evaluation (`15` Non-Clinical Electronics Clips)
Evaluated cleanly via [`scripts/eval_phase4e_15clips.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_phase4e_15clips.py) (`data/audits/phase4e_15clips_eval.json`) across all `15` held-out `test_include.csv` Electronics clips (`LAPTOP`, `SCREEN`, `CAMERA`, `TELEVISION`, `RADIO` — `3` clips per class):

| Metric | Measured Result (`15` Non-Clinical Clips) |
|---|---|
| **Clip Count / Evaluated Classes** | `15` clips / `5` non-clinical classes (`3` per class) |
| **Top-1 Accuracy** | **`0.8667`** (`13 / 15`) |
| **Top-3 Accuracy** | **`1.0000`** (`15 / 15`) |
| **Macro Precision / Recall / F1** | `1.0000` / `0.8667` / `0.9000` |
| **Weighted Precision / Recall / F1** | `1.0000` / `0.8667` / `0.9000` |
| **Per-Class Recall (`SUPPORT=3`)** | `LAPTOP=1.0`, `SCREEN=1.0`, `CAMERA=1.0`, `TELEVISION=1.0`, `RADIO=0.3333` (`2` confused as `MARKET`/`SHIRT`) |
| **Confidence (`min` / `mean`)** | `0.7807` / `0.9605` |
| **Top-1/Top-2 Margin (`min` / `mean`)** | `0.5983` / `0.9374` |
| **Confirmation Triggered** | **`15 / 15`** (`general_include_non_clinical` + uncertainty guards active) |
| **Mean Post-Extraction Recognition Latency** | `719.64 ms` |

- **Additional Frame-Rate Sensitivity Observation:** In a separate `15 fps` downsampled check over the `12` `.MOV` subset clips before full-clip matching, one misclassified `RADIO` clip dropped to confidence `0.4036` (`margin=0.1255`, wrong `DOG` prediction), which the new Phase 4E `< 0.55` confidence + `< 0.15` margin guard caught and withheld behind `needs_confirmation=True`.

---

## 3. Workstream 4 — Recognition Model Engineering (`models.py`, `trainer.py`, `train_isl.py`)
- **Boundary Length Safety ([`models.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py)):** `TemporalConvFrontend.forward()` clamps sequence lengths (`min=1, max=x.size(1)`) so `CedalionCTCTransformer`, `TCNBiGRURecognizer`, and `BiLSTMRecognizer` handle `lengths=0` or oversized padding metadata safely without `pack_padded_sequence` failures.
- **Training Stability & Memory Handling ([`trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py), [`train_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/train_isl.py)):** Added `--grad-accum` (`grad_accum_steps`) for low-VRAM gradient accumulation on the `6141 MiB` RTX 4050, guarded `scheduler.step()` against zero-step epochs, and aborted early on non-finite validation loss.
- **Synthetic-Only Sanity Verification ([`test_phase4e_improvements.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4e_improvements.py)):** Tested clamped `lengths=[999, 0]` across all `3` architectures (`transformer`, `bigru`, `bilstm`) and `grad_accum_steps=2` CTC checkpointing (`best.pt` written) on synthetic tensors. *(Not real ISL accuracy.)*

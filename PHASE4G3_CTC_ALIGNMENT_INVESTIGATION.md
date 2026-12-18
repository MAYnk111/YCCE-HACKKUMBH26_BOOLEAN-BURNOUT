# Phase 4G.3 — Shared CTC Alignment & Boundary Collapse Investigation

**Branch:** `phase4g-ctc-training`  
**Scope:** Strictly read-only investigation across data, features, padding/masking, CTC length handling, and deterministic synthetic CTC tests.  
**Reproducible Audit Artifacts Created:**
- Investigation script (read-only): [`scripts/investigate_phase4g3_ctc_alignment.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/investigate_phase4g3_ctc_alignment.py)
- Machine-readable audit JSON: [`data/audits/phase4g3_alignment_investigation.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g3_alignment_investigation.json)
- Deterministic synthetic CTC tests: [`tests/test_phase4g3_ctc_alignment.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4g3_ctc_alignment.py)

> [!IMPORTANT]
> **Safety Compliance:** No training was started, no checkpoints (`phase4g_internal_ctc/` or `phase4g_internal_ctc_v2/`) were modified, OpenHands weights and the `15` held-out INCLUDE clips remain untouched, original benchmark manifests/JSONs were preserved, and live demo `127.0.0.1:8767` (`task-1311`) remained `RUNNING` and `health: ok`.

---

## 1. Exact Code Paths & Files Inspected
* **Dataset & Labels:** [`scripts/prepare_phase4g_internal_benchmark.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/prepare_phase4g_internal_benchmark.py), [`src/cedalion/data/isl_csltr.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/data/isl_csltr.py), [`src/cedalion/ml/vocabulary.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/vocabulary.py).
* **Landmarks & Temporal Features:** [`scripts/extract_phase4g_internal_landmarks.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/extract_phase4g_internal_landmarks.py), [`src/cedalion/vision/pipeline.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/pipeline.py), [`src/cedalion/vision/normalization.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/normalization.py), [`src/cedalion/vision/features.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/features.py).
* **Dataset, Models, Trainer & Decoder:** [`src/cedalion/ml/dataset.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/dataset.py), [`src/cedalion/ml/models.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py), [`src/cedalion/ml/trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py), [`src/cedalion/ml/decoder.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/decoder.py).

---

## 2. End-to-End Sample Trace (`isl_csltr:i am hungry/i am hungry   (6).MP4`)
1. **Source Video:** `100` frames, `25.0 fps`, `1920x1080`, `4.0 s`.
2. **Landmark `.npz`:** `pose=(100, 33, 4)`, `left_hand=(100, 21, 3)`, `right_hand=(100, 21, 3)`, `face_nonmanual=(100, 40, 3)`, `valid_mask=(100, 4)`, `timestamps_ms=[0, 40, 80, ..., 3880, 3920, 3960]`.
3. **Temporal Feature Tensor (`build_temporal_features`):** `(100, 654)` `float32`, finite `True`, `t0_static_l2 = 11.9134`, **`t0_vel_l2 = 0.0`**, `interior_vel_l2_mean = 1.1493`, `tend_vel_l2 = 0.6265`.
4. **`TemporalConvFrontend` (`stride=2`):** `(1, 50, 256)`, `out_lengths = 50 == (100+1)//2`, `out_mask.sum() = 50`.
5. **Targets & Vocab:** `gloss_sequence = ['I', 'HUNGRY']` → `target_ids = [67, 65]`, `target_lengths = [2]`.
6. **Model Outputs & Decoding:**
   - **Transformer (`best.pt`, ep `13`):** `ctc_logits=(1, 50, 170)`, `ctc_loss = 0.7124`, argmax non-blank steps **`[(0, 'I'), (49, 'HUNGRY')]`**, raw decode `['I', 'HUNGRY']`, pipeline decode `['I']`.
   - **BiGRU (`v2/best.pt`, ep `28`):** `ctc_logits=(1, 50, 170)`, `ctc_loss = 0.6636`, argmax non-blank steps **`[(0, 'I'), (49, 'HUNGRY')]`**, raw decode `['I', 'HUNGRY']`, pipeline decode `['I', 'HUNGRY']`.

---

## 3. CTC Lengths, Targets & Vocabulary Audit (`679 / 679` Clips Verified Clean)
* `total_clips_checked = 679` (`train = 482`, `val = 99`, `test = 98`).
* `BLANK_ID = 0`, `UNK_ID = 1`, `vocab_num_classes = 170`.
* **`length_mismatches_frontend_vs_formula = 0`** (exact parity across `TemporalConvFrontend.out_lengths`, `out_mask.sum()`, and `floor((T + 1) / 2)` for every clip).
* **`ctc_infeasible_clips_T_out_lt_L = 0`**, **`targets_containing_unk = 0`**, **`targets_containing_blank = 0`**, **`csv_gloss_mismatches = 0`**.

---

## 4. Confirmed Padding Leakage Defect in `TemporalConvFrontend`
Inspecting [`TemporalConvFrontend.forward()`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py#L73-L90) with a `T = 50` clip (`out_len = 25`) run singly (`batch_size = 1`, `T_max = 50`) vs. inside a padded batch (`batch_size = 4`, `T_max = 192`, `model.eval()`):

1. `self.proj` (`Linear -> LayerNorm -> GELU -> Dropout`) runs across **all** `T_max` timesteps **before** masking padded indices. On zero-padded tail frames (`x[:, 50:] == 0`), `LayerNorm(0 + bias)` emits **non-zero vectors of `L2 = 10.2126` (Transformer) / `10.6218` (BiGRU)**.
2. Unmasked `Conv1d(kernel_size=3, padding=1)` then reads those non-zero `L2 ≈ 10.4` padding vectors immediately to the right of `t = T_in - 1` when `batch_size > 1`, whereas `batch_size = 1` sees literal `0.0` at the edge:

| Architecture | `frontend_h` max \|diff\| at `t=0` | `frontend_h` max \|diff\| interior | **`frontend_h` max \|diff\| at `t_last`** | `logits` max \|diff\| at `t=0` | `logits` max \|diff\| interior | **`logits` max \|diff\| at `t_last`** |
|---|---|---|---|---|---|---|
| **Transformer** | `0.000004` | `0.000305` | **`2.846964`** | `0.394289` | `1.260315` | **`5.113277`** |
| **BiGRU** | `0.000209` | `0.000191` | **`2.480397`** | `0.216739` | `0.625236` | **`1.500142`** |

*Note:* Both `TransformerEncoder(..., src_key_padding_mask=~out_mask)` and `pack_padded_sequence(..., out_lengths)` mask post-frontend outputs correctly, so **100% of this batch-vs-eval mismatch originates inside unmasked `TemporalConvFrontend`**.

---

## 5. Boundary vs. Interior Feature Statistics & `1,500`-Frame Clip Audit
* **Across all `482` `train` clips (`clean` vs `augmented`):**
  * `t = 0` velocity is **exact `0.000000`** on every clip (`interior = 1.4372`, `t_last = 1.1034`).
  * `either_hand_valid_rate` at `t = 0` is **`0.3589`**, vs **`0.8305` interior** and **`0.6203` at `t_last`** (natural resting-hand clip start/end).
  * Training augmentation (`jitter=0.01, speed=0.9–1.1x`) produces virtually identical distributions (`interior_vel_l2 = 1.4338`, `t0_vel_l2 = 0.0`, `frontend h L2 = 16.06 / 16.32` everywhere) — confirming augmentation introduces no artificial edge spike.
* **`1,500`-Frame Sample (`i do not like it (2).mp4`, `val`, `240x320`):**
  * Raw `.mp4` is **`4,500` frames at `25.0 fps` (`180.0 s`)**; Phase 3 [`extract_video_to_npz(..., max_frames=1500)`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/vision/pipeline.py#L82) capped extraction at `1,500` frames (`60 s`). Only `15.73%` of extracted frames have `vel_l2 < 0.25`.
  * At `t = 0` and `t = 749`, both models still saturate non-blank probability on edges (`Transformer`: `p_blank(0)=0.00021`, `p_blank(749)=0.14583`, `interior_mean=0.9403`; `BiGRU`: `p_blank(0)=0.00004`, `p_blank(749)=0.00192`, `interior_mean=0.9959`).

---

## 6. Deterministic Synthetic CTC Tests ([`test_phase4g3_ctc_alignment.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4g3_ctc_alignment.py))

Trained tiny `d_model = 64` instances of both architectures (`25` epochs, variable lengths `56–84` frames in `batch_size = 8`, `3`-sign sequences placed inside interior windows across `5` recombined classes):
* **Transformer (`d_model=64`):** Gradients finite & non-zero across all CTC path parameters; held-out synthetic exact match = **`12 / 12`**, **`interior_spikes = 100`**, **`boundary_spikes = 0`**, `blank_frac = 0.7653`.
* **BiGRU (`d_model=64`):** Gradients finite & non-zero; held-out synthetic exact match = **`12 / 12`**, **`interior_spikes = 72`**, **`boundary_spikes = 0`**, `blank_frac = 0.8310`.

**Conclusion:** PyTorch `CTCLoss`, length plumbing, `decode_ctc_with_timestamps`, and gradient flow in both architectures converge cleanly onto **interior localized windows** when classes recombine compositionally across sequences.

---

## 7. Root Causes Confirmed vs. Hypotheses

1. **Confirmed NOT the cause:** CTC length mismatch (`0/679`), target IDs / `BLANK_ID` / CSV mapping (`0` errors), augmentation corruption, or broken CTC optimization/decoding mechanics (`12/12` interior alignment on synthetic data).
2. **Confirmed Code Bug (Contributing Edge Noise):** `TemporalConvFrontend` lacks pre-conv input/inter-layer masking, injecting `L2 ≈ 10.4` `LayerNorm(bias)` garbage onto trailing padded frames and causing up to **`5.11` logit error at `t_last`** between batched training (`B=4`) and unbatched eval (`B=1`).
3. **Confirmed Dataset Structural Constraint (Primary Driver of Boundary Collapse Hypothesis):** Cross-sentence vocabulary analysis of `internal_benchmark_manifest.json` shows **`119 / 168` (`70.8%`) of training glosses appear in ONLY `1` fixed sentence (`~4–5` videos each)**, `26` in `2` sentences, and only `23` in `>= 3` sentences (`YOU` in `40`, `I` in `31`, `DO` in `15`). Without word timestamps or cross-sentence gloss recombination for `70.8%` of tokens, **both** bidirectional global encoders (Transformer self-attention + BiGRU full backward `h_0` / forward `h_T`) have zero incentive to localize unknown interior timestamps; gradient descent finds a degenerate two-slot holistic shortcut — routing clip summary states to `t = 0` (distinctive zero-velocity / left Conv1d edge) and `t = T_out - 1` (right Conv1d edge) and outputting `<BLANK>` (`93%`) across all interior frames.

---

## 8. Recommended Smallest Distinguishing Next Experiment (Do Not Run Yet)

Before scaling data or training larger models, run **one minimal controlled ablation (`phase4g_internal_ctc_v3`)** with two strictly targeted fixes on the **same `internal_benchmark_manifest.json`**:
1. **Fix `TemporalConvFrontend` masking:** Zero `x` and intermediate `conv1` activations at padded indices (`>= lengths`) before `conv` layers so `batch=4` training and `batch=1` eval logits match identically (`diff < 1e-5`).
2. **Restrict Encoder Temporal Receptive Field (Windowed / Local-Only Context, `±12–16` steps ≈ `1–1.3 s` instead of global full-clip reach):** Either a sliding local attention mask (`|i - j| <= 12`) in `TransformerEncoder` or chunked local windows — physically **preventing `t = 0` and `t = T_out - 1` from seeing the middle of the video**.
   - **What this cleanly distinguishes:** If interior spikes surge (`>> 1%`) and multi-gloss `>=3`-token recall improves, full-clip bidirectional shortcutting was blocking CTC alignment on fixed-sentence data. If GER stays `~0.79` even when edge shortcutting is physically blocked, then **`~4–5` clips per un-recombined sentence (`70.8%` single-sentence glosses) is strictly data-bound** and requires compositional multi-sign / isolated-to-continuous pretraining rather than architectural tuning.

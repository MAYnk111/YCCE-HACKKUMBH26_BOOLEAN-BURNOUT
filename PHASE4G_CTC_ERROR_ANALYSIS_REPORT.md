# Phase 4G.1 — CTC Error Analysis Report

**Branch:** `phase4g-ctc-training` (based at commit `5d27593`)  
**Protocol:** `internal_split_unverified_signers` (`seed = 20261219`, **not** signer-independent, **not** clinically validated)  
**Analyzed Checkpoint:** `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc\best.pt` (Epoch `13`, `val_loss = 3.2665`, SHA-256 prefix `4f761353f81dbd5c`, unmodified)  
**Read-Only Analysis Artifacts Created:**
- Script: [`scripts/analyze_phase4g_ctc_errors.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/analyze_phase4g_ctc_errors.py)
- Metrics JSON: [`data/audits/phase4g_ctc_error_analysis.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_ctc_error_analysis.json)
- Diagnostic Plots: [`data/audits/plots/`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/plots) (`phase4g_training_curves.png`, `phase4g_gloss_imbalance_vs_f1.png`, `phase4g_ctc_blank_and_lengths.png`, `phase4g_1500_frame_profile.png`)

> [!IMPORTANT]
> **Safety & Read-Only Compliance:** Zero model training was started, zero checkpoints were modified/overwritten, `data/audits/phase4g_ctc_eval_test.json` remains intact as the original baseline, pretrained OpenHands SL-GCN weights and `15` held-out INCLUDE clips remain untouched, and no hyperparameters were tuned on `test`.

---

## 1. Files Inspected & Analysis Methodology
* **Inspected Files:**
  * [`training_history.json`](file:///C:/Users/ADMIN/cedalion_data/experiments/phase4g_internal_ctc/training_history.json), [`experiment_config.json`](file:///C:/Users/ADMIN/cedalion_data/experiments/phase4g_internal_ctc/experiment_config.json), and `best.pt` / `epoch_10.pt` / `epoch_20.pt` / `last.pt` (read-only).
  * [`data/audits/phase4g_ctc_eval_test.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_ctc_eval_test.json) (`98` test sequences, `348` reference tokens, `165` distinct test reference glosses).
  * `C:\Users\ADMIN\cedalion_data\datasets\isl_csltr\metadata\internal_benchmark_manifest.json` (`train = 482`, `val = 99`, `test = 98`).
  * [`src/cedalion/ml/models.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py), [`src/cedalion/ml/decoder.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/decoder.py), [`src/cedalion/ml/trainer.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/trainer.py), [`src/cedalion/ml/metrics.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/metrics.py).
* **Methodology:**
  1. Extracted all 28 epochs of loss, learning rate, GER/SER, duration, and VRAM from `training_history.json`.
  2. Ran read-only `torch.no_grad()` forward passes of `best.pt` over `train` (`482`), `val` (`99`), and `test` (`98`) plus checkpoint trajectory diagnostics strictly on `val` (`epoch_10.pt`, `best.pt`, `epoch_20.pt`, `last.pt`) to quantify framewise `P(<BLANK>)`, argmax `<BLANK>` fraction, non-blank spike widths, and temporal step indices without altering test selection.
  3. Executed a 2×2 component ablation of [`decode_ctc_with_timestamps()`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/decoder.py#L27-L114) separating `smooth_kernel=3` from `min_segment_confidence=0.10`.
  4. Computed Levenshtein edit decompositions (`align_gloss_sequence`), training-frequency bucket correlations, cohort resolution splits, and a frame-level profile of the `1,500`-frame clip.

---

## 2. Training Curves, LR Trajectory & Overfitting Calibration (`28` Epochs)

![Training Curves](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/plots/phase4g_training_curves.png)

* **Trajectory Summary:**
  * `train_loss`: `19.6768` (ep `1`) → `4.3178` (ep `5`) → `2.5237` (ep `10`) → **`1.6871` (ep `13`)** → `0.8430` (ep `20`) → `0.3894` (ep `28`).
  * `val_loss`: `6.2405` (ep `1`) → `4.6155` (ep `5`) → `3.5111` (ep `10`) → **`3.2665` (ep `13`, min)** → `3.6177` (ep `20`) → `4.2501` (ep `28`).
  * `lr` (`CosineAnnealingLR`, `T_max = 80`): `0.000500` (ep `1`) → `0.000473` (ep `13`) → `0.000372` (ep `28`).
* **Loss vs. Decoding Divergence (Measured strictly on `val`):**
  * While `val_loss` increased after epoch `13` (`3.2665 → 4.2501`, classic CTC logit over-confidence on mispredicted frames), validation decoding continued improving through epoch `28`:
    * `best.pt` (ep `13`) `val`: Raw Greedy GER **`0.7373`** (`3/99` exact), Pipeline GER **`0.8051`** (`1/99` exact), `mean_argmax_blank_frac = 0.9506`, `one_step_spike_fraction = 0.9792`, `raw_spike_conf_mean = 0.5243`.
    * `epoch_20.pt` `val`: Raw Greedy GER **`0.7514`** (`5/99` exact), Pipeline GER **`0.7881`** (`4/99` exact), `mean_argmax_blank_frac = 0.9380`, `one_step_spike_fraction = 0.8726`, `raw_spike_conf_mean = 0.6460`.
    * `last.pt` (ep `28`) `val`: Raw Greedy GER **`0.6695`** (`12/99` exact, `S=134, D=89, I=14`), Pipeline GER **`0.7034`** (`6/99` exact), `mean_argmax_blank_frac = 0.9146`, `one_step_spike_fraction = 0.8244`, `raw_spike_conf_mean = 0.7098`.
  * Notice also on `train` at `best.pt` (ep `13`), raw greedy GER is already `0.4912` (`20.12%` exact match vs `4.08%` on `test`) — a `31`-point train–test generalization gap (`0.4912` vs `0.8017`).

---

## 3. CTC Blank Dominance, Boundary Collapse & Length Ratios (Core Discovery)

![CTC Blank Dominance and Decoder Ablation](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/plots/phase4g_ctc_blank_and_lengths.png)

Across all three splits under `best.pt`:
* **`train` (`482` clips):** `mean P(<BLANK>) = 0.9005`, `mean argmax <BLANK> = 0.9359`, `one_step_spike_fraction = 0.9055` (`949 / 1,048` spikes), `mean_len_ratio_raw = 0.6704`, `mean_len_ratio_pipeline = 0.5061`.
* **`val` (`99` clips):** `mean P(<BLANK>) = 0.9211`, `mean argmax <BLANK> = 0.9506`, `one_step_spike_fraction = 0.9792` (`188 / 192` spikes), `mean_len_ratio_raw = 0.6029`, `mean_len_ratio_pipeline = 0.3439`.
* **`test` (`98` clips):** `mean P(<BLANK>) = 0.9293`, `mean argmax <BLANK> = 0.9568` (`range 0.8400–1.0000`), `one_step_spike_fraction = 0.9677` (`180 / 186` spikes; `5` of width `2`, `1` of width `3`), `mean_len_ratio_raw = 0.5989`, `mean_len_ratio_pipeline = 0.3222`.

### Critical Temporal Boundary Anomaly (Directly Observed)
Inspecting the exact subsampled frame indices `t` (`0 .. T_out - 1`) of all **`193` non-blank argmax frames across all `98` test clips** at `best.pt` reveals:
* **`107 / 193` (`55.4%`)** occur at the **start boundary** (`t <= 1`, with **`95` at exact `t = 0`**).
* **`84 / 193` (`43.5%`)** occur at the **end boundary** (`t >= T_out - 2`, all **`84` at exact `t = T_out - 1`**).
* Only **`2 / 193` (`1.04%`)** occur anywhere in the interior (`2 <= t <= T_out - 3`).
* Quantiles of relative spike time `t / (T_out - 1)` across `test`: `[0.0, 0.0, 0.0, 0.014, 1.0, 1.0, 1.0]`.
* Even at epoch `28` (`last.pt` on `val`), **`279 / 371` (`75.2%`)** of non-blank frames still sit at the sequence edges (`181` at `t <= 2`, `98` at `t >= T_out - 3`, `92` interior).

**Why this matters:** With only `2` boundary emission slots (`t ≈ 0` and `t ≈ T_out - 1`) and `mean reference length = 3.55` tokens/clip (`348 / 98`), `best.pt` physically under-generates sequence length (`len_ratio_raw = 0.5989`), directly explaining why **all `4` exact test matches have length `2`** (`['I', 'HUNGRY']`, `['GO', 'SLEEP']`, `['YOUR', 'FOOD']`, `['PREPARE', 'BED']`) while longer `3–7` gloss sentences suffer systematic middle-token deletions!

---

## 4. Why the Pipeline Decoder Performs Worse Than Raw Greedy CTC

A clean 2×2 component ablation on `test` (`best.pt`, `n = 98`, `348` ref glosses) proves exact causality:

| Decoder Variant | `smooth_kernel` | `min_conf` | Test GER | Test SER | Exact Matches | `S` / `D` / `I` | Empty Outputs |
|---|---|---|---|---|---|---|---|
| **A. Raw Greedy** | `1` (off) | `0.00` (off) | **`0.8017`** | **`0.9592`** | **`4 / 98`** | `115 / 163 / 1` | `1 / 98` |
| **B. Smooth Only** | `3` | `0.00` (off) | `0.8592` | `1.0000` | `0 / 98` | `53 / 246 / 0` | `22 / 98` |
| **C. Threshold Only** | `1` (off) | `0.10` | `0.8017` | `0.9592` | `4 / 98` | `114 / 164 / 1` | `1 / 98` |
| **D. Full Pipeline** | `3` | `0.10` | `0.8592` | `1.0000` | `0 / 98` | `53 / 246 / 0` | `22 / 98` |

* **Measured Root Cause (`100%` Smoothing, `~0%` Confidence Threshold):**
  * `min_segment_confidence = 0.10` removes only **`1 / 186` (`0.54%`)** of raw greedy test tokens (average matched spike confidence is `0.5681`, unmatched `0.4396`).
  * Instead, **`smooth_frame_probabilities(kernel_size=3)` accounts for the entire `+0.0575` GER degradation and all `4` lost exact matches.** Because `96.77%` (`180 / 186`) of `best.pt` spikes are `1` step wide (`80 ms`) bordered on one or both sides by `<BLANK>` (`P(<BLANK>) ~ 0.95`), a centered 3-frame boxcar average (`(p_{t-1} + p_t + p_{t+1}) / 3`) dilutes a `0.45–0.65` spike with adjacent `<BLANK>` frames down to `~0.15–0.30` while lifting `<BLANK>` above `0.63`, flipping `argmax` back to `<BLANK>` (`+83` deletions: `163 → 246`; empty outputs jump `1 → 22`).

---

## 5. Per-Gloss Metrics, Confusion Patterns & Training Imbalance

![Gloss Imbalance vs Test F1](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/plots/phase4g_gloss_imbalance_vs_f1.png)

* **Training Vocabulary Skew (`482` train clips, `1,710` tokens, `168` unique glosses, `0` unseen glosses in `test`):**
  * Distribution: `min = 2`, `p25 = 5.0`, `median = 5.0`, `mean = 10.18`, `p75 = 10.0`, `max = 197`.
  * **`110 / 168` (`65.5%`)** of glosses appear `<= 5` times in training (`143 / 168` = `85.1%` appear `<= 10` times).
  * Top `3` tokens alone — `YOU` (`197`), `I` (`158`), `DO` (`75`) — make up **`430 / 1,710` (`25.1%`)** of all training tokens; Top `6` (`+ WHAT=45, NOT=43, IT=40`) make up `558 / 1,710` (`32.6%`).
  * **Tokenization artifacts present in raw CSV glosses:** `(AGE)`, `DONOT` (vs `DO` + `NOT`), and `FINE.` (`3` unnormalized tokens).
* **Test Performance by Training Frequency Bucket (`best.pt` Raw Greedy, `n = 165` test glosses):**
  * `>25` train occurrences (`9` glosses): mean `P = 0.2910`, `R = 0.2707`, **`F1 = 0.2767`** (driven by `I: F1=0.6780`, `WHAT: 0.4444`, `YOU: 0.4186`, `HE: 0.3636`, `HOW: 0.2857`, `DO: 0.1333`, while `ME`, `IT`, `NOT` still score `0.0` in `best.pt`).
  * `11–25` (`16` glosses): mean `F1 = 0.1760` (`GO=0.6667`, `DONOT=0.4000`).
  * `6–10` (`33` glosses): mean **`F1 = 0.0202`**.
  * `1–5` (`107` glosses): mean `F1 = 0.1044` (sparse lucky 1-hit matches on distinctive boundary clips like `HUNGRY`, `SLEEP`, `BED`, `FEVER`).
  * Overall correlation `r(log1p(train_freq), test_F1) = +0.1412` (`r_recall = +0.1176`).
* **Top Error Patterns (`best.pt`, `test`, Raw Greedy `S=115, D=163, I=1`):**
  * **Top Deleted Glosses:** `DO` (`13`), `I` (`12`), `YOU` (`12`), `NOT` (`9`), `WHAT` (`4`), `TAKE` (`4`), `HE` (`4`), `ME` (`3`), `TO` (`3`), `HOW` (`3`). Note `NOT` has `0%` recall (`0` matches in `test`) — critical for clinical negation safety.
  * **Most Over-Predicted Substitutes (Hypothesis Bias):** Out of `115` total substitutions, high-frequency tokens absorb unrelated targets: **`YOU` (`27` wrong substitutions + `1` insertion)**, `DO` (`12`), `I` (`7`), `HOW` (`6`), `WHAT` (`5`), `ME` (`4`), `THAT` (`4`), `DONOT` (`4`).
  * **Top Substitution Pairs:** `YOU→DO` (`3`), `YOU→WHAT` (`2`), `TODAY→YOU` (`2`), `SOMETHING→YOU` (`2`), `WHY→HOW` (`2`), `IT→WAY` (`2`).
* **Resolution Cohort Breakdown on `test`:**
  * `1920x1080` (`71` clips, `250` ref tokens): Raw Greedy `GER = 0.7680` (`4/71` exact; `S=82, D=110`), Pipeline `GER = 0.8480`.
  * `240x320` (`27` clips, `98` ref tokens): Raw Greedy `GER = 0.8878` (`0/27` exact; `S=33, D=53, I=1`), Pipeline `GER = 0.8878`.

---

## 6. Deep Dive: The `1,500`-Frame Sample (`i do not like it (2).mp4`)

![1500 Frame Clip Profile](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/plots/phase4g_1500_frame_profile.png)

* **Physical & Landmark Profile (`split = val`, `resolution = 240x320`):**
  * `1,500` frames at `25 fps` (`59.96 s` vs `88–110` frames / `3.5–4.4 s` for the other `6` `"i do not like it"` clips).
  * Hands remain validly tracked across the full duration (`hand_valid_frac = 0.9953`), with repeated distinct signing/motion bursts across all six 10-second windows (`mean hand velocity L2` per 10s window: `0.81, 0.84, 1.48, 0.70, 0.82, 0.93`).
* **Model Behaviour (`best.pt`, `750` CTC steps):**
  * Argmax is **`<BLANK>` on `748 / 750` frames (`99.73%`)**, emitting ONLY two boundary spikes: **`step 0` (`0.00 s`: `HOW`, `p=0.3981`, `p_blank=0.0002`)** and **`step 749` (`59.92 s`: `CARE`, `p=0.4089`, `p_blank=0.1458`)** (`hyp_raw = ['HOW', 'CARE']`, `hyp_pipeline = ['HOW']`).
  * **Key Observation in Plot Panel 2:** Between `38 s` and `57 s`, `P(<BLANK>)` clearly dips (`0.35–0.65`) aligned with genuine motion bursts (`max P(non-blank)` reaches `0.20`), yet individual gloss probabilities remain split below `P(<BLANK>)`, so nothing decodes in the interior. Meanwhile ALL `6` shorter `88–110`-frame `"i do not like it"` clips (`train` and `test`) exhibit the exact same edge-only pattern (`step 0` + `step T_out - 1`), e.g. test clip `hate it.MP4` (`105` frames) → `step 0: I`, `step 52: YOU`.

---

## 7. Selected Test Case Studies (`best.pt`, `test`)

| Type | Clip (`frames`, `res`) | Reference | Raw Greedy (`confs`) | Pipeline | Observation |
|---|---|---|---|---|---|
| **Exact Match** | `i am hungry (6).MP4` (`100`, `1920x1080`) | `I HUNGRY` | **`I HUNGRY`** (`0.90, 0.29`) | `I` | `2`-gloss clip aligns cleanly to start/end slots; `k=3` smoothing kills `HUNGRY` (`width=1`). |
| **Exact Match** | `go and sleep (5).MP4` (`99`, `1920x1080`) | `GO SLEEP` | **`GO SLEEP`** (`0.67, 0.34`) | `GO` | `2`-gloss match; `k=3` erases `SLEEP`. |
| **Exact Match** | `had your food (5).MP4` (`93`, `1920x1080`) | `YOUR FOOD` | **`YOUR FOOD`** (`0.31, 0.27`) | `[]` | Both tokens `width=1`; `k=3` erases **entire utterance**. |
| **Exact Match** | `prepare the bed (4).MP4` (`110`, `1920x1080`) | `PREPARE BED` | **`PREPARE BED`** (`0.42, 0.79`) | `BED` | `k=3` erases `PREPARE`. |
| **Near Miss** | `i do not mean it/mean (2).MP4` | `I DO NOT MEAN IT` | `I DO IT` | — | Correctly starts/ends (`I`, `IT`) + `DO`, deletes middle `NOT MEAN`. |
| **Empty Collapse** | `happened.MP4` (`62`, `1920x1080`) | `WHAT HAPPENED` | `[]` | `[]` | `100%` `<BLANK>` argmax (`mean P(BLANK)=0.9618`, loss `6.2835`). |
| **Freq Bias Sub** | `do me a favour.mp4` (`50`, `240x320`) | `DO ME FAVOUR` | `YOU` (`0.45`) | `YOU` | Low-res clip emits dominant prior `YOU` (`loss=8.0358`). |
| **High-Loss Long** | `turn on light turn off light.mp4` (`75`, `240x320`) | `TURN ON LIGHT TURN OFF LIGHT` | `YOU HIM` (`0.46, 0.23`) | `[]` | `6`-token ref collapses to `2` frequent pronouns (`raw`), `0` (`pipeline`). |

---

## 8. Synthesis: Observed Evidence vs. Hypotheses

| Factor | Directly Observed Evidence | Mechanistic Hypothesis (Unproven Until Tested) |
|---|---|---|
| **Decoding (`pipeline` worse than `raw`)** | **Proven:** `smooth_kernel=3` alone raises GER `0.8017 → 0.8592` (`+83` deletions), while `min_conf=0.10` changes `1` token. `96.77%` of spikes are `1` step wide (`80 ms`). | Smoothing frame softmax probs destroys sharp CTC spikes. Disabling/replacing boxcar smoothing with width-preserving decoding (or CTC beam search) is immediately warranted. |
| **Alignment / Architecture Boundary Collapse** | **Measured:** `191 / 193` (`98.96%`) of test non-blank spikes at ep 13 sit at `t<=1` (`107`) or `t>=T-2` (`84`); `mean len_ratio_raw = 0.5989`; only `2`-gloss sequences ever match cleanly (`4/4` exact). | Global 4-layer Transformer self-attention + fixed sinusoidal `t=0` + zero-padded `Conv1d` edges gives CTC an easy degenerate shortcut: pool utterance context onto `t=0` and `t=T-1` and leave interior `<BLANK>`. Local inductive bias (`TCNBiGRURecognizer`) or attention windowing should resist this edge shortcut. |
| **Overfitting & Calibration Divergence** | **Measured:** At ep 13, `train` raw GER is `0.4912` vs `test` `0.8017`. From ep 13→28, `val_loss` rises (`3.2665 → 4.2501`) while `val` raw GER improves (`0.7373 → 0.6695`, `12/99` exact). | Cross-entropy/CTC peak sharpening inflates `val_loss` on uncertain frames before sequence alignment finishes converging. Selecting checkpoints by validation GER (or regularizing logits via label/dropout/augmentation) avoids stopping too early at ep 13. |
| **Data Scarcity & Gloss Imbalance** | **Measured:** `482` train clips across `168` glosses (`110` have `<=5` samples; top 3 = `25.1%` of tokens); `YOU` causes `27` wrong substitutions; `240x320` GER (`0.8878`) lags `1920x1080` (`0.7680`). | Extreme few-shot tail (`<=5` samples) prevents reliable unseen lexical discrimination in `test` without data augmentation, gloss normalization (`DONOT`, `FINE.`, `(AGE)`), or pretrained backbone/features. |
| **Feature / `1,500`-Frame Representation** | **Measured:** `max_frames=None` preserved all `1,500` frames (`99.5%` hands valid); `P(BLANK)` dipped during interior motion (`38–57s`) without winning argmax. | Raw coordinates (`654`-dim) carry valid signal, so the failure on `1,500` frames is primarily boundary-collapse + blank bias + `240x320` domain shift rather than feature loss. |

---

## 9. Recommended Smallest Justified Next Experiment (Do Not Execute Yet)

Run **one single controlled `phase4g_internal_ctc_v2` ablation** on the **exact same `internal_benchmark_manifest.json` (`internal_split_unverified_signers`)**, holding `test` untouched until after validation selection, with three targeted, minimal, orthogonal fixes directly tied to the measured root causes above:

1. **Fix Alignment Shortcut (`--arch bigru` vs Transformer):** Switch architecture to the already-implemented [`TCNBiGRURecognizer`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/models.py#L155-L190) (`--arch bigru`) — local bidirectional recurrent state propagates step-by-step across interior frames rather than shortcutting directly from `t=0` and `t=T-1` via global self-attention.
2. **Fix Validation Decoding & Model Selection (`evaluate_model` / checkpoint metric):** Evaluate with unsmoothed CTC (`smooth_kernel=1, min_segment_confidence=0.0`) so `1`-frame CTC spikes are not erased, and select `best_ger.pt` on **validation GER** alongside `best.pt` on `val_loss` (fixing the epoch 13 premature stop while `val GER` was still dropping steeply).
3. **Add Mild Temporal/Spatial Augmentation (`p=0.5` small Gaussian landmark jitter `sigma=0.01` + random temporal speed/frame drop `0.9–1.1x` on `train` only):** Directly addresses the `482`-clip overfitting gap (`0.49` train GER vs `0.80` test GER) and `240x320` vs `1920x1080` domain robustness without touching the dataset manifest or requiring extra data downloads.

*(Keep checkpointing strictly external in `experiments/phase4g_internal_ctc_v2/`, preserve all Phase 4G baseline artifacts in `phase4g_internal_ctc/` and `phase4g_ctc_eval_test.json`, and maintain explicit unverified-signer disclaimers.)*

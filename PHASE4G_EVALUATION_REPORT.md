# Phase 4G — Internal Baseline CTC Evaluation Report

**Evaluated Checkpoint:** `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc\best.pt` (Epoch `13`, selected strictly by lowest validation CTC loss `3.2665`)  
**Evaluation Split:** Held-out internal `test` split (`98` videos, `348` reference gloss tokens across `165` distinct test reference glosses; `0` SHA-256 overlap with `train`/`val`)  
**Protocol:** **`internal_split_unverified_signers`**  
**Evaluation Script & Machine-Readable Output:** [`eval_phase4g_internal_ctc.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_phase4g_internal_ctc.py) → [`data/audits/phase4g_ctc_eval_test.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_ctc_eval_test.json)

> [!CAUTION]
> **Mandatory Generalization & Safety Disclosure:**  
> Signer identities in `ISL_CSLRT_Corpus` are **unknown (`UNKNOWN_SIGNER`)**; **signer leakage across `train`, `val`, and `test` cannot be ruled out**. These metrics measure a closed internal research baseline only and must **NOT** be represented as signer-independent accuracy or clinically validated ISL translation performance. Pretrained OpenHands SL-GCN weights and the `15` held-out AI4Bharat INCLUDE clips remain untouched and separate, and this experimental CTC checkpoint is **NOT activated** in the live demo.

---

## 1. Held-Out Internal Test Results (`n = 98` sequences, `348` ref glosses)

We evaluate strictly once on `test` using `NPZLandmarkDataset(..., max_frames=None)` at `batch_size = 1` (zero truncation, zero cross-clip padding), reporting **both** the default Cedalion pipeline decoder (`smooth_kernel = 3`, `min_segment_confidence = 0.10`) and raw unsmoothed greedy CTC decoding (`smooth_kernel = 1`, `min_segment_confidence = 0.0`):

| Metric | Pipeline Decoder (`smooth_kernel=3, min_conf=0.10`) | Raw Greedy CTC (`smooth_kernel=1, min_conf=0.0`) |
|---|---|---|
| **Mean Test CTC Loss** | `3.5318` | `3.5318` |
| **Token Error Rate (GER)** | **`0.8592`** (`85.92%`) | **`0.8017`** (`80.17%`) |
| **Exact Sequence Match** | `0.0000` (`0 / 98`) | `0.0408` (`4 / 98`) |
| **Sequence Error Rate (SER)** | **`1.0000`** | **`0.9592`** |
| **Substitutions (`S`)** | `53` | `115` |
| **Deletions (`D`)** | `246` | `163` |
| **Insertions (`I`)** | `0` | `1` |
| **Total Edit Operations (`S+D+I`)** | `299 / 348` | `279 / 348` |
| **Aligned Macro Precision (`165` ref glosses)** | `0.0593` | `0.1029` |
| **Aligned Macro Recall (`165` ref glosses)** | `0.0568` | `0.1107` |
| **Aligned Macro F1 (`165` ref glosses)** | `0.0568` | `0.1039` |

* **Inference Latency & Memory on RTX 4050 (`batch_size = 1`):** Mean **`8.83 ms`** / clip (`p95 = 9.43 ms`), Peak Eval PyTorch VRAM **`54.16 MB`** (`4990.0 MB` free after eval; live demo at `127.0.0.1:8767` unaffected).

---

## 2. Per-Gloss Breakdown (Top Supported / Matched Glosses, Raw Greedy Alignment)

Full aligned metrics for all `165` reference glosses (computed via Levenshtein backtrace in [`compute_ctc_per_gloss_metrics`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/ml/metrics.py)) are saved in [`data/audits/phase4g_ctc_eval_test.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g_ctc_eval_test.json). Highest-support / matched glosses:

| Gloss | Support | Predicted | Matched (`TP`) | Substitutions | Deletions | Insertions | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|---|---|
| `I` | `32` | `27` | `20` | `0` | `12` | `0` | `0.7407` | `0.6250` | `0.6780` |
| `YOU` | `40` | `46` | `18` | `10` | `12` | `1` | `0.3913` | `0.4500` | `0.4186` |
| `WHAT` | `9` | `9` | `4` | `1` | `4` | `0` | `0.4444` | `0.4444` | `0.4444` |
| `GO` | `3` | `3` | `2` | `1` | `0` | `0` | `0.6667` | `0.6667` | `0.6667` |
| `DONOT` | `4` | `6` | `2` | `1` | `1` | `0` | `0.3333` | `0.5000` | `0.4000` |
| `HE` | `6` | `5` | `2` | `0` | `4` | `0` | `0.4000` | `0.3333` | `0.3636` |
| `HOW` | `6` | `8` | `2` | `1` | `3` | `0` | `0.2500` | `0.3333` | `0.2857` |
| `DO` | `16` | `14` | `2` | `1` | `13` | `0` | `0.1429` | `0.1250` | `0.1333` |
| `BECOME`, `BED`, `FEVER`, `GRATEFUL`, `HI`, `HUNGRY`, `LET` | `1` each | `1` each | `1` each | `0` | `0` | `0` | `1.0000` | `1.0000` | `1.0000` |

* **Sample Exact Matches (Raw Greedy):**
  - `isl_csltr:i am hungry/i am hungry   (6).MP4`: `['I', 'HUNGRY']` (`conf = 0.4028`)
  - `isl_csltr:go and sleep/sleep (5).MP4`: `['GO', 'SLEEP']` (`conf = 0.4050`)
  - `isl_csltr:had your food/food (5).MP4`: `['YOUR', 'FOOD']` (`conf = 0.2820`)
  - `isl_csltr:prepare the bed/bed (4).MP4`: `['PREPARE', 'BED']` (`conf = 0.5004`)
* **Representative Partial Matches (Raw Greedy):**
  - `isl_csltr:i do not mean it/mean (2).MP4`: ref `['I', 'DO', 'NOT', 'MEAN', 'IT']` → hyp `['I', 'DO', 'IT']`
  - `isl_csltr:how old are you/how old are you (3).MP4`: ref `['HOW', 'OLD', 'YOU']` → hyp `['HOW', 'YOU']`
  - `isl_csltr:what do you want to become/become (3).MP4`: ref `['WHAT', 'DO', 'YOU', 'WANT', 'BECOME']` → hyp `['WHAT', 'BECOME']`

---

## 3. Error Analysis & Scientific Findings
1. **Severe Deletion Dominance (`163` / `246` deletions out of `348` tokens):** Almost half of raw greedy errors and `70.7%` of smoothed pipeline errors are **deletions** (`I = 0–1`, low insertions). Frequent grammatical pronouns/question words (`I`, `YOU`, `WHAT`) emerge early (`F1 = 0.42–0.68`), whereas low-frequency content glosses (`1–2` occurrences in `test` across `482` total `train` clips) are mostly collapsed into `<BLANK>`.
2. **Temporal Smoothing Suppression (`smooth_kernel = 3`, `min_segment_confidence = 0.10`):** Applying 3-frame moving average + `0.10` segment confidence threshold to an early-stopped `170`-class CTC checkpoint attenuated brief 1-frame non-blank spikes against neighboring `<BLANK>` frames, increasing deletions from `163` to `246`, raising GER from `0.8017` to `0.8592`, and eliminating all `4` exact sequence matches.
3. **Raw Annotation Punctuation Artifacts Observed:** `ISL Corpus sign glosses.csv` leaves punctuation/parentheses attached to a small subset of gloss tokens (e.g., `FINE.`, `(AGE)`, and inconsistent `DONOT` vs `DO NOT`), splitting counts unnecessarily across duplicate tokens (`vocab_size = 170`).
4. **Recommendation:** Keep the pretrained **OpenHands SL-GCN** backend active in the live demo (`127.0.0.1:8767`) for isolated-sign demonstration. Do **not** deploy this internal CTC baseline (`80.17%–85.92%` GER) into clinical or continuous patient inference; improving continuous CTC requires (a) verified signer IDs for true unseen-signer evaluation, (b) multi-task/longer training regularization (`label smoothing` / CTC length/blank tuning / sentence gloss normalization), and (c) substantially larger clinical-domain continuous ISL recordings.

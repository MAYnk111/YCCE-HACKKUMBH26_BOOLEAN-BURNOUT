# Phase 4G.2 — Controlled BiGRU Held-Out Test Evaluation Report

**Selected Checkpoint:** `C:\Users\ADMIN\cedalion_data\experiments\phase4g_internal_ctc_v2\best.pt` (Epoch `28`, `val_ger = 0.7712`, `val_loss = 3.1334`)  
**Protocol:** `internal_split_unverified_signers` (`test` split = `98` clips, `348` reference tokens, `165` reference glosses; evaluated **strictly once** after validation selection)  
**Machine-Readable Outputs:** [`data/audits/phase4g2_bigru_eval_test.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g2_bigru_eval_test.json), [`data/audits/phase4g2_bigru_comparison.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4g2_bigru_comparison.json)

> [!CAUTION]
> **Unverified Signer & Safety Disclosure:** Signer identities in `ISL_CSLRT_Corpus` remain unknown (`UNKNOWN_SIGNER`), so signer leakage across splits cannot be ruled out. These metrics measure an internal ablation baseline only, **not** clinical or signer-independent accuracy. This checkpoint is **not** integrated into the live demo (`127.0.0.1:8767`).

---

## 1. Head-to-Head Test Comparison: Phase 4G Baseline Transformer vs. Phase 4G.2 TCN-BiGRU

| Metric (`test`, `n = 98`, `348` ref tokens) | Phase 4G Transformer (`ep 13`) | Phase 4G.2 TCN-BiGRU (`ep 28`) | Change |
|---|---|---|---|
| **Mean Test CTC Loss** | `3.5318` | **`3.4083`** | `-0.1235` (better) |
| **Raw Greedy GER (`k=1, c=0.0`)** | `0.8017` | **`0.7931`** | `-0.0086` (marginal improvement) |
| **Raw Greedy SER (`1 - exact_match`)** | **`0.9592`** (`4 / 98`) | `0.9694` (`3 / 98`) | `+0.0102` |
| **Raw S / D / I (`348` ref)** | `115 / 163 / 1` (`279` edits) | `139 / 135 / 2` (`276` edits) | `-28` deletions, `+24` subs |
| **Pipeline GER (`k=3, c=0.10`)** | `0.8592` (`0 / 98`) | `0.8534` (`1 / 98`) | `-0.0058` |
| **Pipeline S / D / I** | `53 / 246 / 0` (`299` edits) | `44 / 253 / 0` (`297` edits) | Essentially unchanged |
| **Raw Aligned Macro P / R / F1 (`165` glosses)** | **`0.1029 / 0.1107 / 0.1039`** | `0.0496 / 0.0651 / 0.0534` | `-0.0505` Macro F1 |
| **Mean `P(<BLANK>)` / Argmax `<BLANK>`** | `0.9293` / `0.9568` | `0.9295` / `0.9466` | Almost identical blank dominance |
| **Non-Blank Spike Locations (`start` / `interior` / `end`)** | `107 / 2 / 84` (`98.96%` edge) | `100 / 1 / 135` (`99.58%` edge) | **Boundary collapse NOT resolved** |
| **Mean Pred / Ref Length Ratio (Raw / Pipeline)** | `0.5989` / `0.3222` | **`0.6932`** / `0.3013` | `+0.0943` raw length recovery |
| **1-Step Spike Fraction (`80 ms`)** | `0.9677` (`180 / 186`) | `0.9070` (`195 / 215`; `19` width-2) | Slightly wider spikes |
| **Mean Latency / p95 (`batch=1`, RTX 4050)** | **`8.83 ms`** / `9.43 ms` | `11.25 ms` / `14.30 ms` | `+2.42 ms` (recurrent cost) |
| **Peak Eval PyTorch VRAM** | **`54.16 MB`** | `62.29 MB` | Still minimal (`4,984 MB` free) |

---

## 2. Per-Gloss Comparison & High-Frequency Concentration

On raw greedy decoding (`test`), `TCNBiGRURecognizer` improved recall on high-frequency grammatical signs while failing more severely on mid/low-frequency lexical glosses (`Macro F1: 0.0534` vs `0.1039`):

| Gloss (`test` support) | Transformer P / R / F1 (`matched`) | BiGRU P / R / F1 (`matched`) |
|---|---|---|
| `I` (`32`) | `0.7407 / 0.6250 / 0.6780` (`20`) | `0.5909 / 0.8125 / 0.6842` (`26`) |
| `YOU` (`40`) | `0.3913 / 0.4500 / 0.4186` (`18`) | `0.5581 / 0.6000 / 0.5783` (`24`) |
| `WHAT` (`9`) | `0.4444 / 0.4444 / 0.4444` (`4`) | `0.3529 / 0.6667 / 0.4615` (`6`) |
| `IT` (`8`) | `0.0000 / 0.0000 / 0.0000` (`0`) | `0.4444 / 0.5000 / 0.4706` (`4`) |
| `HURT` (`3`) | — | `0.6667 / 0.6667 / 0.6667` (`2`) |

* **Exact Raw Test Matches (`3 / 98`):** `i am hungry/i am hungry   (6).MP4`, `i promise/promise (3).MP4`, `prepare the bed/bed (4).MP4` (all `2`-gloss sequences).
* **`1,500`-Frame Sample (`i do not like it (2).mp4`, `val`):** `argmax_blank_frac = 0.9973` (`mean P(<BLANK>) = 0.9932`), emitting only `step 0: I (p=0.8878)` and `step 749: FOOD (p=0.3596)` (`predicted_raw = ['I', 'FOOD']`, `predicted_pipeline = ['I']`).

---

## 3. Crucial Scientific Falsification & Mechanistic Takeaway

1. **Boundary Collapse Hypothesis FALSIFIED for Transformer-Only Self-Attention:**
   - Replacing global `TransformerEncoder` self-attention with local bidirectional recurrence (`TCNBiGRURecognizer`) **did NOT eliminate boundary collapse**: `235 / 236` (**`99.58%`**) of BiGRU non-blank argmax frames STILL collapsed onto the clip edges (`t <= 1`: `100`; `t >= T_out - 2`: `135`; `interior`: `1`).
   - **Shared Root Cause Identified:** Both a global Transformer and a full-sequence **Bidirectional** GRU allow `t = 0` (complete backward state) and `t = T_out - 1` (complete forward state) — combined with `TemporalConvFrontend` zero-padded edges (`padding=1`) — to serve as full-utterance summary slots. Under sequence-level `nn.CTCLoss` without word timestamps on a `482`-clip corpus (`65.5%` of glosses appearing `<= 5` times), gradient descent minimizes CTC entropy by parking `1–2` high-frequency glosses on the two sequence edges and predicting `<BLANK>` (`93%` probability) everywhere inside.
2. **What BiGRU + Augmentation Actually Changed:**
   - Training-only jitter + speed augmentation and `1.24M` capacity stabilized optimization (`test CTC loss 3.4083` vs `3.5318`, zero val divergence) and reduced deletions (`163 → 135`), improving top-frequency tokens (`YOU`, `I`, `IT`, `WHAT`). However, higher capacity/sharpness (`30` epochs at faster cosine decay `T_max=30`) was not yet enough to break edge anchoring or recover rare `1–5`-sample tail glosses (`Macro F1` dropped `0.1039 → 0.0534`).
3. **Practical Verdict:** Neither Phase 4G (`GER = 0.8017`) nor Phase 4G.2 (`GER = 0.7931`) achieves usable continuous clinical ISL recognition. Keep the **OpenHands SL-GCN** isolated recognizer active in the live demo (`127.0.0.1:8767`) without integrating Phase 4G.2 weights. Future continuous CTC work will need an explicit structural break against bidirectional edge pooling (e.g., strictly local/chunked temporal receptive fields, causal/windowed encoder or CTC blank-bias / length regularization, plus larger verified continuous clinical training corpora).

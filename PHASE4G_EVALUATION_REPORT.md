# Phase 4G — Continuous Evaluation Report

**Status:** **NOT EXECUTED (`0` Trained Checkpoints — Real Data Blocked)**

- No `CedalionCTCTransformer` model was trained or evaluated on ISL-CSLTR because the downloaded `ISL_CSLRT_Corpus.zip` failed both SHA-256 verification and read-only ZIP decompression (`Error -3`).
- Real baseline metrics remain unchanged from Phase 4E (`15` held-out non-clinical INCLUDE Electronics test clips only, using untouched pretrained OpenHands SL-GCN weights: `0.8667` Top-1, `1.0000` Top-3, `0.9000` Macro F1).
- Continuous ISL-CSLTR gloss error rate (`GER`), substitutions, deletions, insertions, and per-gloss performance await a verified uncorrupted archive matching SHA-256 `1a849c89c1d53b7e9ce43dc24f6d4f0afd95e707bf256febc26716782b736686`.

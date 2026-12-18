# Phase 4C.3 — Clinical Integration Evaluation Report

**Evaluation Script:** [`scripts/eval_phase4c3_integration.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_phase4c3_integration.py)  
**Machine-Readable Output:** [`data/audits/phase4c3_eval.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/audits/phase4c3_eval.json)  
**Dataset Used:** Existing `15` held-out real INCLUDE test videos (`Electronics_2of2.zip`, `test_include.csv`) — strictly excluded from training or threshold tuning.

---

## 1. Preserved Phase 4B Baseline Metrics (`15` Videos, `5` Non-Clinical Classes)

| Metric | Measured Value | Notes |
|---|---|---|
| Real videos evaluated | `15` (`0` failed) | `Electronics/56. Laptop`, `57. Screen`, `58. Camera`, `59. Television`, `60. Radio` |
| **Top-1 Accuracy** | **`0.8667` (`86.67%`, `13/15`)** | Preserved exactly from Phase 4B |
| **Top-3 Accuracy** | **`1.0000` (`100.0%`, `15/15`)** | Preserved exactly from Phase 4B |
| **Evaluated-5-Class Macro F1** | **`0.9000`** | `LAPTOP=1.0`, `SCREEN=1.0`, `CAMERA=1.0`, `TELEVISION=1.0`, `RADIO=0.50` (`R=0.3333`) |

---

## 2. Integrated Confidence Distribution & Safety Behaviour

- **Confidence distribution across 15 held-out predictions:**
  - `min`: `0.7807` | `median`: `0.9993` | `mean`: `0.9605` | `max`: `1.0`
  - High (`>= 0.80`): `13` clips (all `13` were Top-1 correct)
  - Medium (`0.55–0.80`): `2` clips (`MVI_4563.MOV` `0.7807`, `MVI_9120.MP4` `0.7941` — precisely the `2` `RADIO` Top-1 misses, both hitting `RADIO` at Rank #2!)
  - Low (`< 0.55`): `0`
- **Clinical vocabulary safety outcomes:**
  - All `15 / 15` non-clinical Electronics outputs were flagged `clinical_mapping_status="general_include_non_clinical"` with `needs_confirmation=True` and explicit clarification prompts (`0` fabricated medical diagnoses).
  - Full `89`-gloss `CLINICAL_LEXICON` audit confirmed `80` verified lexical senses (`27` in INCLUDE + `53` clinical-only waiting on training data), `3` needing clip verification (`PATIENT`, `GOOD`, `BAD`), and `6` INCLUDE semantic mismatches blocked (`COLD`, `HARD`, `HIGH`, `LOW`, `FAST`, `SLOW`).
  - NaN / empty / zero-landmark inputs safely rejected (`recognized_sign=None`, `needs_confirmation=True`, `0` crashes).

---

## 3. End-to-End Post-Landmark Latency

| Stage | Mean (ms) | Max (ms) |
|---|---|---|
| OpenHands SL-GCN GPU forward (`RTX 4050`) | `44.78` | `275.20` |
| Clinical safety mapping + SOV NLP realization | `0.17` | — |
| **Combined post-landmark pipeline** | **`44.95`** | **`275.49`** |

*(Note: 1-time SL-GCN checkpoint load takes `~8.0 s` once when `PersistentOpenHandsWorker` starts, plus OpenCV/MediaPipe frame extraction linear in clip duration.)*

---

## 4. Explicit Limitations

1. **5-Class Non-Clinical Test Scope:** Metrics reflect `15` held-out `Electronics` isolated clips, **not** clinical phrase accuracy or continuous multi-sign segmentation.
2. **Untrained Continuous Model:** `CedalionCTCTransformer` still has `0` trained `.pt` weights on disk (`Phase 4C.2-R` data acquisition blockers remain).
3. **Clinical Sign Coverage Gap:** `53 / 89` clinical lexicon signs are absent from OpenHands' 263-class checkpoint until multi-signer clinical data is collected and trained.

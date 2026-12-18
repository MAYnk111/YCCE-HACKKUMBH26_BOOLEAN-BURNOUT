# Cedalion (MED-04) — Phase 5 Continuous ISL & Clinical Language Reconstruction

**Branch:** `aiml`  
**Evaluation Script:** [eval_clinical_reconstruction.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/eval_clinical_reconstruction.py)

---

## 1. End-to-End Pipeline Architecture
```text
Live / Buffered Landmarks (T, 654)
  └─▶ SignRecognitionEngine (CedalionCTCTransformer, Phase 4)
        └─▶ decode_ctc_with_timestamps() -> GlossToken(gloss, start_ms, end_ms, confidence)
              └─▶ filter_transition_tokens() (removes fleeting <80ms/<0.45 transition artifacts)
                    └─▶ parse_sov_clinical_frame() (controlled clinical lexicon + non-manual cues)
                          └─▶ realize_sov_clinical_english() [+ optional constrained LLM + verify_clinical_fidelity()]
                                └─▶ ClinicalSafetyGuard -> doctor transcript or clarification_required
```

- **Controlled Clinical Lexicon ([clinical_lexicon.py](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/clinical_lexicon.py)):** Covers clinical subjects, time/duration markers, body locations (`CHEST`, `HEAD`, `STOMACH`, `THROAT`, `BACK`, `EAR`, `EYE`, `ARM`, `LEG`, `HEART`), symptoms (`PAIN`, `FEVER`, `COUGH`, `DIZZY`, `ALLERGY`, `SICK`, `COLD`, `WEAK`, `VOMIT`), care objects (`MEDICINE`, `TABLET`, `HOSPITAL`, `FOOD`, `WATER`, `REPORT`, `TEST`), actions, aspect (`FINISH`), negation (`NO`, `NOT`, `NEVER`, `NONE`), and WH-words.
- **No Visual LLM Recognition:** Raw video frames or images are never sent to an LLM. When `use_llm=True` is enabled, the LLM receives only the structured `SOVClinicalFrame` and canonical glosses, and every LLM output must pass `verify_clinical_fidelity()` and `ClinicalSafetyGuard` or fall back deterministically.

---

## 2. Measured Evaluation on the 15 Held-Out Clinical Phrases
Executed directly via `python scripts/eval_clinical_reconstruction.py` against [phrases_manifest.json](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/clinical_eval/phrases_manifest.json):

- **Phrases evaluated:** `15 / 15` (`CLIN-01`..`CLIN-15`, each `3–5` chained SOV glosses)
- **Clinical fidelity preserved (negation, body location, symptom, duration):** **`15 / 15`**
- **Transition-noise artifact filtering (`40 ms`, `0.30` conf artifact injected):** **`15 / 15`** exact gloss recovery
- **Low-confidence (`0.60`) clarification gating:** **`15 / 15`** triggered `needs_confirmation=True` + targeted `clarification_prompt`

| ID | Chained ISL Glosses | Reconstructed Clinical English |
|---|---|---|
| `CLIN-01` | `I YESTERDAY CHEST PAIN` | I have had chest pain since yesterday. |
| `CLIN-02` | `I FEVER THREE DAY` | I have had fever for three days. |
| `CLIN-03` | `I COUGH HAVE NO` | I do not have cough. |
| `CLIN-04` | `TODAY MY HEAD PAIN HIGH` | My head hurts badly today. |
| `CLIN-05` | `FOOD EAT FINISH STOMACH PAIN` | After eating food, I have stomach pain. |
| `CLIN-06` | `TODAY MORNING I MEDICINE TAKE` | I took medicine this morning. |
| `CLIN-07` | `MEDICINE HELP NOT` | The medicine did not help me. |
| `CLIN-08` | `NIGHT I BREATHE HARD` | I have difficulty breathing at night. |
| `CLIN-09` | `MORNING I DIZZY FEEL` | I feel dizzy since morning. |
| `CLIN-10` | `DOCTOR I HOSPITAL NEED` | Doctor, do I need hospital care? |
| `CLIN-11` | `THIS MEDICINE TAKE WHEN` | When should I take this medicine? |
| `CLIN-12` | `THIS TABLET I ALLERGY HAVE` | I am allergic to this tablet. |
| `CLIN-13` | `YESTERDAY NIGHT I SLEEP NO` | I could not sleep last night. |
| `CLIN-14` | `DOCTOR CALL FAST PLEASE` | Please call the doctor urgently. |
| `CLIN-15` | `TODAY MY COUGH GOOD` | Today my cough is better. |

---

## 3. Honest Scope & Limitations
- Evaluation above tests **gloss-sequence + transition-token → clinical English reconstruction** on the `15` manifest phrases. End-to-end **webcam video → CTC logits → English** evaluation on those phrases awaits volunteer signer recordings (`0` collected) and trained Phase 4 dataset weights.

# Phase 4E — Doctor-to-Patient Translation Improvement Report

**Module Updated:** [`src/cedalion/language/text_to_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py)  
**Important Limitation:** Deterministic clinical rule-based SOV structuring only; **not medically or clinically validated**.

---

## 1. Translation Issues Identified & Fixed in `TextToISLConverter`
1. **Decimal Dosage Corruption Fixed:**
   - Previous tokenization (`[A-Za-z0-9']+`) split `"2.5 ml"` into separate tokens `"2"` and `"5 ML"`, losing decimal dosage precision.
   - Updated tokenizer to `r"\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?"`, preserving `"2.5"` as a single numeric token (`dosages=["2.5 ML"]`).
2. **Attached Unit Splitting Fixed:**
   - Added pattern pre-normalization separating number+unit compounds (`"500mg"` → `"500"`, `"mg"`; `"3days"` → `"3"`, `"days"`; `"10ml"` → `"10"`, `"ml"`), ensuring `clinical_slots["dosages"]` and `clinical_slots["durations"]` preserve values even when whispered/typed without spaces.
3. **Symptom Grouping vs Clause Action Verb Ordering Fixed:**
   - Separated `"pain"`, `"cough"`, `"ache"` (`_CLINICAL_NOISE_VERBS`) from anchor verbs (`take`, `feel`, `check`, `monitor`, `start`, `stop`, `avoid`, etc.). When an anchor verb is present (e.g., `"Do you not take 500mg for fever and cough?"`), `FEVER` and `COUGH` stay together inside `object_modifiers` before `TAKE` instead of splitting `COUGH` into verbs, while standalone `"Do you have chest pain?"` still preserves `["YOU", "CHEST", "PAIN"]`.
4. **Expanded Contraction Negations:**
   - Added `"didn't"`, `"doesn't"`, `"isn't"`, `"aren't"`, `"wasn't"`, `"weren't"`, `"haven't"`, `"hasn't"`, `"mustn't"`, `"cannot"`, `"can't"` so negated clinician instructions retain trailing `NOT` and `head_shake` non-manual cues.

---

## 2. Verified Test Scenarios
Verified via [`test_phase4e_improvements.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_phase4e_improvements.py), [`test_speech_to_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_speech_to_isl.py), and [`test_translation_and_safety.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/tests/test_translation_and_safety.py):
- Decimal dosage + attached duration (`"Take 2.5 ml syrup for 3days."`) → `"2.5 ML"`, `"3 DAY"` preserved.
- Negated mixed supported/unsupported clinical instruction (`"Do you not take 500mg for fever and cough?"`) → preserves `500 MG`, `FEVER`, `COUGH`, `TAKE`, `NOT`, plus `YOU` animated & unsupported glosses caption-only.
- Contraction negation (`"Patient didn't sleep at home."`) → `negated=True`, trailing `NOT`, `HOME` preserved.
- WH-question & yes/no non-manual cues preserved cleanly.

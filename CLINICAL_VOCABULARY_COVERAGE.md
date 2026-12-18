# Clinical Vocabulary Coverage Report (Phase 4C.1)

**Source Lexicon:** [`src/cedalion/language/clinical_lexicon.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/clinical_lexicon.py) (`89` canonical glosses, `18` aliases)  
**Held-Out Clinical Phrases:** [`data/clinical_eval/phrases_manifest.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/clinical_eval/phrases_manifest.json) (`15` phrases, `40` unique glosses)  
**Machine-Readable Report:** [`clinical_vocabulary_coverage.json`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/clinical_vocabulary_coverage.json)  
**Audit Generator:** [`scripts/audit_clinical_coverage.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/scripts/audit_clinical_coverage.py)

---

## 1. Executive Coverage Summary

| Metric | Count | % of 89-Gloss Lexicon | Notes |
|---|---|---|---|
| **Canonical `CLINICAL_LEXICON` size** | `89` | `100.0%` | Audited with `_GLOSS_ALIASES` (`18`) |
| **Raw string match in INCLUDE (263)** | `36` | `40.4%` | Includes 6 false/shifted clinical meanings |
| **Semantically Equivalent in INCLUDE** | **`27`** | **`30.3%`** | Safe after human semantic review |
| **Needs Visual Clip Verification** | `3` | `3.4%` | `PATIENT` (`Jobs/88.Patient`), `GOOD`, `BAD` |
| **Semantic Mismatch (Excluded)** | `6` | `6.7%` | Lexical match whose ISL sense differs from clinical usage |
| **Absent from INCLUDE (`not_in_include`)** | **`53`** | **`59.6%`** | Must be recorded from qualified ISL signers / sourced elsewhere |
| **Authentic Train Recordings on Disk** | **`0`** | `0.0%` | Only `15` held-out `Electronics` test clips exist locally |
| **Sign Kit 3D Word Animations Available** | `1` (`4` total) | `1.1%` | Only `YOU` overlaps `CLINICAL_LEXICON` (`HOME`, `PERSON`, `TIME` are extra) |

> **Additional Phase 7 Tokens:** [`text_to_isl.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/language/text_to_isl.py) references `28` additional uppercase tokens/inflections/units (`HEADACHE`, `NAUSEA`, `CAPSULE`, `DROP`, `CHECK`, `SHOW`, `COME`, `SIT`, `TELL`, `START`, `STOP`, `AVOID`, `MONITOR`, `REST`, `THEY`, `WHO`, units `MG`, `G`, `ML`, `MCG`, inflections/negations) not yet registered in `CLINICAL_LEXICON`. Only `THEY` (`Pronouns/47.they`) appears in INCLUDE.

---

## 2. Category Breakdown

| Clinical Category | Total | Equivalent | Needs Verification | Semantic Mismatch | Missing (`not_in_include`) |
|---|---:|---:|---:|---:|---:|
| Body locations | `10` | `0` | `0` | `0` | **`10`** (`HEAD`, `CHEST`, `STOMACH`, `THROAT`, `BACK`, `EAR`, `EYE`, `ARM`, `LEG`, `HEART`) |
| Negation | `4` | `0` | `0` | `0` | **`4`** (`NO`, `NOT`, `NEVER`, `NONE`) |
| Medical questions | `5` | `0` | `0` | `0` | **`5`** (`WHEN`, `WHERE`, `WHAT`, `HOW`, `WHY`) |
| Symptoms | `9` | `3` (`HEALTHY`, `SICK`, `WEAK`) | `0` | `1` (`COLD`) | **`5`** (`ALLERGY`, `COUGH`, `DIZZY`, `FEVER`, `VOMIT`) |
| Symptoms & Actions | `5` | `0` | `0` | `0` | **`5`** (`BREATHE`, `FEEL`, `HAVE`, `NEED`, `SLEEP`) |
| Pain and severity | `8` | `0` | `2` (`GOOD`, `BAD`) | `4` (`HIGH`, `LOW`, `HARD`, `SLOW`) | **`2`** (`PAIN`, `HURT`) |
| Duration and time | `17` | `11` (`MORNING`, `AFTERNOON`, `EVENING`, `NIGHT`, `TODAY`, `YESTERDAY`, `TOMORROW`, `HOUR`, `WEEK`, `MONTH`, `YEAR`) | `0` | `0` | **`6`** (`DAY`, `ONE`, `TWO`, `THREE`, `FOUR`, `FIVE`) |
| Emergency expressions | `4` | `1` (`HOSPITAL`) | `0` | `1` (`FAST`) | **`2`** (`CALL`, `HELP`) |
| Common clinical instructions | `11` | `1` (`MEDICINE`) | `0` | `0` | **`10`** (`DRINK`, `EAT`, `FINISH`, `FOOD`, `REPORT`, `TABLET`, `TAKE`, `TEST`, `WAIT`, `WATER`) |
| Patient responses & Roles | `16` | `11` (`BABY`, `CHILD`, `DOCTOR`, `FATHER`, `HE`, `I`, `MOTHER`, `SHE`, `THANKYOU`, `WE`, `YOU`) | `1` (`PATIENT`) | `0` | **`4`** (`MY`, `PLEASE`, `THIS`, `YOUR`) |

---

## 3. Semantic Equivalence Audit (Critical Non-Equivalences)

Do **not** blindly merge INCLUDE classes whose English gloss collides with a clinical gloss:

| Clinical Gloss | Clinical Sense in `CLINICAL_LEXICON` | INCLUDE Match (`class_id`) | Status | Reason |
|---|---|---|---|---|
| `COLD` | Common cold / nasal congestion / chills | `Adjectives/88.cold` (`235`) | `semantic_mismatch` | Thermal cold (paired with `hot`/`warm`/`cool`), not respiratory cold |
| `HARD` | Difficulty (`BREATHE HARD` = dyspnea) | `Adjectives/26.hard` (`56`) | `semantic_mismatch` | Tactile hardness (paired with `soft`) |
| `HIGH` | Clinical severity (`pain severe`) | `Adjectives/23.high` (`47`) | `semantic_mismatch` | Spatial height/elevation (alias `BIGLARGE` = physical size) |
| `LOW` | Clinical severity (`mild`) | `Adjectives/24.low` (`50`) | `semantic_mismatch` | Spatial low height (alias `SMALLLITTLE` = small physical size) |
| `FAST` | Clinical urgency (`DOCTOR CALL FAST`) | `Adjectives/86.fast` (`231`) | `semantic_mismatch` | Physical velocity (paired with `slow`) |
| `SLOW` | Clinical slow onset/taper | `Adjectives/85.slow` (`228`) | `semantic_mismatch` | Physical movement speed |
| `PATIENT` | Healthcare patient | `Jobs/88.Patient` (`234`) | `needs_clip_verification` | Filed under `Jobs` next to `Doctor`; verify visually vs "patience" |
| `GOOD` | Symptom improvement (`better`) | `Adjectives/94.good` (`250`) | `needs_clip_verification` | General approval/goodness vs comparative clinical recovery |
| `BAD` | Symptom worsening (`worse`) | `Adjectives/95.bad` (`252`) | `needs_clip_verification` | General quality/badness vs clinical deterioration |

---

## 4. Sign Kit Animation Coverage (`external/Sign-Kit`)

- Verified `word_animations` on disk: `HOME`, `PERSON`, `TIME`, `YOU` (`4` files total).
- Overlap with `CLINICAL_LEXICON`: **`YOU` only** (`1 / 89` = `1.1%`). (`TIME` aligns with INCLUDE `86.Time` (`230`) for temporal queries.)
- Non-manual skeleton cues (`mixamorigNeck`): `head_shake` (`NO`/`NOT`/`NEVER`/`NONE`), `question_tilt` (`WHEN`/`WHERE`/`WHAT`/`HOW`/`WHY`), `head_nod` (`GOOD`); `0` facial blendshapes on `xbot.glb` / `ybot.glb`.
- **Policy preserved:** Missing animations retain synchronized patient captions + clarification fallback; A–Z fingerspelling is never substituted for clinical symptoms.

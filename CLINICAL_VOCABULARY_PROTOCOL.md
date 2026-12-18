# Cedalion (MED-04) — Held-Out Clinical Vocabulary Evaluation Protocol

**Manifest:** [phrases_manifest.json](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/data/clinical_eval/phrases_manifest.json)  
**Collection Status:** **Protocol defined (`15` phrases); `0` video recordings collected.** (No recordings fabricated.)

---

## 1. Protocol Rules
1. **Phrase Structure:** `15` multi-sign clinical phrases, each containing **`3–5` chained ISL glosses** in SOV order with realistic inter-sign transitions.
2. **Independent Signers:** Recordings must be captured from volunteer signers **not present** in INCLUDE or ISL-CSLTR training sets, with written consent stored locally outside Git.
3. **Recording Conditions:** Standard 720p/1080p webcam (`>= 25 fps`), upper-body + face + both hands visible, realistic indoor room lighting, `0.5s` neutral start/end buffer per clip.
4. **Annotation Guidelines:** Record start/end frame timestamps (`ms`) per gloss, clause-level SOV gloss sequence, intended clinical English sentence, and binary/categorical non-manual cues (e.g., `head_shake` for negation, `eyebrow_raise` for yes/no, `brow_furrow` for wh-questions).
5. **Strict Separation:** Stored under `C:\Users\ADMIN\cedalion_data\clinical_eval\recordings\` and evaluated **only** in Phases 5 and 12.

---

## 2. The 15 Held-Out Clinical Phrases

| ID | Category | Clinical English | Chained ISL Gloss Sequence (3–5 signs) | Key Non-Manual Cue |
|---|---|---|---|---|
| `CLIN-01` | Pain & Location | I have chest pain since yesterday. | `I YESTERDAY CHEST PAIN` | shoulder_lean |
| `CLIN-02` | Duration & Symptom | I have had fever for three days. | `I FEVER THREE DAY` | duration_emphasis |
| `CLIN-03` | Negation | I do not have cough. | `I COUGH HAVE NO` | head_shake |
| `CLIN-04` | Pain & Location | My head hurts badly today. | `TODAY MY HEAD PAIN HIGH` | brow_furrow |
| `CLIN-05` | GI & Nutrition | After eating food my stomach hurts. | `FOOD EAT FINISH STOMACH PAIN` | topic_raise |
| `CLIN-06` | Medication History | I took medicine this morning. | `TODAY MORNING I MEDICINE TAKE` | neutral_statement |
| `CLIN-07` | Negation & Efficacy | Medicine did not help me. | `MEDICINE HELP NOT` | head_shake |
| `CLIN-08` | Respiratory | I cannot breathe easily at night. | `NIGHT I BREATHE HARD` | brow_furrow |
| `CLIN-09` | Neurological | I feel dizzy since morning. | `MORNING I DIZZY FEEL` | eye_squint |
| `CLIN-10` | Patient Question | Doctor, do I need hospital care? | `DOCTOR I HOSPITAL NEED` | eyebrow_raise_yes_no_question |
| `CLIN-11` | Patient Question | When should I take this medicine? | `THIS MEDICINE TAKE WHEN` | brow_furrow_wh_question |
| `CLIN-12` | Allergy & Safety | I am allergic to this tablet. | `THIS TABLET I ALLERGY HAVE` | emphatic_warning |
| `CLIN-13` | Sleep & Fatigue | I could not sleep last night. | `YESTERDAY NIGHT I SLEEP NO` | head_shake |
| `CLIN-14` | Emergency | Please call the doctor urgently. | `DOCTOR CALL FAST PLEASE` | rapid_signing_urgency |
| `CLIN-15` | Follow-up | Today my cough is better. | `TODAY MY COUGH GOOD` | head_nod |

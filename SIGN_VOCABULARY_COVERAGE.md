# Cedalion (MED-04) — Sign-Kit Vocabulary Coverage Report

**Generated from:** `SignKitAdapter.coverage_report()` against `external/Sign-Kit/client/src/Animations/`

---

## 1. Authoritative Sign-Kit Inventory
- **Supported Word Animations (`4` total):**
  - `HOME` (`signkit:word:HOME`, `20` bone keyframe commands, `3` phases)
  - `PERSON` (`signkit:word:PERSON`, `41` bone keyframe commands, `3` phases)
  - `TIME` (`signkit:word:TIME`, `64` bone keyframe commands, `4` phases)
  - `YOU` (`signkit:word:YOU`, `28` bone keyframe commands, `2` phases)
- **Supported Alphabet Fingerspelling (`26` total):** `A` through `Z` (`signkit:alphabet:<LETTER>`) — *disabled by default for clinical word fallback per MED-04 rules (no A–Z substitution for continuous/clinical ISL signs).*
- **Rest Pose (`1`):** `defaultPose.js` (`signkit:pose:default`, `5` bone commands)
- **Non-Manual Rig Cues (`3`):** `head_shake`, `head_nod`, `question_tilt` (`mixamorigNeck` bone rotations)

---

## 2. Coverage Against Cedalion Benchmarks
| Benchmark / Vocabulary | Total Glosses | Matched by Sign-Kit Words | Coverage | Notes |
|---|---|---|---|---|
| **AI4Bharat INCLUDE** | `263` | `2` (`TIME`, `YOU`) | `0.76%` | `261` glosses require custom motion/video assets or caption fallback |
| **AI4Bharat INCLUDE-50** | `50` | `1` (`TIME`) | `2.00%` | `49` glosses unmapped |
| **Held-Out 15 Clinical Phrases (`CLIN-01..15`)** | `40` | `0` | **`0.00%`** | Core clinical terms (`PAIN`, `FEVER`, `CHEST`, `STOMACH`, `HEAD`, `COUGH`, `MEDICINE`, `HOSPITAL`, `DOCTOR`, `BREATHE`, `NO`, `NOT`, etc.) are absent from Sign-Kit |
| **Mixed Doctor Prompts** (e.g., `"You have time at home"`) | `4` (`YOU`, `TIME`, `HOME`, `HAVE`) | `3` (`YOU`, `TIME`, `HOME`) | **`75.00%`** | `HAVE` triggers `caption_and_clarification` fallback while `YOU`, `TIME`, `HOME` animate |

---

## 3. Clinical Safety Policy for Missing Signs
1. **Zero Silent Substitution:** Unmapped clinical glosses are **never** replaced with unrelated words or silent A–Z fingerspelling.
2. **Explicit Fallback Metadata:** Missing glosses emit `available=False`, `animation_id=None`, `fallback_mode="caption_and_clarification"`, and a visible warning banner alongside high-contrast English captions.
3. **Honest Scope:** Sign-Kit currently animates only `4` full-word ISL signs; full clinical-domain 3D avatar coverage requires authoring additional Mixamo bone/video animations in future iterations.

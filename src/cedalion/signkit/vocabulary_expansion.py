"""Structured Phase 4J clinical ISL vocabulary audit & expansion proposal (no unvalidated signs)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from cedalion.signkit.registry import DEFAULT_PAUSE_MS, DEFAULT_PLAYBACK_SPEED, SIGNKIT_LICENSE_UNSPECIFIED

CATEGORY_ORDER: tuple[str, ...] = (
    "1. Patient and people",
    "2. Body parts",
    "3. Symptoms",
    "4. Pain and severity",
    "5. Time and duration",
    "6. Medicine and dosage",
    "7. Medical instructions",
    "8. Questions and answers",
    "9. Emergency communication",
    "10. Negation and warning concepts",
)


@dataclass(frozen=True)
class ClinicalVocabularyProposalItem:
    gloss: str
    meaning: str
    category: str
    regional_variation: str
    animation_availability: Literal[
        "signkit_legacy_unverified",
        "missing_caption_fallback",
    ]
    source: str
    license: str
    supported_rigs: tuple[str, ...]
    duration_ms: int | None
    playback_speed: float
    pause_ms: int
    validation_status: Literal["unverified_external", "blocked_needs_expert_and_asset"]
    isl_expert_approval: bool
    reference_dataset_note: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _prop(
    gloss: str,
    meaning: str,
    category: str,
    *,
    regional_variation: str = "Pan-India ISL regional variation check required before capture",
    signkit_present: bool = False,
    duration_ms: int | None = None,
    reference_note: str = "No 3D animation asset; requires qualified Deaf signer recording + Blender rigging",
) -> ClinicalVocabularyProposalItem:
    if signkit_present:
        return ClinicalVocabularyProposalItem(
            gloss=gloss,
            meaning=meaning,
            category=category,
            regional_variation="Sign-Kit unverified variant; regional ISL equivalence unconfirmed",
            animation_availability="signkit_legacy_unverified",
            source="external/Sign-Kit (spectre900/Sign-Kit-An-Avatar-based-ISL-Toolkit)",
            license=SIGNKIT_LICENSE_UNSPECIFIED,
            supported_rigs=("xbot", "ybot"),
            duration_ms=duration_ms,
            playback_speed=DEFAULT_PLAYBACK_SPEED,
            pause_ms=DEFAULT_PAUSE_MS,
            validation_status="unverified_external",
            isl_expert_approval=False,
            reference_dataset_note=reference_note,
        )
    return ClinicalVocabularyProposalItem(
        gloss=gloss,
        meaning=meaning,
        category=category,
        regional_variation=regional_variation,
        animation_availability="missing_caption_fallback",
        source="PENDING_LICENSED_NATIVE_SIGNER_CAPTURE",
        license="PENDING_CC_BY_OR_CUSTOM_CONSENT",
        supported_rigs=("future_morph_capable_open_rig",),
        duration_ms=None,
        playback_speed=DEFAULT_PLAYBACK_SPEED,
        pause_ms=DEFAULT_PAUSE_MS,
        validation_status="blocked_needs_expert_and_asset",
        isl_expert_approval=False,
        reference_dataset_note=reference_note,
    )


CLINICAL_VOCABULARY_EXPANSION_PLAN: list[ClinicalVocabularyProposalItem] = [
    # 1. Patient and people
    _prop("YOU", "Second-person pronoun (patient/addressee)", "1. Patient and people", signkit_present=True, duration_ms=1617, reference_note="Sign-Kit Words/YOU.js + INCLUDE Pronouns + ISL-CSLTR word"),
    _prop("I", "First-person pronoun (clinician/speaker self-reference)", "1. Patient and people", reference_note="INCLUDE video reference available (CC-BY-4.0); 3D clip missing"),
    _prop("DOCTOR", "Physician / clinician", "1. Patient and people", reference_note="INCLUDE Jobs video reference available; 3D clip missing"),
    _prop("PATIENT", "Person receiving medical care", "1. Patient and people", reference_note="INCLUDE Jobs/88.Patient requires visual verification (vs 'patience')"),
    _prop("CHILD", "Pediatric patient", "1. Patient and people", reference_note="INCLUDE video reference available; 3D clip missing"),
    _prop("MOTHER", "Mother / parent guardian", "1. Patient and people", reference_note="INCLUDE video reference available; 3D clip missing"),
    # 2. Body parts
    _prop("HEAD", "Cranium / head region", "2. Body parts", regional_variation="Index/palm localization near head; standard lexical variant check required"),
    _prop("CHEST", "Thoracic / chest region", "2. Body parts", regional_variation="Distinguish carefully from HEART and BREATHE in clinical intake"),
    _prop("STOMACH", "Abdomen / stomach region", "2. Body parts"),
    _prop("THROAT", "Pharynx / throat region", "2. Body parts"),
    _prop("HEART", "Cardiac region / heart", "2. Body parts", reference_note="ISL-CSLTR word frame ref (2D only); distinguish from CHEST"),
    _prop("EAR", "Ear / auditory organ", "2. Body parts"),
    _prop("EYE", "Eye / ocular organ", "2. Body parts"),
    # 3. Symptoms
    _prop("FEVER", "Elevated body temperature / pyrexia", "3. Symptoms", reference_note="ISL-CSLTR 2D word ref; verify standard clinical ISL form"),
    _prop("COUGH", "Coughing symptom", "3. Symptoms"),
    _prop("DIZZY", "Vertigo / lightheadedness", "3. Symptoms", regional_variation="Requires coordinated head/eye non-manual movement"),
    _prop("ALLERGY", "Allergic hypersensitivity / reaction", "3. Symptoms", reference_note="High clinical priority; absent from INCLUDE and ISL-CSLTR"),
    _prop("VOMIT", "Emesis / vomiting", "3. Symptoms"),
    _prop("BREATHE", "Respiration / breathing", "3. Symptoms"),
    _prop("SICK", "Ill / unwell", "3. Symptoms", reference_note="INCLUDE video ref available; 3D clip missing"),
    # 4. Pain and severity
    _prop("PAIN", "Localized or general physical pain", "4. Pain and severity", regional_variation="Spatial locus placement + facial discomfort NMM require morph rig"),
    _prop("HURT", "Physical ache / tenderness", "4. Pain and severity", reference_note="ISL-CSLTR 2D word ref"),
    _prop("GOOD", "Better / improving symptom state", "4. Pain and severity", reference_note="INCLUDE 94.good needs clinical comparative verification"),
    _prop("BAD", "Worse / deteriorating state", "4. Pain and severity", reference_note="INCLUDE 95.bad needs clinical comparative verification"),
    _prop("MILD", "Low clinical intensity (replaces spatial LOW mismatch)", "4. Pain and severity", reference_note="Do NOT reuse INCLUDE Adjectives/24.low (spatial height)"),
    _prop("SEVERE", "High clinical intensity (replaces spatial HIGH mismatch)", "4. Pain and severity", reference_note="Do NOT reuse INCLUDE Adjectives/23.high (spatial height)"),
    # 5. Time and duration
    _prop("TIME", "General time concept", "5. Time and duration", signkit_present=True, duration_ms=3217, reference_note="Sign-Kit Words/TIME.js (outside 89-gloss CLINICAL_LEXICON; unverified)"),
    _prop("TODAY", "Current day / present time frame", "5. Time and duration", reference_note="INCLUDE + ISL-CSLTR 2D refs available; 3D clip missing"),
    _prop("YESTERDAY", "Previous day / onset timeline", "5. Time and duration", reference_note="INCLUDE timeline ref available"),
    _prop("MORNING", "Morning dosing / onset window", "5. Time and duration", reference_note="INCLUDE ref available"),
    _prop("NIGHT", "Nighttime / nocturnal window", "5. Time and duration", reference_note="INCLUDE ref available"),
    _prop("DAY", "Duration unit: day(s)", "5. Time and duration"),
    _prop("HOUR", "Duration unit: hour(s)", "5. Time and duration", reference_note="INCLUDE ref available"),
    # 6. Medicine and dosage
    _prop("MEDICINE", "Medication / drug therapy", "6. Medicine and dosage", reference_note="INCLUDE + ISL-CSLTR 2D refs available; 3D clip missing"),
    _prop("TABLET", "Oral pill / tablet", "6. Medicine and dosage"),
    _prop("DROP", "Liquid drops (ear/eye/oral)", "6. Medicine and dosage"),
    _prop("DOSE_ONE", "Quantity: one unit (dosage-critical)", "6. Medicine and dosage", regional_variation="Numeral handshape requires high-clarity finger articulation + numeral caption"),
    _prop("DOSE_TWO", "Quantity: two units (dosage-critical)", "6. Medicine and dosage"),
    _prop("TWICE_DAILY", "Frequency: twice per day", "6. Medicine and dosage", reference_note="Requires caption backup at all times for patient safety"),
    # 7. Medical instructions
    _prop("TAKE", "Consume / ingest medication", "7. Medical instructions"),
    _prop("DRINK", "Drink water / oral fluids", "7. Medical instructions"),
    _prop("EAT", "Consume food (pre/post-meal dosing)", "7. Medical instructions"),
    _prop("WATER", "Drinking water", "7. Medical instructions", reference_note="ISL-CSLTR 2D ref available"),
    _prop("FOOD", "Meal / food", "7. Medical instructions", reference_note="ISL-CSLTR 2D ref available"),
    _prop("WAIT", "Wait / hold for review", "7. Medical instructions"),
    _prop("SLEEP", "Rest / sleep", "7. Medical instructions", reference_note="ISL-CSLTR 2D ref available"),
    # 8. Questions and answers
    _prop("WHAT", "WH-interrogative: what", "8. Questions and answers", regional_variation="Requires simultaneous brow-furrow NMM on future morph rig", reference_note="ISL-CSLTR 2D ref"),
    _prop("WHEN", "WH-interrogative: when", "8. Questions and answers", regional_variation="Requires simultaneous brow-furrow NMM on future morph rig", reference_note="ISL-CSLTR 2D ref"),
    _prop("WHERE", "WH-interrogative: where", "8. Questions and answers", regional_variation="Requires simultaneous brow-furrow + locus point", reference_note="ISL-CSLTR 2D ref"),
    _prop("HOW", "WH-interrogative: how", "8. Questions and answers", reference_note="ISL-CSLTR 2D ref"),
    _prop("YES", "Affirmative confirmation response", "8. Questions and answers"),
    # 9. Emergency communication
    _prop("HELP", "Urgent assistance request", "9. Emergency communication", reference_note="ISL-CSLTR 2D ref available"),
    _prop("HOSPITAL", "Hospital / emergency facility", "9. Emergency communication", reference_note="INCLUDE ref available"),
    _prop("CALL", "Call / summon emergency contact or clinician", "9. Emergency communication"),
    _prop("EMERGENCY", "Urgent acute warning (replaces physical-speed FAST mismatch)", "9. Emergency communication", reference_note="Do NOT substitute INCLUDE Adjectives/86.fast (velocity)"),
    # 10. Negation and warning concepts
    _prop("NO", "Negation marker (no)", "10. Negation and warning concepts", regional_variation="Mandatory co-articulated head-shake NMM"),
    _prop("NOT", "Clause-final negation marker (not)", "10. Negation and warning concepts", regional_variation="Mandatory co-articulated head-shake NMM", reference_note="ISL-CSLTR 2D ref"),
    _prop("NEVER", "Absolute negation (never)", "10. Negation and warning concepts", reference_note="ISL-CSLTR 2D ref"),
    _prop("STOP", "Discontinue medication / halt action", "10. Negation and warning concepts"),
    _prop("AVOID", "Warning to refrain from substance/activity", "10. Negation and warning concepts"),
]


def build_vocabulary_expansion_report() -> dict[str, object]:
    """Return structured, honest inventory and blocked clinical vocabulary expansion proposal."""
    by_category: dict[str, list[dict[str, object]]] = {c: [] for c in CATEGORY_ORDER}
    for item in CLINICAL_VOCABULARY_EXPANSION_PLAN:
        by_category.setdefault(item.category, []).append(item.to_dict())

    signkit_legacy_count = sum(
        1 for i in CLINICAL_VOCABULARY_EXPANSION_PLAN if i.animation_availability == "signkit_legacy_unverified"
    )
    expert_approved_count = sum(1 for i in CLINICAL_VOCABULARY_EXPANSION_PLAN if i.isl_expert_approval)

    return {
        "total_proposed_priority_signs": len(CLINICAL_VOCABULARY_EXPANSION_PLAN),
        "categories": list(CATEGORY_ORDER),
        "current_signkit_word_count": 4,
        "current_signkit_words": ["HOME", "PERSON", "TIME", "YOU"],
        "current_signkit_alphabet_count": 26,
        "alphabet_note": "A-Z fingerspelling animations exist (26 letters) and do NOT count as clinical vocabulary signs.",
        "signkit_clinical_priority_overlap": signkit_legacy_count,
        "isl_expert_approved_count": expert_approved_count,
        "license_blocker": (
            f"Sign-Kit uses {SIGNKIT_LICENSE_UNSPECIFIED} (no LICENSE file); Mixamo GLBs prohibit standalone redistribution; "
            "all new clinical signs require licensed capture + certified Deaf ISL expert validation."
        ),
        "rig_blocker": (
            "Current ybot.glb & xbot.glb have 67 skeleton joints and 0 facial morph targets; "
            "eyebrow raise/furrow and mouth expressions require an open-license morph-capable humanoid GLB rig."
        ),
        "items_by_category": by_category,
    }

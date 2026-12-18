"""Authoritative 15-expression Doctor-to-Patient clinical vocabulary registry & safety matcher.

Strictly separates target clinical expressions from unverified external Sign-Kit assets
and unvalidated draft gloss tokens. Never counts A-Z fingerspelling or partial unverified
overlap as approved clinical phrase animation coverage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from cedalion.signkit.registry import SIGNKIT_LICENSE_UNSPECIFIED, SignKitRegistry

CoverageStatus = Literal["fully_animated", "partially_animated", "caption_only"]


@dataclass(frozen=True)
class ClinicalExpressionEntry:
    expression_id: str
    order_index: int
    english_phrase: str
    category: str
    draft_isl_gloss_sequence: tuple[str, ...]
    expert_approved_isl_gloss_sequence: tuple[str, ...] | None = None
    non_manual_grammar_note: str = ""
    regional_variant: str = (
        "PAN-India standardized clinical target; regional lexical variants require Deaf ISL consultant review."
    )
    animation_asset_refs: tuple[str, ...] = field(default_factory=tuple)
    legacy_unverified_signkit_overlap: tuple[str, ...] = field(default_factory=tuple)
    licensing_status: str = "blocked_no_licensed_clinical_asset"
    expert_validation_status: str = "pending_isl_expert_validation"
    isl_expert_validated: bool = False
    is_emergency_related: bool = False
    accepted_exact_variants: tuple[str, ...] = field(default_factory=tuple)


# Exactly the 15 target Doctor -> Patient expressions specified for Phase 4L.
# Draft gloss sequences remain explicitly unapproved (`expert_approved_isl_gloss_sequence=None`)
# until certified Deaf ISL consultants sign off on authentic lexical signs and non-manual cues.
CLINICAL_15_EXPRESSIONS: tuple[ClinicalExpressionEntry, ...] = (
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_01_HELLO",
        order_index=1,
        english_phrase="Hello.",
        category="greeting",
        draft_isl_gloss_sequence=("HELLO",),
        non_manual_grammar_note="Warm facial greeting + open palm wave (not animatable cleanly without verified asset; 0 morphs on xbot/ybot).",
        accepted_exact_variants=("hello",),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_02_HOW_ARE_YOU",
        order_index=2,
        english_phrase="How are you?",
        category="greeting",
        draft_isl_gloss_sequence=("YOU", "HOW"),
        non_manual_grammar_note="WH-question brow furrow required; Sign-Kit has unverified 'YOU' only, not 'HOW'.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("how are you",),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_03_FEELING_PAIN",
        order_index=3,
        english_phrase="Are you feeling pain?",
        category="pain_assessment",
        draft_isl_gloss_sequence=("YOU", "PAIN", "FEEL"),
        non_manual_grammar_note="Yes/no question eyebrow raise + pain affect; pain severity requires expert facial NMMs.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("are you feeling pain", "do you feel pain", "do you have pain"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_04_WHERE_PAIN",
        order_index=4,
        english_phrase="Where is the pain?",
        category="pain_assessment",
        draft_isl_gloss_sequence=("PAIN", "WHERE"),
        non_manual_grammar_note="WH-question brow furrow + localization pointing space.",
        accepted_exact_variants=("where is the pain", "where does it hurt"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_05_FEVER",
        order_index=5,
        english_phrase="Do you have a fever?",
        category="symptom_check",
        draft_isl_gloss_sequence=("YOU", "FEVER", "HAVE"),
        non_manual_grammar_note="Yes/no question eyebrow raise + forehead temperature sign (unverified draft).",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("do you have a fever", "do you have fever", "are you having a fever"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_06_HEADACHE",
        order_index=6,
        english_phrase="Do you have a headache?",
        category="symptom_check",
        draft_isl_gloss_sequence=("YOU", "HEADACHE", "HAVE"),
        non_manual_grammar_note="Yes/no question eyebrow raise + head locus pain sign (unverified draft).",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("do you have a headache", "do you have headache"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_07_COUGHING",
        order_index=7,
        english_phrase="Are you coughing?",
        category="symptom_check",
        draft_isl_gloss_sequence=("YOU", "COUGH"),
        non_manual_grammar_note="Yes/no question eyebrow raise.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("are you coughing", "do you have a cough"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_08_DIZZY",
        order_index=8,
        english_phrase="Are you feeling dizzy?",
        category="symptom_check",
        draft_isl_gloss_sequence=("YOU", "DIZZY", "FEEL"),
        non_manual_grammar_note="Yes/no question eyebrow raise + vestibular motion cue.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("are you feeling dizzy", "do you feel dizzy"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_09_BREATHING",
        order_index=9,
        english_phrase="Do you have difficulty breathing?",
        category="emergency_check",
        draft_isl_gloss_sequence=("YOU", "DIFFICULTY", "BREATHE"),
        non_manual_grammar_note="Emergency symptom check; requires clear chest/respiratory motion + urgent verification.",
        legacy_unverified_signkit_overlap=("YOU",),
        is_emergency_related=True,
        accepted_exact_variants=("do you have difficulty breathing", "are you having difficulty breathing"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_10_HOW_LONG",
        order_index=10,
        english_phrase="How long have you had this problem?",
        category="history",
        draft_isl_gloss_sequence=("YOU", "PROBLEM", "LONG", "HOW"),
        non_manual_grammar_note="Duration WH-question brow furrow; timeline marker.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("how long have you had this problem",),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_11_TAKING_MEDICINES",
        order_index=11,
        english_phrase="Are you taking any medicines?",
        category="medication_safety",
        draft_isl_gloss_sequence=("YOU", "MEDICINE", "TAKE"),
        non_manual_grammar_note="Yes/no question eyebrow raise; patient may respond with named drugs or A-Z fingerspelling.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("are you taking any medicines", "are you taking any medicine"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_12_ALLERGIES",
        order_index=12,
        english_phrase="Do you have any allergies?",
        category="medication_safety",
        draft_isl_gloss_sequence=("YOU", "ALLERGY", "HAVE"),
        non_manual_grammar_note="Yes/no question eyebrow raise; critical medication safety check.",
        legacy_unverified_signkit_overlap=("YOU",),
        accepted_exact_variants=("do you have any allergies", "do you have allergies"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_13_TAKE_MEDICINE",
        order_index=13,
        english_phrase="Please take this medicine.",
        category="instruction",
        draft_isl_gloss_sequence=("THIS", "MEDICINE", "TAKE"),
        non_manual_grammar_note="Polite clinical instruction; dosages must always accompany verbatim caption if specified.",
        accepted_exact_variants=("please take this medicine", "take this medicine"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_14_DRINK_WATER",
        order_index=14,
        english_phrase="Drink plenty of water.",
        category="instruction",
        draft_isl_gloss_sequence=("WATER", "PLENTY", "DRINK"),
        non_manual_grammar_note="Imperative supportive care instruction.",
        accepted_exact_variants=("drink plenty of water", "please drink plenty of water"),
    ),
    ClinicalExpressionEntry(
        expression_id="CLINICAL_EXPR_15_FOLLOW_UP",
        order_index=15,
        english_phrase="Come back for a follow-up.",
        category="follow_up",
        draft_isl_gloss_sequence=("FOLLOW-UP", "COME"),
        non_manual_grammar_note="Temporal follow-up scheduling instruction (specific day/time must remain verbatim in caption).",
        accepted_exact_variants=("come back for a follow up", "come back for a follow-up", "please come back for a follow up"),
    ),
)

_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|don't|dont|do not|didn't|didnt|doesn't|doesnt|isn't|isnt|aren't|arent|cannot|can't|cant|won't|wont|stop|avoid|without)\b",
    re.IGNORECASE,
)
_DOSAGE_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g|tablet|tablets|pill|pills|capsule|capsules|drop|drops)|twice|once|daily|thrice)\b|\b\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(
    r"\b(?:\d+|one|two|three|four|five|six|seven|ten|few|several)\s*(?:minute|minutes|hour|hours|day|days|week|weeks|month|months|year|years)\b",
    re.IGNORECASE,
)
_MEDICATION_NAME_RE = re.compile(
    r"\b(?:paracetamol|acetaminophen|ibuprofen|aspirin|amoxicillin|azithromycin|metformin|insulin|omeprazole|cetirizine|salbutamol|steroid|antibiotic|syrup|inhaler)\b",
    re.IGNORECASE,
)
_ALLERGY_DETAIL_RE = re.compile(
    r"\b(?:allergic to|penicillin|sulfa|peanut|seafood|latex|dust|pollen)\b",
    re.IGNORECASE,
)
_EMERGENCY_RE = re.compile(
    r"\b(?:difficulty breathing|shortness of breath|cannot breathe|can't breathe|chest pain|severe pain|unconscious|seizure|bleeding|emergency)\b",
    re.IGNORECASE,
)


def compute_expression_coverage_status(
    gloss_sequence: tuple[str, ...] | list[str] | None,
    approved_asset_glosses: set[str],
) -> CoverageStatus:
    """Compute honest expression animation coverage from ONLY licensed + expert-validated assets.

    Returns 'caption_only' when approved gloss count is 0 or gloss sequence is unapproved/empty,
    'partially_animated' when 0 < approved_count < total_count, and 'fully_animated' only when
    every non-empty gloss in an expert-approved sequence has a licensed & validated animation.
    """
    tokens = [g.strip().upper() for g in (gloss_sequence or []) if g.strip()]
    if not tokens:
        return "caption_only"
    approved_hits = sum(1 for tok in tokens if tok in approved_asset_glosses)
    if approved_hits == 0:
        return "caption_only"
    if approved_hits < len(tokens):
        return "partially_animated"
    return "fully_animated"


def normalize_phrase_for_match(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return " ".join(cleaned.split())


def entry_to_dict(
    entry: ClinicalExpressionEntry,
    *,
    approved_asset_glosses: set[str] | None = None,
) -> dict[str, Any]:
    approved_set = approved_asset_glosses if approved_asset_glosses is not None else set()
    # Coverage status uses expert_approved_isl_gloss_sequence (not unapproved draft guesses)
    status = compute_expression_coverage_status(entry.expert_approved_isl_gloss_sequence, approved_set)
    return {
        "expression_id": entry.expression_id,
        "order_index": entry.order_index,
        "english_phrase": entry.english_phrase,
        "category": entry.category,
        "expert_approved_isl_gloss_sequence": (
            list(entry.expert_approved_isl_gloss_sequence)
            if entry.expert_approved_isl_gloss_sequence is not None
            else None
        ),
        "draft_isl_gloss_sequence_unvalidated": list(entry.draft_isl_gloss_sequence),
        "non_manual_grammar_note": entry.non_manual_grammar_note,
        "regional_variant": entry.regional_variant,
        "animation_asset_refs": list(entry.animation_asset_refs),
        "legacy_unverified_signkit_overlap": list(entry.legacy_unverified_signkit_overlap),
        "licensing_status": entry.licensing_status,
        "expert_validation_status": entry.expert_validation_status,
        "isl_expert_validated": entry.isl_expert_validated,
        "is_emergency_related": entry.is_emergency_related,
        "coverage_status": status,
    }


def build_clinical_15_registry_report(
    signkit_registry: SignKitRegistry | None = None,
    *,
    expressions: tuple[ClinicalExpressionEntry, ...] | list[ClinicalExpressionEntry] = CLINICAL_15_EXPRESSIONS,
    approved_asset_glosses: set[str] | None = None,
) -> dict[str, Any]:
    """Build complete honest registry & sourcing report for the 15 clinical expressions."""
    if approved_asset_glosses is None and signkit_registry is not None:
        approved_asset_glosses = {
            gloss
            for gloss, asset in signkit_registry.word_animations.items()
            if asset.metadata is not None
            and asset.metadata.permission_status == "approved"
            and asset.metadata.isl_expert_validated
        }
    approved_set = approved_asset_glosses or set()

    items = [entry_to_dict(e, approved_asset_glosses=approved_set) for e in expressions]
    fully_animated = sum(1 for it in items if it["coverage_status"] == "fully_animated")
    partially_animated = sum(1 for it in items if it["coverage_status"] == "partially_animated")
    caption_only = sum(1 for it in items if it["coverage_status"] == "caption_only")
    expert_approved = sum(1 for it in items if it["isl_expert_validated"])

    signkit_words = sorted(signkit_registry.word_animations.keys()) if signkit_registry else []
    signkit_alphabets = sorted(signkit_registry.alphabet_animations.keys()) if signkit_registry else []

    return {
        "total_target_expressions": len(items),
        "fully_animated_expressions": fully_animated,
        "partially_animated_expressions": partially_animated,
        "caption_only_expressions": caption_only,
        "expert_approved_expressions": expert_approved,
        "licensing_approved_assets": len(approved_set),
        "signkit_audit": {
            "word_animations": signkit_words,
            "word_count": len(signkit_words),
            "alphabet_animations_count": len(signkit_alphabets),
            "alphabets_excluded_from_clinical_coverage": True,
            "license_status": SIGNKIT_LICENSE_UNSPECIFIED,
            "all_signkit_assets_expert_validated": False,
        },
        "sourcing_plan": {
            "phase_1_linguistic_specification": "Engage certified Deaf ISL consultants & ISL linguists to author and regional-tag canonical ISL gloss sequences and non-manual grammar (eyebrow, head tilt, mouthing) for all 15 expressions.",
            "phase_2_open_rig_and_licensing": "Replace Mixamo/Sign-Kit (UNSPECIFIED_DEFAULT_COPYRIGHT, 0 facial morphs) with an open-license (CC0/CC-BY) Blender glTF 2.0 avatar supporting FACS/ARKit facial blendshapes.",
            "phase_3_authentic_capture": "Record consenting fluent ISL signers for missing clinical glosses under explicit open research/telehealth license; never fabricate hand shapes or reuse A-Z spelling.",
            "phase_4_validation_gate": "Require qualified ISL expert sign-off (isl_expert_validated=True) and confirmed asset license (permission_status='approved') per expression before upgrading coverage_status beyond 'caption_only'.",
        },
        "expressions": items,
    }


def extract_clinical_safety_flags(text: str) -> tuple[list[str], list[str]]:
    """Detect clinical safety-sensitive elements that must never be dropped or coerced."""
    flags: list[str] = []
    warnings: list[str] = []
    if _NEGATION_RE.search(text):
        flags.append("negation")
        warnings.append("Negation detected; exact negative meaning preserved and affirmative shortcutting blocked.")
    if _DOSAGE_RE.search(text):
        flags.append("dosage_or_number")
        warnings.append("Dosage/numeric values detected; verbatim dosage caption preserved.")
    if _MEDICATION_NAME_RE.search(text):
        flags.append("medication_name")
        warnings.append("Specific medication name detected; exact drug name preserved in caption.")
    if _DURATION_RE.search(text):
        flags.append("frequency_or_duration")
        warnings.append("Duration/frequency expression detected; exact timeframe preserved.")
    if _ALLERGY_DETAIL_RE.search(text):
        flags.append("allergy_detail")
        warnings.append("Specific allergen/allergy detail detected; preserved without simplification.")
    if _EMERGENCY_RE.search(text):
        flags.append("emergency_symptom")
        warnings.append("Emergency symptom language detected; confirm immediate patient comprehension visually and via caption.")
    return flags, warnings


def match_clinical_expression(
    text: str,
    *,
    stt_confidence: float | None = None,
    is_uncertain_stt: bool = False,
    approved_asset_glosses: set[str] | None = None,
) -> dict[str, Any]:
    """Match Doctor English strictly and safely against the 15 target clinical expressions.

    Never coerces negated, dosage-bearing, medication-specific, duration-specific,
    allergy-specific, or low-confidence/uncertain STT sentences into a different canned phrase.
    """
    norm = normalize_phrase_for_match(text)
    flags, warnings = extract_clinical_safety_flags(text)

    if is_uncertain_stt or (stt_confidence is not None and stt_confidence < 0.70):
        flags.append("uncertain_speech_recognition")
        warnings.append(
            f"Uncertain speech transcript (confidence={stt_confidence if stt_confidence is not None else 'low'}); "
            "doctor review and clarification required before sending."
        )
        return {
            "matched": False,
            "match_reason": "blocked_uncertain_stt",
            "expression": None,
            "coverage_status": "caption_only",
            "safety_flags": flags,
            "warnings": warnings,
            "clarification_required": True,
        }

    # Check exact normalized matches first across all 15 entries
    candidate: ClinicalExpressionEntry | None = None
    for entry in CLINICAL_15_EXPRESSIONS:
        phrases = {normalize_phrase_for_match(entry.english_phrase)} | {
            normalize_phrase_for_match(v) for v in entry.accepted_exact_variants
        }
        if norm in phrases:
            candidate = entry
            break

    if candidate is None:
        return {
            "matched": False,
            "match_reason": "unmatched_custom_or_detailed_phrase",
            "expression": None,
            "coverage_status": "caption_only",
            "safety_flags": flags,
            "warnings": warnings
            + [
                "Phrase does not map cleanly to the 15 target expressions; "
                "preserving exact English caption and rule-based SOV glosses without altering clinical meaning."
            ],
            "clarification_required": bool(flags),
        }

    # Double-check hard negation safety even if regex variants matched
    if "negation" in flags:
        return {
            "matched": False,
            "match_reason": "blocked_by_negation_guard",
            "expression": None,
            "coverage_status": "caption_only",
            "safety_flags": flags,
            "warnings": warnings,
            "clarification_required": False,
        }

    # Specific drug/dosage/duration/allergen details never collapse into a generic template
    detail_blockers = {"dosage_or_number", "medication_name", "frequency_or_duration", "allergy_detail"}
    if detail_blockers & set(flags):
        return {
            "matched": False,
            "match_reason": "blocked_preserve_specific_clinical_details",
            "expression": None,
            "coverage_status": "caption_only",
            "safety_flags": flags,
            "warnings": warnings,
            "clarification_required": False,
        }

    expr_dict = entry_to_dict(candidate, approved_asset_glosses=approved_asset_glosses)
    return {
        "matched": True,
        "match_reason": "exact_clinical_expression_match",
        "expression": expr_dict,
        "coverage_status": expr_dict["coverage_status"],
        "safety_flags": flags,
        "warnings": warnings
        + [
            f"Matched {candidate.expression_id} ('{candidate.english_phrase}'); "
            f"coverage_status={expr_dict['coverage_status']} ({candidate.expert_validation_status})."
        ],
        "clarification_required": False,
    }

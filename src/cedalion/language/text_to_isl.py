"""Clinical English-to-ISL SOV gloss converter preserving dosage, duration, negation, and questions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_STOPWORDS = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "am",
    "was",
    "were",
    "be",
    "been",
    "to",
    "of",
    "please",
    "do",
    "does",
    "did",
    "have",
    "has",
    "had",
    "for",
}
_SUBJECT_TOKENS = {"i", "you", "we", "they", "he", "she", "patient", "doctor", "your", "my"}
_VERB_TOKENS = {
    "feel",
    "have",
    "take",
    "drink",
    "eat",
    "sleep",
    "breathe",
    "check",
    "show",
    "hurt",
    "pain",
    "ache",
    "cough",
    "come",
    "wait",
    "sit",
    "tell",
    "need",
    "start",
    "stop",
    "avoid",
    "monitor",
    "rest",
}
_NEGATION_TOKENS = {
    "no",
    "not",
    "never",
    "dont",
    "don't",
    "didnt",
    "didn't",
    "doesnt",
    "doesn't",
    "isnt",
    "isn't",
    "arent",
    "aren't",
    "wasnt",
    "wasn't",
    "werent",
    "weren't",
    "havent",
    "haven't",
    "hasnt",
    "hasn't",
    "cannot",
    "cant",
    "can't",
    "shouldn't",
    "shouldnt",
    "mustnt",
    "mustn't",
    "wont",
    "won't",
}
_WH_TOKENS = {"when", "where", "what", "how", "why", "who"}
_BODY_LOCATIONS = {"chest", "head", "stomach", "throat", "back", "ear", "eye", "arm", "leg", "heart"}
_SYMPTOMS = {"pain", "fever", "cough", "dizzy", "allergy", "sick", "cold", "weak", "vomit", "nausea", "headache"}
_DOSAGE_UNITS = {"mg", "g", "ml", "mcg", "tablet", "tablets", "pill", "pills", "capsule", "capsules", "drop", "drops"}
_DURATION_UNITS = {"hour", "hours", "day", "days", "week", "weeks", "month", "months", "year", "years"}
_CLINICAL_NOISE_VERBS = {"pain", "cough", "ache"}
_CLAUSE_ANCHOR_VERBS = _VERB_TOKENS - _CLINICAL_NOISE_VERBS

_SINGULAR_MAP = {
    "tablets": "TABLET",
    "pills": "TABLET",
    "capsules": "CAPSULE",
    "drops": "DROP",
    "hours": "HOUR",
    "days": "DAY",
    "weeks": "WEEK",
    "months": "MONTH",
    "years": "YEAR",
}


@dataclass(frozen=True)
class ISLConversionResult:
    glosses: list[str]
    sov_structure: dict[str, list[str]]
    high_contrast_caption: str
    non_manual_cues: list[str] = field(default_factory=list)
    clinical_slots: dict[str, object] = field(default_factory=dict)
    sentence_type: str = "statement"
    warnings: list[str] = field(default_factory=list)


class TextToISLConverter:
    """Converts doctor English utterances into normalized clinical ISL gloss sequences."""

    def convert(self, text: str) -> ISLConversionResult:
        normalized_caption = " ".join(text.strip().split())
        # Preserve decimal numbers (e.g. '2.5 ml') and separate attached units ('500mg' -> '500', 'mg')
        separated = re.sub(
            r"(\d+(?:\.\d+)?)(mg|mcg|ml|g|hours?|days?|weeks?|months?|years?)\b",
            r"\1 \2",
            normalized_caption.lower(),
        )
        raw_tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?", separated)
        has_anchor_verb = any(tok in _CLAUSE_ANCHOR_VERBS for tok in raw_tokens)

        subjects: list[str] = []
        objects: list[str] = []
        verbs: list[str] = []
        wh_words: list[str] = []
        negations: list[str] = []

        body_locations: list[str] = []
        symptoms: list[str] = []
        dosages: list[str] = []
        durations: list[str] = []

        for idx, tok in enumerate(raw_tokens):
            if tok in _NEGATION_TOKENS:
                negations.append("NEVER" if tok == "never" else ("NO" if tok == "no" else "NOT"))
                continue
            if tok in _STOPWORDS:
                continue
            if tok in _WH_TOKENS:
                wh_words.append(tok.upper())
                continue

            upper = _SINGULAR_MAP.get(tok, tok.upper())

            # Track clinical slots explicitly so dosage/duration/body/symptom never vanish silently
            if tok in _BODY_LOCATIONS:
                body_locations.append(upper)
            if tok in _SYMPTOMS:
                symptoms.append(upper)
            if tok in _DOSAGE_UNITS and idx > 0:
                dosages.append(f"{raw_tokens[idx - 1].upper()} {upper}")
            elif tok in {"twice", "once", "daily"}:
                dosages.append(upper)
            if tok in _DURATION_UNITS and idx > 0:
                durations.append(f"{raw_tokens[idx - 1].upper()} {upper}")

            if tok in _SUBJECT_TOKENS:
                subjects.append(upper)
            elif tok in _VERB_TOKENS and not (tok in _CLINICAL_NOISE_VERBS and has_anchor_verb):
                verbs.append(upper)
            else:
                objects.append(upper)

        # ISL SOV ordering: Subject -> Object/Time/Dosage/Modifier -> Verb -> Negation -> WH
        ordered_glosses = subjects + objects + verbs + negations + wh_words
        if not ordered_glosses and raw_tokens:
            ordered_glosses = [t.upper() for t in raw_tokens]

        non_manual_cues: list[str] = []
        sentence_type = "statement"
        is_neg_imperative = (
            len(raw_tokens) >= 2
            and raw_tokens[0] == "do"
            and raw_tokens[1] in _NEGATION_TOKENS
        )
        if negations:
            non_manual_cues.append("head_shake")
        if wh_words:
            sentence_type = "wh_question"
            non_manual_cues.append("brow_furrow_wh_question")
        elif "?" in normalized_caption or (
            raw_tokens
            and raw_tokens[0] in {"do", "does", "did", "are", "is", "can", "will"}
            and not is_neg_imperative
        ):
            sentence_type = "yes_no_question"
            non_manual_cues.append("eyebrow_raise_yes_no_question")

        warnings: list[str] = []
        if dosages:
            warnings.append(
                f"Dosage/frequency instructions detected ({', '.join(dosages)}); "
                "ensure numeric dosage captions remain clearly visible to patient."
            )

        return ISLConversionResult(
            glosses=ordered_glosses,
            sov_structure={
                "subject": subjects,
                "object_modifiers": objects,
                "verb": verbs,
                "negation": negations,
                "wh_words": wh_words,
            },
            high_contrast_caption=normalized_caption,
            non_manual_cues=non_manual_cues,
            clinical_slots={
                "body_locations": body_locations,
                "symptoms": symptoms,
                "dosages": dosages,
                "durations": durations,
                "negated": len(negations) > 0,
                "sentence_type": sentence_type,
            },
            sentence_type=sentence_type,
            warnings=warnings,
        )

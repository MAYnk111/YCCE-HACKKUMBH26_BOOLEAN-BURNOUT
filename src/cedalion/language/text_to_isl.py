"""English-to-ISL gloss conversion with basic SOV ordering for Phase 1 API contracts."""

from __future__ import annotations

import re
from dataclasses import dataclass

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
}
_SUBJECT_TOKENS = {"i", "you", "we", "they", "he", "she", "patient", "doctor"}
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
}
_NEGATION_TOKENS = {"no", "not", "never", "dont", "don't", "cannot", "can't"}


@dataclass(frozen=True)
class ISLConversionResult:
    glosses: list[str]
    sov_structure: dict[str, list[str]]
    high_contrast_caption: str


class TextToISLConverter:
    """Converts doctor English utterances into normalized ISL gloss sequences."""

    def convert(self, text: str) -> ISLConversionResult:
        normalized_caption = " ".join(text.strip().split())
        raw_tokens = re.findall(r"[A-Za-z0-9']+", normalized_caption.lower())

        subjects: list[str] = []
        objects: list[str] = []
        verbs: list[str] = []
        negations: list[str] = []

        for tok in raw_tokens:
            if tok in _NEGATION_TOKENS:
                negations.append("NOT" if tok != "never" else "NEVER")
                continue
            if tok in _STOPWORDS:
                continue
            upper = tok.upper()
            if tok in _SUBJECT_TOKENS:
                subjects.append(upper)
            elif tok in _VERB_TOKENS:
                verbs.append(upper)
            else:
                objects.append(upper)

        # ISL SOV ordering: Subject -> Object/Time/Modifier -> Verb -> Negation
        ordered_glosses = subjects + objects + verbs + negations
        if not ordered_glosses and raw_tokens:
            ordered_glosses = [t.upper() for t in raw_tokens]

        return ISLConversionResult(
            glosses=ordered_glosses,
            sov_structure={
                "subject": subjects,
                "object_modifiers": objects,
                "verb": verbs,
                "negation": negations,
            },
            high_contrast_caption=normalized_caption,
        )

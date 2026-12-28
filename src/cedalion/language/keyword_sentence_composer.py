"""Transparent rule-based keyword-to-English sentence composer for isolated ISL sequences."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ComposedKeywordSentence:
    keywords: list[str] = field(default_factory=list)
    confidences: list[float] = field(default_factory=list)
    sentence: str = ""
    ambiguous: bool = False
    clarification_prompt: str | None = None


_PATTERN_TEMPLATES: list[tuple[tuple[str, ...], str]] = [
    (("I", "HAVE", "FEVER"), "I have a fever."),
    (("I", "HAVE", "HEADACHE"), "I have a headache."),
    (("I", "HAVE", "COLD"), "I have a cold."),
    (("I", "HAVE", "COUGH"), "I have a cough."),
    (("I", "HAVE", "PAIN"), "I have pain."),
    (("I", "FEEL", "PAIN"), "I feel pain."),
    (("I", "NEED", "WATER"), "I need water."),
    (("I", "NEED", "DOCTOR"), "I need a doctor."),
    (("I", "WANT", "DOCTOR"), "I need a doctor."),
    (("I", "NEED", "FOOD"), "I need food."),
    (("THANK_YOU",), "Thank you."),
    (("HELLO",), "Hello."),
    (("YES",), "Yes."),
    (("NO",), "No."),
    (("SORRY",), "Sorry."),
    (("STOP",), "Stop."),
    (("REPEAT",), "Please repeat."),
]

_SINGLE_SYMPTOM_MAP: dict[str, str] = {
    "FEVER": "I have a fever.",
    "HEADACHE": "I have a headache.",
    "COLD": "I have a cold.",
    "COUGH": "I have a cough.",
    "PAIN": "I have pain.",
    "STOMACH_ACHE": "I have a stomach ache.",
    "VOMITING": "I am vomiting.",
}


def compose_keyword_sequence(
    keywords: list[str],
    confidences: list[float] | None = None,
    *,
    min_confidence: float = 0.45,
) -> ComposedKeywordSentence:
    """Compose ordered isolated-sign keywords into a conservative English sentence."""
    clean = [k.strip().upper().replace(" ", "_") for k in keywords if k.strip()]
    confs = list(confidences or [1.0] * len(clean))
    if not clean:
        return ComposedKeywordSentence(
            keywords=[],
            confidences=[],
            sentence="",
            ambiguous=True,
            clarification_prompt="No clear sign keywords recognised. Please sign again.",
        )

    if any(c < min_confidence for c in confs[: len(clean)]):
        return ComposedKeywordSentence(
            keywords=clean,
            confidences=confs[: len(clean)],
            sentence="",
            ambiguous=True,
            clarification_prompt=f"Low-confidence signs ({', '.join(clean)}); please confirm.",
        )

    key_tuple = tuple(clean)
    for pat, sentence in _PATTERN_TEMPLATES:
        if key_tuple == pat:
            return ComposedKeywordSentence(
                keywords=clean,
                confidences=confs[: len(clean)],
                sentence=sentence,
                ambiguous=False,
            )

    if len(clean) == 1 and clean[0] in _SINGLE_SYMPTOM_MAP:
        return ComposedKeywordSentence(
            keywords=clean,
            confidences=confs[: len(clean)],
            sentence=_SINGLE_SYMPTOM_MAP[clean[0]],
            ambiguous=False,
        )

    return ComposedKeywordSentence(
        keywords=clean,
        confidences=confs[: len(clean)],
        sentence="",
        ambiguous=True,
        clarification_prompt=f"Recognised signs in order: {' + '.join(clean)}. Please clarify your message.",
    )

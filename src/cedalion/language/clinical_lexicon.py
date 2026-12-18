"""Controlled clinical ISL lexicon with semantic roles and canonical gloss mapping."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SemanticRole = Literal[
    "SUBJECT",
    "TIME",
    "NUMBER",
    "DURATION_UNIT",
    "BODY_LOCATION",
    "SYMPTOM",
    "OBJECT",
    "VERB",
    "ASPECT",
    "MODIFIER",
    "NEGATION",
    "WH_WORD",
    "POLITE",
    "UNKNOWN",
]


@dataclass(frozen=True)
class LexiconEntry:
    gloss: str
    role: SemanticRole
    english: str
    clinical_critical: bool = False
    ambiguous_with: tuple[str, ...] = ()


# Controlled clinical lexicon grounded in INCLUDE overlap + MED-04 clinical telehealth vocabulary.
CLINICAL_LEXICON: dict[str, LexiconEntry] = {
    # Subjects & determiners
    "I": LexiconEntry("I", "SUBJECT", "I"),
    "MY": LexiconEntry("MY", "SUBJECT", "my"),
    "YOU": LexiconEntry("YOU", "SUBJECT", "you"),
    "YOUR": LexiconEntry("YOUR", "SUBJECT", "your"),
    "HE": LexiconEntry("HE", "SUBJECT", "he"),
    "SHE": LexiconEntry("SHE", "SUBJECT", "she"),
    "WE": LexiconEntry("WE", "SUBJECT", "we"),
    "THIS": LexiconEntry("THIS", "SUBJECT", "this"),
    "DOCTOR": LexiconEntry("DOCTOR", "SUBJECT", "doctor", clinical_critical=True),
    "PATIENT": LexiconEntry("PATIENT", "SUBJECT", "patient"),
    "CHILD": LexiconEntry("CHILD", "SUBJECT", "child"),
    "BABY": LexiconEntry("BABY", "SUBJECT", "baby"),
    "MOTHER": LexiconEntry("MOTHER", "SUBJECT", "mother"),
    "FATHER": LexiconEntry("FATHER", "SUBJECT", "father"),
    # Time & duration
    "TODAY": LexiconEntry("TODAY", "TIME", "today"),
    "YESTERDAY": LexiconEntry("YESTERDAY", "TIME", "yesterday"),
    "TOMORROW": LexiconEntry("TOMORROW", "TIME", "tomorrow"),
    "MORNING": LexiconEntry("MORNING", "TIME", "morning"),
    "AFTERNOON": LexiconEntry("AFTERNOON", "TIME", "afternoon"),
    "EVENING": LexiconEntry("EVENING", "TIME", "evening"),
    "NIGHT": LexiconEntry("NIGHT", "TIME", "night"),
    "ONE": LexiconEntry("ONE", "NUMBER", "one", clinical_critical=True),
    "TWO": LexiconEntry("TWO", "NUMBER", "two", clinical_critical=True),
    "THREE": LexiconEntry("THREE", "NUMBER", "three", clinical_critical=True),
    "FOUR": LexiconEntry("FOUR", "NUMBER", "four", clinical_critical=True),
    "FIVE": LexiconEntry("FIVE", "NUMBER", "five", clinical_critical=True),
    "HOUR": LexiconEntry("HOUR", "DURATION_UNIT", "hour", clinical_critical=True),
    "DAY": LexiconEntry("DAY", "DURATION_UNIT", "day", clinical_critical=True),
    "WEEK": LexiconEntry("WEEK", "DURATION_UNIT", "week", clinical_critical=True),
    "MONTH": LexiconEntry("MONTH", "DURATION_UNIT", "month", clinical_critical=True),
    "YEAR": LexiconEntry("YEAR", "DURATION_UNIT", "year", clinical_critical=True),
    # Body locations (clinical critical)
    "HEAD": LexiconEntry("HEAD", "BODY_LOCATION", "head", clinical_critical=True),
    "CHEST": LexiconEntry("CHEST", "BODY_LOCATION", "chest", clinical_critical=True, ambiguous_with=("HEART", "STOMACH")),
    "STOMACH": LexiconEntry("STOMACH", "BODY_LOCATION", "stomach", clinical_critical=True, ambiguous_with=("CHEST",)),
    "THROAT": LexiconEntry("THROAT", "BODY_LOCATION", "throat", clinical_critical=True),
    "BACK": LexiconEntry("BACK", "BODY_LOCATION", "back", clinical_critical=True),
    "EAR": LexiconEntry("EAR", "BODY_LOCATION", "ear", clinical_critical=True),
    "EYE": LexiconEntry("EYE", "BODY_LOCATION", "eye", clinical_critical=True),
    "ARM": LexiconEntry("ARM", "BODY_LOCATION", "arm", clinical_critical=True),
    "LEG": LexiconEntry("LEG", "BODY_LOCATION", "leg", clinical_critical=True),
    "HEART": LexiconEntry("HEART", "BODY_LOCATION", "heart", clinical_critical=True, ambiguous_with=("CHEST",)),
    # Symptoms & states (clinical critical)
    "PAIN": LexiconEntry("PAIN", "SYMPTOM", "pain", clinical_critical=True),
    "FEVER": LexiconEntry("FEVER", "SYMPTOM", "fever", clinical_critical=True),
    "COUGH": LexiconEntry("COUGH", "SYMPTOM", "cough", clinical_critical=True),
    "DIZZY": LexiconEntry("DIZZY", "SYMPTOM", "dizzy", clinical_critical=True),
    "ALLERGY": LexiconEntry("ALLERGY", "SYMPTOM", "allergy", clinical_critical=True),
    "SICK": LexiconEntry("SICK", "SYMPTOM", "sick", clinical_critical=True),
    "COLD": LexiconEntry("COLD", "SYMPTOM", "cold", clinical_critical=True, ambiguous_with=("HOT",)),
    "WEAK": LexiconEntry("WEAK", "SYMPTOM", "weak", clinical_critical=True),
    "VOMIT": LexiconEntry("VOMIT", "SYMPTOM", "vomiting", clinical_critical=True),
    "BREATHE": LexiconEntry("BREATHE", "VERB", "breathe", clinical_critical=True),
    "SLEEP": LexiconEntry("SLEEP", "VERB", "sleep", clinical_critical=True),
    "GOOD": LexiconEntry("GOOD", "MODIFIER", "better", ambiguous_with=("BAD",)),
    "BAD": LexiconEntry("BAD", "MODIFIER", "worse", clinical_critical=True, ambiguous_with=("GOOD",)),
    "HEALTHY": LexiconEntry("HEALTHY", "SYMPTOM", "healthy"),
    # Care objects
    "MEDICINE": LexiconEntry("MEDICINE", "OBJECT", "medicine", clinical_critical=True),
    "TABLET": LexiconEntry("TABLET", "OBJECT", "tablet", clinical_critical=True),
    "FOOD": LexiconEntry("FOOD", "OBJECT", "food"),
    "WATER": LexiconEntry("WATER", "OBJECT", "water"),
    "HOSPITAL": LexiconEntry("HOSPITAL", "OBJECT", "hospital", clinical_critical=True),
    "REPORT": LexiconEntry("REPORT", "OBJECT", "report"),
    "TEST": LexiconEntry("TEST", "OBJECT", "test"),
    # Verbs & aspect
    "HAVE": LexiconEntry("HAVE", "VERB", "have"),
    "FEEL": LexiconEntry("FEEL", "VERB", "feel"),
    "TAKE": LexiconEntry("TAKE", "VERB", "take", clinical_critical=True),
    "EAT": LexiconEntry("EAT", "VERB", "eat"),
    "DRINK": LexiconEntry("DRINK", "VERB", "drink"),
    "HELP": LexiconEntry("HELP", "VERB", "help"),
    "NEED": LexiconEntry("NEED", "VERB", "need", clinical_critical=True),
    "CALL": LexiconEntry("CALL", "VERB", "call"),
    "HURT": LexiconEntry("HURT", "VERB", "hurt", clinical_critical=True),
    "WAIT": LexiconEntry("WAIT", "VERB", "wait"),
    "FINISH": LexiconEntry("FINISH", "ASPECT", "after"),
    # Modifiers
    "HIGH": LexiconEntry("HIGH", "MODIFIER", "severe", clinical_critical=True, ambiguous_with=("LOW",)),
    "LOW": LexiconEntry("LOW", "MODIFIER", "mild", clinical_critical=True, ambiguous_with=("HIGH",)),
    "HARD": LexiconEntry("HARD", "MODIFIER", "difficulty", clinical_critical=True),
    "FAST": LexiconEntry("FAST", "MODIFIER", "urgently", clinical_critical=True),
    "SLOW": LexiconEntry("SLOW", "MODIFIER", "slowly"),
    # Negation, WH, Polite
    "NO": LexiconEntry("NO", "NEGATION", "no", clinical_critical=True),
    "NOT": LexiconEntry("NOT", "NEGATION", "not", clinical_critical=True),
    "NEVER": LexiconEntry("NEVER", "NEGATION", "never", clinical_critical=True),
    "NONE": LexiconEntry("NONE", "NEGATION", "none", clinical_critical=True),
    "WHEN": LexiconEntry("WHEN", "WH_WORD", "when", clinical_critical=True),
    "WHERE": LexiconEntry("WHERE", "WH_WORD", "where", clinical_critical=True),
    "WHAT": LexiconEntry("WHAT", "WH_WORD", "what"),
    "HOW": LexiconEntry("HOW", "WH_WORD", "how"),
    "WHY": LexiconEntry("WHY", "WH_WORD", "why"),
    "PLEASE": LexiconEntry("PLEASE", "POLITE", "please"),
    "THANKYOU": LexiconEntry("THANKYOU", "POLITE", "thank you"),
}

_GLOSS_ALIASES: dict[str, str] = {
    "BIGLARGE": "HIGH",
    "SMALLLITTLE": "LOW",
    "ACHE": "PAIN",
    "HURTING": "PAIN",
    "PILL": "TABLET",
    "PILLS": "TABLET",
    "DAYS": "DAY",
    "WEEKS": "WEEK",
    "HOURS": "HOUR",
    "MONTHS": "MONTH",
    "YEARS": "YEAR",
    "MEDS": "MEDICINE",
    "THANK_YOU": "THANKYOU",
    "URGENT": "FAST",
    "URGENTLY": "FAST",
    "SEVERELY": "HIGH",
    "SEVERE": "HIGH",
}


def canonicalize_gloss(raw_gloss: str) -> str:
    """Normalize raw gloss strings into controlled clinical lexicon keys."""
    cleaned = raw_gloss.strip().upper().replace(" ", "_")
    return _GLOSS_ALIASES.get(cleaned, cleaned)


def lookup_gloss(raw_gloss: str) -> LexiconEntry | None:
    """Look up a gloss in the controlled clinical lexicon."""
    return CLINICAL_LEXICON.get(canonicalize_gloss(raw_gloss))

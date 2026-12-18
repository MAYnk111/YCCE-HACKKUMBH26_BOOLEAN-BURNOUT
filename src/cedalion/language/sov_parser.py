"""Transition noise filtering and SOV semantic frame parsing for continuous ISL glosses."""

from __future__ import annotations

from dataclasses import dataclass, field

from cedalion.language.clinical_lexicon import canonicalize_gloss, lookup_gloss
from cedalion.schemas.sign_recognition import GlossToken

_QUESTION_YES_NO_CUES = {"eyebrow_raise_yes_no_question", "brow_raise", "polar_question"}
_QUESTION_WH_CUES = {"brow_furrow_wh_question", "wh_question"}
_NEGATION_CUES = {"head_shake", "headshake"}


@dataclass
class SOVClinicalFrame:
    """Structured clinical semantics parsed from a continuous ISL gloss sequence."""

    canonical_glosses: list[str]
    subjects: list[str] = field(default_factory=list)
    time_markers: list[str] = field(default_factory=list)
    duration_phrases: list[str] = field(default_factory=list)
    body_locations: list[str] = field(default_factory=list)
    symptoms: list[str] = field(default_factory=list)
    objects: list[str] = field(default_factory=list)
    verbs: list[str] = field(default_factory=list)
    modifiers: list[str] = field(default_factory=list)
    wh_words: list[str] = field(default_factory=list)
    has_finish_aspect: bool = False
    is_polite: bool = False
    negated: bool = False
    sentence_type: str = "statement"  # statement | yes_no_question | wh_question | request
    unknown_glosses: list[str] = field(default_factory=list)
    ambiguous_glosses: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "canonical_glosses": self.canonical_glosses,
            "subjects": self.subjects,
            "time_markers": self.time_markers,
            "duration_phrases": self.duration_phrases,
            "body_locations": self.body_locations,
            "symptoms": self.symptoms,
            "objects": self.objects,
            "verbs": self.verbs,
            "modifiers": self.modifiers,
            "wh_words": self.wh_words,
            "has_finish_aspect": self.has_finish_aspect,
            "is_polite": self.is_polite,
            "negated": self.negated,
            "sentence_type": self.sentence_type,
            "unknown_glosses": self.unknown_glosses,
            "ambiguous_glosses": self.ambiguous_glosses,
        }


def filter_transition_tokens(
    tokens: list[GlossToken],
    *,
    min_transition_duration_ms: int = 80,
    min_transition_confidence: float = 0.45,
    merge_gap_ms: int = 100,
) -> tuple[list[GlossToken], list[str]]:
    """Remove fleeting transition artifacts and merge micro-split identical segments."""
    if not tokens:
        return [], []

    notes: list[str] = []
    filtered: list[GlossToken] = []

    for tok in tokens:
        canon = canonicalize_gloss(tok.gloss)
        dur = max(0, tok.end_ms - tok.start_ms)
        if dur < min_transition_duration_ms and tok.confidence < min_transition_confidence:
            notes.append(
                f"Filtered likely transition artifact '{canon}' (dur={dur}ms, conf={tok.confidence:.2f})."
            )
            continue

        norm_tok = GlossToken(
            gloss=canon,
            start_ms=tok.start_ms,
            end_ms=tok.end_ms,
            confidence=tok.confidence,
        )
        if filtered and filtered[-1].gloss == canon and (norm_tok.start_ms - filtered[-1].end_ms) <= merge_gap_ms:
            prev = filtered[-1]
            merged_conf = round(max(prev.confidence, norm_tok.confidence), 4)
            filtered[-1] = GlossToken(
                gloss=canon,
                start_ms=prev.start_ms,
                end_ms=max(prev.end_ms, norm_tok.end_ms),
                confidence=merged_conf,
            )
            notes.append(f"Merged micro-split identical sign '{canon}'.")
        else:
            filtered.append(norm_tok)

    return filtered, notes


def parse_sov_clinical_frame(
    glosses: list[str],
    *,
    non_manual_cues: list[str] | None = None,
) -> SOVClinicalFrame:
    """Parse canonical ISL glosses and non-manual cues into an SOVClinicalFrame."""
    cues = {c.strip().lower() for c in (non_manual_cues or []) if c.strip()}
    canon_list = [canonicalize_gloss(g) for g in glosses if g.strip()]

    frame = SOVClinicalFrame(canonical_glosses=canon_list)

    idx = 0
    while idx < len(canon_list):
        g = canon_list[idx]
        entry = lookup_gloss(g)
        if entry is None:
            frame.unknown_glosses.append(g)
            idx += 1
            continue

        if entry.ambiguous_with:
            frame.ambiguous_glosses.append(g)

        # Pair NUMBER + DURATION_UNIT (e.g. THREE DAY -> "three days")
        if entry.role == "NUMBER" and idx + 1 < len(canon_list):
            nxt = lookup_gloss(canon_list[idx + 1])
            if nxt is not None and nxt.role == "DURATION_UNIT":
                unit = nxt.english if entry.english == "one" else f"{nxt.english}s"
                frame.duration_phrases.append(f"{entry.english} {unit}")
                idx += 2
                continue

        if entry.role == "SUBJECT":
            frame.subjects.append(g)
        elif entry.role == "TIME":
            frame.time_markers.append(g)
        elif entry.role == "DURATION_UNIT":
            frame.duration_phrases.append(entry.english)
        elif entry.role == "BODY_LOCATION":
            frame.body_locations.append(g)
        elif entry.role == "SYMPTOM":
            frame.symptoms.append(g)
        elif entry.role == "OBJECT":
            frame.objects.append(g)
        elif entry.role == "VERB":
            frame.verbs.append(g)
        elif entry.role == "ASPECT" and g == "FINISH":
            frame.has_finish_aspect = True
        elif entry.role == "MODIFIER":
            frame.modifiers.append(g)
        elif entry.role == "NEGATION":
            frame.negated = True
        elif entry.role == "WH_WORD":
            frame.wh_words.append(g)
        elif entry.role == "POLITE":
            frame.is_polite = True

        idx += 1

    if cues & _NEGATION_CUES:
        frame.negated = True

    if frame.wh_words or (cues & _QUESTION_WH_CUES):
        frame.sentence_type = "wh_question"
    elif cues & _QUESTION_YES_NO_CUES:
        frame.sentence_type = "yes_no_question"
    elif frame.is_polite or ("CALL" in frame.verbs and "DOCTOR" in frame.subjects):
        frame.sentence_type = "request"
    else:
        frame.sentence_type = "statement"

    return frame

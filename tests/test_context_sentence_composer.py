"""Tests for the modular context-aware rule-based sentence composer."""

from __future__ import annotations

from cedalion.language.context_sentence_composer import (
    UNSUPPORTED_PATTERNS,
    compose_with_context,
    detect_doctor_context,
)


def test_single_and_multi_symptom_sentences() -> None:
    assert compose_with_context(["FEVER"]).sentence == "I have a fever."
    assert compose_with_context(["FEVER", "HEADACHE"]).sentence == "I have a fever and a headache."
    assert compose_with_context(["FEVER", "HEADACHE", "TODAY"]).sentence == "I have a fever and a headache today."
    assert (
        compose_with_context(["FEVER", "HEADACHE", "YESTERDAY"]).sentence
        == "I have a fever and a headache since yesterday."
    )
    assert compose_with_context(["NO", "FEVER"]).sentence == "I do not have a fever."


def test_head_is_never_assumed_to_be_headache() -> None:
    res = compose_with_context(["HEAD"])
    assert res.ambiguous is True
    assert res.sentence == ""
    assert res.clarification_prompt is not None
    assert "headache" in res.clarification_prompt.lower()


def test_doctor_question_context_symptom_duration() -> None:
    q = "Since when have you had these symptoms?"
    assert detect_doctor_context(q) == "symptom_duration"

    today = compose_with_context(["TODAY"], doctor_question=q)
    assert today.context == "symptom_duration"
    assert today.sentence == "I have had these symptoms since today."
    assert today.source_keywords == ["TODAY"]

    yest = compose_with_context(["YESTERDAY"], doctor_question=q)
    assert yest.sentence == "I have had these symptoms since yesterday."

    tmrw = compose_with_context(["TOMORROW"], doctor_question=q)
    assert tmrw.ambiguous is True
    assert tmrw.sentence == ""


def test_doctor_question_context_confirmation_and_location() -> None:
    q_conf = "Do you have a fever?"
    assert detect_doctor_context(q_conf) == "symptom_confirmation"
    assert compose_with_context(["YES"], doctor_question=q_conf).sentence == "Yes, I have these symptoms."
    assert compose_with_context(["NO", "FEVER"], doctor_question=q_conf).sentence == "No, I do not have a fever."

    q_loc = "Where does it hurt?"
    assert detect_doctor_context(q_loc) == "symptom_location"
    loc = compose_with_context(["HEAD"], doctor_question=q_loc)
    assert loc.ambiguous is False
    assert loc.sentence == "The pain is in my head."


def test_low_confidence_and_unsupported_patterns() -> None:
    low = compose_with_context(["FEVER"], confidences=[0.20])
    assert low.ambiguous is True
    assert low.sentence == ""
    assert low.source_keywords == ["FEVER"]
    assert len(UNSUPPORTED_PATTERNS) >= 4

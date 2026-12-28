"""Tests for the rule-based keyword-to-English sentence composer."""

from __future__ import annotations

from cedalion.language.keyword_sentence_composer import compose_keyword_sequence


def test_known_patterns_and_order_preserved():
    assert compose_keyword_sequence(["I", "HAVE", "FEVER"]).sentence == "I have a fever."
    assert compose_keyword_sequence(["I", "HAVE", "HEADACHE"]).sentence == "I have a headache."
    assert compose_keyword_sequence(["I", "NEED", "WATER"]).sentence == "I need water."
    assert compose_keyword_sequence(["I", "WANT", "DOCTOR"]).sentence == "I need a doctor."
    assert compose_keyword_sequence(["I", "FEEL", "PAIN"]).sentence == "I feel pain."


def test_ambiguous_and_low_confidence_request_clarification():
    low = compose_keyword_sequence(["FEVER"], [0.2])
    assert low.ambiguous is True
    assert low.sentence == ""
    assert low.clarification_prompt is not None

    amb = compose_keyword_sequence(["TOMORROW", "LOW"])
    assert amb.ambiguous is True
    assert amb.clarification_prompt is not None
    assert "TOMORROW + LOW" in amb.clarification_prompt

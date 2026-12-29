"""Tests for the modular context-aware rule-based sentence composer."""

from __future__ import annotations

from cedalion.language.context_sentence_composer import (
    UNSUPPORTED_PATTERNS,
    compose_with_context,
    detect_doctor_context,
)


def test_single_and_multi_symptom_sentences() -> None:
    assert compose_with_context(["FEVER"]).sentence == "I have a fever."
    assert compose_with_context(["FEVER", "TODAY"]).sentence == "I have a fever today."
    assert compose_with_context(["HEADACHE", "TODAY"]).sentence == "I have a headache today."
    assert compose_with_context(["STOMACH_ACHE", "YESTERDAY"]).sentence == "I have a stomach ache since yesterday."
    assert compose_with_context(["COUGH", "TODAY"]).sentence == "I have a cough today."
    assert compose_with_context(["FEVER", "HEADACHE"]).sentence == "I have a fever and a headache."
    assert compose_with_context(["FEVER", "HEADACHE", "TODAY"]).sentence == "I have a fever and a headache today."
    assert (
        compose_with_context(["FEVER", "HEADACHE", "YESTERDAY"]).sentence
        == "I have a fever and a headache since yesterday."
    )
    assert compose_with_context(["NO", "FEVER"]).sentence == "I do not have a fever."
    assert compose_with_context(["NO", "HEADACHE", "TODAY"]).sentence == "I do not have a headache today."
    assert compose_with_context(["YES", "FEVER", "YESTERDAY"]).sentence == "Yes, I have a fever since yesterday."


def test_severity_repeated_and_polite_sequences() -> None:
    assert compose_with_context(["PAIN", "HIGH"]).sentence == "I have severe pain."
    assert compose_with_context(["HIGH", "PAIN"]).sentence == "I have severe pain."
    assert compose_with_context(["PAIN", "LOW"]).sentence == "I have mild pain."
    assert compose_with_context(["HIGH", "FEVER"]).sentence == "I have a high fever."
    assert compose_with_context(["FEVER", "LOW"]).sentence == "I have a low fever."
    assert compose_with_context(["HEADACHE", "HIGH", "YESTERDAY"]).sentence == "I have a severe headache since yesterday."

    # Repeated keywords collapse cleanly for composition while preserving source_keywords
    dup_fever = compose_with_context(["FEVER", "FEVER", "TODAY"])
    assert dup_fever.sentence == "I have a fever today."
    assert dup_fever.source_keywords == ["FEVER", "FEVER", "TODAY"]
    assert dup_fever.composition_method == "rule"

    dup_yes = compose_with_context(["YES", "YES"])
    assert dup_yes.sentence == "Yes."
    assert dup_yes.source_keywords == ["YES", "YES"]

    assert compose_with_context(["NO", "WATER"]).sentence == "I do not need water."
    assert compose_with_context(["YES", "DOCTOR"]).sentence == "Yes, I need a doctor."

    assert compose_with_context(["HELLO", "FEVER", "TODAY"]).sentence == "Hello. I have a fever today."
    assert compose_with_context(["COUGH", "TODAY", "THANK_YOU"]).sentence == "I have a cough today. Thank you."
    assert compose_with_context(["FEVER", "TOMORROW"]).ambiguous is True
    assert compose_with_context(["PAIN", "HIGH", "TOMORROW"]).ambiguous is True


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


def test_hybrid_llm_fallback_dedup_timeout_failure_and_ambiguity() -> None:
    import asyncio
    from cedalion.language.context_sentence_composer import (
        clear_llm_compose_cache,
        refine_sentence_optional_async,
    )

    clear_llm_compose_cache()

    async def _run_all() -> None:
        # 1. Rule-matched sequence must NOT call LLM
        calls = 0

        async def ok_llm(_prompt: str) -> tuple[str, str]:
            nonlocal calls
            calls += 1
            return "I have a low fever starting tomorrow.", "qwen_local:Qwen2.5-3B-Instruct"

        rule_res = compose_with_context(["FEVER", "HEADACHE", "TODAY"])
        assert rule_res.composition_method == "rule"
        rule_after = await refine_sentence_optional_async(rule_res, llm_caller=ok_llm)
        assert rule_after.composition_method == "rule"
        assert calls == 0

        # 2. Unmatched sequence invokes LLM and preserves source_keywords & confidences
        unmatched = compose_with_context(["SLEEP", "DOCTOR"], confidences=[0.88, 0.91])
        assert unmatched.ambiguous is True
        llm_res = await refine_sentence_optional_async(
            unmatched,
            conversation_context="Patient previously mentioned poor sleep.",
            llm_caller=ok_llm,
        )
        assert llm_res.composition_method == "llm"
        assert llm_res.llm_used is True
        assert llm_res.source_keywords == ["SLEEP", "DOCTOR"]
        assert llm_res.confidences == [0.88, 0.91]
        assert calls == 1

        # 3. Duplicate call for identical sequence & context hits cache (no second LLM call)
        unmatched_dup = compose_with_context(["SLEEP", "DOCTOR"], confidences=[0.88, 0.91])
        cached_res = await refine_sentence_optional_async(
            unmatched_dup,
            conversation_context="Patient previously mentioned poor sleep.",
            llm_caller=ok_llm,
        )
        assert cached_res.llm_cache_hit is True
        assert cached_res.composition_method == "llm"
        assert calls == 1

        # 4. Ambiguous LLM clarification question keeps ambiguous=True
        async def clarify_llm(_prompt: str) -> tuple[str, str]:
            return "Did you mean you have a headache or pain in your head?", "qwen_local:mock"

        head_res = compose_with_context(["HEAD"])
        cl_res = await refine_sentence_optional_async(head_res, llm_caller=clarify_llm)
        assert cl_res.ambiguous is True
        assert cl_res.sentence == ""
        assert cl_res.composition_method == "clarification_required"
        assert "?" in (cl_res.clarification_prompt or "")

        # 5. LLM failure handled gracefully
        async def fail_llm(_prompt: str) -> tuple[str, str]:
            raise RuntimeError("GPU OOM")

        fail_res = compose_with_context(["TOMORROW", "LOW"])
        fail_out = await refine_sentence_optional_async(fail_res, llm_caller=fail_llm)
        assert fail_out.ambiguous is True
        assert fail_out.composition_method == "clarification_required"
        assert fail_out.source_keywords == ["TOMORROW", "LOW"]

        # 6. LLM timeout handled gracefully
        async def slow_llm(_prompt: str) -> tuple[str, str]:
            await asyncio.sleep(0.5)
            return "Too slow", "qwen_local:mock"

        to_res = compose_with_context(["HIGH", "LOW"])
        to_out = await refine_sentence_optional_async(to_res, timeout_seconds=0.05, llm_caller=slow_llm)
        assert to_out.ambiguous is True
        assert to_out.composition_method == "clarification_required"
        assert any("timed out" in w.lower() for w in to_out.warnings)

    asyncio.run(_run_all())

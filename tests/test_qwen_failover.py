"""Tests for Gemini primary -> local Qwen2.5-3B-Instruct backup routing and safety."""

from __future__ import annotations

import pytest

from cedalion.agents.config import AgentSettings
from cedalion.agents.llm import (
    BaseConsultationExtractor,
    LLMConfigurationError,
    RoutedConsultationExtractor,
    _is_failover_eligible_error,
)
from cedalion.agents.schemas import ConsultationExtractionOutput, LLMUsageMetrics


class _FakeExtractor(BaseConsultationExtractor):
    def __init__(self, *, result: ConsultationExtractionOutput | None = None, exc: Exception | None = None, provider: str = "fake") -> None:
        self._result = result
        self._exc = exc
        self._provider = provider
        self.calls = 0

    def extract(self, *, segments, rag_hits, patient_id):
        self.calls += 1
        if self._exc is not None:
            raise self._exc
        return self._result, LLMUsageMetrics(provider=self._provider, model=f"{self._provider}-model", llm_calls=1)


def test_failover_eligibility_distinguishes_quota_from_validation():
    assert _is_failover_eligible_error(RuntimeError("429 ResourceExhausted: quota exceeded")) is True
    assert _is_failover_eligible_error(RuntimeError("ServiceUnavailable: 503")) is True
    assert _is_failover_eligible_error(ValueError("Invalid schema")) is False


def test_routed_extractor_gemini_success_and_failover():
    out = ConsultationExtractionOutput(patient_symptoms=["fever"], summary_text="Fever reported.")
    gem_ok = _FakeExtractor(result=out, provider="gemini")
    qwen_ok = _FakeExtractor(result=out, provider="qwen_local")
    routed = RoutedConsultationExtractor(primary=gem_ok, backup=qwen_ok, backup_enabled=True)

    res, usage = routed.extract(segments=[], rag_hits=[], patient_id="p1")
    assert usage.provider == "gemini"
    assert gem_ok.calls == 1 and qwen_ok.calls == 0

    # Quota exhaustion -> automatic failover to Qwen
    gem_quota = _FakeExtractor(exc=RuntimeError("429 ResourceExhausted: quota exceeded"), provider="gemini")
    routed2 = RoutedConsultationExtractor(primary=gem_quota, backup=qwen_ok, backup_enabled=True)
    res2, usage2 = routed2.extract(segments=[], rag_hits=[], patient_id="p1")
    assert usage2.provider == "qwen_local"
    assert qwen_ok.calls == 1


def test_routed_extractor_qwen_unavailable_raises_gracefully():
    gem_down = _FakeExtractor(exc=RuntimeError("503 ServiceUnavailable"), provider="gemini")
    qwen_down = _FakeExtractor(exc=LLMConfigurationError("Qwen weights missing"), provider="qwen_local")
    routed = RoutedConsultationExtractor(primary=gem_down, backup=qwen_down, backup_enabled=True)
    with pytest.raises(LLMConfigurationError):
        routed.extract(segments=[], rag_hits=[], patient_id="p1")

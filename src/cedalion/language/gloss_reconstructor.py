"""SOV-aware ISL gloss-to-clinical-English reconstruction (expanded in Phase 5)."""

from __future__ import annotations

from cedalion.schemas.common import ComponentReadiness, ComponentStatus

_NEGATION_GLOSSES = {"NO", "NOT", "NEVER", "NONE", "NO-PAIN"}


class GlossReconstructor:
    """Reconstructs structured clinical English from continuous ISL gloss sequences."""

    def __init__(self) -> None:
        self._llm_ready = False

    def reconstruct_baseline(self, glosses: list[str]) -> tuple[str, list[str]]:
        """Deterministic Phase 1 baseline preserving negation and token order notes."""
        cleaned = [g.strip().upper() for g in glosses if g.strip()]
        if not cleaned:
            return "", ["Empty gloss sequence."]

        warnings: list[str] = []
        has_negation = any(g in _NEGATION_GLOSSES for g in cleaned)
        joined = " ".join(g.lower().replace("_", " ") for g in cleaned)
        if has_negation:
            warnings.append("Negation marker detected; verify clinical polarity.")
        return f"[Baseline SOV Glosses]: {joined}", warnings

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="gloss_reconstruction",
            status=ComponentStatus.READY if self._llm_ready else ComponentStatus.BASELINE_ONLY,
            phase="Phase 5",
            detail=(
                "Clinical SOV LLM reconstructor ready."
                if self._llm_ready
                else "Deterministic SOV baseline active; clinical lexicon & controlled LLM added in Phase 5."
            ),
        )

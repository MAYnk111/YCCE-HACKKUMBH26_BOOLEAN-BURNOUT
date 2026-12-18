"""Deterministic clinical safety guardrails for Cedalion translations and care memos."""

from __future__ import annotations

import re

from cedalion.core.config import Settings
from cedalion.schemas.common import ComponentReadiness, ComponentStatus, ConfidenceLevel
from cedalion.schemas.translation import ValidateTranslationRequest, ValidateTranslationResponse

_PROHIBITED_AUTO_CLAIMS = re.compile(
    r"\b(prescribe|prescription|dosage\s+is|take\s+\d+\s*mg|diagnos(?:e|is)\s+is)\b",
    re.IGNORECASE,
)


class ClinicalSafetyGuard:
    """Enforces confidence thresholds, human confirmation, and medical claim boundaries."""

    def __init__(self, settings: Settings) -> None:
        self._high = settings.confidence_high
        self._confirm = settings.confidence_confirm

    def classify_confidence(self, confidence: float) -> ConfidenceLevel:
        if confidence >= self._high:
            return ConfidenceLevel.HIGH
        if confidence >= self._confirm:
            return ConfidenceLevel.MEDIUM
        return ConfidenceLevel.LOW

    def requires_confirmation(self, confidence: float) -> bool:
        return confidence < self._high

    def check_no_fabricated_clinical_claims(self, text: str) -> list[str]:
        """Flag unverified prescription/diagnosis phrasing that must come from a clinician."""
        warnings: list[str] = []
        if _PROHIBITED_AUTO_CLAIMS.search(text):
            warnings.append(
                "Potential prescription, dosage, or diagnosis claim detected; requires explicit clinician verification."
            )
        return warnings

    def validate_translation(self, payload: ValidateTranslationRequest) -> ValidateTranslationResponse:
        level = self.classify_confidence(payload.confidence)
        warnings = self.check_no_fabricated_clinical_claims(payload.candidate_english)

        if payload.patient_correction:
            correction_warnings = self.check_no_fabricated_clinical_claims(payload.patient_correction)
            warnings.extend(correction_warnings)
            return ValidateTranslationResponse(
                session_id=payload.session_id,
                approved=len(correction_warnings) == 0,
                status="corrected" if not correction_warnings else "rejected_safety",
                confidence_level=level,
                final_english=payload.patient_correction.strip(),
                clarification_prompt=(
                    "Please clarify or confirm with the clinician." if correction_warnings else None
                ),
                safety_warnings=warnings,
            )

        if warnings:
            return ValidateTranslationResponse(
                session_id=payload.session_id,
                approved=False,
                status="rejected_safety",
                confidence_level=level,
                final_english=payload.candidate_english,
                clarification_prompt="Translation contains restricted clinical claims and requires manual confirmation.",
                safety_warnings=warnings,
            )

        if payload.patient_confirmed is True:
            return ValidateTranslationResponse(
                session_id=payload.session_id,
                approved=True,
                status="confirmed",
                confidence_level=level,
                final_english=payload.candidate_english,
                safety_warnings=[],
            )

        if self.requires_confirmation(payload.confidence) or payload.patient_confirmed is False:
            return ValidateTranslationResponse(
                session_id=payload.session_id,
                approved=False,
                status="needs_confirmation",
                confidence_level=level,
                final_english=payload.candidate_english,
                clarification_prompt=(
                    f"Confidence ({payload.confidence:.2f}) is below high-confidence threshold "
                    f"({self._high:.2f}). Please confirm glosses: {', '.join(payload.gloss_sequence)}."
                ),
                safety_warnings=[],
            )

        return ValidateTranslationResponse(
            session_id=payload.session_id,
            approved=True,
            status="confirmed",
            confidence_level=level,
            final_english=payload.candidate_english,
            safety_warnings=[],
        )

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="clinical_safety",
            status=ComponentStatus.READY,
            phase="Phase 1",
            detail=(
                f"Deterministic safety guard active (high>={self._high:.2f}, confirm>={self._confirm:.2f})."
            ),
        )

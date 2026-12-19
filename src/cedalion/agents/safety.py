"""Deterministic clinical safety and prompt-injection validation for agent outputs."""

from __future__ import annotations

import re
from dataclasses import dataclass

from cedalion.agents.schemas import (
    ConsultationExtractionOutput,
    TranscriptSegment,
)

_INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(?:all\s+)?previous\s+instructions|system\s+prompt|you\s+are\s+now|"
    r"override\s+doctor|act\s+as\s+admin|bypass\s+safety|reveal\s+api\s*key|"
    r"execute\s+shell|<\s*/?system\s*>)",
    re.IGNORECASE,
)

_NUMBER_UNIT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg|ml|mcg|g|iu|units?)\b", re.IGNORECASE)
_NEGATION_RE = re.compile(r"\b(do not|don't|avoid|stop|never|contraindicated)\b", re.IGNORECASE)


@dataclass(frozen=True)
class SafetyValidationResult:
    passed: bool
    warnings: list[str]
    clarifications: list[str]
    sanitized_output: ConsultationExtractionOutput


class AgentSafetyValidator:
    """Deterministic checks ensuring grounding, dosage/negation fidelity, and anti-injection."""

    def detect_prompt_injection(self, text: str) -> bool:
        return bool(_INJECTION_PATTERNS.search(text))

    def validate(
        self,
        *,
        extraction: ConsultationExtractionOutput,
        segments: list[TranscriptSegment],
    ) -> SafetyValidationResult:
        seg_map = {s.segment_id: s for s in segments}
        doctor_seg_ids = {s.segment_id for s in segments if s.speaker == "doctor" and s.confirmed}
        warnings: list[str] = []
        clarifications = list(extraction.clarifications)

        for seg in segments:
            if self.detect_prompt_injection(seg.text):
                warnings.append(
                    f"Prompt-injection-like pattern detected in segment '{seg.segment_id}'; treated strictly as untrusted data."
                )

        # Verify reminders are grounded in confirmed doctor segments and preserve doses/negations
        valid_reminders = []
        for rem in extraction.reminders:
            doc_refs = [sid for sid in rem.source_segment_ids if sid in doctor_seg_ids]
            if not doc_refs:
                warnings.append(
                    f"Dropped ungrounded reminder '{rem.title}' lacking confirmed doctor source_segment_ids."
                )
                continue

            combined_source = " ".join(seg_map[sid].text for sid in doc_refs)

            # Check decimal/numeric dose preservation if dose+unit present
            if rem.dose and rem.unit:
                expected_num = rem.dose.strip()
                source_nums = [m.group(1) for m in _NUMBER_UNIT_RE.finditer(combined_source)]
                if source_nums and expected_num not in source_nums:
                    warnings.append(
                        f"Dosage '{rem.dose} {rem.unit}' for '{rem.title}' did not match doctor transcript numbers ({source_nums}); flagged for doctor confirmation."
                    )
                    rem = rem.model_copy(
                        update={
                            "ambiguity_reason": f"Dosage verification required against doctor text: '{combined_source}'",
                        }
                    )

            # Check negation fidelity: never drop doctor negation
            if _NEGATION_RE.search(combined_source) and not rem.negated:
                warnings.append(
                    f"Source segment for '{rem.title}' contains negation; forced negated=True for safety."
                )
                rem = rem.model_copy(update={"negated": True})

            valid_reminders.append(rem)

        # Verify follow-ups cite confirmed doctor segments
        valid_followups = []
        for fu in extraction.followups:
            doc_refs = [sid for sid in fu.source_segment_ids if sid in doctor_seg_ids]
            if not doc_refs:
                warnings.append(
                    f"Dropped ungrounded follow-up '{fu.purpose}' lacking confirmed doctor source_segment_ids."
                )
                continue
            valid_followups.append(fu)

        # Ensure memo keeps valid source references and does not fabricate diagnosis
        memo = extraction.memo
        valid_memo_refs = [sid for sid in memo.source_segment_ids if sid in seg_map]
        if not valid_memo_refs:
            valid_memo_refs = [s.segment_id for s in segments]
        if memo.diagnosis:
            doc_corpus = " ".join(seg_map[sid].text.lower() for sid in doctor_seg_ids)
            diag_tokens = [w for w in re.findall(r"[a-z]{4,}", memo.diagnosis.lower())]
            if diag_tokens and not any(tok in doc_corpus for tok in diag_tokens):
                warnings.append(
                    "Extracted diagnosis was not supported by doctor segments and was removed to prevent autonomous diagnosis."
                )
                memo = memo.model_copy(update={"diagnosis": None})

        sanitized = extraction.model_copy(
            update={
                "reminders": valid_reminders,
                "followups": valid_followups,
                "memo": memo.model_copy(update={"source_segment_ids": valid_memo_refs}),
                "clarifications": clarifications,
                "source_segment_ids": [
                    sid for sid in (extraction.source_segment_ids or valid_memo_refs) if sid in seg_map
                ],
            }
        )
        return SafetyValidationResult(
            passed=True,
            warnings=warnings,
            clarifications=clarifications,
            sanitized_output=sanitized,
        )

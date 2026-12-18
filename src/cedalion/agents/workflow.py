"""Consultation workflow & care memo builder (expanded with LangGraph in Phase 8/9)."""

from __future__ import annotations

from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.consultation import (
    CareTaskProposal,
    ConsultationSummaryRequest,
    ConsultationSummaryResponse,
)


class ConsultationWorkflowService:
    """Builds deterministic consultation summaries and confirmation-gated care tasks."""

    def __init__(self, safety_guard: ClinicalSafetyGuard) -> None:
        self._safety = safety_guard
        self._langgraph_ready = False

    def build_summary(self, request: ConsultationSummaryRequest) -> ConsultationSummaryResponse:
        warnings: list[str] = []
        if not request.patient_consent_for_summary:
            return ConsultationSummaryResponse(
                session_id=request.session_id,
                summary_text="Summary withheld: patient consent not granted.",
                extracted_verified_instructions=[],
                proposed_tasks=[],
                unconfirmed_turn_count=sum(1 for t in request.turns if not t.confirmed),
                requires_clinician_and_patient_review=True,
                warnings=["Patient consent is required before generating a consultation summary."],
            )

        unconfirmed_turns = [t for t in request.turns if not t.confirmed]
        summary_lines = [
            f"[{turn.speaker.upper()}{' (UNCONFIRMED)' if not turn.confirmed else ''}] {turn.text.strip()}"
            for turn in request.turns
        ]

        proposed_tasks: list[CareTaskProposal] = []
        for idx, instruction in enumerate(request.verified_doctor_instructions, start=1):
            clean_instr = instruction.strip()
            if not clean_instr:
                continue
            warnings.extend(self._safety.check_no_fabricated_clinical_claims(clean_instr))
            proposed_tasks.append(
                CareTaskProposal(
                    task_type="follow_up",
                    title=f"Verified Doctor Instruction #{idx}",
                    description=clean_instr,
                    requires_confirmation=True,
                    confirmed=False,
                )
            )

        if unconfirmed_turns:
            proposed_tasks.append(
                CareTaskProposal(
                    task_type="clarification",
                    title="Review unconfirmed patient translations",
                    description=f"{len(unconfirmed_turns)} translation turn(s) still require confirmation.",
                    requires_confirmation=True,
                    confirmed=False,
                )
            )

        return ConsultationSummaryResponse(
            session_id=request.session_id,
            summary_text="\n".join(summary_lines),
            extracted_verified_instructions=[
                i.strip() for i in request.verified_doctor_instructions if i.strip()
            ],
            proposed_tasks=proposed_tasks,
            unconfirmed_turn_count=len(unconfirmed_turns),
            requires_clinician_and_patient_review=True,
            warnings=warnings,
        )

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="langgraph_agents",
            status=ComponentStatus.READY if self._langgraph_ready else ComponentStatus.BASELINE_ONLY,
            phase="Phase 8",
            detail=(
                "LangGraph confirmation & care memo workflows ready."
                if self._langgraph_ready
                else "Deterministic summary/confirmation baseline active; LangGraph state graph added in Phase 8."
            ),
        )

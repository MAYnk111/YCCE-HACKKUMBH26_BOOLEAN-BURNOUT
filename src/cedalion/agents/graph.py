"""LangGraph orchestration for Cedalion's 3-agent post-consultation workflow."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from cedalion.agents.config import (
    AgentSettings,
    configure_langsmith_environment,
    redact_for_trace,
)
from cedalion.agents.llm import (
    BaseConsultationExtractor,
    GeminiStructuredExtractor,
    QwenLocalExtractor,
    RoutedConsultationExtractor,
    LLMConfigurationError,
    RuleBasedDemoExtractor,
)
from cedalion.agents.rag import PatientScopedVectorRAG, should_retrieve_rag
from cedalion.agents.safety import AgentSafetyValidator
from cedalion.agents.scheduler import PersistentReminderScheduler
from cedalion.agents.schemas import (
    AgentRunRecord,
    ApproveRunRequest,
    ConsultationExtractionOutput,
    FollowupRecord,
    LLMUsageMetrics,
    MedicalMemoRecord,
    ProcessConsultationRequest,
    RagHit,
    ReminderRecord,
    TranscriptSegment,
)
from cedalion.agents.services import (
    FollowupAgent,
    MedicalMemoAgent,
    SmartReminderAgent,
    parse_consultation_dt,
)
from cedalion.agents.storage import AgentsSQLiteStore
from cedalion.core.exceptions import AuthorizationError, CedalionError
from cedalion.core.security import AuthContext


def _merge_lists(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return list(left) + list(right)


class ConsultationGraphState(TypedDict, total=False):
    run_id: str
    consultation_id: str
    patient_id: str
    doctor_id: str
    transcript_version: int
    content_hash: str
    consultation_timestamp: str
    timezone_name: str
    segments: list[TranscriptSegment]
    use_rag: bool
    allow_demo_fallback: bool
    actor_uid: str
    actor_role: str
    actor_auth_mode: str

    rag_skipped: bool
    rag_hits: list[RagHit]
    extraction: ConsultationExtractionOutput
    usage: LLMUsageMetrics

    proposed_reminders: list[ReminderRecord]
    proposed_followups: list[FollowupRecord]
    proposed_memo: MedicalMemoRecord
    clarifications: list[str]
    safety_warnings: list[str]
    safety_passed: bool

    approval_request: ApproveRunRequest | None
    approved_status: str
    activated_reminder_ids: list[str]
    indexed_rag_count: int
    trace_events: Annotated[list[dict[str, Any]], _merge_lists]


class AgentOrchestrator:
    """Coordinates LangGraph execution, safety validation, SQLite state, RAG, and APScheduler."""

    def __init__(
        self,
        *,
        settings: AgentSettings,
        store: AgentsSQLiteStore,
        rag: PatientScopedVectorRAG,
        scheduler: PersistentReminderScheduler,
        extractor: BaseConsultationExtractor | None = None,
        safety_validator: AgentSafetyValidator | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.rag = rag
        self.scheduler = scheduler
        self.live_extractor = extractor or RoutedConsultationExtractor(
            primary=GeminiStructuredExtractor(settings),
            backup=QwenLocalExtractor(settings),
            backup_enabled=settings.qwen_backup_enabled,
        )
        self.demo_extractor = RuleBasedDemoExtractor()
        self.safety = safety_validator or AgentSafetyValidator()
        self.reminder_agent = SmartReminderAgent()
        self.followup_agent = FollowupAgent()
        self.memo_agent = MedicalMemoAgent()
        self.langsmith_status = configure_langsmith_environment(settings)
        self._checkpointer = MemorySaver()
        self._graph = self._compile_graph()

    def _compile_graph(self):
        builder = StateGraph(ConsultationGraphState)
        builder.add_node("validate_input", self._node_validate_input)
        builder.add_node("optional_rag_retrieval", self._node_optional_rag)
        builder.add_node("extract_structured", self._node_extract_structured)
        builder.add_node("reminder_agent", self._node_reminder_agent)
        builder.add_node("followup_agent", self._node_followup_agent)
        builder.add_node("memo_agent", self._node_memo_agent)
        builder.add_node("consolidate_outputs", self._node_consolidate_outputs)
        builder.add_node("safety_validation", self._node_safety_validation)
        builder.add_node("persist_approved", self._node_persist_approved)
        builder.add_node("activate_schedules", self._node_activate_schedules)

        builder.add_edge(START, "validate_input")
        builder.add_edge("validate_input", "optional_rag_retrieval")
        builder.add_edge("optional_rag_retrieval", "extract_structured")

        # Parallel deterministic agent fan-out consuming the single shared LLM extraction
        builder.add_edge("extract_structured", "reminder_agent")
        builder.add_edge("extract_structured", "followup_agent")
        builder.add_edge("extract_structured", "memo_agent")

        builder.add_edge(["reminder_agent", "followup_agent", "memo_agent"], "consolidate_outputs")
        builder.add_edge("consolidate_outputs", "safety_validation")
        builder.add_edge("safety_validation", "persist_approved")
        builder.add_edge("persist_approved", "activate_schedules")
        builder.add_edge("activate_schedules", END)

        return builder.compile(
            checkpointer=self._checkpointer,
            interrupt_before=["persist_approved"],
        )

    @staticmethod
    def compute_content_hash(
        *,
        patient_id: str,
        consultation_id: str,
        transcript_version: int,
        segments: list[TranscriptSegment],
    ) -> str:
        canonical = json.dumps(
            {
                "patient_id": patient_id,
                "consultation_id": consultation_id,
                "transcript_version": transcript_version,
                "segments": [
                    {
                        "id": s.segment_id,
                        "speaker": s.speaker,
                        "text": s.text.strip(),
                        "confirmed": s.confirmed,
                    }
                    for s in segments
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _trace(node: str, **details: Any) -> list[dict[str, Any]]:
        return [
            {
                "node": node,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **details,
            }
        ]

    # ------------------------------------------------------------------
    # LangGraph Nodes
    # ------------------------------------------------------------------

    def _node_validate_input(self, state: ConsultationGraphState) -> dict[str, Any]:
        segments = state["segments"]
        confirmed = [s for s in segments if s.confirmed]
        if not confirmed:
            raise CedalionError(
                "At least one confirmed transcript segment is required.",
                error_code="UNCONFIRMED_TRANSCRIPT",
                status_code=422,
            )
        has_doctor = any(s.speaker == "doctor" for s in confirmed)
        if not has_doctor:
            raise CedalionError(
                "Confirmed doctor transcript statements are required before running agents.",
                error_code="MISSING_DOCTOR_TRANSCRIPT",
                status_code=422,
            )
        tz_name = state.get("timezone_name") or self.settings.app_timezone
        dt = parse_consultation_dt(state.get("consultation_timestamp"), tz_name)
        return {
            "segments": confirmed,
            "timezone_name": tz_name,
            "consultation_timestamp": dt.isoformat(),
            "trace_events": self._trace(
                "validate_input",
                confirmed_segments=len(confirmed),
                **redact_for_trace(state["patient_id"], state["consultation_id"]),
            ),
        }

    def _node_optional_rag(self, state: ConsultationGraphState) -> dict[str, Any]:
        use_rag = state.get("use_rag", True)
        segments = state["segments"]
        if not use_rag or not should_retrieve_rag(segments):
            return {
                "rag_skipped": True,
                "rag_hits": [],
                "trace_events": self._trace("optional_rag_retrieval", skipped=True, hits=0),
            }

        auth = AuthContext(
            uid=state.get("actor_uid", "local-dev-user"),
            role=state.get("actor_role", "dev_bypass"),
            auth_mode=state.get("actor_auth_mode", "disabled"),
            authenticated=state.get("actor_auth_mode", "disabled") != "disabled",
        )
        query_text = " ".join(s.text for s in segments[-4:])[:400]
        hits = self.rag.search(
            patient_id=state["patient_id"],
            query=query_text,
            top_k=self.settings.rag_top_k,
            user=auth,
        )
        return {
            "rag_skipped": False,
            "rag_hits": hits,
            "trace_events": self._trace("optional_rag_retrieval", skipped=False, hits=len(hits)),
        }

    def _node_extract_structured(self, state: ConsultationGraphState) -> dict[str, Any]:
        if self.settings.agents_cache_enabled:
            cached = self.store.get_cached_extraction(
                patient_id=state["patient_id"],
                consultation_id=state["consultation_id"],
                transcript_version=state["transcript_version"],
                content_hash=state["content_hash"],
            )
            if cached is not None:
                extraction, meta = cached
                metrics = LLMUsageMetrics(
                    llm_calls=0,
                    input_tokens=0,
                    output_tokens=0,
                    thinking_tokens=0,
                    latency_ms=0.0,
                    provider=self.settings.llm_provider,
                    model=str(meta["model"]),
                    cache_hit=True,
                )
                return {
                    "extraction": extraction,
                    "usage": metrics,
                    "trace_events": self._trace("extract_structured", cache_hit=True, llm_calls=0),
                }

        extractor: BaseConsultationExtractor = self.live_extractor
        if (
            isinstance(extractor, GeminiStructuredExtractor)
            and not self.settings.has_google_api_key
            and state.get("allow_demo_fallback", False)
        ):
            extractor = self.demo_extractor

        extraction, metrics = extractor.extract(
            segments=state["segments"],
            rag_hits=state.get("rag_hits", []),
            consultation_timestamp=state["consultation_timestamp"],
            timezone_name=state["timezone_name"],
        )

        if self.settings.agents_cache_enabled and not metrics.truncated:
            self.store.save_cached_extraction(
                patient_id=state["patient_id"],
                consultation_id=state["consultation_id"],
                transcript_version=state["transcript_version"],
                content_hash=state["content_hash"],
                model=metrics.model,
                extraction=extraction,
                input_tokens=metrics.input_tokens,
                output_tokens=metrics.output_tokens,
                thinking_tokens=metrics.thinking_tokens,
                created_at=datetime.now(timezone.utc).isoformat(),
            )

        return {
            "extraction": extraction,
            "usage": metrics,
            "trace_events": self._trace(
                "extract_structured",
                cache_hit=False,
                llm_calls=metrics.llm_calls,
                model=metrics.model,
                input_tokens=metrics.input_tokens,
                output_tokens=metrics.output_tokens,
                is_demo_fallback=metrics.is_demo_fallback,
            ),
        }

    def _node_reminder_agent(self, state: ConsultationGraphState) -> dict[str, Any]:
        dt = parse_consultation_dt(state["consultation_timestamp"], state["timezone_name"])
        reminders = self.reminder_agent.build_proposals(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=state["extraction"].reminders,
            consultation_dt=dt,
            timezone_name=state["timezone_name"],
        )
        return {
            "proposed_reminders": reminders,
            "trace_events": self._trace("reminder_agent", count=len(reminders)),
        }

    def _node_followup_agent(self, state: ConsultationGraphState) -> dict[str, Any]:
        dt = parse_consultation_dt(state["consultation_timestamp"], state["timezone_name"])
        followups = self.followup_agent.build_proposals(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=state["extraction"].followups,
            consultation_dt=dt,
            timezone_name=state["timezone_name"],
        )
        return {
            "proposed_followups": followups,
            "trace_events": self._trace("followup_agent", count=len(followups)),
        }

    def _node_memo_agent(self, state: ConsultationGraphState) -> dict[str, Any]:
        memo = self.memo_agent.build_proposal(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=state["extraction"].memo,
        )
        return {
            "proposed_memo": memo,
            "trace_events": self._trace("memo_agent", memo_id=memo.id),
        }

    def _node_consolidate_outputs(self, state: ConsultationGraphState) -> dict[str, Any]:
        clarifications = list(state["extraction"].clarifications)
        for r in state.get("proposed_reminders", []):
            if r.needs_confirmation and r.ambiguity_reason:
                note = f"{r.title}: {r.ambiguity_reason}"
                if note not in clarifications:
                    clarifications.append(note)
        return {
            "clarifications": clarifications,
            "trace_events": self._trace("consolidate_outputs", clarifications=len(clarifications)),
        }

    def _node_safety_validation(self, state: ConsultationGraphState) -> dict[str, Any]:
        result = self.safety.validate(
            extraction=state["extraction"],
            segments=state["segments"],
        )
        # Re-build proposals if deterministic safety validation sanitized any item
        dt = parse_consultation_dt(state["consultation_timestamp"], state["timezone_name"])
        reminders = self.reminder_agent.build_proposals(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=result.sanitized_output.reminders,
            consultation_dt=dt,
            timezone_name=state["timezone_name"],
        )
        followups = self.followup_agent.build_proposals(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=result.sanitized_output.followups,
            consultation_dt=dt,
            timezone_name=state["timezone_name"],
        )
        memo = self.memo_agent.build_proposal(
            run_id=state["run_id"],
            consultation_id=state["consultation_id"],
            patient_id=state["patient_id"],
            doctor_id=state["doctor_id"],
            extracted=result.sanitized_output.memo,
        )
        return {
            "extraction": result.sanitized_output,
            "proposed_reminders": reminders,
            "proposed_followups": followups,
            "proposed_memo": memo,
            "safety_warnings": result.warnings,
            "safety_passed": result.passed,
            "trace_events": self._trace("safety_validation", warnings=len(result.warnings)),
        }

    def _node_persist_approved(self, state: ConsultationGraphState) -> dict[str, Any]:
        req = state.get("approval_request")
        if req is None or not req.approved:
            return {
                "approved_status": "rejected",
                "trace_events": self._trace("persist_approved", approved=False),
            }

        now_iso = datetime.now(timezone.utc).isoformat()
        dt = parse_consultation_dt(state["consultation_timestamp"], state["timezone_name"])

        approved_rem_ids = set(req.approved_reminder_ids) if req.approved_reminder_ids is not None else None
        persisted_reminders: list[ReminderRecord] = []
        for rem in state.get("proposed_reminders", []):
            if approved_rem_ids is not None and rem.id not in approved_rem_ids:
                continue
            override_time = req.reminder_time_overrides.get(rem.id)
            next_trigger = rem.next_trigger_at
            needs_conf = rem.needs_confirmation
            status = "active"
            if override_time:
                rebuilt = self.reminder_agent.build_proposals(
                    run_id=rem.run_id,
                    consultation_id=rem.consultation_id,
                    patient_id=rem.patient_id,
                    doctor_id=rem.doctor_id,
                    extracted=[
                        self._to_extracted_reminder(rem, override_time),
                    ],
                    consultation_dt=dt,
                    timezone_name=rem.timezone,
                )[0]
                next_trigger = rebuilt.next_trigger_at
                needs_conf = rebuilt.needs_confirmation
            if needs_conf and not override_time:
                status = "pending_confirmation"
            if rem.negated:
                status = "active"

            updated_rem = rem.model_copy(
                update={
                    "time_of_day": override_time or rem.time_of_day,
                    "next_trigger_at": next_trigger,
                    "needs_confirmation": needs_conf,
                    "status": status,
                    "approved_by_doctor": True,
                    "updated_at": now_iso,
                }
            )
            stored_rem, _ = self.store.upsert_reminder(updated_rem)
            persisted_reminders.append(stored_rem)

        approved_fu_ids = set(req.approved_followup_ids) if req.approved_followup_ids is not None else None
        confirm_booking_ids = set(req.confirm_followup_booking_ids)
        persisted_followups: list[FollowupRecord] = []
        for fu in state.get("proposed_followups", []):
            if approved_fu_ids is not None and fu.id not in approved_fu_ids:
                continue
            booking_ok = fu.id in confirm_booking_ids
            updated_fu = fu.model_copy(
                update={
                    "approved_by_doctor": True,
                    "booking_confirmed": booking_ok,
                    "status": "confirmed" if booking_ok else "pending",
                    "updated_at": now_iso,
                }
            )
            self.store.upsert_followup(updated_fu)
            persisted_followups.append(updated_fu)

        memo = state["proposed_memo"]
        edited = False
        if req.memo_edits is not None:
            edits = req.memo_edits
            extracted_memo = state["extraction"].memo.model_copy(
                update={
                    k: v
                    for k, v in {
                        "patient_symptoms": edits.patient_symptoms,
                        "doctor_observations": edits.doctor_observations,
                        "diagnosis": edits.diagnosis,
                        "medication_instructions": edits.medication_instructions,
                        "tests_and_care": edits.tests_and_care,
                        "followup_requirements": edits.followup_requirements,
                        "warnings": edits.warnings,
                    }.items()
                    if v is not None
                }
            )
            formatted = self.memo_agent.format_memo_text(extracted_memo)
            isl_text, isl_glosses = self.memo_agent.build_accessible_isl(extracted_memo)
            edited = True
            memo = memo.model_copy(
                update={
                    "patient_symptoms": extracted_memo.patient_symptoms,
                    "doctor_observations": extracted_memo.doctor_observations,
                    "diagnosis": extracted_memo.diagnosis,
                    "medication_instructions": extracted_memo.medication_instructions,
                    "tests_and_care": extracted_memo.tests_and_care,
                    "followup_requirements": extracted_memo.followup_requirements,
                    "warnings": extracted_memo.warnings,
                    "formatted_text": formatted,
                    "accessible_isl_text": isl_text,
                    "isl_glosses": isl_glosses,
                }
            )

        approved_memo = memo.model_copy(
            update={
                "approved_by_doctor": True,
                "edited_by_doctor": edited,
                "updated_at": now_iso,
            }
        )
        self.store.upsert_memo(approved_memo)

        rag_indexed = 0
        if req.index_in_rag:
            rag_indexed = self.rag.index_approved_memo_and_followups(
                memo=approved_memo,
                followups=persisted_followups,
            )

        return {
            "proposed_reminders": persisted_reminders,
            "proposed_followups": persisted_followups,
            "proposed_memo": approved_memo,
            "approved_status": "approved",
            "indexed_rag_count": rag_indexed,
            "trace_events": self._trace(
                "persist_approved",
                approved=True,
                reminders=len(persisted_reminders),
                followups=len(persisted_followups),
                rag_indexed=rag_indexed,
            ),
        }

    def _node_activate_schedules(self, state: ConsultationGraphState) -> dict[str, Any]:
        if state.get("approved_status") != "approved":
            return {
                "activated_reminder_ids": [],
                "trace_events": self._trace("activate_schedules", activated=0),
            }
        activated: list[str] = []
        for rem in state.get("proposed_reminders", []):
            if rem.approved_by_doctor and rem.status == "active" and not rem.negated and not rem.needs_confirmation:
                job_id = self.scheduler.schedule_reminder(rem)
                if job_id:
                    activated.append(rem.id)

        req = state.get("approval_request")
        if req and req.schedule_synthetic_test_reminder:
            syn = self.trigger_synthetic_test_reminder(
                patient_id=state["patient_id"],
                doctor_id=state["doctor_id"],
                consultation_id=state["consultation_id"],
                delay_seconds=req.synthetic_test_delay_seconds,
                run_id=state["run_id"],
            )
            activated.append(syn.id)

        return {
            "activated_reminder_ids": activated,
            "trace_events": self._trace("activate_schedules", activated=len(activated)),
        }

    @staticmethod
    def _to_extracted_reminder(rem: ReminderRecord, time_of_day: str):
        from cedalion.agents.schemas import ExtractedReminder

        return ExtractedReminder(
            category=rem.category,
            title=rem.title,
            medication_name=rem.medication_name,
            dose=rem.dose,
            unit=rem.unit,
            frequency=rem.frequency,
            schedule_kind=rem.schedule_kind,
            time_of_day=time_of_day,
            interval_hours=rem.interval_hours,
            duration_days=rem.duration_days,
            negated=rem.negated,
            source_segment_ids=rem.source_segment_ids,
        )

    # ------------------------------------------------------------------
    # Public Service API
    # ------------------------------------------------------------------

    def process_consultation(
        self,
        request: ProcessConsultationRequest,
        *,
        user: AuthContext | None = None,
    ) -> AgentRunRecord:
        if user and user.auth_mode != "disabled":
            if user.role not in {"doctor", "clinician", "admin"} and user.uid != request.patient_id:
                raise AuthorizationError("Not authorized to process consultations for this patient.")

        t0 = time.perf_counter()
        content_hash = self.compute_content_hash(
            patient_id=request.patient_id,
            consultation_id=request.consultation_id,
            transcript_version=request.transcript_version,
            segments=request.segments,
        )

        # Idempotent replay if exact run already awaiting_approval or approved
        existing = self.store.get_latest_run_by_hash(
            patient_id=request.patient_id,
            consultation_id=request.consultation_id,
            transcript_version=request.transcript_version,
            content_hash=content_hash,
        )
        if existing is not None and existing.status in {"awaiting_approval", "approved"}:
            return existing

        run_id = f"run-{uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        initial_state: ConsultationGraphState = {
            "run_id": run_id,
            "consultation_id": request.consultation_id,
            "patient_id": request.patient_id,
            "doctor_id": request.doctor_id,
            "transcript_version": request.transcript_version,
            "content_hash": content_hash,
            "consultation_timestamp": request.consultation_timestamp or now_iso,
            "timezone_name": request.timezone or self.settings.app_timezone,
            "segments": request.segments,
            "use_rag": request.use_rag,
            "allow_demo_fallback": request.allow_demo_fallback,
            "actor_uid": user.uid if user else "local-dev-user",
            "actor_role": user.role if user else "dev_bypass",
            "actor_auth_mode": user.auth_mode if user else "disabled",
            "trace_events": [],
        }

        config = {"configurable": {"thread_id": run_id}}
        out_state = self._graph.invoke(initial_state, config=config)
        usage: LLMUsageMetrics = out_state.get("usage", LLMUsageMetrics())
        if usage.latency_ms == 0.0:
            usage = usage.model_copy(update={"latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)})

        run = AgentRunRecord(
            run_id=run_id,
            consultation_id=request.consultation_id,
            patient_id=request.patient_id,
            doctor_id=request.doctor_id,
            transcript_version=request.transcript_version,
            content_hash=content_hash,
            status="awaiting_approval",
            rag_skipped=out_state.get("rag_skipped", True),
            rag_hits=out_state.get("rag_hits", []),
            proposed_reminders=out_state.get("proposed_reminders", []),
            proposed_followups=out_state.get("proposed_followups", []),
            proposed_memo=out_state.get("proposed_memo"),
            clarifications=out_state.get("clarifications", []),
            safety_warnings=out_state.get("safety_warnings", []),
            safety_passed=out_state.get("safety_passed", True),
            usage=usage,
            trace_events=out_state.get("trace_events", []),
            created_at=now_iso,
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        self.store.save_run(run)
        return run

    def approve_run(
        self,
        run_id: str,
        approval: ApproveRunRequest,
        *,
        user: AuthContext | None = None,
    ) -> AgentRunRecord:
        if user and user.auth_mode != "disabled" and user.role not in {"doctor", "clinician", "admin"}:
            raise AuthorizationError("Only verified doctors/clinicians may approve agent outputs.")

        run = self.store.get_run(run_id)
        if run is None:
            raise CedalionError(f"Agent run '{run_id}' not found.", error_code="RUN_NOT_FOUND", status_code=404)
        if run.status == "approved":
            return run

        config = {"configurable": {"thread_id": run_id}}
        snapshot = self._graph.get_state(config)
        if snapshot and snapshot.values:
            self._graph.update_state(config, {"approval_request": approval})
            out_state = self._graph.invoke(None, config=config)
        else:
            # Restart recovery: replay persistence + schedule activation cleanly from SQLite snapshot
            recovered_state: ConsultationGraphState = {
                "run_id": run.run_id,
                "consultation_id": run.consultation_id,
                "patient_id": run.patient_id,
                "doctor_id": run.doctor_id,
                "consultation_timestamp": run.created_at,
                "timezone_name": self.settings.app_timezone,
                "extraction": ConsultationExtractionOutput(
                    memo=self._memo_to_extracted(run.proposed_memo) if run.proposed_memo else None
                )
                if run.proposed_memo
                else ConsultationExtractionOutput(),
                "proposed_reminders": run.proposed_reminders,
                "proposed_followups": run.proposed_followups,
                "proposed_memo": run.proposed_memo,
                "approval_request": approval,
                "trace_events": list(run.trace_events),
            }
            step1 = self._node_persist_approved(recovered_state)
            recovered_state.update(step1)  # type: ignore[arg-type]
            step2 = self._node_activate_schedules(recovered_state)
            recovered_state.update(step2)  # type: ignore[arg-type]
            out_state = recovered_state

        updated = run.model_copy(
            update={
                "status": "approved" if approval.approved else "rejected",
                "proposed_reminders": out_state.get("proposed_reminders", run.proposed_reminders),
                "proposed_followups": out_state.get("proposed_followups", run.proposed_followups),
                "proposed_memo": out_state.get("proposed_memo", run.proposed_memo),
                "trace_events": out_state.get("trace_events", run.trace_events),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self.store.save_run(updated)
        return updated

    @staticmethod
    def _memo_to_extracted(memo: MedicalMemoRecord):
        from cedalion.agents.schemas import ExtractedMemo

        return ExtractedMemo(
            patient_symptoms=memo.patient_symptoms,
            doctor_observations=memo.doctor_observations,
            diagnosis=memo.diagnosis,
            medication_instructions=memo.medication_instructions,
            tests_and_care=memo.tests_and_care,
            followup_requirements=memo.followup_requirements,
            warnings=memo.warnings,
            source_segment_ids=memo.source_segment_ids,
        )

    def trigger_synthetic_test_reminder(
        self,
        *,
        patient_id: str,
        doctor_id: str,
        consultation_id: str,
        title: str = "Synthetic Hydration & Medication Check",
        delay_seconds: int = 35,
        run_id: str = "synthetic-test-run",
    ) -> ReminderRecord:
        now_iso = datetime.now(timezone.utc).isoformat()
        rem_id = f"rem-test-{uuid4().hex[:8]}"
        dedupe = hashlib.sha256(f"{patient_id}|{rem_id}".encode("utf-8")).hexdigest()[:24]
        rem = ReminderRecord(
            id=rem_id,
            run_id=run_id,
            consultation_id=consultation_id,
            patient_id=patient_id,
            doctor_id=doctor_id,
            category="hydration",
            title=f"[SYNTHETIC TEST] {title}",
            frequency="one-time synthetic test",
            schedule_kind="one_time",
            timezone=self.settings.app_timezone,
            dedupe_key=dedupe,
            status="active",
            approved_by_doctor=True,
            source_segment_ids=["synthetic-test"],
            created_at=now_iso,
            updated_at=now_iso,
        )
        stored, _ = self.store.upsert_reminder(rem)
        trigger_at = self.scheduler.schedule_synthetic_test_reminder(
            reminder=stored,
            delay_seconds=delay_seconds,
        )
        updated = stored.model_copy(update={"next_trigger_at": trigger_at})
        self.store.upsert_reminder(updated)
        return updated

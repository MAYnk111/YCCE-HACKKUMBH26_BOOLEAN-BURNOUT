"""FastAPI endpoints for Cedalion Smart Reminder, Follow-up, and Medical Memo Agents."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from cedalion.agents.graph import AgentOrchestrator
from cedalion.agents.schemas import (
    AgentHealthResponse,
    AgentRunRecord,
    ApproveRunRequest,
    CheckinRequest,
    FollowupRecord,
    MedicalMemoRecord,
    MemoSearchRequest,
    ProcessConsultationRequest,
    RagHit,
    ReminderRecord,
    SnoozeRequest,
    SyntheticTestReminderRequest,
)
from cedalion.agents.services import FollowupAgent
from cedalion.core.exceptions import AuthorizationError
from cedalion.core.security import AuthContext, get_current_user

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


def get_orchestrator(request: Request) -> AgentOrchestrator:
    return request.app.state.agent_orchestrator


def _authorize_patient_scope(user: AuthContext, patient_id: str | None) -> None:
    if user.auth_mode == "disabled":
        return
    if user.role in {"doctor", "clinician", "admin"}:
        return
    if patient_id and user.uid == patient_id:
        return
    raise AuthorizationError("Access denied for another patient's clinical agent data.")


@router.get("/health", response_model=AgentHealthResponse)
async def agents_health(orch: AgentOrchestrator = Depends(get_orchestrator)) -> AgentHealthResponse:
    return AgentHealthResponse(
        llm_provider=orch.settings.llm_provider,
        llm_model=orch.settings.llm_model,
        llm_configured=orch.settings.has_google_api_key,
        langgraph_ready=True,
        rag_status=orch.rag.status(),
        scheduler_status=orch.scheduler.status(),
        langsmith_status=orch.langsmith_status,
    )


@router.get("/demo", response_class=HTMLResponse, include_in_schema=False)
async def agents_demo_page() -> HTMLResponse:
    html_path = Path(__file__).with_name("demo.html")
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@router.post("/process-consultation", response_model=AgentRunRecord)
async def process_consultation(
    payload: ProcessConsultationRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> AgentRunRecord:
    return await asyncio.to_thread(orch.process_consultation, payload, user=user)


@router.get("/runs/{run_id}", response_model=AgentRunRecord)
async def get_run(
    run_id: str,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> AgentRunRecord:
    run = orch.store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    _authorize_patient_scope(user, run.patient_id)
    return run


@router.post("/runs/{run_id}/approve", response_model=AgentRunRecord)
async def approve_run(
    run_id: str,
    payload: ApproveRunRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> AgentRunRecord:
    return await asyncio.to_thread(orch.approve_run, run_id, payload, user=user)


@router.get("/reminders", response_model=list[ReminderRecord])
async def list_reminders(
    patient_id: str | None = Query(default=None),
    consultation_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    approved_only: bool = Query(default=False),
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> list[ReminderRecord]:
    effective_patient = patient_id
    if user.auth_mode != "disabled" and user.role == "patient":
        if patient_id and patient_id != user.uid:
            raise AuthorizationError("Patients can only list their own reminders.")
        effective_patient = user.uid
    return orch.store.list_reminders(
        patient_id=effective_patient,
        consultation_id=consultation_id,
        status=status,
        approved_only=approved_only,
    )


@router.post("/reminders/test-trigger", response_model=ReminderRecord)
async def trigger_test_reminder(
    payload: SyntheticTestReminderRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> ReminderRecord:
    _authorize_patient_scope(user, payload.patient_id)
    return orch.trigger_synthetic_test_reminder(
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        consultation_id=payload.consultation_id,
        title=payload.title,
        delay_seconds=payload.delay_seconds,
    )


@router.post("/reminders/{reminder_id}/acknowledge", response_model=ReminderRecord)
async def acknowledge_reminder(
    reminder_id: str,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> ReminderRecord:
    rem = orch.store.get_reminder(reminder_id)
    if rem is None:
        raise HTTPException(status_code=404, detail=f"Reminder '{reminder_id}' not found.")
    _authorize_patient_scope(user, rem.patient_id)
    if not rem.approved_by_doctor:
        raise HTTPException(status_code=409, detail="Reminder requires doctor approval before interaction.")
    return orch.scheduler.acknowledge_reminder(rem)


@router.post("/reminders/{reminder_id}/snooze", response_model=ReminderRecord)
async def snooze_reminder(
    reminder_id: str,
    payload: SnoozeRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> ReminderRecord:
    rem = orch.store.get_reminder(reminder_id)
    if rem is None:
        raise HTTPException(status_code=404, detail=f"Reminder '{reminder_id}' not found.")
    _authorize_patient_scope(user, rem.patient_id)
    if not rem.approved_by_doctor:
        raise HTTPException(status_code=409, detail="Reminder requires doctor approval before snoozing.")
    return orch.scheduler.snooze_reminder(rem, payload.minutes)


@router.post("/reminders/{reminder_id}/cancel", response_model=ReminderRecord)
async def cancel_reminder(
    reminder_id: str,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> ReminderRecord:
    rem = orch.store.get_reminder(reminder_id)
    if rem is None:
        raise HTTPException(status_code=404, detail=f"Reminder '{reminder_id}' not found.")
    _authorize_patient_scope(user, rem.patient_id)
    return orch.scheduler.cancel_reminder(rem)


@router.get("/followups", response_model=list[FollowupRecord])
async def list_followups(
    patient_id: str | None = Query(default=None),
    consultation_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    approved_only: bool = Query(default=False),
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> list[FollowupRecord]:
    effective_patient = patient_id
    if user.auth_mode != "disabled" and user.role == "patient":
        if patient_id and patient_id != user.uid:
            raise AuthorizationError("Patients can only list their own follow-ups.")
        effective_patient = user.uid
    return orch.store.list_followups(
        patient_id=effective_patient,
        consultation_id=consultation_id,
        status=status,
        approved_only=approved_only,
    )


@router.post("/followups/{followup_id}/checkin", response_model=FollowupRecord)
async def checkin_followup(
    followup_id: str,
    payload: CheckinRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> FollowupRecord:
    fu = orch.store.get_followup(followup_id)
    if fu is None:
        raise HTTPException(status_code=404, detail=f"Follow-up '{followup_id}' not found.")
    if fu.patient_id != payload.patient_id:
        raise AuthorizationError("Follow-up does not belong to the specified patient.")
    _authorize_patient_scope(user, fu.patient_id)
    if not fu.approved_by_doctor:
        raise HTTPException(status_code=409, detail="Follow-up requires doctor approval before check-in.")
    updated = FollowupAgent.apply_checkin(
        followup=fu,
        progress_status=payload.progress_status,
        notes=payload.notes,
        completed=payload.completed,
    )
    orch.store.upsert_followup(updated)
    return updated


@router.get("/memos", response_model=list[MedicalMemoRecord])
async def list_memos(
    patient_id: str | None = Query(default=None),
    approved_only: bool = Query(default=True),
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> list[MedicalMemoRecord]:
    effective_patient = patient_id
    if user.auth_mode != "disabled" and user.role == "patient":
        if patient_id and patient_id != user.uid:
            raise AuthorizationError("Patients can only access their own medical memos.")
        effective_patient = user.uid
    return orch.store.list_memos(patient_id=effective_patient, approved_only=approved_only)


@router.post("/memos/search", response_model=list[RagHit])
async def search_memos(
    payload: MemoSearchRequest,
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> list[RagHit]:
    return orch.rag.search(
        patient_id=payload.patient_id,
        query=payload.query,
        top_k=payload.top_k,
        user=user,
    )


@router.get("/notifications")
async def list_notifications(
    patient_id: str | None = Query(default=None),
    orch: AgentOrchestrator = Depends(get_orchestrator),
    user: AuthContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    effective_patient = patient_id
    if user.auth_mode != "disabled" and user.role == "patient":
        if patient_id and patient_id != user.uid:
            raise AuthorizationError("Patients can only view their own notifications.")
        effective_patient = user.uid
    return orch.store.list_notifications(patient_id=effective_patient)

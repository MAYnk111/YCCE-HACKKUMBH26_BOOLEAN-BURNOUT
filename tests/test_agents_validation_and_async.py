"""Regression tests for /api/v1/agents/process-consultation validation and non-blocking execution."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from cedalion.agents.router import router as agents_router
from cedalion.agents.schemas import AgentRunRecord, TranscriptSegment
from cedalion.core.exceptions import register_exception_handlers
from cedalion.core.security import AuthContext, get_current_user


def _build_test_app(mock_orch: MagicMock) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.state.agent_orchestrator = mock_orch
    app.dependency_overrides[get_current_user] = lambda: AuthContext(
        uid="doc-test-1",
        role="doctor",
        auth_mode="disabled",
        authenticated=True,
    )
    app.include_router(agents_router)
    return app


def _dummy_run() -> AgentRunRecord:
    now = "2026-12-29T01:00:00Z"
    return AgentRunRecord(
        run_id="run-1",
        consultation_id="consult-1",
        patient_id="pat-1",
        doctor_id="doc-1",
        content_hash="abc123",
        status="awaiting_approval",
        created_at=now,
        updated_at=now,
    )


def test_long_segment_id_up_to_128_is_accepted() -> None:
    mock_orch = MagicMock()
    mock_orch.process_consultation.return_value = _dummy_run()
    client = TestClient(_build_test_app(mock_orch))

    seg_id = "seg-" + ("a" * 96)  # 100 chars (previously rejected at >64)
    resp = client.post(
        "/api/v1/agents/process-consultation",
        json={
            "consultation_id": "consult-1",
            "patient_id": "pat-1",
            "doctor_id": "doc-1",
            "segments": [
                {
                    "segment_id": seg_id,
                    "speaker": "doctor",
                    "text": "Take paracetamol 500 mg after dinner.",
                    "confirmed": True,
                }
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "awaiting_approval"
    assert mock_orch.process_consultation.called


@pytest.mark.parametrize(
    "payload, expected_field",
    [
        (
            {
                "consultation_id": "consult-1",
                "patient_id": "",
                "doctor_id": "doc-1",
                "segments": [{"segment_id": "s1", "speaker": "doctor", "text": "Hi"}],
            },
            "patient_id",
        ),
        (
            {
                "consultation_id": "consult-1",
                "patient_id": "pat-1",
                "doctor_id": "doc-1",
                "segments": [],
            },
            "segments",
        ),
        (
            {
                "consultation_id": "consult-1",
                "patient_id": "pat-1",
                "doctor_id": "doc-1",
                "segments": [{"segment_id": "s" * 130, "speaker": "doctor", "text": "Hi"}],
            },
            "segment_id",
        ),
        (
            {
                "consultation_id": "consult-1",
                "patient_id": "pat-1",
                "doctor_id": "doc-1",
                "segments": [{"segment_id": "s1", "speaker": "nurse", "text": "Hi"}],
            },
            "speaker",
        ),
    ],
)
def test_invalid_process_consultation_returns_structured_422(
    payload: dict, expected_field: str
) -> None:
    mock_orch = MagicMock()
    client = TestClient(_build_test_app(mock_orch))

    resp = client.post("/api/v1/agents/process-consultation", json=payload)
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "REQUEST_VALIDATION_ERROR"
    errors = body["details"]["errors"]
    assert isinstance(errors, list) and len(errors) >= 1
    assert any(expected_field in ".".join(str(x) for x in err.get("loc", [])) for err in errors)
    assert not mock_orch.process_consultation.called


def test_transcript_segment_max_length_is_128() -> None:
    seg = TranscriptSegment(segment_id="x" * 128, speaker="patient", text="Fever")
    assert len(seg.segment_id) == 128


def test_process_consultation_runs_in_threadpool(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real_to_thread = asyncio.to_thread

    async def _spy_to_thread(func, *args, **kwargs):
        calls.append(getattr(func, "__name__", str(func)))
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr("cedalion.agents.router.asyncio.to_thread", _spy_to_thread)

    mock_orch = MagicMock()
    mock_orch.process_consultation.__name__ = "process_consultation"
    mock_orch.process_consultation.return_value = _dummy_run()
    client = TestClient(_build_test_app(mock_orch))

    resp = client.post(
        "/api/v1/agents/process-consultation",
        json={
            "consultation_id": "consult-1",
            "patient_id": "pat-1",
            "doctor_id": "doc-1",
            "segments": [{"segment_id": "s1", "speaker": "doctor", "text": "Rest well."}],
        },
    )
    assert resp.status_code == 200
    assert calls == ["process_consultation"]


def test_reminders_and_followups_filter_by_consultation_id(tmp_path) -> None:
    from cedalion.agents.schemas import FollowupRecord, ReminderRecord
    from cedalion.agents.storage import AgentsSQLiteStore

    store = AgentsSQLiteStore(tmp_path / "agents.db")
    now = "2026-12-29T06:00:00Z"
    for cid in ("call-old", "call-new"):
        store.upsert_reminder(
            ReminderRecord(
                id=f"rem-{cid}",
                run_id=f"run-{cid}",
                consultation_id=cid,
                patient_id="pat-1",
                doctor_id="doc-1",
                category="medication",
                title=f"Paracetamol ({cid})",
                dedupe_key=f"dedupe-{cid}",
                approved_by_doctor=True,
                created_at=now,
                updated_at=now,
            )
        )
        store.upsert_followup(
            FollowupRecord(
                id=f"fu-{cid}",
                run_id=f"run-{cid}",
                consultation_id=cid,
                patient_id="pat-1",
                doctor_id="doc-1",
                purpose=f"Checkup ({cid})",
                approved_by_doctor=True,
                created_at=now,
                updated_at=now,
            )
        )

    mock_orch = MagicMock()
    mock_orch.store = store
    client = TestClient(_build_test_app(mock_orch))

    # Scoped to current call returns ONLY call-new
    r_new = client.get("/api/v1/agents/reminders?patient_id=pat-1&consultation_id=call-new&approved_only=true")
    assert r_new.status_code == 200
    assert [x["id"] for x in r_new.json()] == ["rem-call-new"]

    f_new = client.get("/api/v1/agents/followups?patient_id=pat-1&consultation_id=call-new&approved_only=true")
    assert f_new.status_code == 200
    assert [x["id"] for x in f_new.json()] == ["fu-call-new"]

    # Historical unfiltered query (Care Board) preserves BOTH consultations
    r_all = client.get("/api/v1/agents/reminders?patient_id=pat-1&approved_only=true")
    assert {x["id"] for x in r_all.json()} == {"rem-call-old", "rem-call-new"}

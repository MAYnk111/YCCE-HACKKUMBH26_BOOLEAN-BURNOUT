"""Tests for AI Patient Assistant consultation engine, medical memory, memo generation & call scheduling."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from cedalion.agents.ai_assistant import (
    AIAssistantStore,
    AIPatientAssistantEngine,
    detect_emergency_flags,
)


def test_emergency_detection() -> None:
    assert "chest_pain" in detect_emergency_flags("I have chest pain right now")
    assert "breathing" in detect_emergency_flags("I cannot breathe properly")
    assert detect_emergency_flags("I have a mild fever today") == []


def test_full_intake_memory_isolation_memo_and_calls(tmp_path: Path) -> None:
    store = AIAssistantStore(db_path=tmp_path / "test_ai.db")
    engine = AIPatientAssistantEngine(store=store)

    # Seed doctor-confirmed allergy for p1 and unrelated data for p2
    store.add_memory(
        patient_id="p1",
        category="allergy",
        content="Penicillin allergy confirmed by Dr. Sharma",
        source_status="doctor_confirmed",
    )
    store.add_memory(
        patient_id="p2",
        category="medication",
        content="Patient p2 takes metformin",
        source_status="doctor_confirmed",
    )

    # Verify strict patient isolation
    p1_mem = store.retrieve_relevant_memories("p1", "penicillin metformin")
    assert len(p1_mem) == 1
    assert p1_mem[0]["patient_id"] == "p1"
    assert p1_mem[0]["source_status"] == "doctor_confirmed"

    async def _run() -> None:
        sess = store.create_session(patient_id="p1", consent_mic=True, consent_cam=True)
        sid = sess["session_id"]

        # Sign turn
        t1 = await engine.process_patient_turn(
            sid,
            text="I have a fever and a headache today.",
            input_mode="sign",
            source_keywords=["FEVER", "HEADACHE", "TODAY"],
        )
        assert t1["emergency_alert"] is False
        assert "fever" in t1["slots"]["symptoms"]
        assert t1["slots"]["duration"] == "today"
        assert t1["stage"] == "severity"

        # Speech turn
        t2 = await engine.process_patient_turn(sid, text="It feels moderate.", input_mode="speech")
        assert t2["slots"]["severity"] == "moderate"
        assert t2["stage"] == "associated_symptoms"

        # Text turn
        t3 = await engine.process_patient_turn(sid, text="No cough or vomiting.", input_mode="text")
        assert t3["stage"] == "medical_history"

        # History turn
        t4 = await engine.process_patient_turn(sid, text="I have a penicillin allergy.", input_mode="text")
        assert t4["stage"] == "confirmation"

        # Confirm turn
        t5 = await engine.process_patient_turn(sid, text="Yes, that is correct.", input_mode="text")
        assert t5["slots"]["confirmed"] is True

        # Generate structured memo
        memo = engine.generate_memo(sid)
        assert memo["ai_generated"] is True
        assert memo["prescriptions_created"] is False
        assert memo["doctor_review_status"] == "pending_patient_review"
        assert len(memo["important_medical_history"]["doctor_confirmed"]) == 1
        assert memo["answers_collected"][0]["source_keywords"] == ["FEVER", "HEADACHE", "TODAY"]

        # Submit for doctor review
        submitted = store.submit_memo_for_doctor_review(memo["memo_id"])
        assert submitted is not None
        assert submitted["doctor_review_status"] == "submitted_for_doctor_review"

        # Emergency turn in a second session
        sess2 = store.create_session(patient_id="p1")
        em = await engine.process_patient_turn(
            sess2["session_id"],
            text="I have severe chest pain and cannot breathe",
            input_mode="text",
        )
        assert em["emergency_alert"] is True
        assert em["stage"] == "emergency_alert"
        assert "112" in em["reply"]

    asyncio.run(_run())

    # Scheduled AI calls require explicit patient approval
    with pytest.raises(ValueError):
        store.schedule_call(
            patient_id="p1",
            scheduled_at="2026-12-30T10:00:00Z",
            purpose="Check-in",
            patient_approved=False,
        )

    call = store.schedule_call(
        patient_id="p1",
        scheduled_at="2026-12-30T10:00:00Z",
        purpose="Fever follow-up",
        patient_approved=True,
    )
    assert call["lock_screen_title"] == "Cedalion AI Check-in Call"
    assert "fever" not in call["lock_screen_title"].lower()

    missed1 = store.update_call_status(call["call_id"], "missed")
    assert missed1 is not None and missed1["retry_count"] == 1
    missed2 = store.update_call_status(call["call_id"], "missed")
    assert missed2 is not None and missed2["retry_count"] == 2
    missed3 = store.update_call_status(call["call_id"], "missed")
    assert missed3 is not None and missed3["retry_count"] == 2

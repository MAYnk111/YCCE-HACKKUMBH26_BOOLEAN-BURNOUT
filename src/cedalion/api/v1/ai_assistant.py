"""REST API and UI routes for the separate AI Patient Assistant video consultation mode."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user

router = APIRouter(prefix="/assistant", tags=["ai-patient-assistant"])

_engine_singleton: Any = None


def _get_engine() -> Any:
    global _engine_singleton
    if _engine_singleton is None:
        from cedalion.agents.ai_assistant import AIPatientAssistantEngine

        _engine_singleton = AIPatientAssistantEngine()
    return _engine_singleton


class StartAISessionRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    session_id: str | None = Field(default=None, max_length=64)
    consent_mic: bool = Field(default=False)
    consent_cam: bool = Field(default=False)


class AIMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    input_mode: str = Field(default="text", pattern="^(text|speech|sign)$")
    source_keywords: list[str] = Field(default_factory=list, max_length=40)
    use_llm: bool = Field(default=False)


class AddMemoryRequest(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=1500)
    source_status: str = Field(default="patient_reported", pattern="^(patient_reported|doctor_confirmed)$")
    consultation_id: str | None = Field(default=None, max_length=64)


class ScheduleAICallRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=128)
    scheduled_at: str = Field(min_length=4, max_length=64)
    purpose: str = Field(min_length=2, max_length=200)
    patient_approved: bool = Field(default=True)
    linked_followup_id: str | None = Field(default=None, max_length=64)


class UpdateCallStatusRequest(BaseModel):
    status: str = Field(pattern="^(scheduled|answered|declined|missed|completed|cancelled)$")


@router.get("/ui", response_class=HTMLResponse, summary="Serve separate AI Patient Assistant video consultation UI")
async def ai_assistant_ui() -> HTMLResponse:
    path = Path(__file__).resolve().parents[2] / "signkit" / "ai_assistant.html"
    return HTMLResponse(path.read_text(encoding="utf-8"))


@router.get("/llm-status", summary="Inspect Qwen2.5-3B-Instruct local and Gemini fallback readiness")
async def ai_llm_status() -> dict[str, Any]:
    from cedalion.agents.config import AgentSettings
    from cedalion.language.context_sentence_composer import _QWEN_CACHE_MODEL

    settings = AgentSettings()
    qwen_dir = settings.qwen_model_path
    return {
        "primary_provider": "qwen_local",
        "qwen_model_name": qwen_dir.name,
        "qwen_weights_present": qwen_dir.is_dir(),
        "qwen_loaded": str(qwen_dir) in _QWEN_CACHE_MODEL,
        "fallback_provider": "gemini",
        "gemini_model": settings.llm_model,
        "gemini_configured": bool(settings.google_api_key),
    }


class ResponseToISLRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    avatar_id: str = Field(default="ybot", pattern="^(ybot|xbot)$")
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)


def _build_isl_response_payload(
    container: AppContainer,
    text: str,
    *,
    avatar_id: str = "ybot",
    speed: float = 0.12,
    pause_ms: int = 600,
) -> dict[str, Any]:
    """Reusable hybrid response-to-ISL planner: word sign when available, otherwise A-Z fingerspelling."""
    return container.signkit_adapter.build_hybrid_isl_plan(
        text,
        avatar_id=avatar_id,
        speed=speed,
        word_pause_ms=pause_ms,
        letter_pause_ms=220,
    )


@router.get("/isl-24-manifest", summary="Return honest 24-keyword sign_ds ISL animation validation manifest")
async def get_isl_24_manifest(
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    import json

    manifest_path = Path(__file__).resolve().parents[2] / "signkit" / "sign_ds_24_manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    words_loaded = sorted(container.signkit_adapter.registry.word_animations.keys())
    keywords = data.get("keywords") or []
    verified_count = sum(1 for k in keywords if k.get("isl_verified") is True)
    available_on_disk = sum(1 for k in keywords if str(k.get("keyword", "")).upper() in words_loaded)
    return {
        **data,
        "summary": {
            "total_keywords": len(keywords),
            "signkit_words_loaded": words_loaded,
            "available_word_animations_for_24": available_on_disk,
            "verified_isl_count": verified_count,
            "fingerspell_fallback_count": len(keywords) - available_on_disk,
        },
    }


class Isl24TestClipRequest(BaseModel):
    keyword: str = Field(min_length=1, max_length=64)
    avatar_id: str = Field(default="ybot", pattern="^(ybot|xbot)$")
    speed: float = Field(default=0.12, ge=0.05, le=0.50)
    pause_ms: int = Field(default=600, ge=0, le=2000)


@router.post("/isl-24-test-clip", summary="Return real 3D playback plan + source metadata for any of the 24 sign_ds keywords")
async def isl_24_test_clip(
    payload: Isl24TestClipRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    import json

    kw = payload.keyword.strip().lower().replace(" ", "_")
    manifest_path = Path(__file__).resolve().parents[2] / "signkit" / "sign_ds_24_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = next((e for e in (manifest.get("keywords") or []) if e.get("keyword") == kw), None)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Keyword '{kw}' not found in 24-keyword manifest.")
    isl = container.signkit_adapter.build_hybrid_isl_plan(
        kw.upper(),
        avatar_id=payload.avatar_id,
        speed=payload.speed,
        word_pause_ms=payload.pause_ms,
        include_provisional_words=True,
    )
    return {
        "keyword": kw,
        "manifest_entry": entry,
        "isl_plan": isl,
    }


@router.post("/response-to-isl", summary="Convert an AI assistant English response into a Sign-Kit ISL playback plan")
async def response_to_isl_endpoint(
    payload: ResponseToISLRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return _build_isl_response_payload(
        container,
        payload.text,
        avatar_id=payload.avatar_id,
        speed=payload.speed,
        pause_ms=payload.pause_ms,
    )


@router.post("/sessions", summary="Start or resume an AI Patient Assistant intake consultation")
async def start_ai_session(
    payload: StartAISessionRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    sess = _get_engine().store.create_session(
        patient_id=payload.patient_id,
        session_id=payload.session_id,
        consent_mic=payload.consent_mic,
        consent_cam=payload.consent_cam,
    )
    last_a = next((m for m in reversed(sess.get("messages") or []) if m.get("role") == "assistant"), None)
    if last_a:
        isl = _build_isl_response_payload(container, last_a["text"])
        last_a["isl_glosses"] = isl["glosses"]
        last_a["isl_coverage_ratio"] = isl["coverage_ratio"]
        _get_engine().store.save_session_state(sess)
        sess["isl_plan"] = isl
    return sess


@router.get("/sessions/{session_id}", summary="Inspect an AI consultation session")
async def get_ai_session(
    session_id: str,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    sess = _get_engine().store.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="AI consultation session not found.")
    return sess


@router.post("/sessions/{session_id}/message", summary="Send a patient speech, text, or sign message to AI Assistant")
async def send_ai_message(
    session_id: str,
    payload: AIMessageRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        res = await _get_engine().process_patient_turn(
            session_id,
            text=payload.text,
            input_mode=payload.input_mode,
            source_keywords=payload.source_keywords,
            use_llm=payload.use_llm,
        )
        isl = _build_isl_response_payload(container, res["reply"])
        res["isl_plan"] = isl
        # Persist ISL gloss sequence into the shared session transcript for AI Doctor monitor
        sess = _get_engine().store.get_session(session_id)
        if sess and sess.get("messages"):
            for m in reversed(sess["messages"]):
                if m.get("role") == "assistant":
                    m["isl_glosses"] = isl["glosses"]
                    m["isl_coverage_ratio"] = isl["coverage_ratio"]
                    break
            _get_engine().store.save_session_state(sess)
        return res
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/sessions/{session_id}/end-and-memo", summary="End AI consultation and generate structured AI memo")
async def end_ai_session_and_memo(
    session_id: str,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _get_engine().generate_memo(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/memos/{memo_id}/submit", summary="Patient submits reviewed AI memo for doctor review")
async def submit_memo_endpoint(
    memo_id: str,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    memo = _get_engine().store.submit_memo_for_doctor_review(memo_id)
    if memo is None:
        raise HTTPException(status_code=404, detail="AI memo not found.")
    return memo


@router.get("/patients/{patient_id}/memos", summary="List AI-generated memos for a patient")
async def list_patient_memos(
    patient_id: str,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return {"patient_id": patient_id, "memos": _get_engine().store.list_memos(patient_id)}


@router.get("/patients/{patient_id}/memory", summary="Retrieve patient medical memory separated by confirmation source")
async def get_patient_memory(
    patient_id: str,
    query: str = "",
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    store = _get_engine().store
    all_items = store.list_memories(patient_id)
    return {
        "patient_id": patient_id,
        "patient_reported": [m for m in all_items if m["source_status"] == "patient_reported"],
        "doctor_confirmed": [m for m in all_items if m["source_status"] == "doctor_confirmed"],
        "relevant": store.retrieve_relevant_memories(patient_id, query, limit=5) if query else all_items[:5],
    }


@router.post("/patients/{patient_id}/memory", summary="Record a patient-reported or doctor-confirmed memory entry")
async def add_patient_memory(
    patient_id: str,
    payload: AddMemoryRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _get_engine().store.add_memory(
            patient_id=patient_id,
            category=payload.category,
            content=payload.content,
            source_status=payload.source_status,
            consultation_id=payload.consultation_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/calls/schedule", summary="Schedule a patient-approved AI check-in call")
async def schedule_ai_call(
    payload: ScheduleAICallRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _get_engine().store.schedule_call(
            patient_id=payload.patient_id,
            scheduled_at=payload.scheduled_at,
            purpose=payload.purpose,
            patient_approved=payload.patient_approved,
            linked_followup_id=payload.linked_followup_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/patients/{patient_id}/calls", summary="List scheduled and past AI check-in calls")
async def list_ai_calls(
    patient_id: str,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return {"patient_id": patient_id, "calls": _get_engine().store.list_calls(patient_id)}


@router.post("/calls/{call_id}/status", summary="Record answer, decline, missed, or completion status for an AI call")
async def update_ai_call_status(
    call_id: str,
    payload: UpdateCallStatusRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    updated = _get_engine().store.update_call_status(call_id, payload.status)
    if updated is None:
        raise HTTPException(status_code=404, detail="Scheduled AI call not found.")
    return updated

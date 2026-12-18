"""Two-sided Patient <-> Doctor demo UI routes, consultation session REST API, and Judge Demo samples."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.schemas.consultation_live import (
    ConsultationMessageRecord,
    ConsultationRoomStateResponse,
    DoctorResponseBroadcastRequest,
    DoctorSignedBroadcastPayload,
    PatientRecognitionBroadcastRequest,
    PreparedSampleTriggerRequest,
    validate_consultation_id,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/demo", tags=["demo"])


def _service_status_snapshot(container: AppContainer) -> dict[str, Any]:
    return {
        "openhands_slgcn_ready": container.clinical_recognizer.is_ready,
        "mediapipe_ready": container.landmark_processor.is_mediapipe_ready,
        "whisper_stt_ready": container.speech_processor.is_stt_ready,
        "signkit_ready": container.signkit_adapter.is_ready,
        "cedalion_ctc_trained": container.sign_recognizer._model_loaded,  # noqa: SLF001
        "limitations": [
            "CedalionCTCTransformer has 0 trained checkpoints on disk.",
            "OpenHands SL-GCN is an isolated-sign baseline (263 INCLUDE classes, 15-video Electronics test evaluation only).",
            "Clinical vocabulary coverage is incomplete (53/89 clinical glosses uncollected; no continuous clinical validation).",
        ],
    }


def _demo_auth_notice(container: AppContainer) -> str:
    if container.settings.auth_mode == "disabled":
        return "DEMO ONLY: Authentication is disabled (`CEDALION_AUTH_MODE=disabled`). Do not expose on untrusted networks."
    return f"Auth mode: {container.settings.auth_mode}."


def _build_doctor_signed_payload(
    req: DoctorResponseBroadcastRequest,
    container: AppContainer,
) -> DoctorSignedBroadcastPayload:
    t0 = time.perf_counter()
    conv = container.text_to_isl.convert(req.text)
    plan = container.signkit_adapter.build_playback_plan(
        conv.glosses,
        caption_text=conv.high_contrast_caption,
        non_manual_cues=conv.non_manual_cues,
        avatar_id=req.avatar_id,
        speed=req.speed,
        pause_ms=req.pause_ms,
    )
    warnings = list(conv.warnings)
    for w in plan.warnings:
        if w not in warnings:
            warnings.append(w)
    if req.is_prepared_sample:
        warnings.insert(0, "PREPARED DEMO SAMPLE — not live microphone speech.")
    delivery_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return DoctorSignedBroadcastPayload(
        transcript=req.text,
        source_mode=req.source_mode,
        stt_confidence=req.stt_confidence,
        isl_glosses=conv.glosses,
        non_manual_cues=conv.non_manual_cues,
        clinical_slots=conv.clinical_slots,
        playback_plan=plan,
        warnings=warnings,
        delivery_latency_ms=delivery_ms,
    )


def _html_file(filename: str) -> str:
    path = Path(__file__).resolve().parents[2] / "signkit" / filename
    return path.read_text(encoding="utf-8")


@router.get("", response_class=HTMLResponse, summary="Two-sided Cedalion Judge Demo Launcher")
async def demo_launcher(container: AppContainer = Depends(get_container)) -> HTMLResponse:
    st = _service_status_snapshot(container)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Cedalion MED-04 — Two-Sided Hackathon Demo Launcher</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0b0f19; color: #f8fafc; margin: 0; padding: 32px; max-width: 960px; }}
    .card {{ background: #121826; border: 1px solid #2b364d; border-radius: 10px; padding: 20px; margin-bottom: 18px; }}
    h1 {{ color: #38bdf8; margin-top: 0; }}
    .btn {{ display: inline-block; background: #0284c7; color: #fff; padding: 12px 18px; border-radius: 8px; text-decoration: none; font-weight: 700; margin-right: 12px; }}
    .btn.doc {{ background: #0d9488; }}
    .badge {{ display: inline-block; padding: 4px 10px; border-radius: 999px; font-size: 0.85rem; margin-right: 8px; background: #1e293b; border: 1px solid #475569; }}
    .warn {{ background: #451a03; border: 1px solid #f59e0b; color: #fde68a; padding: 12px; border-radius: 8px; font-size: 0.9rem; }}
    input {{ background: #0f172a; color: #fff; border: 1px solid #334155; padding: 8px 12px; border-radius: 6px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Cedalion MED-04 — Two-Way ISL Telehealth Demo</h1>
    <p>Open the Patient and Doctor views side-by-side in two tabs or two machines connected to the same Consultation ID.</p>
    <label>Consultation ID: <input id="cid" value="cedalion-demo-01" /></label>
    <div style="margin-top: 14px;">
      <a id="link-pat" class="btn" href="/api/v1/ai/demo/patient?session=cedalion-demo-01" target="_blank">Open Patient Interface</a>
      <a id="link-doc" class="btn doc" href="/api/v1/ai/demo/doctor?session=cedalion-demo-01" target="_blank">Open Doctor Dashboard</a>
      <a class="btn" style="background:#334155;" href="/api/v1/ai/signkit/player" target="_blank">Legacy Single-Tab Player</a>
    </div>
  </div>
  <div class="card">
    <h3>Live Service &amp; Model Status</h3>
    <span class="badge">OpenHands SL-GCN (Isolated): {"READY" if st["openhands_slgcn_ready"] else "NOT LOADED (lazy on demand)"}</span>
    <span class="badge">MediaPipe Holistic: {"READY" if st["mediapipe_ready"] else "MISSING"}</span>
    <span class="badge">Whisper STT: {"READY" if st["whisper_stt_ready"] else "NOT LOADED (typed fallback active)"}</span>
    <span class="badge">Sign-Kit 3D Avatar: {"READY" if st["signkit_ready"] else "MISSING"}</span>
    <span class="badge">Cedalion CTC Transformer: {"TRAINED" if st["cedalion_ctc_trained"] else "UNTRAINED (0 ckpts)"}</span>
  </div>
  <div class="warn">
    <strong>Honest Research &amp; Security Notice:</strong><br/>
    {_demo_auth_notice(container)}<br/>
    {" | ".join(st["limitations"])}
  </div>
  <script>
    const cid = document.getElementById("cid");
    cid.addEventListener("input", () => {{
      const val = encodeURIComponent(cid.value.trim() || "cedalion-demo-01");
      document.getElementById("link-pat").href = `/api/v1/ai/demo/patient?session=${{val}}`;
      document.getElementById("link-doc").href = `/api/v1/ai/demo/doctor?session=${{val}}`;
    }});
  </script>
</body>
</html>"""
    return HTMLResponse(html)


@router.get("/patient", response_class=HTMLResponse, summary="Serve Patient ISL Telehealth View")
async def demo_patient_page() -> HTMLResponse:
    return HTMLResponse(_html_file("patient.html"))


@router.get("/doctor", response_class=HTMLResponse, summary="Serve Doctor Telehealth Dashboard")
async def demo_doctor_page() -> HTMLResponse:
    return HTMLResponse(_html_file("doctor.html"))


@router.get(
    "/consultation/{consultation_id}/state",
    response_model=ConsultationRoomStateResponse,
    summary="Inspect shared consultation session state and history",
)
async def consultation_state(
    consultation_id: str,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> ConsultationRoomStateResponse:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    pat, doc = container.consultation_hub.role_counts(cid)
    return ConsultationRoomStateResponse(
        consultation_id=cid,
        patient_connected_count=pat,
        doctor_connected_count=doc,
        history=container.consultation_hub.get_history(cid),
        service_status=_service_status_snapshot(container),
        auth_notice=_demo_auth_notice(container),
    )


@router.post(
    "/consultation/{consultation_id}/patient-recognition",
    summary="Broadcast validated patient recognition result into shared consultation room",
)
async def post_patient_recognition(
    consultation_id: str,
    payload: PatientRecognitionBroadcastRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    rec = ConsultationMessageRecord(
        message_id=payload.message_id,
        consultation_id=cid,
        sender_role="patient",
        event_kind="patient_recognition",
        is_prepared_sample=payload.is_prepared_sample,
        sample_label=payload.sample_label,
        payload=payload.model_dump(mode="json"),
    )
    created, stored = await container.consultation_hub.publish_message(rec)
    return {"accepted": True, "deduplicated": not created, "message": stored.model_dump(mode="json")}


@router.post(
    "/consultation/{consultation_id}/doctor-response",
    summary="Convert editable doctor English to ISL + Sign-Kit plan and deliver to Patient",
)
async def post_doctor_response(
    consultation_id: str,
    payload: DoctorResponseBroadcastRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    signed = _build_doctor_signed_payload(payload, container)
    rec = ConsultationMessageRecord(
        message_id=payload.message_id,
        consultation_id=cid,
        sender_role="doctor",
        event_kind="doctor_signed_response",
        is_prepared_sample=payload.is_prepared_sample,
        sample_label=payload.sample_label,
        payload=signed.model_dump(mode="json"),
    )
    created, stored = await container.consultation_hub.publish_message(rec)
    return {"accepted": True, "deduplicated": not created, "message": stored.model_dump(mode="json")}


@router.post(
    "/consultation/{consultation_id}/sample",
    summary="Trigger a clearly labelled Judge Demo prepared scenario (never marked as live inference)",
)
async def post_prepared_sample(
    consultation_id: str,
    payload: PreparedSampleTriggerRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.scenario_id == "doctor_dosage_negation":
        doc_req = DoctorResponseBroadcastRequest(
            message_id=payload.message_id,
            text="Do not take 500 mg tablet for 3 days",
            source_mode="prepared_sample",
            is_prepared_sample=True,
            sample_label="PREPARED SAMPLE — Doctor Dosage & Negation Preservation",
        )
        return await post_doctor_response(cid, doc_req, container=container)

    # Prepared patient sample scenario executed cleanly through real ClinicalRecognitionPipeline safety audit
    sample_catalog: dict[str, tuple[list[str], list[float], str]] = {
        "supported_sick": (["98.sick", "87.Doctor", "3.Medicine"], [0.91, 0.06, 0.03], "PREPARED SAMPLE — Supported Clinical Sign (SICK)"),
        "supported_doctor": (["87.Doctor", "30.Hospital", "3.Medicine"], [0.93, 0.05, 0.02], "PREPARED SAMPLE — Supported Clinical Sign (DOCTOR)"),
        "ambiguous_cold": (["88.cold", "89.warm", "90.cool"], [0.89, 0.08, 0.03], "PREPARED SAMPLE — Semantic Mismatch Clarification (COLD)"),
        "unsupported_laptop": (["56. Laptop", "57. Screen", "59. Television"], [0.98, 0.01, 0.01], "PREPARED SAMPLE — Non-Clinical INCLUDE Sign (LAPTOP)"),
    }
    raw_words, probs, label = sample_catalog[payload.scenario_id]
    helper = ClinicalRecognitionPipeline(
        container.gloss_reconstructor if isinstance(container.gloss_reconstructor, GlossReconstructor) else GlossReconstructor(container.safety_guard),
        predict_fn=lambda a, k: {"top_indices": [0], "top_probs": [1.0]},
        gloss_list=raw_words,
        confidence_high=container.settings.confidence_high,
        confidence_confirm=container.settings.confidence_confirm,
    )
    out = helper.build_output_from_topk(
        top_indices=list(range(len(raw_words))),
        top_probs=probs,
        frames_processed=48,
        valid_hand_frames=42,
    )
    warnings = ["PREPARED DEMO SAMPLE (NOT LIVE CAMERA RECOGNITION)."] + list(out.warnings)
    rec_req = PatientRecognitionBroadcastRequest(
        message_id=payload.message_id,
        recognized_sign=out.recognized_sign,
        raw_label=out.raw_label,
        confidence=out.confidence,
        confidence_level=out.confidence_level,
        clinical_mapping_status=out.clinical_mapping_status,
        top_predictions=[
            {
                "canonical_gloss": c.canonical_gloss,
                "raw_label": c.raw_label,
                "confidence": c.confidence,
                "clinical_status": c.clinical_status,
                "clinical_note": c.clinical_note,
            }
            for c in out.top_predictions
        ],
        clinical_english=out.clinical_english,
        needs_confirmation=out.needs_confirmation,
        clarification_prompt=out.clarification_prompt,
        warnings=warnings,
        latency_ms=0.0,
        frames_processed=0,
        valid_hand_frames=0,
        backend="prepared_demo_sample",
        is_prepared_sample=True,
        sample_label=label,
    )
    return await post_patient_recognition(cid, rec_req, container=container)


@router.post(
    "/consultation/{consultation_id}/reset",
    summary="Clear consultation transcript and broadcast reset to both Patient and Doctor",
)
async def reset_consultation(
    consultation_id: str,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await container.consultation_hub.reset_room(cid)

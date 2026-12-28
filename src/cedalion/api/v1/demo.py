"""Two-sided Patient <-> Doctor demo UI routes, consultation session REST API, and Judge Demo samples."""

from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.model_comparison import INTERNAL_SPLIT_WARNING, extract_video_landmarks_once
from cedalion.signkit.vocabulary_expansion import build_vocabulary_expansion_report
from cedalion.vision.diagnostics import (
    get_mediapipe_landmark_schema,
    inspect_feature_pipeline,
    inspect_landmark_frame,
)
from cedalion.vision.features import frames_to_raw_sequence
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.schemas.consultation_live import (
    ConsultationMessageRecord,
    ConsultationRoomStateResponse,
    DoctorResponseBroadcastRequest,
    DoctorSignedBroadcastPayload,
    PatientPainReportRequest,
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
            "OpenHands SL-GCN is active as an isolated-sign baseline (263 INCLUDE classes, 15-video Electronics evaluation only).",
            "Experimental Phase 4G CTC models (Transformer/BiGRU) remain disabled pending compositional/signer-verified data.",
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
    return container.realtime_bridge.build_doctor_signed_payload(req)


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
    "/assistant/patient",
    response_class=HTMLResponse,
    summary="Serve standalone AI Patient Assistant Demo (Patient Side)",
)
async def demo_assistant_patient_page() -> HTMLResponse:
    return HTMLResponse(_html_file("assistant_patient_demo.html"))


@router.get(
    "/assistant/doctor",
    response_class=HTMLResponse,
    summary="Serve standalone AI Patient Assistant Demo (AI Doctor Side)",
)
async def demo_assistant_doctor_page() -> HTMLResponse:
    return HTMLResponse(_html_file("assistant_doctor_demo.html"))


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

    if not payload.doctor_confirmed:
        raise HTTPException(
            status_code=422,
            detail="Doctor confirmation is required before transmitting recognized speech or clinical text to the patient.",
        )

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
    "/consultation/{consultation_id}/pain-report",
    summary="Confirm and deliver a patient touch-to-report body pain report to the doctor",
)
async def post_patient_pain_report(
    consultation_id: str,
    payload: PatientPainReportRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        stored = await container.realtime_bridge.publish_patient_pain_report(consultation_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"accepted": True, "message": stored.model_dump(mode="json")}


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
    container.realtime_bridge.reset_room(cid)
    return await container.consultation_hub.reset_room(cid)


DEMO_RECOGNITION_SAMPLES: tuple[str, ...] = (
    "HELLO",
    "I AM HAPPY",
    "I AM NOT FEELING WELL",
    "I HAVE A FEVER",
    "THANK YOU",
    "YES",
    "NO",
)


@router.get(
    "/recognition-mode",
    summary="Read temporary Demo Recognition Mode configuration (CEDALION_DEMO_RECOGNITION)",
)
async def get_demo_recognition_mode(
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    """Return whether temporary simulated demo recognition fallback is enabled.

    Purely read-only: never modifies consultation state, transcripts, medical records,
    Smart Memo, or Pain Map. Never emits fabricated confidence scores.
    """
    enabled = bool(container.settings.demo_recognition)
    return {
        "enabled": enabled,
        "env_flag": "CEDALION_DEMO_RECOGNITION",
        "simulated": enabled,
        "badge_label": "SIMULATED DEMO",
        "samples": list(DEMO_RECOGNITION_SAMPLES),
        "persists_to_records": False,
        "notice": (
            "Temporary simulated demo phrases shown only when live ISL recognition "
            "returns 0% confidence or an uncertain result. Never saved to patient records, "
            "consultation history, Smart Memo, or Pain Map."
        ),
    }


@router.get(
    "/consultation/{consultation_id}/live-diagnostics",
    summary="Inspect latest live landmark extraction, FPS, and frame diagnostics for a consultation room",
)
async def consultation_live_diagnostics(
    consultation_id: str,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return container.realtime_bridge.get_live_diagnostics(cid)


class MentoringTestClipRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01")
    clip_id: str = Field(min_length=3, max_length=300)


class DebugSequenceInspectRequest(BaseModel):
    frames: list[LandmarkFrame] = Field(min_length=1, max_length=600)
    window_size: int = Field(default=16, ge=2, le=64)
    frame_sample_index: int = Field(default=-1, ge=-1, le=599)


class DebugReplayRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01")
    frames: list[LandmarkFrame] = Field(min_length=1, max_length=600)
    window_size: int = Field(default=16, ge=2, le=64)
    stride: int = Field(default=8, ge=1, le=32)
    frame_sample_index: int = Field(default=-1, ge=-1, le=599)
    live_predictions: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


@router.get(
    "/mentoring/models-status",
    summary="Mentoring-only inspection of checkpoint readiness and held-out test clip catalog",
)
async def mentoring_models_status(
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    clin_rec = container.ensure_openhands_clinical_recognizer()
    clips = container.model_comparison.list_held_out_test_clips()
    return {
        "mentoring_only": True,
        "protocol_warning": INTERNAL_SPLIT_WARNING,
        "models": container.model_comparison.checkpoint_status_summary(clinical_recognizer=clin_rec),
        "held_out_test_clips": [
            {
                "clip_id": c.clip_id,
                "dataset": c.dataset,
                "label_summary": c.label_summary,
                "ground_truth_glosses": c.ground_truth_glosses,
                "protocol": c.protocol,
            }
            for c in clips
        ],
    }


@router.get(
    "/mentoring/vocabulary-plan",
    summary="Mentoring-only Sign-Kit inventory, licensing audit, rig limits, and 10-category expansion plan",
)
async def mentoring_vocabulary_plan(
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    clinical_manifest = container.settings.data_dir / "clinical_eval" / "phrases_manifest.json"
    if not clinical_manifest.is_file():
        clinical_manifest = Path(__file__).resolve().parents[4] / "data" / "clinical_eval" / "phrases_manifest.json"
    return {
        "mentoring_only": True,
        "signkit_coverage": container.signkit_adapter.coverage_report(clinical_manifest_path=clinical_manifest),
        "expansion_plan": build_vocabulary_expansion_report(),
    }


@router.get(
    "/mentoring/clip-video",
    summary="Stream an allowlisted held-out test clip read-only for Demo A mentoring video preview",
)
async def mentoring_clip_video(
    clip_id: str = Query(..., min_length=3, max_length=300),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> FileResponse:
    clip = container.model_comparison.get_held_out_clip(clip_id)
    if clip is None or not clip.video_path.is_file():
        raise HTTPException(status_code=404, detail=f"Held-out clip '{clip_id}' not found.")
    ext = clip.video_path.suffix.lower()
    media = "video/mp4" if ext == ".mp4" else ("video/quicktime" if ext == ".mov" else "application/octet-stream")
    return FileResponse(clip.video_path, media_type=media, filename=clip.video_path.name)


@router.post(
    "/mentoring/compare-models/video",
    summary="Mentoring-only 3-model comparison on a single patient video upload (experimental models stay isolated)",
)
async def mentoring_compare_video(
    video: UploadFile = File(...),
    session_id: str = Form(default="cedalion-demo-01"),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    raw_bytes = await video.read()
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded video file is empty.")

    mp_model = container.landmark_processor._model_path  # noqa: SLF001
    if not container.landmark_processor.is_mediapipe_ready or mp_model is None:
        raise HTTPException(status_code=503, detail="MediaPipe HolisticLandmarker model bundle is unavailable.")

    suffix = Path(video.filename or "clip.mp4").suffix or ".mp4"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)
        _, raw_seq, valid_hands = extract_video_landmarks_once(tmp_path, mp_model)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Video decoding/extraction failed: {exc}") from exc
    finally:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)

    clin_rec = container.ensure_openhands_clinical_recognizer()
    return container.model_comparison.compare_raw_sequence(
        raw_seq,
        clinical_recognizer=clin_rec,
        session_id=cid,
        input_source=f"uploaded_video:{video.filename or 'webcam_sign.webm'}",
        valid_hand_frames=valid_hands,
    )


@router.post(
    "/mentoring/compare-models/test-clip",
    summary="Mentoring-only 3-model comparison on a held-out labelled test clip (never edits clinical room history)",
)
async def mentoring_compare_test_clip(
    payload: MentoringTestClipRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, object]:
    try:
        cid = validate_consultation_id(payload.session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    clip = container.model_comparison.get_held_out_clip(payload.clip_id)
    if clip is None:
        raise HTTPException(status_code=404, detail=f"Held-out test clip '{payload.clip_id}' not found on disk.")

    mp_model = container.landmark_processor._model_path  # noqa: SLF001
    if not container.landmark_processor.is_mediapipe_ready or mp_model is None:
        raise HTTPException(status_code=503, detail="MediaPipe HolisticLandmarker model bundle is unavailable.")

    try:
        frames, raw_seq, valid_hands = extract_video_landmarks_once(clip.video_path, mp_model)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Held-out test clip extraction failed: {exc}") from exc

    clin_rec = container.ensure_openhands_clinical_recognizer()
    comparison = container.model_comparison.compare_raw_sequence(
        raw_seq,
        clinical_recognizer=clin_rec,
        session_id=cid,
        input_source=clip.clip_id,
        valid_hand_frames=valid_hands,
        ground_truth_glosses=clip.ground_truth_glosses,
        ground_truth_protocol=clip.protocol,
    )
    return comparison


@router.get(
    "/mentoring/debug/schema",
    summary="Authoritative MediaPipe landmark topology and tensor schema for Recognition Debug Mode",
)
def mentoring_debug_schema(_: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    return get_mediapipe_landmark_schema()


@router.post(
    "/mentoring/debug/inspect-sequence",
    summary="Read-only inspection of captured LandmarkFrames and (T,654)/(2,T,27) features",
)
def mentoring_debug_inspect_sequence(
    payload: DebugSequenceInspectRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    raw_seq = frames_to_raw_sequence(payload.frames)
    features = inspect_feature_pipeline(
        raw_seq,
        buffer_depth=len(payload.frames),
        window_size=payload.window_size,
        frame_sample_index=payload.frame_sample_index,
    )
    frame_stats = [
        {
            "frame_index": f.frame_index,
            "timestamp_ms": f.timestamp_ms,
            "counts": diag["counts"],
            "tracking_status": diag["tracking_status"],
            "non_finite_coordinate_count": diag["validity"]["non_finite_coordinate_count"],
        }
        for f in payload.frames
        for diag in [inspect_landmark_frame(f)]
    ]
    return {
        "frame_count": len(payload.frames),
        "features": features,
        "frame_summaries": frame_stats,
        "isolated_from_clinical_history": True,
    }


@router.post(
    "/mentoring/debug/replay",
    summary="Local-only landmark replay through existing streaming & OpenHands pipeline without modifying clinical room history",
)
def mentoring_debug_replay(
    payload: DebugReplayRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        cid = validate_consultation_id(payload.session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    frames = list(payload.frames)
    raw_seq = frames_to_raw_sequence(frames)
    features = inspect_feature_pipeline(
        raw_seq,
        buffer_depth=len(frames),
        window_size=payload.window_size,
        frame_sample_index=payload.frame_sample_index,
    )

    backend, stream_pipe = container.realtime_bridge.create_isolated_debug_pipeline(
        window_size=payload.window_size,
        stride=payload.stride,
    )
    window_events: list[dict[str, Any]] = []
    for fr in frames:
        partials, uncertainties = stream_pipe.push_frames([fr])
        if partials:
            snap = stream_pipe.debug_snapshot()
            for p_evt in partials:
                window_events.append(
                    {
                        "window_id": p_evt.window_id,
                        "timestamp_ms": fr.timestamp_ms,
                        "partial_gloss": p_evt.partial_gloss,
                        "confidence": p_evt.confidence,
                        "is_stable": p_evt.is_stable,
                        "latency_ms": p_evt.inference_latency_ms,
                        "top_predictions": snap.get("top_predictions", []),
                        "stability_progress": snap.get("stability_progress"),
                        "low_or_unknown": bool(p_evt.partial_gloss is None or p_evt.confidence < 0.55),
                        "uncertainty_count": len(uncertainties),
                    }
                )
    finalized = stream_pipe.finalize_utterance()

    full_clip_out: dict[str, Any]
    if backend.model_mode == "mock" or not container.clinical_recognizer.is_ready:
        win_pred = backend.predict_window(raw_seq)
        full_clip_out = {
            "backend": backend.name,
            "recognized_sign": win_pred.gloss,
            "confidence": round(float(win_pred.confidence), 4),
            "top_predictions": [
                {"canonical_gloss": g, "confidence": round(float(c), 4)}
                for g, c in win_pred.top_k[:5]
            ],
            "clinical_english": win_pred.clinical_english,
            "needs_confirmation": win_pred.needs_confirmation,
            "clarification_prompt": win_pred.clarification_prompt,
            "warnings": win_pred.warnings,
            "latency_ms": win_pred.inference_latency_ms,
        }
    else:
        clin_rec = container.ensure_openhands_clinical_recognizer()
        rec_out = clin_rec.recognize_raw_sequence(raw_seq, top_k=5)
        full_clip_out = {
            "backend": "openhands_slgcn_isolated",
            "recognized_sign": rec_out.recognized_sign,
            "raw_label": rec_out.raw_label,
            "confidence": rec_out.confidence,
            "confidence_level": rec_out.confidence_level.value,
            "clinical_mapping_status": rec_out.clinical_mapping_status,
            "top_predictions": [
                {
                    "canonical_gloss": c.canonical_gloss,
                    "raw_label": c.raw_label,
                    "confidence": c.confidence,
                    "clinical_status": c.clinical_status,
                    "clinical_note": c.clinical_note,
                }
                for c in rec_out.top_predictions[:5]
            ],
            "clinical_english": rec_out.clinical_english,
            "needs_confirmation": rec_out.needs_confirmation,
            "clarification_prompt": rec_out.clarification_prompt,
            "warnings": rec_out.warnings,
            "latency_ms": rec_out.latency_ms,
        }

    live_glosses = [str(item.get("raw_gloss") or item.get("partial_gloss") or "") for item in payload.live_predictions if item]
    replay_glosses = [str(w.get("partial_gloss") or "") for w in window_events]
    exact_parity = bool(live_glosses) and (live_glosses == replay_glosses)

    frame_summaries = [
        {
            "frame_index": f.frame_index,
            "timestamp_ms": f.timestamp_ms,
            "completeness_pct": diag["counts"]["completeness_pct"],
            "missing_left_hand": diag["counts"]["missing_left_hand"],
            "missing_right_hand": diag["counts"]["missing_right_hand"],
            "non_finite_coordinate_count": diag["validity"]["non_finite_coordinate_count"],
        }
        for f in frames
        for diag in [inspect_landmark_frame(f)]
    ]

    return {
        "session_id": cid,
        "isolated_from_clinical_history": True,
        "persisted_to_disk": False,
        "calibration_note": "Model confidence values are uncalibrated OpenHands SL-GCN softmax scores (not calibrated probabilities or clinical certainty).",
        "frame_count": len(frames),
        "full_sequence_prediction": full_clip_out,
        "streaming_replay": {
            "window_size": payload.window_size,
            "stride": payload.stride,
            "windows": window_events,
            "finalized": finalized.model_dump(mode="json"),
        },
        "live_vs_replay": {
            "live_window_glosses": live_glosses,
            "replay_window_glosses": replay_glosses,
            "exact_window_parity": exact_parity if live_glosses else None,
        },
        "features": features,
        "frame_summaries": frame_summaries,
    }

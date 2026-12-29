"""Patient sign recognition endpoints integrating OpenHands SL-GCN with clinical safety NLP."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

import cv2
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from cedalion.api.deps import AppContainer, get_container
from cedalion.core.security import AuthContext, get_current_user
from cedalion.ml.clinical_recognition import ClinicalRecognitionOutput
from cedalion.schemas.common import ConfidenceLevel
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import frames_to_raw_sequence

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/recognize", tags=["recognition"])


class RecognizeLandmarksRequest(BaseModel):
    frames: list[LandmarkFrame] = Field(min_length=1, max_length=1500)
    non_manual_cues: list[str] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=20)


class CandidatePredictionSchema(BaseModel):
    canonical_gloss: str
    raw_label: str
    confidence: float = Field(ge=0.0, le=1.0)
    clinical_status: str
    clinical_note: str


class ClinicalRecognizeResponse(BaseModel):
    recognized_sign: str | None = None
    raw_label: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel
    clinical_mapping_status: str
    top_predictions: list[CandidatePredictionSchema] = Field(default_factory=list)
    gloss_sequence: list[GlossToken] = Field(default_factory=list)
    clinical_english: str = ""
    sov_frame: dict[str, Any] = Field(default_factory=dict)
    needs_confirmation: bool = True
    clarification_prompt: str | None = None
    warnings: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0
    frames_processed: int = 0
    valid_hand_frames: int = 0
    backend: str = "openhands_slgcn"
    model_ready: bool = False


def _to_response(res: ClinicalRecognitionOutput, *, model_ready: bool) -> ClinicalRecognizeResponse:
    return ClinicalRecognizeResponse(
        recognized_sign=res.recognized_sign,
        raw_label=res.raw_label,
        confidence=res.confidence,
        confidence_level=res.confidence_level,
        clinical_mapping_status=res.clinical_mapping_status,
        top_predictions=[
            CandidatePredictionSchema(
                canonical_gloss=c.canonical_gloss,
                raw_label=c.raw_label,
                confidence=c.confidence,
                clinical_status=c.clinical_status,
                clinical_note=c.clinical_note,
            )
            for c in res.top_predictions
        ],
        gloss_sequence=res.gloss_sequence,
        clinical_english=res.clinical_english,
        sov_frame=res.sov_frame,
        needs_confirmation=res.needs_confirmation,
        clarification_prompt=res.clarification_prompt,
        warnings=res.warnings,
        latency_ms=res.latency_ms,
        frames_processed=res.frames_processed,
        valid_hand_frames=res.valid_hand_frames,
        backend=res.backend,
        model_ready=model_ready,
    )


@router.post(
    "/landmarks",
    response_model=ClinicalRecognizeResponse,
    summary="Recognize isolated patient ISL sign landmarks with clinical vocabulary safety",
)
async def recognize_landmarks(
    payload: RecognizeLandmarksRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> ClinicalRecognizeResponse:
    if not container.clinical_recognizer.is_ready:
        container.ensure_openhands_clinical_recognizer()
    try:
        out = container.clinical_recognizer.recognize_frames(
            payload.frames,
            non_manual_cues=payload.non_manual_cues or None,
            top_k=payload.top_k,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Clinical landmark recognition failed cleanly: %s", exc)
        raise HTTPException(status_code=503, detail=f"Sign recognition execution failed: {exc}") from exc
    return _to_response(out, model_ready=container.clinical_recognizer.is_ready)


@router.post("/body-pointing/detect")
async def detect_body_pointing_endpoint(frame: LandmarkFrame) -> dict[str, object]:
    """Detect pointed body region and sensory prompt from a MediaPipe Holistic LandmarkFrame."""
    from dataclasses import asdict
    from cedalion.vision.body_pointing import detect_body_pointing

    return asdict(detect_body_pointing(frame))


@router.post("/clinical-message/compose")
async def compose_clinical_message_endpoint(payload: dict[str, object]) -> dict[str, object]:
    """Combine ISL glosses, body pointing, 3D selection, and sensory confirmation into clinical English."""
    from dataclasses import asdict
    from cedalion.language.clinical_composer import compose_clinical_message

    msg = compose_clinical_message(
        recognised_glosses=list(payload.get("recognised_glosses") or []),  # type: ignore[arg-type]
        reconstructed_english=str(payload.get("reconstructed_english") or ""),
        detected_body_part=payload.get("detected_body_part"),  # type: ignore[arg-type]
        side=str(payload.get("side") or "unknown"),  # type: ignore[arg-type]
        selected_3d_location=payload.get("selected_3d_location"),  # type: ignore[arg-type]
        symptom_category=payload.get("symptom_category"),  # type: ignore[arg-type]
        sensory_category=payload.get("sensory_category"),  # type: ignore[arg-type]
        patient_confirmed=bool(payload.get("patient_confirmed", False)),
        confidence=float(payload.get("confidence") or 0.0),  # type: ignore[arg-type]
    )
    return asdict(msg)


@router.get("/isl-t5-status")
async def isl_t5_status_endpoint() -> dict[str, object]:
    """Return live availability of the experimental iSign T5-Small Motion model."""
    from cedalion.ml.isl_t5_adapter import ISLT5SubprocessRunner

    runner = ISLT5SubprocessRunner()
    return {
        "available": runner.is_available,
        "model_name": "iSign T5-Small Motion (Experimental)" if runner.is_available else "iSign T5-Small Motion (Unavailable)",
        "experimental": True,
    }


@router.post("/isl-t5-translate")
async def isl_t5_translate_endpoint(payload: dict[str, object]) -> dict[str, object]:
    """Experimental iSign T5-Small Motion translation routed through clinical_composer."""
    from dataclasses import asdict
    from cedalion.language.clinical_composer import compose_clinical_message
    from cedalion.ml.isl_t5_adapter import ISLT5SubprocessRunner

    raw_frames = payload.get("frames") or []
    frames = [LandmarkFrame.model_validate(f) for f in raw_frames]  # type: ignore[union-attr]
    runner = ISLT5SubprocessRunner()
    t5_res = runner.translate_frames(frames)

    msg = compose_clinical_message(
        reconstructed_english=t5_res.generated_english,
        detected_body_part=payload.get("detected_body_part"),  # type: ignore[arg-type]
        side=str(payload.get("side") or "unknown"),  # type: ignore[arg-type]
        selected_3d_location=payload.get("selected_3d_location"),  # type: ignore[arg-type]
        symptom_category=payload.get("symptom_category"),  # type: ignore[arg-type]
        sensory_category=payload.get("sensory_category"),  # type: ignore[arg-type]
        patient_confirmed=bool(payload.get("patient_confirmed", False)),
        confidence=0.40 if t5_res.generated_english else 0.0,
    )
    return {
        "experimental": True,
        "t5_result": asdict(t5_res),
        "clinical_message": asdict(msg),
    }


@router.post(
    "/video",
    response_model=ClinicalRecognizeResponse,
    summary="Decode patient ISL video/webcam clip -> MediaPipe Holistic -> OpenHands SL-GCN -> clinical English",
)
async def recognize_video(
    video: UploadFile = File(...),
    non_manual_cues: str = Form(default=""),
    top_k: int = Form(default=5),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> ClinicalRecognizeResponse:
    raw_bytes = await video.read()
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded video file is empty.")

    if not container.landmark_processor.is_mediapipe_ready or container.landmark_processor._model_path is None:  # noqa: SLF001
        raise HTTPException(status_code=503, detail="MediaPipe HolisticLandmarker model bundle is not available on server.")

    if not container.clinical_recognizer.is_ready:
        container.ensure_openhands_clinical_recognizer()

    suffix = Path(video.filename or "clip.mp4").suffix or ".mp4"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)

        cap = cv2.VideoCapture(str(tmp_path))
        if not cap.isOpened():
            cap.release()
            raise HTTPException(status_code=422, detail="Uploaded video could not be decoded by OpenCV.")

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        if fps <= 1.0 or fps > 240.0:
            fps = 25.0
        frames: list[LandmarkFrame] = []
        with MediaPipeHolisticExtractor(container.landmark_processor._model_path, video_mode=False) as extractor:  # noqa: SLF001
            idx = 0
            while len(frames) < 600:
                ok, bgr = cap.read()
                if not ok:
                    break
                ts_ms = int(round((idx * 1000.0) / fps))
                frames.append(extractor.process_bgr_frame(bgr, frame_index=idx, timestamp_ms=ts_ms))
                idx += 1
        cap.release()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Video landmark extraction failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Video extraction unavailable: {exc}") from exc
    finally:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)

    if not frames:
        raise HTTPException(status_code=422, detail="Uploaded video contained zero decodable frames.")

    cues = [c.strip() for c in non_manual_cues.split(",") if c.strip()] or None
    seq = frames_to_raw_sequence(frames)
    try:
        out = container.clinical_recognizer.recognize_raw_sequence(
            seq,
            non_manual_cues=cues,
            top_k=max(1, min(top_k, 20)),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Sign recognition execution failed: {exc}") from exc

    return _to_response(out, model_ready=container.clinical_recognizer.is_ready)


@router.post("/body-pointing/detect")
async def detect_body_pointing_endpoint(frame: LandmarkFrame) -> dict[str, object]:
    """Detect pointed body region and sensory prompt from a MediaPipe Holistic LandmarkFrame."""
    from dataclasses import asdict
    from cedalion.vision.body_pointing import detect_body_pointing

    return asdict(detect_body_pointing(frame))


@router.post("/clinical-message/compose")
async def compose_clinical_message_endpoint(payload: dict[str, object]) -> dict[str, object]:
    """Combine ISL glosses, body pointing, 3D selection, and sensory confirmation into clinical English."""
    from dataclasses import asdict
    from cedalion.language.clinical_composer import compose_clinical_message

    msg = compose_clinical_message(
        recognised_glosses=list(payload.get("recognised_glosses") or []),  # type: ignore[arg-type]
        reconstructed_english=str(payload.get("reconstructed_english") or ""),
        detected_body_part=payload.get("detected_body_part"),  # type: ignore[arg-type]
        side=str(payload.get("side") or "unknown"),  # type: ignore[arg-type]
        selected_3d_location=payload.get("selected_3d_location"),  # type: ignore[arg-type]
        symptom_category=payload.get("symptom_category"),  # type: ignore[arg-type]
        sensory_category=payload.get("sensory_category"),  # type: ignore[arg-type]
        patient_confirmed=bool(payload.get("patient_confirmed", False)),
        confidence=float(payload.get("confidence") or 0.0),  # type: ignore[arg-type]
    )
    return asdict(msg)


@router.get("/isl-t5-status")
async def isl_t5_status_endpoint() -> dict[str, object]:
    """Return live availability of the experimental iSign T5-Small Motion model."""
    from cedalion.ml.isl_t5_adapter import ISLT5SubprocessRunner

    runner = ISLT5SubprocessRunner()
    return {
        "available": runner.is_available,
        "model_name": "iSign T5-Small Motion (Experimental)" if runner.is_available else "iSign T5-Small Motion (Unavailable)",
        "experimental": True,
    }


@router.post("/isl-t5-translate")
async def isl_t5_translate_endpoint(payload: dict[str, object]) -> dict[str, object]:
    """Experimental iSign T5-Small Motion translation routed through clinical_composer."""
    from dataclasses import asdict
    from cedalion.language.clinical_composer import compose_clinical_message
    from cedalion.ml.isl_t5_adapter import ISLT5SubprocessRunner

    raw_frames = payload.get("frames") or []
    frames = [LandmarkFrame.model_validate(f) for f in raw_frames]  # type: ignore[union-attr]
    runner = ISLT5SubprocessRunner()
    t5_res = runner.translate_frames(frames)

    msg = compose_clinical_message(
        reconstructed_english=t5_res.generated_english,
        detected_body_part=payload.get("detected_body_part"),  # type: ignore[arg-type]
        side=str(payload.get("side") or "unknown"),  # type: ignore[arg-type]
        selected_3d_location=payload.get("selected_3d_location"),  # type: ignore[arg-type]
        symptom_category=payload.get("symptom_category"),  # type: ignore[arg-type]
        sensory_category=payload.get("sensory_category"),  # type: ignore[arg-type]
        patient_confirmed=bool(payload.get("patient_confirmed", False)),
        confidence=0.40 if t5_res.generated_english else 0.0,
    )
    return {
        "experimental": True,
        "t5_result": asdict(t5_res),
        "clinical_message": asdict(msg),
    }


_sign_ds_adapter: Any = None


def _get_sign_ds_adapter() -> Any:
    global _sign_ds_adapter
    if _sign_ds_adapter is None:
        from cedalion.ml.sign_ds_adapter import SignDSAdapter

        _sign_ds_adapter = SignDSAdapter()
    return _sign_ds_adapter


class SignDSLandmarksRequest(BaseModel):
    frames: list[LandmarkFrame] = Field(min_length=1, max_length=1500)
    threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    top_k: int = Field(default=5, ge=1, le=24)


@router.get(
    "/sign-ds/status",
    summary="Return readiness and metadata for the selectable sign_ds isolated-sign model",
)
async def sign_ds_status_endpoint() -> dict[str, Any]:
    return _get_sign_ds_adapter().status_summary()


@router.post(
    "/sign-ds",
    summary="Recognize isolated patient ISL keyword from LandmarkFrames using sign_ds_isolated_p1_to_p2.pt",
)
async def sign_ds_landmarks_endpoint(
    payload: SignDSLandmarksRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    adapter = _get_sign_ds_adapter()
    result = adapter.predict_frames(
        payload.frames,
        threshold=payload.threshold,
        top_k=payload.top_k,
    )
    return result.to_dict()


@router.post(
    "/sign-ds/video",
    summary="Decode patient ISL video/webcam clip -> MediaPipe Holistic -> (T,654) -> sign_ds isolated-sign keyword",
)
async def sign_ds_video_endpoint(
    video: UploadFile = File(...),
    threshold: float = Form(default=0.45),
    top_k: int = Form(default=5),
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    raw_bytes = await video.read()
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded video file is empty.")

    mp_model = container.landmark_processor._model_path  # noqa: SLF001
    if not container.landmark_processor.is_mediapipe_ready or mp_model is None:
        raise HTTPException(
            status_code=503,
            detail="MediaPipe HolisticLandmarker model bundle is not available on server.",
        )

    suffix = Path(video.filename or "clip.mp4").suffix or ".mp4"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)

        cap = cv2.VideoCapture(str(tmp_path))
        if not cap.isOpened():
            cap.release()
            raise HTTPException(status_code=422, detail="Uploaded video could not be decoded by OpenCV.")

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        if fps <= 1.0 or fps > 240.0:
            fps = 25.0
        frames: list[LandmarkFrame] = []
        with MediaPipeHolisticExtractor(mp_model, video_mode=False) as extractor:
            idx = 0
            while len(frames) < 600:
                ok, bgr = cap.read()
                if not ok:
                    break
                ts_ms = int(round((idx * 1000.0) / fps))
                frames.append(extractor.process_bgr_frame(bgr, frame_index=idx, timestamp_ms=ts_ms))
                idx += 1
        cap.release()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("sign_ds video landmark extraction failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"Video extraction unavailable: {exc}") from exc
    finally:
        if tmp_path is not None and tmp_path.is_file():
            tmp_path.unlink(missing_ok=True)

    if not frames:
        raise HTTPException(status_code=422, detail="Uploaded video contained zero decodable frames.")

    clamped_thresh = max(0.0, min(float(threshold), 1.0))
    clamped_topk = max(1, min(int(top_k), 24))
    adapter = _get_sign_ds_adapter()
    result = adapter.predict_frames(
        frames,
        threshold=clamped_thresh,
        top_k=clamped_topk,
    )
    return result.to_dict()


import threading

_sign_ds_streams: dict[str, Any] = {}
_sign_ds_extractor: Any = None
_sign_ds_extractor_lock = threading.Lock()


def _get_sign_ds_extractor(mp_model_path: Path) -> tuple[Any, Any]:
    global _sign_ds_extractor
    with _sign_ds_extractor_lock:
        if _sign_ds_extractor is None:
            _sign_ds_extractor = MediaPipeHolisticExtractor(mp_model_path, video_mode=False)
    return _sign_ds_extractor, _sign_ds_extractor_lock


def _get_sign_ds_stream(session_id: str) -> Any:
    from cedalion.ml.sign_ds_stream import SignDSContinuousRecognizer

    sid = (session_id or "cedalion-demo-01").strip()[:64]
    if sid not in _sign_ds_streams:
        _sign_ds_streams[sid] = SignDSContinuousRecognizer(_get_sign_ds_adapter())
    return _sign_ds_streams[sid]


class SignDSStreamFrameRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01", max_length=64)
    image_b64: str = Field(min_length=16)
    timestamp_ms: int = Field(default=0, ge=0)
    frame_index: int = Field(default=0, ge=0)
    threshold: float = Field(default=0.45, ge=0.05, le=0.99)
    cooldown_ms: int = Field(default=600, ge=0, le=5000)


class SignDSStreamResetRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01", max_length=64)


class SignDSComposeRequest(BaseModel):
    keywords: list[str] = Field(default_factory=list, max_length=40)
    confidences: list[float] | None = Field(default=None)
    doctor_question: str = Field(default="", max_length=1000)
    conversation_context: str = Field(default="", max_length=2000)
    context_override: str = Field(default="", max_length=64)
    min_confidence: float = Field(default=0.45, ge=0.0, le=1.0)
    use_llm_if_ambiguous: bool = Field(default=False)


@router.post(
    "/sign-ds/stream/frame",
    summary="Push one webcam JPEG frame into the sliding-window sign_ds continuous recognizer",
)
async def sign_ds_stream_frame_endpoint(
    payload: SignDSStreamFrameRequest,
    container: AppContainer = Depends(get_container),
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    import asyncio
    import base64
    import time
    import numpy as np

    mp_model = container.landmark_processor._model_path  # noqa: SLF001
    if not container.landmark_processor.is_mediapipe_ready or mp_model is None:
        raise HTTPException(
            status_code=503,
            detail="MediaPipe HolisticLandmarker model bundle is not available on server.",
        )

    def _process_sync() -> dict[str, Any]:
        raw_b64 = payload.image_b64.split(",", 1)[-1]
        img_bytes = base64.b64decode(raw_b64)
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None or bgr.size == 0:
            raise ValueError("Decoded frame is empty.")
        h, w = bgr.shape[:2]
        if max(h, w) > 640:
            scale = 640.0 / float(max(h, w))
            bgr = cv2.resize(
                bgr,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )

        extractor, ext_lock = _get_sign_ds_extractor(mp_model)
        t_mp = time.perf_counter()
        with ext_lock:
            frame = extractor.process_bgr_frame(
                bgr,
                frame_index=payload.frame_index,
                timestamp_ms=payload.timestamp_ms,
            )
        mediapipe_ms = round((time.perf_counter() - t_mp) * 1000.0, 2)

        stream = _get_sign_ds_stream(payload.session_id)
        stream.update_config(threshold=payload.threshold, cooldown_ms=payload.cooldown_ms)
        step = stream.push_frame(frame, timestamp_ms=payload.timestamp_ms, mediapipe_ms=mediapipe_ms)
        return step.to_dict()

    try:
        return await asyncio.to_thread(_process_sync)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=f"Invalid JPEG frame payload: {exc}") from exc


@router.post(
    "/sign-ds/stream/reset",
    summary="Reset sliding-window buffer and boundary state for a sign_ds continuous session",
)
async def sign_ds_stream_reset_endpoint(
    payload: SignDSStreamResetRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    stream = _get_sign_ds_stream(payload.session_id)
    stream.reset()
    return {"reset": True, "state": stream.get_state_snapshot()}


@router.get(
    "/sign-ds/stream/state",
    summary="Inspect current sliding-window boundary state for a sign_ds session",
)
async def sign_ds_stream_state_endpoint(
    session_id: str = "cedalion-demo-01",
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return _get_sign_ds_stream(session_id).get_state_snapshot()


@router.post(
    "/sign-ds/compose",
    summary="Compose ordered confirmed sign_ds keywords into context-aware clinical English",
)
async def sign_ds_compose_endpoint(
    payload: SignDSComposeRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    from cedalion.language.context_sentence_composer import (
        UNSUPPORTED_PATTERNS,
        compose_with_context,
        refine_sentence_optional_async,
    )

    result = compose_with_context(
        payload.keywords,
        confidences=payload.confidences,
        doctor_question=payload.doctor_question,
        context_override=payload.context_override or None,
        min_confidence=payload.min_confidence,
    )
    if payload.use_llm_if_ambiguous and result.ambiguous:
        result = await refine_sentence_optional_async(
            result,
            conversation_context=payload.conversation_context,
        )
    out = result.to_dict()
    out["unsupported_patterns"] = UNSUPPORTED_PATTERNS
    return out


class SignDSBufferAddRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01", max_length=64)
    keyword: str = Field(min_length=1, max_length=64)
    doctor_question: str = Field(default="", max_length=1000)


class SignDSBufferEditRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01", max_length=64)
    new_keyword: str = Field(min_length=1, max_length=64)
    doctor_question: str = Field(default="", max_length=1000)


class SignDSBufferActionRequest(BaseModel):
    session_id: str = Field(default="cedalion-demo-01", max_length=64)
    doctor_question: str = Field(default="", max_length=1000)


def _buffer_sync_payload(stream: Any, doctor_question: str = "") -> dict[str, Any]:
    from cedalion.language.context_sentence_composer import compose_with_context

    items = stream.get_buffer()
    snap = stream.get_state_snapshot()
    kws = [it["keyword"] for it in items]
    confs = [float(it.get("confidence", 1.0)) for it in items]
    comp = compose_with_context(kws, confidences=confs, doctor_question=doctor_question).to_dict()
    return {
        "buffer": items,
        "undo_available": snap.get("undo_available", 0),
        "suppressed_keyword": snap.get("suppressed_keyword"),
        "composed": comp,
    }


@router.get(
    "/sign-ds/stream/buffer",
    summary="Read authoritative patient keyword buffer and composed sentence for a session",
)
async def sign_ds_buffer_get_endpoint(
    session_id: str = "cedalion-demo-01",
    doctor_question: str = "",
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return _buffer_sync_payload(_get_sign_ds_stream(session_id), doctor_question=doctor_question)


@router.post(
    "/sign-ds/stream/buffer/add",
    summary="Manually add one of the 24 trained sign_ds keywords to the shared session buffer",
)
async def sign_ds_buffer_add_endpoint(
    payload: SignDSBufferAddRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    from cedalion.language.context_sentence_composer import SIGN_DS_VOCAB

    normalized = payload.keyword.strip().upper().replace(" ", "_")
    if normalized not in SIGN_DS_VOCAB:
        raise HTTPException(
            status_code=422,
            detail=f"Keyword '{payload.keyword}' is not in the 24 trained sign_ds keywords.",
        )
    stream = _get_sign_ds_stream(payload.session_id)
    added = stream.add_manual_buffer_item(normalized.lower())
    out = _buffer_sync_payload(stream, doctor_question=payload.doctor_question)
    out["added_item"] = added.to_dict()
    return out


@router.delete(
    "/sign-ds/stream/buffer/{item_id}",
    summary="Delete a specific keyword from the backend session buffer without restarting the camera",
)
async def sign_ds_buffer_delete_endpoint(
    item_id: str,
    session_id: str = "cedalion-demo-01",
    doctor_question: str = "",
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    stream = _get_sign_ds_stream(session_id)
    deleted, removed = stream.delete_buffer_item(item_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Buffer item '{item_id}' not found.")
    out = _buffer_sync_payload(stream, doctor_question=doctor_question)
    out["deleted_item"] = removed.to_dict() if removed else None
    return out


@router.patch(
    "/sign-ds/stream/buffer/{item_id}",
    summary="Replace a misinterpreted keyword with one of the 24 trained sign_ds keywords",
)
async def sign_ds_buffer_edit_endpoint(
    item_id: str,
    payload: SignDSBufferEditRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    from cedalion.language.context_sentence_composer import SIGN_DS_VOCAB

    normalized = payload.new_keyword.strip().upper().replace(" ", "_")
    if normalized not in SIGN_DS_VOCAB:
        raise HTTPException(
            status_code=422,
            detail=f"Keyword '{payload.new_keyword}' is not in the 24 trained sign_ds keywords.",
        )
    stream = _get_sign_ds_stream(payload.session_id)
    updated, item = stream.replace_buffer_item(item_id, normalized.lower())
    if not updated:
        raise HTTPException(status_code=404, detail=f"Buffer item '{item_id}' not found.")
    out = _buffer_sync_payload(stream, doctor_question=payload.doctor_question)
    out["updated_item"] = item.to_dict() if item else None
    return out


@router.post(
    "/sign-ds/stream/buffer/undo",
    summary="Undo the most recent keyword deletion or clear in the backend session buffer",
)
async def sign_ds_buffer_undo_endpoint(
    payload: SignDSBufferActionRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    stream = _get_sign_ds_stream(payload.session_id)
    restored = stream.undo_last_buffer_action()
    out = _buffer_sync_payload(stream, doctor_question=payload.doctor_question)
    out["restored"] = restored
    return out


@router.post(
    "/sign-ds/stream/buffer/clear",
    summary="Clear all keywords from the backend session buffer (undoable)",
)
async def sign_ds_buffer_clear_endpoint(
    payload: SignDSBufferActionRequest,
    _: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    stream = _get_sign_ds_stream(payload.session_id)
    cleared = stream.clear_buffer()
    out = _buffer_sync_payload(stream, doctor_question=payload.doctor_question)
    out["cleared_count"] = cleared
    return out

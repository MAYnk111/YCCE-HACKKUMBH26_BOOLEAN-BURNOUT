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

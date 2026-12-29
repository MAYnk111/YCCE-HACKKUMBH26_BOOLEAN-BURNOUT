"""Real-time Patient <-> Doctor streaming bridge connecting Phase 4F engines to ConsultationHub."""

from __future__ import annotations

import asyncio
import base64
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

import cv2
import numpy as np

from cedalion.api.consultation_hub import ConsultationHub
from cedalion.core.config import Settings
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.streaming_recognizer import (
    CedalionCTCStreamingBackend,
    OpenHandsIsolatedStreamingBackend,
    PatientStreamingPipeline,
    StreamingRecognizerBackend,
)
from cedalion.schemas.consultation_live import (
    ConsultationMessageRecord,
    DoctorResponseBroadcastRequest,
    DoctorSignedBroadcastPayload,
    PatientPainReportRequest,
    PatientRecognitionBroadcastRequest,
    validate_consultation_id,
)
from cedalion.schemas.realtime_events import (
    AvatarPlaybackStateEvent,
    DoctorTranscriptEvent,
    FinalizedGlossEvent,
    PartialRecognitionEvent,
    PatientPainReportedEvent,
    RecognitionStatusEvent,
    TranslatedISLEvent,
    UncertaintyConfirmationEvent,
)
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.clinical_expressions import match_clinical_expression
from cedalion.speech.audio_utils import decode_audio_bytes
from cedalion.speech.speech_processor import SpeechProcessor
from cedalion.speech.streaming_doctor import DoctorStreamingSession
from cedalion.vision.diagnostics import inspect_feature_pipeline, inspect_landmark_frame
from cedalion.vision.extractor import MediaPipeHolisticExtractor, assess_frame_quality
from cedalion.vision.features import frames_to_raw_sequence
from cedalion.vision.landmark_processor import LandmarkProcessor

logger = logging.getLogger(__name__)


@dataclass
class _RoomBridgeState:
    consultation_id: str
    patient_pipeline: PatientStreamingPipeline
    doctor_session: DoctorStreamingSession
    patient_busy: bool = False
    frames_dropped_busy: int = 0
    frames_captured_total: int = 0
    valid_hand_frames: int = 0
    capture_started_perf: float | None = None
    last_patient_partial_key: tuple[str | None, float] | None = None
    patient_top_predictions: list[dict[str, Any]] = field(default_factory=list)
    last_telemetry_hands: int | None = None
    last_telemetry_frame: int = 0
    last_error: str | None = None
    locked_rotation_deg: int | None = None
    last_frame_width: int = 0
    last_frame_height: int = 0
    preview_mirrored: bool | None = None
    developer_debug_enabled: bool = False
    last_frame_received_perf: float | None = None
    last_frame_age_ms: float | None = None
    last_status_snapshot: dict[str, Any] | None = None


def _rotate_bgr(bgr: np.ndarray, deg: int) -> np.ndarray:
    if deg == 90:
        return cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(bgr, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return bgr


class RealtimeBridgeManager:
    """Per-consultation real-time orchestrator reusing OpenHands, MediaPipe, Whisper, and Sign-Kit."""

    def __init__(
        self,
        *,
        settings: Settings,
        hub: ConsultationHub,
        landmark_processor: LandmarkProcessor,
        gloss_reconstructor: GlossReconstructor,
        text_to_isl: TextToISLConverter,
        speech_processor: SpeechProcessor,
        signkit_adapter: SignKitAdapter,
        clinical_recognizer_getter: Any,
    ) -> None:
        self._settings = settings
        self._hub = hub
        self._landmark_processor = landmark_processor
        self._gloss_reconstructor = gloss_reconstructor
        self._text_to_isl = text_to_isl
        self._speech_processor = speech_processor
        self._signkit_adapter = signkit_adapter
        self._get_clinical_recognizer = clinical_recognizer_getter

        self._rooms: dict[str, _RoomBridgeState] = {}
        self._override_backend: StreamingRecognizerBackend | None = None
        self._mp_lock = threading.Lock()
        self._mp_extractor: MediaPipeHolisticExtractor | None = None

    def set_streaming_backend_override(self, backend: StreamingRecognizerBackend | None) -> None:
        """Allow isolated tests to inject a deterministic StreamingRecognizerBackend cleanly."""
        self._override_backend = backend
        self._rooms.clear()

    def active_backend_info(self) -> dict[str, object]:
        backend = self._resolve_streaming_backend()
        return {
            "backend_name": backend.name,
            "model_mode": backend.model_mode,
            "is_ready": backend.is_ready,
            "ctc_experimental_disabled": True,
        }

    def _resolve_streaming_backend(self) -> StreamingRecognizerBackend:
        if self._override_backend is not None:
            return self._override_backend
        if self._settings.recognizer_backend == "openhands_slgcn":
            pipe: ClinicalRecognitionPipeline = self._get_clinical_recognizer()
            return OpenHandsIsolatedStreamingBackend(pipe)
        # Experimental Phase 4G CTC models remain explicitly disabled for live streaming
        return CedalionCTCStreamingBackend(checkpoint_ready=False)

    def create_isolated_debug_pipeline(
        self,
        *,
        window_size: int = 16,
        stride: int = 8,
    ) -> tuple[StreamingRecognizerBackend, PatientStreamingPipeline]:
        """Build an isolated, non-clinical PatientStreamingPipeline for Phase 4K landmark replay."""
        backend = self._resolve_streaming_backend()
        pipe = PatientStreamingPipeline(
            backend,
            self._gloss_reconstructor,
            consultation_id="debug-replay-isolated",
            max_buffer_frames=max(60, window_size * 2),
            window_size=window_size,
            stride=stride,
            stability_count=2,
            slow_inference_budget_ms=450.0,
        )
        return backend, pipe

    def _get_mediapipe_extractor(self) -> MediaPipeHolisticExtractor | None:
        model_path: Path | None = getattr(self._landmark_processor, "_model_path", None)
        if not self._landmark_processor.is_mediapipe_ready or model_path is None:
            return None
        with self._mp_lock:
            if self._mp_extractor is None:
                self._mp_extractor = MediaPipeHolisticExtractor(
                    model_path,
                    hand_model_path=self._settings.mediapipe_hand_model_path,
                    video_mode=False,
                    min_pose_confidence=0.35,
                    min_hand_confidence=0.30,
                    min_face_confidence=0.35,
                )
            return self._mp_extractor

    def _get_room_state(self, consultation_id: str) -> _RoomBridgeState:
        cid = validate_consultation_id(consultation_id)
        if cid not in self._rooms:
            backend = self._resolve_streaming_backend()
            p_pipe = PatientStreamingPipeline(
                backend,
                self._gloss_reconstructor,
                consultation_id=cid,
                max_buffer_frames=60,
                window_size=16,
                stride=8,
                stability_count=2,
                slow_inference_budget_ms=450.0,
            )
            d_sess = DoctorStreamingSession(
                self._speech_processor,
                self._text_to_isl,
                self._signkit_adapter,
                consultation_id=cid,
            )
            self._rooms[cid] = _RoomBridgeState(
                consultation_id=cid,
                patient_pipeline=p_pipe,
                doctor_session=d_sess,
            )
        return self._rooms[cid]

    def close(self) -> None:
        with self._mp_lock:
            if self._mp_extractor is not None:
                try:
                    self._mp_extractor.__exit__(None, None, None)
                except Exception:  # noqa: BLE001
                    pass
                self._mp_extractor = None

    def reset_room(self, consultation_id: str) -> None:
        state = self._rooms.get(consultation_id)
        if state is None:
            return
        state.patient_pipeline.reset()
        state.patient_busy = False
        state.frames_dropped_busy = 0
        state.frames_captured_total = 0
        state.valid_hand_frames = 0
        state.capture_started_perf = None
        state.last_patient_partial_key = None
        state.patient_top_predictions.clear()
        state.last_status_snapshot = None
        state.last_frame_received_perf = None
        state.last_frame_age_ms = None
        state.doctor_session.interrupt_stream()

    def cleanup_role(self, consultation_id: str, role: Literal["patient", "doctor"]) -> None:
        state = self._rooms.get(consultation_id)
        if state is None:
            return
        if role == "patient":
            state.patient_pipeline.reset()
            state.patient_busy = False
            state.frames_dropped_busy = 0
            state.frames_captured_total = 0
            state.valid_hand_frames = 0
            state.capture_started_perf = None
        elif role == "doctor":
            state.doctor_session.interrupt_stream()

    def set_developer_debug(self, consultation_id: str, enabled: bool) -> dict[str, Any] | None:
        state = self._get_room_state(consultation_id)
        state.developer_debug_enabled = bool(enabled)
        return dict(state.last_status_snapshot) if state.last_status_snapshot is not None else None

    def get_live_diagnostics(self, consultation_id: str) -> dict[str, Any]:
        cid = validate_consultation_id(consultation_id)
        state = self._rooms.get(cid)
        if state is None:
            return {
                "consultation_id": cid,
                "active": False,
                "frames_captured_total": 0,
                "frames_received": 0,
                "valid_hand_frames": 0,
                "frames_dropped_busy": 0,
                "developer_debug_enabled": False,
                "latest_status": None,
            }
        snap = state.patient_pipeline.debug_snapshot()
        return {
            "consultation_id": cid,
            "active": True,
            "frames_captured_total": state.frames_captured_total,
            "frames_received": state.patient_pipeline.metrics.frames_received,
            "valid_hand_frames": state.valid_hand_frames,
            "frames_dropped_busy": state.frames_dropped_busy,
            "locked_rotation_deg": state.locked_rotation_deg,
            "last_frame_width": state.last_frame_width,
            "last_frame_height": state.last_frame_height,
            "developer_debug_enabled": state.developer_debug_enabled,
            "pipeline": snap,
            "latest_status": state.last_status_snapshot,
        }

    def build_doctor_signed_payload(self, req: DoctorResponseBroadcastRequest) -> DoctorSignedBroadcastPayload:
        t0 = time.perf_counter()
        conv = self._text_to_isl.convert(req.text)
        expr_match = match_clinical_expression(req.text, stt_confidence=req.stt_confidence)
        if req.fallback_mode == "english_fingerspelling":
            plan = self._signkit_adapter.build_phrase_fingerspelling_plan(
                req.text,
                avatar_id=req.avatar_id,
                speed=req.speed,
                pause_ms=req.pause_ms,
                letter_pause_ms=req.letter_pause_ms,
            )
        else:
            plan = self._signkit_adapter.build_playback_plan(
                conv.glosses,
                caption_text=conv.high_contrast_caption,
                non_manual_cues=conv.non_manual_cues,
                avatar_id=req.avatar_id,
                speed=req.speed,
                pause_ms=req.pause_ms,
            )
        warnings = list(conv.warnings)
        for w in plan.warnings + list(expr_match.get("warnings", [])):
            if w not in warnings:
                warnings.append(w)
        missing_full_isl = any((not step.available) or step.step_kind != "word" for step in plan.steps)
        # Seamless selective fingerspelling fallback — no jarring warning banner.
        if req.is_prepared_sample:
            warnings.insert(0, "PREPARED DEMO SAMPLE — not live microphone speech.")
        delivery_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return DoctorSignedBroadcastPayload(
            transcript=req.text,
            source_mode=req.source_mode,
            stt_confidence=req.stt_confidence,
            doctor_confirmed=req.doctor_confirmed,
            matched_expression=expr_match.get("expression"),
            expression_coverage_status=expr_match.get("coverage_status", "caption_only"),
            safety_flags=list(expr_match.get("safety_flags", [])),
            isl_glosses=conv.glosses,
            non_manual_cues=conv.non_manual_cues,
            clinical_slots=conv.clinical_slots,
            playback_plan=plan,
            warnings=warnings,
            delivery_latency_ms=delivery_ms,
        )

    async def process_patient_video_frame_b64(
        self,
        consultation_id: str,
        image_b64: str,
        *,
        timestamp_ms: int,
        frame_index: int = 0,
        simulated_slow_ms: float = 0.0,
        debug: bool = False,
        capture_fps: float | None = None,
        mirrored_preview: bool | None = None,
    ) -> dict[str, object]:
        state = self._get_room_state(consultation_id)
        state.frames_captured_total += 1
        state.preview_mirrored = mirrored_preview
        if state.patient_busy:
            state.frames_dropped_busy += 1
            return {
                "type": "patient_frame_ack",
                "consultation_id": consultation_id,
                "accepted": False,
                "dropped_backpressure": True,
                "reason": "inference_busy",
                "frames_received": state.patient_pipeline.metrics.frames_received,
                "frames_dropped_backpressure": state.frames_dropped_busy
                + state.patient_pipeline.metrics.frames_dropped_backpressure,
            }

        frame, applied_deg, extraction_details, quality_report, extraction_ms = await asyncio.to_thread(
            self._decode_and_extract_patient_frame_sync,
            state,
            image_b64,
            timestamp_ms=timestamp_ms,
            frame_index=frame_index,
        )

        return await self.process_patient_landmark_frame(
            consultation_id,
            frame,
            simulated_slow_ms=simulated_slow_ms,
            debug=debug,
            extraction_ms=extraction_ms,
            captured_frame_number=state.frames_captured_total,
            capture_fps=capture_fps,
            orientation_deg=applied_deg,
            preview_mirrored=mirrored_preview,
            detection_source=str(extraction_details.get("detection_source", "none")),
            pose_upper_body_ok=bool(extraction_details.get("pose_upper_body_ok", False)),
            brightness=round(float(quality_report.mean_brightness), 1),
            blur_score=round(float(quality_report.blur_laplacian_var), 1),
        )

    def _decode_and_extract_patient_frame_sync(
        self,
        state: _RoomBridgeState,
        image_b64: str,
        *,
        timestamp_ms: int,
        frame_index: int,
    ) -> tuple[LandmarkFrame, int, dict[str, Any], Any, float]:
        """Blocking decode + resize + single-pass MediaPipe extraction (run in worker thread)."""
        raw_bytes = base64.b64decode(image_b64.split(",", 1)[-1], validate=True)
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Failed to decode video_frame image bytes.")

        h, w = bgr.shape[:2]
        if max(h, w) > 640:
            scale = 640.0 / float(max(h, w))
            bgr = cv2.resize(
                bgr,
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                interpolation=cv2.INTER_AREA,
            )

        extractor = self._get_mediapipe_extractor()
        if extractor is None:
            raise RuntimeError("MediaPipe HolisticLandmarker is not available on this server.")

        t_mp0 = time.perf_counter()
        if state.last_frame_received_perf is not None:
            state.last_frame_age_ms = round((t_mp0 - state.last_frame_received_perf) * 1000.0, 1)
        state.last_frame_received_perf = t_mp0
        applied_deg = state.locked_rotation_deg or 0
        work_bgr = _rotate_bgr(bgr, applied_deg)
        quality_report = assess_frame_quality(work_bgr)
        extraction_details: dict[str, Any] = {}
        with self._mp_lock:
            frame = extractor.process_bgr_frame(work_bgr, frame_index=frame_index, timestamp_ms=timestamp_ms)
            extraction_details = dict(getattr(extractor, "last_extraction_details", {}) or {})
            summary_primary = self._landmark_processor.validate_and_summarize(frame)
            if not summary_primary.has_left_hand and not summary_primary.has_right_hand:
                # Auto-lock orientation quickly when unknown; once locked, re-probe infrequently
                # so idle/no-hand frames don't multiply MediaPipe latency 4x.
                should_probe = state.locked_rotation_deg is None or (state.frames_captured_total % 30 == 1)
                if should_probe:
                    for probe_deg in (0, 90, 270, 180):
                        if probe_deg == applied_deg:
                            continue
                        cand_bgr = _rotate_bgr(bgr, probe_deg)
                        cand_frame = extractor.process_bgr_frame(
                            cand_bgr,
                            frame_index=frame_index,
                            timestamp_ms=timestamp_ms,
                        )
                        cand_details = dict(getattr(extractor, "last_extraction_details", {}) or {})
                        cand_sum = self._landmark_processor.validate_and_summarize(cand_frame)
                        if cand_sum.has_left_hand or cand_sum.has_right_hand or (
                            not summary_primary.has_pose and cand_sum.has_pose
                        ):
                            frame = cand_frame
                            applied_deg = probe_deg
                            state.locked_rotation_deg = probe_deg
                            extraction_details = cand_details
                            quality_report = assess_frame_quality(cand_bgr)
                            break
        state.last_frame_width = int(frame.image_width or work_bgr.shape[1])
        state.last_frame_height = int(frame.image_height or work_bgr.shape[0])
        extraction_ms = round((time.perf_counter() - t_mp0) * 1000.0, 2)
        return frame, applied_deg, extraction_details, quality_report, extraction_ms

    async def process_patient_video_frame_with_landmarks_b64(
        self,
        consultation_id: str,
        image_b64: str,
        *,
        timestamp_ms: int,
        frame_index: int = 0,
        simulated_slow_ms: float = 0.0,
        debug: bool = False,
        capture_fps: float | None = None,
        mirrored_preview: bool | None = None,
    ) -> tuple[dict[str, object], LandmarkFrame | None, float]:
        """Single-pass decode + MediaPipe extraction returning both room ACK and extracted LandmarkFrame."""
        state = self._get_room_state(consultation_id)
        state.frames_captured_total += 1
        state.preview_mirrored = mirrored_preview
        if state.patient_busy:
            state.frames_dropped_busy += 1
            return (
                {
                    "type": "patient_frame_ack",
                    "consultation_id": consultation_id,
                    "accepted": False,
                    "dropped_backpressure": True,
                    "reason": "inference_busy",
                    "frames_received": state.patient_pipeline.metrics.frames_received,
                    "frames_dropped_backpressure": state.frames_dropped_busy
                    + state.patient_pipeline.metrics.frames_dropped_backpressure,
                },
                None,
                0.0,
            )

        frame, applied_deg, extraction_details, quality_report, extraction_ms = await asyncio.to_thread(
            self._decode_and_extract_patient_frame_sync,
            state,
            image_b64,
            timestamp_ms=timestamp_ms,
            frame_index=frame_index,
        )

        ack = await self.process_patient_landmark_frame(
            consultation_id,
            frame,
            simulated_slow_ms=simulated_slow_ms,
            debug=debug,
            extraction_ms=extraction_ms,
            captured_frame_number=state.frames_captured_total,
            capture_fps=capture_fps,
            orientation_deg=applied_deg,
            preview_mirrored=mirrored_preview,
            detection_source=str(extraction_details.get("detection_source", "none")),
            pose_upper_body_ok=bool(extraction_details.get("pose_upper_body_ok", False)),
            brightness=round(float(quality_report.mean_brightness), 1),
            blur_score=round(float(quality_report.blur_laplacian_var), 1),
        )
        return ack, frame, extraction_ms

    async def process_patient_landmark_frame(
        self,
        consultation_id: str,
        frame: LandmarkFrame,
        *,
        simulated_slow_ms: float = 0.0,
        debug: bool = False,
        extraction_ms: float | None = None,
        captured_frame_number: int | None = None,
        capture_fps: float | None = None,
        orientation_deg: int = 0,
        preview_mirrored: bool | None = None,
        detection_source: str = "landmark_stream",
        pose_upper_body_ok: bool | None = None,
        brightness: float | None = None,
        blur_score: float | None = None,
    ) -> dict[str, object]:
        state = self._get_room_state(consultation_id)
        if captured_frame_number is None:
            state.frames_captured_total += 1
            captured_frame_number = state.frames_captured_total
        if state.patient_busy:
            state.frames_dropped_busy += 1
            return {
                "type": "patient_frame_ack",
                "consultation_id": consultation_id,
                "accepted": False,
                "dropped_backpressure": True,
                "reason": "inference_busy",
                "frames_received": state.patient_pipeline.metrics.frames_received,
                "frames_dropped_backpressure": state.frames_dropped_busy
                + state.patient_pipeline.metrics.frames_dropped_backpressure,
            }

        state.patient_busy = True
        if state.capture_started_perf is None:
            state.capture_started_perf = time.perf_counter()

        try:
            summary = self._landmark_processor.validate_and_summarize(frame)
            if summary.has_left_hand or summary.has_right_hand:
                state.valid_hand_frames += 1
            hands_detected = int(summary.has_left_hand) + int(summary.has_right_hand)
            state.last_error = None
            partials, uncertainties = state.patient_pipeline.push_frames(
                [frame],
                simulated_slow_ms=simulated_slow_ms,
            )
            for p_evt in partials:
                p_key = (p_evt.partial_gloss, round(p_evt.confidence, 3))
                if p_evt.partial_gloss and p_key == state.last_patient_partial_key and not p_evt.is_stable:
                    continue
                state.last_patient_partial_key = p_key
                await self._hub.publish_ephemeral_event(consultation_id, p_evt.model_dump(mode="json"))

            for u_evt in uncertainties:
                await self._hub.publish_ephemeral_event(consultation_id, u_evt.model_dump(mode="json"))

            elapsed_s = max(1e-3, time.perf_counter() - state.capture_started_perf)
            proc_fps = round(state.patient_pipeline.metrics.frames_received / elapsed_s, 2)
            snap = state.patient_pipeline.debug_snapshot()
            total_dropped = (
                state.frames_dropped_busy
                + state.patient_pipeline.metrics.frames_dropped_backpressure
                + state.patient_pipeline.metrics.frames_dropped_camera_gap
            )
            backend_info = self.active_backend_info()
            raw_conf = 0.0
            if partials:
                raw_conf = float(partials[-1].confidence)
            elif snap.get("top_predictions"):
                raw_conf = float(snap["top_predictions"][0].get("confidence", 0.0))

            if hands_detected == 0:
                stage = "no_hands_detected"
            elif int(snap["buffer_depth"]) < int(snap["window_size"]):
                stage = "collecting_window"
            elif bool(snap["last_window_stable"]) or (partials and raw_conf >= 0.55 and partials[-1].partial_gloss):
                stage = "isolated_candidate"
            else:
                stage = "uncertain_low_confidence"

            lh_count = len(frame.left_hand)
            rh_count = len(frame.right_hand)
            pose_count = len(frame.pose)
            if pose_upper_body_ok is None:
                upper_vis = sum(
                    1
                    for idx in (11, 12, 13, 14, 15, 16)
                    if idx < pose_count and (frame.pose[idx].visibility is None or frame.pose[idx].visibility >= 0.35)
                )
                pose_upper_body_ok = pose_count == 33 and upper_vis >= 4
            completeness_pct = round(min(100.0, ((lh_count + rh_count + min(33, pose_count)) / 75.0) * 100.0), 1)
            if lh_count == 21 and rh_count == 21:
                hand_tracking_state = "both_hands"
            elif lh_count == 21:
                hand_tracking_state = "left_hand_only"
            elif rh_count == 21:
                hand_tracking_state = "right_hand_only"
            elif pose_count > 0:
                hand_tracking_state = "pose_only_no_hands"
            else:
                hand_tracking_state = "no_landmarks"

            failure_reason: str | None = None
            if hands_detected == 0:
                if brightness is not None and brightness < 25.0:
                    failure_reason = "low_light"
                elif blur_score is not None and blur_score < 12.0:
                    failure_reason = "blurry_frame"
                elif pose_count > 0:
                    failure_reason = "hands_out_of_frame_pose_only"
                else:
                    failure_reason = "no_hands_in_frame"
            elif stage == "collecting_window":
                failure_reason = "collecting_window"
            elif stage == "uncertain_low_confidence":
                failure_reason = "insufficient_confidence"

            include_overlay = bool(state.developer_debug_enabled or debug)
            overlay_payload: dict[str, Any] | None = None
            if include_overlay:
                overlay_payload = {
                    "frame_width": int(frame.image_width or state.last_frame_width),
                    "frame_height": int(frame.image_height or state.last_frame_height),
                    "orientation_deg": orientation_deg,
                    "pose": [[round(p.x, 4), round(p.y, 4)] for p in frame.pose],
                    "left_hand": [[round(p.x, 4), round(p.y, 4)] for p in frame.left_hand],
                    "right_hand": [[round(p.x, 4), round(p.y, 4)] for p in frame.right_hand],
                }

            top_preds = list(snap.get("top_predictions") or [])

            status_evt = RecognitionStatusEvent(
                consultation_id=consultation_id,
                stage=stage,
                hands_detected=hands_detected,
                left_hand_landmarks=lh_count,
                right_hand_landmarks=rh_count,
                pose_landmarks=pose_count,
                pose_detected=summary.has_pose,
                pose_upper_body_ok=bool(pose_upper_body_ok),
                landmark_completeness_pct=completeness_pct,
                hand_tracking_state=hand_tracking_state,
                detection_source=detection_source,
                failure_reason=failure_reason,
                quality_ok=summary.quality_ok,
                processed_fps=proc_fps,
                capture_fps=capture_fps,
                frame_age_ms=state.last_frame_age_ms,
                brightness=brightness,
                blur_score=blur_score,
                extraction_latency_ms=extraction_ms,
                inference_latency_ms=float(snap["last_inference_latency_ms"])
                if float(snap["last_inference_latency_ms"]) > 0.0 or snap.get("last_inference_utc")
                else None,
                buffer_depth=int(snap["buffer_depth"]),
                window_size=int(snap["window_size"]),
                window_fill_pct=float(snap["window_fill_pct"]),
                stability_progress=str(snap["stability_progress"]),
                stable_predictions_count=int(snap.get("stable_predictions_count", 0)),
                frames_received=state.patient_pipeline.metrics.frames_received,
                dropped_frames=total_dropped,
                frame_width=int(frame.image_width or state.last_frame_width),
                frame_height=int(frame.image_height or state.last_frame_height),
                orientation_deg=orientation_deg,
                preview_mirrored=preview_mirrored if preview_mirrored is not None else state.preview_mirrored,
                inference_mirrored=False,
                last_raw_gloss=snap.get("last_raw_gloss") if isinstance(snap.get("last_raw_gloss"), str) else None,
                last_stable_gloss=snap.get("last_stable_gloss") if isinstance(snap.get("last_stable_gloss"), str) else None,
                confidence=round(raw_conf, 4),
                needs_confirmation=bool(snap.get("needs_confirmation", True)),
                model_name=str(backend_info["backend_name"]),
                model_mode=str(backend_info["model_mode"]),
                ctc_status="untrained_disabled",
                top_predictions=top_preds,
                skeleton_overlay=overlay_payload,
                last_inference_utc=snap.get("last_inference_utc") if isinstance(snap.get("last_inference_utc"), str) else None,
                last_error=state.last_error,
            )
            state.last_status_snapshot = status_evt.model_dump(mode="json")

            should_broadcast_status = bool(
                include_overlay
                or partials
                or uncertainties
                or state.patient_pipeline.metrics.frames_received == 1
                or state.last_telemetry_hands != hands_detected
                or (state.patient_pipeline.metrics.frames_received - state.last_telemetry_frame) >= 2
            )
            if should_broadcast_status:
                state.last_telemetry_hands = hands_detected
                state.last_telemetry_frame = state.patient_pipeline.metrics.frames_received
                await self._hub.publish_ephemeral_event(
                    consultation_id,
                    status_evt.model_dump(mode="json"),
                    roles=("doctor",),
                )

            ack: dict[str, object] = {
                "type": "patient_frame_ack",
                "consultation_id": consultation_id,
                "accepted": True,
                "quality_ok": summary.quality_ok,
                "hands_detected": hands_detected,
                "pose_detected": summary.has_pose,
                "stage": stage,
                "processed_fps": proc_fps,
                "extraction_latency_ms": extraction_ms,
                "inference_latency_ms": snap["last_inference_latency_ms"],
                "buffer_depth": snap["buffer_depth"],
                "window_size": snap["window_size"],
                "window_fill_pct": snap["window_fill_pct"],
                "stability_progress": snap["stability_progress"],
                "stable_predictions_count": snap.get("stable_predictions_count", 0),
                "last_raw_gloss": snap.get("last_raw_gloss"),
                "last_stable_gloss": snap.get("last_stable_gloss"),
                "confidence": round(raw_conf, 4),
                "last_inference_utc": snap.get("last_inference_utc"),
                "dropped_backpressure": False,
                "windows_evaluated": state.patient_pipeline.metrics.windows_evaluated,
                "duplicate_glosses_suppressed": state.patient_pipeline.metrics.duplicate_glosses_suppressed,
                "frames_received": state.patient_pipeline.metrics.frames_received,
                "frames_dropped_backpressure": state.frames_dropped_busy
                + state.patient_pipeline.metrics.frames_dropped_backpressure,
                "dropped_frames": total_dropped,
                "frame_width": int(frame.image_width or state.last_frame_width),
                "frame_height": int(frame.image_height or state.last_frame_height),
                "orientation_deg": orientation_deg,
                "backend": backend_info,
            }
            if debug:
                snap["frames_captured_total"] = state.frames_captured_total
                snap["total_dropped_frames"] = total_dropped
                debug_payload: dict[str, object] = {
                    "frame": inspect_landmark_frame(
                        frame,
                        extraction_ms=extraction_ms,
                        captured_frame_index=captured_frame_number,
                        processed_frame_index=state.patient_pipeline.metrics.frames_received,
                        capture_fps=capture_fps,
                        processing_fps=proc_fps,
                    ),
                    "stream": snap,
                    "window_evaluated_this_frame": bool(partials),
                }
                buf_frames = state.patient_pipeline.get_buffered_frames()
                if partials or len(buf_frames) in {1, 8, 16}:
                    debug_payload["features"] = inspect_feature_pipeline(
                        frames_to_raw_sequence(buf_frames),
                        buffer_depth=len(buf_frames),
                        window_size=int(snap["window_size"]),
                        max_buffer_frames=int(snap["max_buffer_frames"]),
                    )
                ack["debug"] = debug_payload
            return ack
        finally:
            state.patient_busy = False

    async def finalize_patient_stream(
        self,
        consultation_id: str,
        *,
        message_id: str | None = None,
    ) -> tuple[FinalizedGlossEvent, ConsultationMessageRecord]:
        state = self._get_room_state(consultation_id)
        candidate_gloss = state.patient_pipeline.last_candidate_gloss
        candidate_topk = state.patient_pipeline.last_candidate_top_k
        valid_hands_count = state.valid_hand_frames
        fin: FinalizedGlossEvent = state.patient_pipeline.finalize_utterance(
            capture_started_perf=state.capture_started_perf,
        )
        state.capture_started_perf = None
        state.valid_hand_frames = 0
        state.last_patient_partial_key = None

        recognized_sign = fin.gloss_sequence[0] if fin.gloss_sequence else None
        raw_label = recognized_sign if recognized_sign is not None else candidate_gloss
        if fin.gloss_sequence:
            map_status = "isolated_baseline_only" if fin.is_isolated_baseline else "verified_equivalent"
        elif candidate_gloss is not None:
            map_status = "unconfirmed_candidate"
        else:
            map_status = "unsupported"

        top_preds = [
            {
                "canonical_gloss": g,
                "raw_label": g,
                "confidence": round(float(c), 4),
                "clinical_status": "isolated_baseline" if fin.is_isolated_baseline else "streamed",
            }
            for g, c in (
                [(g, fin.confidence) for g in fin.gloss_sequence]
                if fin.gloss_sequence
                else candidate_topk[:3]
            )
        ]

        req = PatientRecognitionBroadcastRequest(
            message_id=message_id or f"pat-stream-{uuid4().hex[:10]}",
            recognized_sign=recognized_sign,
            raw_label=raw_label,
            confidence=fin.confidence,
            confidence_level=fin.confidence_level,
            clinical_mapping_status=map_status,
            top_predictions=top_preds,
            clinical_english=fin.clinical_english,
            needs_confirmation=fin.needs_confirmation,
            clarification_prompt=fin.clarification_prompt,
            warnings=fin.warnings,
            latency_ms=fin.inference_latency_ms,
            frames_processed=state.patient_pipeline.metrics.frames_received,
            valid_hand_frames=valid_hands_count,
            backend=str(self.active_backend_info()["backend_name"]),
            is_prepared_sample=False,
        )
        rec = ConsultationMessageRecord(
            message_id=req.message_id,
            consultation_id=validate_consultation_id(consultation_id),
            sender_role="patient",
            event_kind="patient_recognition",
            is_prepared_sample=False,
            payload=req.model_dump(mode="json"),
        )
        await self._hub.publish_message(rec)
        return fin, rec

    async def push_doctor_audio_chunk(
        self,
        consultation_id: str,
        *,
        audio_b64: str,
        encoding: Literal["wav", "webm", "opus", "pcm_s16le"] = "pcm_s16le",
        sample_rate_hz: int = 16000,
    ) -> dict[str, object]:
        state = self._get_room_state(consultation_id)
        if not state.doctor_session.is_recording:
            state.doctor_session.start_stream()

        raw_bytes = base64.b64decode(audio_b64, validate=True)
        waveform = decode_audio_bytes(raw_bytes, encoding=encoding, sample_rate_hz=sample_rate_hz)
        evt: DoctorTranscriptEvent | None = state.doctor_session.push_audio_waveform(waveform)
        if evt is not None:
            await self._hub.publish_ephemeral_event(consultation_id, evt.model_dump(mode="json"))

        return {
            "type": "doctor_audio_ack",
            "consultation_id": consultation_id,
            "stt_ready": self._speech_processor.is_stt_ready,
            "emitted_partial": evt is not None,
            "transcript": evt.transcript if evt is not None else None,
            "duplicate_partials_suppressed": state.doctor_session.metrics.duplicate_partials_suppressed,
            "chunks_received": state.doctor_session.metrics.chunks_received,
        }

    async def interrupt_doctor_audio(self, consultation_id: str) -> DoctorTranscriptEvent | None:
        state = self._get_room_state(consultation_id)
        evt = state.doctor_session.interrupt_stream()
        if evt is not None:
            await self._hub.publish_ephemeral_event(consultation_id, evt.model_dump(mode="json"))
        return evt

    async def finalize_doctor_audio(
        self,
        consultation_id: str,
        *,
        auto_send: bool = False,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        message_id: str | None = None,
    ) -> dict[str, object]:
        state = self._get_room_state(consultation_id)
        t_evt, isl_evt = state.doctor_session.finalize_audio(avatar_id=avatar_id)
        await self._hub.publish_ephemeral_event(consultation_id, t_evt.model_dump(mode="json"))

        delivered_msg: ConsultationMessageRecord | None = None
        if auto_send and t_evt.transcript.strip():
            delivered_msg = await self.send_doctor_text(
                consultation_id,
                text=t_evt.transcript,
                source_mode="mic_edited",
                stt_confidence=t_evt.stt_confidence,
                avatar_id=avatar_id,
                message_id=message_id,
            )

        return {
            "type": "doctor_audio_finalized",
            "consultation_id": consultation_id,
            "transcript_event": t_evt.model_dump(mode="json"),
            "isl_preview": isl_evt.model_dump(mode="json") if isl_evt is not None else None,
            "auto_sent": delivered_msg is not None,
            "requires_doctor_confirmation": delivered_msg is None,
            "message_id": delivered_msg.message_id if delivered_msg is not None else None,
        }

    async def send_doctor_text(
        self,
        consultation_id: str,
        *,
        text: str,
        source_mode: Literal["mic_edited", "typed", "prepared_sample"] = "typed",
        stt_confidence: float | None = None,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        fallback_mode: Literal["caption_only", "english_fingerspelling"] = "caption_only",
        message_id: str | None = None,
    ) -> ConsultationMessageRecord:
        cid = validate_consultation_id(consultation_id)
        req = DoctorResponseBroadcastRequest(
            message_id=message_id or f"doc-live-{uuid4().hex[:10]}",
            text=text,
            source_mode=source_mode,
            stt_confidence=stt_confidence,
            fallback_mode=fallback_mode,
            avatar_id=avatar_id,
        )
        signed = self.build_doctor_signed_payload(req)
        trans_evt = TranslatedISLEvent(
            consultation_id=cid,
            transcript=signed.transcript,
            isl_glosses=signed.isl_glosses,
            non_manual_cues=signed.non_manual_cues,
            clinical_slots=signed.clinical_slots,
            playback_plan=signed.playback_plan,
            translation_latency_ms=signed.delivery_latency_ms,
            warnings=signed.warnings,
        )
        await self._hub.publish_ephemeral_event(cid, trans_evt.model_dump(mode="json"))

        any_anim = any(s.available for s in signed.playback_plan.steps)
        anim_evt = AvatarPlaybackStateEvent(
            consultation_id=cid,
            logical_event="avatar.animation.requested" if any_anim else "avatar.animation.unsupported",
            status="queued" if any_anim else "completed",
            subtitle_text=signed.transcript,
            available=any_anim,
            scheduling_latency_ms=signed.delivery_latency_ms,
        ) if hasattr(AvatarPlaybackStateEvent, "logical_event") else AvatarPlaybackStateEvent(
            consultation_id=cid,
            status="queued" if any_anim else "completed",
            subtitle_text=signed.transcript,
            available=any_anim,
            scheduling_latency_ms=signed.delivery_latency_ms,
        )
        await self._hub.publish_ephemeral_event(cid, anim_evt.model_dump(mode="json"))

        rec = ConsultationMessageRecord(
            message_id=req.message_id,
            consultation_id=cid,
            sender_role="doctor",
            event_kind="doctor_signed_response",
            is_prepared_sample=False,
            payload=signed.model_dump(mode="json"),
        )
        _, stored = await self._hub.publish_message(rec)
        return stored

    async def publish_patient_pain_report(
        self,
        consultation_id: str,
        req: PatientPainReportRequest,
    ) -> ConsultationMessageRecord:
        cid = validate_consultation_id(consultation_id)
        if not req.confirmed:
            raise ValueError("Explicit patient confirmation is required before sending a pain report.")
        region_label = req.body_region_label.strip() or req.body_region.replace("_", " ").title()
        symptom_label = req.symptom.replace("_", " ")
        all_labels = [
            (r.body_region_label.strip() or r.body_region.replace("_", " ").title())
            for r in req.regions
        ] or [region_label]
        joined_regions = ", ".join(all_labels).lower()
        intensity_part = f", intensity {req.intensity}/10" if req.intensity is not None else ""
        duration_part = f", duration {req.duration.strip()}" if req.duration.strip() else ""
        note_part = f" Note: {req.note.strip()}" if req.note.strip() else ""
        transcript_text = (
            f"Patient reports {symptom_label} in the {joined_regions}{intensity_part}{duration_part}.{note_part} "
            "(Patient-reported, not a diagnosis.)"
        )
        evt = PatientPainReportedEvent(
            consultation_id=cid,
            body_region=req.body_region,
            body_region_label=region_label,
            side=req.side,
            symptom=req.symptom,
            intensity=req.intensity,
            duration=req.duration.strip(),
            view=req.view,
            note=req.note.strip(),
            regions=[r.model_dump(mode="json") for r in req.regions]
            or [
                {
                    "body_region": req.body_region,
                    "body_region_label": region_label,
                    "side": req.side,
                    "view": req.view,
                    "intensity": req.intensity,
                    "symptom": req.symptom,
                    "duration": req.duration.strip(),
                    "note": req.note.strip(),
                }
            ],
            transcript_text=transcript_text,
            patient_reported_only=True,
        )
        rec = ConsultationMessageRecord(
            message_id=req.message_id,
            consultation_id=cid,
            sender_role="patient",
            event_kind="patient_pain_report",
            is_prepared_sample=False,
            payload=evt.model_dump(mode="json"),
        )
        await self._hub.publish_ephemeral_event(cid, evt.model_dump(mode="json"))
        _, stored = await self._hub.publish_message(rec)
        return stored

"""Real-time Patient <-> Doctor streaming bridge connecting Phase 4F engines to ConsultationHub."""

from __future__ import annotations

import base64
import logging
import threading
import time
from dataclasses import dataclass, field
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
    PatientRecognitionBroadcastRequest,
    validate_consultation_id,
)
from cedalion.schemas.realtime_events import (
    DoctorTranscriptEvent,
    FinalizedGlossEvent,
    PartialRecognitionEvent,
    UncertaintyConfirmationEvent,
)
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.clinical_expressions import match_clinical_expression
from cedalion.speech.audio_utils import decode_audio_bytes
from cedalion.speech.speech_processor import SpeechProcessor
from cedalion.speech.streaming_doctor import DoctorStreamingSession
from cedalion.vision.diagnostics import inspect_feature_pipeline, inspect_landmark_frame
from cedalion.vision.extractor import MediaPipeHolisticExtractor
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
                self._mp_extractor = MediaPipeHolisticExtractor(model_path, video_mode=False)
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
    ) -> dict[str, object]:
        state = self._get_room_state(consultation_id)
        state.frames_captured_total += 1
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

        raw_bytes = base64.b64decode(image_b64, validate=True)
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Failed to decode video_frame image bytes.")

        extractor = self._get_mediapipe_extractor()
        if extractor is None:
            raise RuntimeError("MediaPipe HolisticLandmarker is not available on this server.")

        t_mp0 = time.perf_counter()
        with self._mp_lock:
            frame = extractor.process_bgr_frame(bgr, frame_index=frame_index, timestamp_ms=timestamp_ms)
        extraction_ms = round((time.perf_counter() - t_mp0) * 1000.0, 2)

        return await self.process_patient_landmark_frame(
            consultation_id,
            frame,
            simulated_slow_ms=simulated_slow_ms,
            debug=debug,
            extraction_ms=extraction_ms,
            captured_frame_number=state.frames_captured_total,
            capture_fps=capture_fps,
        )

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

            ack: dict[str, object] = {
                "type": "patient_frame_ack",
                "consultation_id": consultation_id,
                "accepted": True,
                "quality_ok": summary.quality_ok,
                "dropped_backpressure": False,
                "windows_evaluated": state.patient_pipeline.metrics.windows_evaluated,
                "duplicate_glosses_suppressed": state.patient_pipeline.metrics.duplicate_glosses_suppressed,
                "frames_received": state.patient_pipeline.metrics.frames_received,
                "frames_dropped_backpressure": state.frames_dropped_busy
                + state.patient_pipeline.metrics.frames_dropped_backpressure,
                "backend": self.active_backend_info(),
            }
            if debug:
                elapsed_s = max(1e-3, time.perf_counter() - state.capture_started_perf)
                proc_fps = state.patient_pipeline.metrics.frames_received / elapsed_s
                snap = state.patient_pipeline.debug_snapshot()
                snap["frames_captured_total"] = state.frames_captured_total
                snap["total_dropped_frames"] = (
                    state.frames_dropped_busy
                    + state.patient_pipeline.metrics.frames_dropped_backpressure
                    + state.patient_pipeline.metrics.frames_dropped_camera_gap
                )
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
        message_id: str | None = None,
    ) -> ConsultationMessageRecord:
        cid = validate_consultation_id(consultation_id)
        req = DoctorResponseBroadcastRequest(
            message_id=message_id or f"doc-live-{uuid4().hex[:10]}",
            text=text,
            source_mode=source_mode,
            stt_confidence=stt_confidence,
            avatar_id=avatar_id,
        )
        signed = self.build_doctor_signed_payload(req)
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

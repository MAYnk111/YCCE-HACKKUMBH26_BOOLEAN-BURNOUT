"""WebSocket endpoints for live patient ISL landmarks and doctor speech streaming."""

from __future__ import annotations

import base64
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError

from cedalion.api.deps import AppContainer
from cedalion.core.exceptions import AuthenticationError
from cedalion.core.logging import session_id_ctx
from cedalion.core.security import authenticate_websocket
from cedalion.schemas.sign_recognition import (
    SignRecognitionWSClientEvent,
    SignRecognitionWSServerEvent,
)
from cedalion.schemas.speech import SpeechWSClientEvent, SpeechWSServerEvent
from cedalion.speech.pipeline import DoctorSpeechToISLPipeline

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websockets"])


@router.websocket("/ws/sign-recognition")
async def ws_sign_recognition(websocket: WebSocket) -> None:
    """Real-time landmark stream -> continuous ISL glosses & clinical reconstruction."""
    container: AppContainer = websocket.app.state.container
    try:
        user = authenticate_websocket(websocket, container.settings)
    except AuthenticationError as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=exc.message)
        return

    requested_sid = websocket.query_params.get("session_id")
    session = await container.ws_manager.connect(
        websocket,
        channel="sign-recognition",
        user_uid=user.uid,
        requested_session_id=requested_sid,
    )
    token_ctx = session_id_ctx.set(session.session_id)
    container.sign_recognizer.start_session(session.session_id)

    try:
        await websocket.send_json(
            SignRecognitionWSServerEvent(
                type="session_ack",
                session_id=session.session_id,
                model_ready=container.sign_recognizer.is_model_loaded,
                message="Connected to Cedalion sign-recognition stream.",
            ).model_dump(mode="json")
        )

        while True:
            raw_text = await websocket.receive_text()
            try:
                payload = SignRecognitionWSClientEvent.model_validate(json.loads(raw_text))
            except (json.JSONDecodeError, ValidationError) as exc:
                await websocket.send_json(
                    SignRecognitionWSServerEvent(
                        type="error",
                        session_id=session.session_id,
                        model_ready=container.sign_recognizer.is_model_loaded,
                        message=f"Invalid sign-recognition event payload: {exc}",
                    ).model_dump(mode="json")
                )
                continue

            if payload.type == "ping":
                await websocket.send_json(
                    SignRecognitionWSServerEvent(
                        type="pong",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        model_ready=container.sign_recognizer.is_model_loaded,
                    ).model_dump(mode="json")
                )
            elif payload.type == "session_start":
                await websocket.send_json(
                    SignRecognitionWSServerEvent(
                        type="session_ack",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        model_ready=container.sign_recognizer.is_model_loaded,
                        message="Sign-recognition session initialized.",
                    ).model_dump(mode="json")
                )
            elif payload.type == "landmark_frame":
                if payload.frame is None:
                    await websocket.send_json(
                        SignRecognitionWSServerEvent(
                            type="error",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            model_ready=container.sign_recognizer.is_model_loaded,
                            message="landmark_frame event requires 'frame' payload.",
                        ).model_dump(mode="json")
                    )
                    continue
                summary = container.landmark_processor.validate_and_summarize(payload.frame)
                buf_len = container.sign_recognizer.push_frame(session.session_id, payload.frame)
                session.frames_received += 1
                await websocket.send_json(
                    SignRecognitionWSServerEvent(
                        type="frame_ack",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        model_ready=container.sign_recognizer.is_model_loaded,
                        message=(
                            f"Buffered frame {summary.frame_index} "
                            f"(quality_ok={summary.quality_ok}, buffer_len={buf_len})."
                        ),
                    ).model_dump(mode="json")
                )
            elif payload.type == "end_of_utterance":
                if not container.sign_recognizer.is_model_loaded:
                    await websocket.send_json(
                        SignRecognitionWSServerEvent(
                            type="clarification_required",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            needs_confirmation=True,
                            model_ready=False,
                            clarification_prompt=(
                                "ISL recognition model is not loaded yet (scheduled for Phase 4)."
                            ),
                            message="No recognition checkpoint loaded.",
                        ).model_dump(mode="json")
                    )
                    continue

                oh_out = container.sign_recognizer.recognize_clinical_buffered(session.session_id)
                if oh_out is not None:
                    sov_payload = dict(oh_out.sov_frame)
                    sov_payload["top_predictions"] = [
                        {
                            "canonical_gloss": c.canonical_gloss,
                            "raw_label": c.raw_label,
                            "confidence": c.confidence,
                            "clinical_status": c.clinical_status,
                        }
                        for c in oh_out.top_predictions
                    ]
                    sov_payload["clinical_mapping_status"] = oh_out.clinical_mapping_status
                    await websocket.send_json(
                        SignRecognitionWSServerEvent(
                            type="clarification_required" if oh_out.needs_confirmation else "final_translation",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            gloss_sequence=oh_out.gloss_sequence,
                            clinical_english=oh_out.clinical_english,
                            sov_frame=sov_payload,
                            confidence=oh_out.confidence,
                            confidence_level=oh_out.confidence_level,
                            needs_confirmation=oh_out.needs_confirmation,
                            clarification_prompt=oh_out.clarification_prompt,
                            warnings=oh_out.warnings,
                            model_ready=True,
                        ).model_dump(mode="json")
                    )
                    continue

                tokens, confidence = container.sign_recognizer.recognize_buffered(session.session_id)
                recon = container.gloss_reconstructor.reconstruct_clinical(
                    tokens,
                    utterance_confidence=confidence,
                )
                await websocket.send_json(
                    SignRecognitionWSServerEvent(
                        type="clarification_required" if recon.needs_confirmation else "final_translation",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        gloss_sequence=recon.gloss_sequence,
                        clinical_english=recon.clinical_english,
                        sov_frame=recon.sov_frame,
                        confidence=recon.confidence,
                        confidence_level=recon.confidence_level,
                        needs_confirmation=recon.needs_confirmation,
                        clarification_prompt=recon.clarification_prompt,
                        warnings=recon.warnings,
                        model_ready=True,
                    ).model_dump(mode="json")
                )
    except WebSocketDisconnect:
        logger.info("Client disconnected from ws/sign-recognition")
    finally:
        container.sign_recognizer.end_session(session.session_id)
        container.ws_manager.disconnect(session.session_id)
        session_id_ctx.reset(token_ctx)


@router.websocket("/ws/speech")
async def ws_speech(websocket: WebSocket) -> None:
    """Doctor speech stream -> transcript -> ISL glosses -> Sign Kit & captions."""
    container: AppContainer = websocket.app.state.container
    try:
        user = authenticate_websocket(websocket, container.settings)
    except AuthenticationError as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=exc.message)
        return

    requested_sid = websocket.query_params.get("session_id")
    session = await container.ws_manager.connect(
        websocket,
        channel="speech",
        user_uid=user.uid,
        requested_session_id=requested_sid,
    )
    token_ctx = session_id_ctx.set(session.session_id)
    container.speech_processor.start_session(session.session_id)
    speech_pipeline = DoctorSpeechToISLPipeline(
        container.speech_processor,
        container.text_to_isl,
        container.signkit_adapter,
    )
    stream_encoding = "pcm_s16le"
    stream_sr = 16000

    try:
        await websocket.send_json(
            SpeechWSServerEvent(
                type="session_ack",
                session_id=session.session_id,
                stt_ready=container.speech_processor.is_stt_ready,
                signkit_ready=container.signkit_adapter.is_ready,
                message="Connected to Cedalion speech stream.",
            ).model_dump(mode="json")
        )

        while True:
            raw_text = await websocket.receive_text()
            try:
                payload = SpeechWSClientEvent.model_validate(json.loads(raw_text))
            except (json.JSONDecodeError, ValidationError) as exc:
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="error",
                        session_id=session.session_id,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                        message=f"Invalid speech event payload: {exc}",
                    ).model_dump(mode="json")
                )
                continue

            if payload.type == "ping":
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="pong",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                    ).model_dump(mode="json")
                )
            elif payload.type in {"session_start", "audio_config"}:
                stream_encoding = payload.encoding
                stream_sr = payload.sample_rate_hz
                container.speech_processor.start_session(session.session_id)
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="session_ack",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                        message=f"Speech stream configured ({stream_sr} Hz, {stream_encoding}).",
                    ).model_dump(mode="json")
                )
            elif payload.type == "audio_chunk":
                if not payload.audio_b64:
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="error",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message="audio_chunk requires base64-encoded 'audio_b64'.",
                        ).model_dump(mode="json")
                    )
                    continue
                try:
                    audio_bytes = base64.b64decode(payload.audio_b64, validate=True)
                    container.speech_processor.push_audio_chunk(
                        session.session_id,
                        audio_bytes,
                        encoding=payload.encoding or stream_encoding,
                        sample_rate_hz=payload.sample_rate_hz or stream_sr,
                    )
                except Exception as exc:
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="error",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message=f"Invalid audio_chunk payload: {exc}",
                        ).model_dump(mode="json")
                    )
                    continue

                buf_audio = container.speech_processor.get_session_audio(session.session_id)
                if container.speech_processor.is_stt_ready and len(buf_audio) >= 8000:
                    stt = container.speech_processor.transcribe_waveform(buf_audio)
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="stt_partial",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            transcript=stt.text or None,
                            confidence=stt.confidence,
                            is_uncertain=stt.is_uncertain,
                            warnings=stt.warnings,
                            stt_ready=True,
                            signkit_ready=container.signkit_adapter.is_ready,
                        ).model_dump(mode="json")
                    )
                else:
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="stt_partial",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            transcript=None,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message=(
                                "Buffering audio chunk."
                                if container.speech_processor.is_stt_ready
                                else "Audio chunk received; Faster-Whisper STT model not loaded in this environment."
                            ),
                        ).model_dump(mode="json")
                    )
            elif payload.type == "transcript_input":
                if not payload.text or not payload.text.strip():
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="error",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message="transcript_input requires non-empty 'text'.",
                        ).model_dump(mode="json")
                    )
                    continue
                res = speech_pipeline.process_text(payload.text)
                plan = res.playback_plan
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="patient_signed_output",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        transcript=res.transcript,
                        confidence=1.0,
                        is_uncertain=False,
                        caption_text=plan.caption_text if plan else res.transcript,
                        isl_glosses=res.conversion.glosses if res.conversion else [],
                        non_manual_cues=res.conversion.non_manual_cues if res.conversion else [],
                        clinical_slots=res.conversion.clinical_slots if res.conversion else {},
                        animations=plan.steps if plan else [],
                        missing_glosses=plan.missing_glosses if plan else [],
                        coverage_ratio=plan.coverage_ratio if plan else 0.0,
                        warnings=res.warnings,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                    ).model_dump(mode="json")
                )
            elif payload.type == "end_of_speech":
                buf_audio = container.speech_processor.get_session_audio(session.session_id)
                if len(buf_audio) > 0 and container.speech_processor.is_stt_ready:
                    res = speech_pipeline.process_waveform(buf_audio)
                    plan = res.playback_plan
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="patient_signed_output" if plan else "stt_final",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            transcript=res.transcript,
                            confidence=res.stt_confidence,
                            is_uncertain=res.is_uncertain,
                            caption_text=plan.caption_text if plan else res.transcript,
                            isl_glosses=res.conversion.glosses if res.conversion else [],
                            non_manual_cues=res.conversion.non_manual_cues if res.conversion else [],
                            clinical_slots=res.conversion.clinical_slots if res.conversion else {},
                            animations=plan.steps if plan else [],
                            missing_glosses=plan.missing_glosses if plan else [],
                            coverage_ratio=plan.coverage_ratio if plan else 0.0,
                            warnings=res.warnings,
                            stt_ready=True,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message=None if res.transcript else "No speech transcribed from audio.",
                        ).model_dump(mode="json")
                    )
                else:
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="stt_final",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message="End of speech acknowledged.",
                        ).model_dump(mode="json")
                    )
                container.speech_processor.start_session(session.session_id)
    except WebSocketDisconnect:
        logger.info("Client disconnected from ws/speech")
    finally:
        container.speech_processor.end_session(session.session_id)
        container.ws_manager.disconnect(session.session_id)
        session_id_ctx.reset(token_ctx)


@router.websocket("/ws/consultation/{consultation_id}")
async def ws_consultation_room(websocket: WebSocket, consultation_id: str) -> None:
    """Two-sided Patient <-> Doctor consultation room WebSocket with room isolation and dedup."""
    from cedalion.schemas.consultation_live import PatientPainReportRequest, validate_consultation_id

    container: AppContainer = websocket.app.state.container
    try:
        user = authenticate_websocket(websocket, container.settings)
    except AuthenticationError as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=exc.message)
        return

    role = (websocket.query_params.get("role") or "").strip().lower()
    if role not in {"patient", "doctor"}:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Query param 'role' must be 'patient' or 'doctor'.")
        return
    if container.settings.auth_mode == "required" and user.role not in {role, "admin"}:
        await websocket.close(
            code=status.WS_1008_POLICY_VIOLATION,
            reason=f"Authenticated role '{user.role}' cannot join as '{role}'.",
        )
        return

    try:
        cid = validate_consultation_id(consultation_id)
    except ValueError as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=str(exc))
        return

    client_id = (websocket.query_params.get("client_id") or "").strip()[:64] or None
    room, conn = await container.consultation_hub.connect(
        websocket,
        consultation_id=cid,
        role=role,  # type: ignore[arg-type]
        client_id=client_id,
    )
    pat_cnt, doc_cnt = container.consultation_hub.role_counts(cid)

    try:
        await websocket.send_json(
            {
                "schema_version": "1.0.0",
                "type": "room_sync",
                "consultation_id": cid,
                "role": role,
                "connection_id": conn.connection_id,
                "room_event_seq": room.event_seq,
                "patient_connected_count": pat_cnt,
                "doctor_connected_count": doc_cnt,
                "history": [m.model_dump(mode="json") for m in room.history],
                "model_ready": container.clinical_recognizer.is_ready,
                "stt_ready": container.speech_processor.is_stt_ready,
                "signkit_ready": container.signkit_adapter.is_ready,
                "streaming_backend": container.realtime_bridge.active_backend_info(),
            }
        )
        await container.consultation_hub.broadcast_presence(cid)

        while True:
            raw = await websocket.receive_text()
            if len(raw) > 2_097_152:
                await websocket.send_json({"type": "error", "message": "Message payload exceeds 2 MB limit."})
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError as exc:
                await websocket.send_json({"type": "error", "message": f"Invalid JSON payload: {exc}"})
                continue

            mtype = str(msg.get("type", ""))
            if mtype != "video_frame" and len(raw) > 262144:
                await websocket.send_json({"type": "error", "message": "Message payload exceeds 256 KB limit."})
                continue
            if mtype == "ping":
                await websocket.send_json({"type": "pong", "consultation_id": cid, "room_event_seq": room.event_seq})
            elif mtype == "video_frame":
                if role != "patient":
                    await websocket.send_json({"type": "error", "message": "Only patient role may stream video_frame."})
                    continue
                img_b64 = msg.get("image_b64")
                if not img_b64 or not isinstance(img_b64, str):
                    await websocket.send_json({"type": "error", "message": "video_frame requires base64 'image_b64'."})
                    continue
                try:
                    raw_cap_fps = msg.get("capture_fps")
                    ack = await container.realtime_bridge.process_patient_video_frame_b64(
                        cid,
                        img_b64,
                        timestamp_ms=int(msg.get("timestamp_ms", 0)),
                        frame_index=int(msg.get("frame_index", 0)),
                        simulated_slow_ms=float(msg.get("simulated_slow_ms", 0.0)),
                        debug=bool(msg.get("debug", False)),
                        capture_fps=float(raw_cap_fps) if raw_cap_fps is not None else None,
                        mirrored_preview=bool(msg.get("mirrored_preview"))
                        if "mirrored_preview" in msg
                        else None,
                    )
                    # Continuous 24-keyword sign_ds live bridge: feed every incoming Flutter WS
                    # camera frame into the per-session sliding-window SignDSContinuousRecognizer
                    # inside a worker thread so the WS event loop never stalls.
                    mp_model = container.landmark_processor._model_path  # noqa: SLF001
                    if container.landmark_processor.is_mediapipe_ready and mp_model is not None:
                        try:
                            import asyncio as _asyncio
                            import base64 as _b64
                            import time as _time
                            import cv2 as _cv2
                            import numpy as _np
                            from cedalion.api.v1.recognition import _get_sign_ds_extractor, _get_sign_ds_stream

                            _frame_idx = int(msg.get("frame_index", 0))
                            _ts_ms = int(msg.get("timestamp_ms", 0))

                            def _run_sign_ds_step() -> dict[str, Any] | None:
                                _raw_b64 = img_b64.split(",", 1)[-1]
                                _arr = _np.frombuffer(_b64.b64decode(_raw_b64), dtype=_np.uint8)
                                _bgr = _cv2.imdecode(_arr, _cv2.IMREAD_COLOR)
                                if _bgr is None or _bgr.size == 0:
                                    logger.warning(
                                        "WS sign_ds decode_fail room=%s frame=%d",
                                        cid,
                                        _frame_idx,
                                    )
                                    return None
                                # Preserve aspect ratio and cap oversized Android captures
                                # (90-150 KB full-res frames) to 640px max side so MediaPipe
                                # Holistic stays fast (~50-70 ms instead of 2-3 s/frame).
                                _h, _w = _bgr.shape[:2]
                                if max(_h, _w) > 640:
                                    _scale = 640.0 / float(max(_h, _w))
                                    _bgr = _cv2.resize(
                                        _bgr,
                                        (max(1, int(round(_w * _scale))), max(1, int(round(_h * _scale)))),
                                        interpolation=_cv2.INTER_AREA,
                                    )
                                _ext, _lock = _get_sign_ds_extractor(mp_model)
                                _t_mp = _time.perf_counter()
                                with _lock:
                                    _fr = _ext.process_bgr_frame(
                                        _bgr,
                                        frame_index=_frame_idx,
                                        timestamp_ms=_ts_ms,
                                    )
                                _mp_ms = round((_time.perf_counter() - _t_mp) * 1000.0, 2)
                                _stream = _get_sign_ds_stream(cid)
                                _step = _stream.push_frame(
                                    _fr,
                                    timestamp_ms=_ts_ms,
                                    mediapipe_ms=_mp_ms,
                                )
                                return _step.to_dict()

                            _sds_dict = await _asyncio.to_thread(_run_sign_ds_step)
                            if _sds_dict is not None:
                                ack["sign_ds"] = _sds_dict
                                _accepted = _sds_dict.get("accepted_event")
                                _accepted_kw = _accepted.get("keyword") if isinstance(_accepted, dict) else None
                                if _accepted_kw or _frame_idx == 0 or _frame_idx % 10 == 0:
                                    logger.info(
                                        "WS sign_ds room=%s frame=%d status=%s hands=%s pred=%s "
                                        "raw_conf=%s ema_conf=%s accepted=%s buf=%s mp_ms=%s inf_ms=%s",
                                        cid,
                                        _frame_idx,
                                        _sds_dict.get("status"),
                                        _sds_dict.get("valid_hand_frames"),
                                        _sds_dict.get("top_keyword"),
                                        _sds_dict.get("raw_confidence"),
                                        _sds_dict.get("smoothed_confidence"),
                                        _accepted_kw,
                                        _sds_dict.get("buffer_size"),
                                        (_sds_dict.get("latency_ms") or {}).get("mediapipe_ms"),
                                        (_sds_dict.get("latency_ms") or {}).get("inference_ms"),
                                    )
                        except Exception as _sds_exc:  # noqa: BLE001
                            logger.warning("WS sign_ds bridge skipped frame cleanly: %s", _sds_exc)
                    await websocket.send_json(ack)
                except Exception as exc:  # noqa: BLE001
                    try:
                        await websocket.send_json({"type": "error", "message": f"video_frame failed: {exc}"})
                    except Exception:  # noqa: BLE001
                        break
            elif mtype == "landmark_frame":
                if role != "patient":
                    await websocket.send_json({"type": "error", "message": "Only patient role may stream landmark_frame."})
                    continue
                try:
                    from cedalion.schemas.sign_recognition import LandmarkFrame

                    frame_obj = LandmarkFrame.model_validate(msg.get("frame") or {})
                    raw_cap_fps = msg.get("capture_fps")
                    ack = await container.realtime_bridge.process_patient_landmark_frame(
                        cid,
                        frame_obj,
                        simulated_slow_ms=float(msg.get("simulated_slow_ms", 0.0)),
                        debug=bool(msg.get("debug", False)),
                        capture_fps=float(raw_cap_fps) if raw_cap_fps is not None else None,
                    )
                    await websocket.send_json(ack)
                except Exception as exc:  # noqa: BLE001
                    await websocket.send_json({"type": "error", "message": f"Invalid landmark_frame: {exc}"})
            elif mtype == "patient_stream_stop":
                if role != "patient":
                    await websocket.send_json({"type": "error", "message": "Only patient role may finalize patient_stream_stop."})
                    continue
                fin, _ = await container.realtime_bridge.finalize_patient_stream(
                    cid,
                    message_id=msg.get("message_id"),
                )
                await websocket.send_json(fin.model_dump(mode="json"))
            elif mtype == "doctor_audio_chunk":
                if role != "doctor":
                    await websocket.send_json({"type": "error", "message": "Only doctor role may send doctor_audio_chunk."})
                    continue
                audio_b64 = msg.get("audio_b64")
                if not audio_b64 or not isinstance(audio_b64, str):
                    await websocket.send_json({"type": "error", "message": "doctor_audio_chunk requires 'audio_b64'."})
                    continue
                try:
                    ack = await container.realtime_bridge.push_doctor_audio_chunk(
                        cid,
                        audio_b64=audio_b64,
                        encoding=msg.get("encoding", "pcm_s16le"),
                        sample_rate_hz=int(msg.get("sample_rate_hz", 16000)),
                    )
                    await websocket.send_json(ack)
                except Exception as exc:  # noqa: BLE001
                    await websocket.send_json({"type": "error", "message": f"doctor_audio_chunk failed: {exc}"})
            elif mtype == "doctor_audio_interrupt":
                if role != "doctor":
                    await websocket.send_json({"type": "error", "message": "Only doctor role may interrupt doctor audio."})
                    continue
                evt = await container.realtime_bridge.interrupt_doctor_audio(cid)
                await websocket.send_json(
                    {
                        "type": "doctor_audio_interrupted",
                        "consultation_id": cid,
                        "partial_transcript": evt.transcript if evt else "",
                    }
                )
            elif mtype == "doctor_audio_stop":
                if role != "doctor":
                    await websocket.send_json({"type": "error", "message": "Only doctor role may stop doctor audio."})
                    continue
                try:
                    res = await container.realtime_bridge.finalize_doctor_audio(
                        cid,
                        auto_send=bool(msg.get("auto_send", False)),
                        avatar_id=msg.get("avatar_id", "ybot"),
                        message_id=msg.get("message_id"),
                    )
                    await websocket.send_json(res)
                except Exception as exc:  # noqa: BLE001
                    await websocket.send_json({"type": "error", "message": f"doctor_audio_stop failed: {exc}"})
            elif mtype == "doctor_text_send":
                if role != "doctor":
                    await websocket.send_json({"type": "error", "message": "Only doctor role may send doctor_text_send."})
                    continue
                txt = str(msg.get("text") or "").strip()
                if not txt:
                    await websocket.send_json({"type": "error", "message": "doctor_text_send requires non-empty 'text'."})
                    continue
                stored = await container.realtime_bridge.send_doctor_text(
                    cid,
                    text=txt,
                    source_mode=msg.get("source_mode", "typed"),
                    stt_confidence=msg.get("stt_confidence"),
                    avatar_id=msg.get("avatar_id", "ybot"),
                    fallback_mode=msg.get("fallback_mode", "caption_only"),
                    message_id=msg.get("message_id"),
                )
                await websocket.send_json({"type": "doctor_text_ack", "message_id": stored.message_id})
            elif mtype in {"patient_pain_report", "patient.pain.reported"}:
                if role != "patient":
                    await websocket.send_json({"type": "error", "message": "Only patient role may send patient_pain_report."})
                    continue
                try:
                    raw_pain = {k: v for k, v in msg.items() if k != "type"}
                    pain_req = PatientPainReportRequest.model_validate(raw_pain)
                    stored = await container.realtime_bridge.publish_patient_pain_report(cid, pain_req)
                    await websocket.send_json(
                        {
                            "type": "patient_pain_report_ack",
                            "message_id": stored.message_id,
                            "body_region": pain_req.body_region,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    await websocket.send_json({"type": "error", "message": f"Invalid patient_pain_report: {exc}"})
            elif mtype == "developer_debug_mode":
                if role != "doctor":
                    await websocket.send_json({"type": "error", "message": "Only doctor role may toggle developer_debug_mode."})
                    continue
                enabled = bool(msg.get("enabled", False))
                container.realtime_bridge.set_developer_debug(cid, enabled)
                await websocket.send_json({"type": "developer_debug_ack", "enabled": enabled})
            elif mtype in {
                "webrtc_ready",
                "webrtc_offer",
                "webrtc_answer",
                "webrtc_ice",
                "webrtc_hangup",
                "media_state",
            }:
                raw_target_role = str(msg.get("target_role") or "").strip().lower()
                target_role = raw_target_role if raw_target_role in {"patient", "doctor"} else None
                raw_target_conn = str(msg.get("target_connection_id") or "").strip() or None
                clean_msg = {
                    k: v
                    for k, v in msg.items()
                    if k not in {"sender_connection_id", "sender_role", "consultation_id", "room_event_seq"}
                }
                await container.consultation_hub.relay_ephemeral_signal(
                    cid,
                    sender_connection_id=conn.connection_id,
                    sender_role=role,  # type: ignore[arg-type]
                    event_payload=clean_msg,
                    target_role=target_role,  # type: ignore[arg-type]
                    target_connection_id=raw_target_conn,
                )
            elif mtype in {
                "partial_recognition",
                "doctor_transcript",
                "avatar_playback_state",
                "playback_started",
                "playback_completed",
                "subtitle_update",
                "uncertainty_confirmation",
            }:
                await container.consultation_hub.publish_ephemeral_event(
                    cid,
                    {**msg, "sender_role": role},
                )
            else:
                await websocket.send_json({"type": "error", "message": f"Unsupported inbound consultation WS event '{mtype}'."})
    except WebSocketDisconnect:
        logger.info("Consultation WS disconnected room=%s role=%s", cid, role)
    finally:
        container.realtime_bridge.cleanup_role(cid, role)  # type: ignore[arg-type]
        container.consultation_hub.disconnect(cid, conn.connection_id)
        try:
            await container.consultation_hub.broadcast_presence(cid)
        except Exception:  # noqa: BLE001
            pass

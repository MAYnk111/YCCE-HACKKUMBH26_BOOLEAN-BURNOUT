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
    from cedalion.schemas.consultation_live import validate_consultation_id

    container: AppContainer = websocket.app.state.container
    try:
        _ = authenticate_websocket(websocket, container.settings)
    except AuthenticationError as exc:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason=exc.message)
        return

    role = (websocket.query_params.get("role") or "").strip().lower()
    if role not in {"patient", "doctor"}:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Query param 'role' must be 'patient' or 'doctor'.")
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
            }
        )
        await container.consultation_hub.broadcast_presence(cid)

        while True:
            raw = await websocket.receive_text()
            if len(raw) > 65536:
                await websocket.send_json({"type": "error", "message": "Message payload exceeds 64 KB limit."})
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError as exc:
                await websocket.send_json({"type": "error", "message": f"Invalid JSON payload: {exc}"})
                continue

            mtype = str(msg.get("type", ""))
            if mtype == "ping":
                await websocket.send_json({"type": "pong", "consultation_id": cid, "room_event_seq": room.event_seq})
            elif mtype in {"partial_recognition", "doctor_transcript", "avatar_playback_state", "subtitle_update"}:
                await container.consultation_hub.publish_ephemeral_event(
                    cid,
                    {**msg, "sender_role": role},
                )
            else:
                await websocket.send_json({"type": "error", "message": f"Unsupported inbound consultation WS event '{mtype}'."})
    except WebSocketDisconnect:
        logger.info("Consultation WS disconnected room=%s role=%s", cid, role)
    finally:
        container.consultation_hub.disconnect(cid, conn.connection_id)
        try:
            await container.consultation_hub.broadcast_presence(cid)
        except Exception:  # noqa: BLE001
            pass

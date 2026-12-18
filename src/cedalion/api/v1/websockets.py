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
                tokens, confidence = container.sign_recognizer.recognize_buffered(session.session_id)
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
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="session_ack",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                        message=f"Speech stream configured ({payload.sample_rate_hz} Hz, {payload.encoding}).",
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
                except Exception:
                    await websocket.send_json(
                        SpeechWSServerEvent(
                            type="error",
                            session_id=session.session_id,
                            sequence_id=payload.sequence_id,
                            stt_ready=container.speech_processor.is_stt_ready,
                            signkit_ready=container.signkit_adapter.is_ready,
                            message="Invalid base64 audio_b64 payload.",
                        ).model_dump(mode="json")
                    )
                    continue

                transcript = container.speech_processor.transcribe_chunk(
                    audio_bytes, sample_rate_hz=payload.sample_rate_hz
                )
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="stt_partial",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        transcript=transcript,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                        message=(
                            None
                            if container.speech_processor.is_stt_ready
                            else "Audio chunk received; Faster-Whisper STT model scheduled for Phase 7."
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
                conversion = container.text_to_isl.convert(payload.text)
                animations, _ = container.signkit_adapter.map_glosses(conversion.glosses)
                await websocket.send_json(
                    SpeechWSServerEvent(
                        type="patient_signed_output",
                        session_id=session.session_id,
                        sequence_id=payload.sequence_id,
                        transcript=payload.text.strip(),
                        caption_text=conversion.high_contrast_caption,
                        isl_glosses=conversion.glosses,
                        animations=animations,
                        stt_ready=container.speech_processor.is_stt_ready,
                        signkit_ready=container.signkit_adapter.is_ready,
                    ).model_dump(mode="json")
                )
            elif payload.type == "end_of_speech":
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
    except WebSocketDisconnect:
        logger.info("Client disconnected from ws/speech")
    finally:
        container.ws_manager.disconnect(session.session_id)
        session_id_ctx.reset(token_ctx)

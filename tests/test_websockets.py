"""Tests for sign-recognition and speech WebSocket endpoints."""

import base64

import pytest
from starlette.websockets import WebSocketDisconnect

from cedalion.core.config import Settings
from cedalion.main import create_app
from fastapi.testclient import TestClient


def _sample_hand():
    return [{"x": 0.1 * i, "y": 0.2, "z": 0.0} for i in range(21)]


def test_ws_sign_recognition_lifecycle(client):
    with client.websocket_connect("/api/v1/ai/ws/sign-recognition?session_id=ws-sign-1") as ws:
        ack = ws.receive_json()
        assert ack["type"] == "session_ack"
        assert ack["session_id"] == "ws-sign-1"
        assert ack["model_ready"] is False

        ws.send_json({"type": "ping", "sequence_id": 1})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert pong["sequence_id"] == 1

        ws.send_json(
            {
                "type": "landmark_frame",
                "sequence_id": 2,
                "frame": {
                    "frame_index": 0,
                    "timestamp_ms": 100,
                    "left_hand": [],
                    "right_hand": _sample_hand(),
                    "pose": [],
                    "face": [],
                },
            }
        )
        frame_ack = ws.receive_json()
        assert frame_ack["type"] == "frame_ack"
        assert "quality_ok=True" in frame_ack["message"]

        ws.send_json({"type": "end_of_utterance", "sequence_id": 3})
        end_evt = ws.receive_json()
        assert end_evt["type"] == "clarification_required"
        assert end_evt["model_ready"] is False
        assert end_evt["needs_confirmation"] is True


def test_ws_sign_recognition_rejects_invalid_hand_landmark_count(client):
    with client.websocket_connect("/api/v1/ai/ws/sign-recognition") as ws:
        _ = ws.receive_json()
        ws.send_json(
            {
                "type": "landmark_frame",
                "frame": {
                    "frame_index": 0,
                    "timestamp_ms": 50,
                    "right_hand": [{"x": 0.1, "y": 0.2, "z": 0.0}],
                },
            }
        )
        err = ws.receive_json()
        assert err["type"] == "error"


def test_ws_speech_lifecycle_and_transcript_to_isl(client):
    with client.websocket_connect("/api/v1/ai/ws/speech?session_id=ws-speech-1") as ws:
        ack = ws.receive_json()
        assert ack["type"] == "session_ack"
        assert ack["session_id"] == "ws-speech-1"
        assert ack["stt_ready"] is False

        ws.send_json(
            {
                "type": "audio_chunk",
                "sequence_id": 1,
                "sample_rate_hz": 16000,
                "audio_b64": base64.b64encode(b"\x00\x00\x01\x00").decode("ascii"),
            }
        )
        partial = ws.receive_json()
        assert partial["type"] == "stt_partial"
        assert partial["stt_ready"] is False

        ws.send_json(
            {
                "type": "transcript_input",
                "sequence_id": 2,
                "text": "I need you to breathe slowly",
            }
        )
        out = ws.receive_json()
        assert out["type"] == "patient_signed_output"
        assert out["caption_text"] == "I need you to breathe slowly"
        assert "BREATHE" in out["isl_glosses"]
        assert len(out["animations"]) == len(out["isl_glosses"])


def test_ws_rejects_unauthenticated_when_auth_required():
    app = create_app(Settings(env="test", auth_mode="required", log_level="WARNING"))
    with TestClient(app) as auth_client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with auth_client.websocket_connect("/api/v1/ai/ws/sign-recognition"):
                pass
        assert exc_info.value.code == 1008

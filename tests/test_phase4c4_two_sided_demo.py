"""Tests for Phase 4C.4 Two-Sided Patient <-> Doctor Hackathon Demo (Scenarios A-H)."""

from __future__ import annotations

import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cedalion.core.config import Settings
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.main import create_app
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import FACE_NONMANUAL_COUNT, HAND_LANDMARKS, POSE_TOTAL_LANDMARKS


def _make_frames(n: int = 12) -> list[dict]:
    frames = []
    for i in range(n):
        pose = [LandmarkPoint(x=0.5, y=0.5, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
        pose[11] = LandmarkPoint(x=0.35, y=0.40, z=0.0, visibility=0.99)
        pose[12] = LandmarkPoint(x=0.65, y=0.40, z=0.0, visibility=0.99)
        lh = [LandmarkPoint(x=0.30 + 0.002 * j, y=0.50, z=0.0) for j in range(HAND_LANDMARKS)]
        rh = [LandmarkPoint(x=0.70 + 0.002 * j, y=0.50, z=0.0) for j in range(HAND_LANDMARKS)]
        face = [LandmarkPoint(x=0.5, y=0.3, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
        frames.append(
            LandmarkFrame(
                frame_index=i,
                timestamp_ms=i * 40,
                left_hand=lh,
                right_hand=rh,
                pose=pose,
                face=face,
                image_width=1920,
                image_height=1080,
            ).model_dump(mode="json")
        )
    return frames


def _make_wav_bytes(duration_s: float = 0.6, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    pcm = (np.sin(2 * np.pi * 440.0 * t) * 8000).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_scenario_a_c_d_patient_doctor_two_way_flow_and_transcribe() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        # Attach stubbed OpenHands clinical recognizer cleanly
        app.state.container.clinical_recognizer = ClinicalRecognitionPipeline(
            GlossReconstructor(app.state.container.safety_guard),
            predict_fn=lambda arr, k: {"top_indices": [0, 1], "top_probs": [0.91, 0.06]},
            gloss_list=["98.sick", "87.Doctor"],
        )

        # Verify launcher, patient, and doctor pages serve cleanly
        assert client.get("/api/v1/ai/demo").status_code == 200
        pat_html = client.get("/api/v1/ai/demo/patient").text
        doc_html = client.get("/api/v1/ai/demo/doctor").text
        assert "/api/v1/ai/ws/consultation/" in pat_html
        assert "/api/v1/ai/ws/consultation/" in doc_html
        assert "not medical certainty" in pat_html.lower()
        assert "/api/v1/ai/speech/transcribe" in doc_html

        with client.websocket_connect("/api/v1/ai/ws/consultation/demo-room-1?role=patient") as ws_pat:
            sync_pat = ws_pat.receive_json()
            assert sync_pat["type"] == "room_sync"
            assert sync_pat["patient_connected_count"] == 1
            _ = ws_pat.receive_json()  # presence_update

            with client.websocket_connect("/api/v1/ai/ws/consultation/demo-room-1?role=doctor") as ws_doc:
                sync_doc = ws_doc.receive_json()
                assert sync_doc["type"] == "room_sync"
                assert sync_doc["doctor_connected_count"] == 1
                _ = ws_pat.receive_json()  # presence_update
                _ = ws_doc.receive_json()  # presence_update

                # Scenario A: Patient recognition -> Doctor receives live
                rec_resp = client.post("/api/v1/ai/recognize/landmarks", json={"frames": _make_frames(14), "top_k": 2})
                assert rec_resp.status_code == 200
                rec_body = rec_resp.json()
                assert rec_body["recognized_sign"] == "SICK"

                bcast_resp = client.post(
                    "/api/v1/ai/demo/consultation/demo-room-1/patient-recognition",
                    json={**rec_body, "message_id": "msg-pat-1", "is_prepared_sample": False},
                )
                assert bcast_resp.status_code == 200
                assert bcast_resp.json()["deduplicated"] is False

                doc_msg = ws_doc.receive_json()
                pat_msg = ws_pat.receive_json()
                assert doc_msg["type"] == "consultation_message"
                assert doc_msg["message"]["sender_role"] == "patient"
                assert doc_msg["message"]["payload"]["recognized_sign"] == "SICK"
                assert doc_msg["message"]["is_prepared_sample"] is False
                assert pat_msg["message"]["message_id"] == "msg-pat-1"

                # Scenario C: Doctor audio -> editable transcript endpoint (unloaded whisper degrades cleanly)
                stt_resp = client.post(
                    "/api/v1/ai/speech/transcribe",
                    files={"audio": ("doc.wav", _make_wav_bytes(), "audio/wav")},
                    data={"encoding": "wav", "sample_rate_hz": "16000"},
                )
                assert stt_resp.status_code == 200
                assert "warnings" in stt_resp.json()

                # Scenario D: Doctor edits/types phrase -> preserves negation + 500 mg + 3 days -> Patient receives avatar plan
                doc_send = client.post(
                    "/api/v1/ai/demo/consultation/demo-room-1/doctor-response",
                    json={
                        "message_id": "msg-doc-1",
                        "text": "You do not take 500 mg tablet at home for 3 days",
                        "source_mode": "mic_edited",
                    },
                )
                assert doc_send.status_code == 200
                pat_recv = ws_pat.receive_json()
                _ = ws_doc.receive_json()
                dp = pat_recv["message"]["payload"]
                assert "NOT" in dp["isl_glosses"]
                assert "500" in dp["isl_glosses"] and "MG" in dp["isl_glosses"]
                assert "HOME" in dp["isl_glosses"]
                assert "HOME" in [s["gloss"] for s in dp["playback_plan"]["steps"] if s["available"]]
                assert "MG" in dp["playback_plan"]["missing_glosses"]


def test_scenario_e_g_h_samples_room_isolation_dedup_and_reset() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/room-alpha?role=doctor") as ws_alpha, \
             client.websocket_connect("/api/v1/ai/ws/consultation/room-beta?role=doctor") as ws_beta:
            assert ws_alpha.receive_json()["type"] == "room_sync"
            assert ws_alpha.receive_json()["type"] == "presence_update"
            assert ws_beta.receive_json()["type"] == "room_sync"
            assert ws_beta.receive_json()["type"] == "presence_update"

            # Scenario E: Ambiguous COLD prepared sample -> triggers clarification, labelled PREPARED SAMPLE
            s_resp = client.post(
                "/api/v1/ai/demo/consultation/room-alpha/sample",
                json={"scenario_id": "ambiguous_cold", "message_id": "sample-cold-1"},
            )
            assert s_resp.status_code == 200
            alpha_evt = ws_alpha.receive_json()
            assert alpha_evt["message"]["is_prepared_sample"] is True
            assert alpha_evt["message"]["payload"]["clinical_mapping_status"] == "semantic_mismatch"
            assert alpha_evt["message"]["payload"]["needs_confirmation"] is True

            # Scenario H (dedup): sending exact same message_id does not duplicate in room-alpha
            dup_resp = client.post(
                "/api/v1/ai/demo/consultation/room-alpha/sample",
                json={"scenario_id": "ambiguous_cold", "message_id": "sample-cold-1"},
            )
            assert dup_resp.status_code == 200
            assert dup_resp.json()["deduplicated"] is True

            # Scenario G (isolation): room-beta history remains completely empty (0 cross-room leaks)
            beta_state = client.get("/api/v1/ai/demo/consultation/room-beta/state").json()
            assert len(beta_state["history"]) == 0
            alpha_state = client.get("/api/v1/ai/demo/consultation/room-alpha/state").json()
            assert len(alpha_state["history"]) == 1

            # Scenario H (reconnect): new client gets exact 1 history message on room_sync (no duplicates)
            with client.websocket_connect("/api/v1/ai/ws/consultation/room-alpha?role=patient") as ws_alpha_pat:
                sync = ws_alpha_pat.receive_json()
                assert len(sync["history"]) == 1
                assert sync["history"][0]["message_id"] == "sample-cold-1"

            # Reset consultation clears room-alpha history and notifies subscribers
            rst = client.post("/api/v1/ai/demo/consultation/room-alpha/reset")
            assert rst.status_code == 200
            assert client.get("/api/v1/ai/demo/consultation/room-alpha/state").json()["history"] == []


def test_scenario_f_invalid_ws_role_room_and_payload_errors() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc_role:
            with client.websocket_connect("/api/v1/ai/ws/consultation/room-valid?role=admin"):
                pass
        assert exc_role.value.code == 1008

        assert client.get("/api/v1/ai/demo/consultation/bad$room/state").status_code == 422

        with client.websocket_connect("/api/v1/ai/ws/consultation/room-valid?role=patient") as ws:
            _ = ws.receive_json()
            _ = ws.receive_json()
            ws.send_text("{not-json")
            err = ws.receive_json()
            assert err["type"] == "error"
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"

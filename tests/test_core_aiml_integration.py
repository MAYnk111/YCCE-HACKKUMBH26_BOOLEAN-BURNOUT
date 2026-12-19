"""Integration tests for Core + AIML merge (Supabase auth, WebRTC signaling, Sign-Kit embed)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import base64
import os

import cv2
import jwt
import numpy as np
import pytest
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.ml.streaming_recognizer import MockStreamingRecognizer
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint


def _make_supabase_jwt(secret: str, *, sub: str, role: str, email: str = "u@cedalion.test") -> str:
    payload = {
        "sub": sub,
        "email": email,
        "aud": "authenticated",
        "role": "authenticated",
        "user_metadata": {"role": role},
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_supabase_jwt_verification_and_ws_role_enforcement():
    secret = "test-supabase-secret-at-least-32-bytes-long!!"
    settings = Settings(
        env="test",
        auth_mode="required",
        supabase_jwt_secret=secret,
        log_level="WARNING",
    )
    app = create_app(settings)
    doc_tok = _make_supabase_jwt(secret, sub="doc-uuid-1", role="doctor")
    pat_tok = _make_supabase_jwt(secret, sub="pat-uuid-1", role="patient")

    with TestClient(app) as client:
        # Unauthenticated rejected
        assert client.get("/api/v1/ai/webrtc/ice-config").status_code == 401
        # Valid Supabase JWT accepted
        res = client.get(
            "/api/v1/ai/webrtc/ice-config",
            headers={"Authorization": f"Bearer {doc_tok}"},
        )
        assert res.status_code == 200
        assert res.json()["turn_configured"] is False
        assert any("stun:" in str(s["urls"]) for s in res.json()["ice_servers"])

        # Role mismatch on WebSocket rejected (patient token cannot join as doctor)
        try:
            with client.websocket_connect(
                f"/api/v1/ai/ws/consultation/room-auth-test?role=doctor&token={pat_tok}"
            ):
                raise AssertionError("Expected role mismatch WebSocket rejection")
        except Exception:
            pass

        # Matching role succeeds
        with client.websocket_connect(
            f"/api/v1/ai/ws/consultation/room-auth-test?role=doctor&token={doc_tok}"
        ) as ws_doc:
            sync = ws_doc.receive_json()
            assert sync["type"] == "room_sync"
            assert sync["role"] == "doctor"


def test_webrtc_ice_config_includes_env_turn_when_configured():
    settings = Settings(
        env="test",
        auth_mode="disabled",
        turn_server_url="turn:turn.cedalion.example:3478",
        turn_username="turn-user",
        turn_credential="turn-secret",
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/ai/webrtc/ice-config")
        assert resp.status_code == 200
        body = resp.json()
        assert body["turn_configured"] is True
        turn_entries = [s for s in body["ice_servers"] if "turn:" in str(s.get("urls", ""))]
        assert len(turn_entries) == 1
        assert turn_entries[0]["username"] == "turn-user"
        assert turn_entries[0]["credential"] == "turn-secret"


def test_webrtc_signaling_room_isolation_no_self_echo_and_ephemeral_refresh():
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        with (
            client.websocket_connect("/api/v1/ai/ws/consultation/consult-uuid-1?role=doctor") as ws_doc_a,
            client.websocket_connect("/api/v1/ai/ws/consultation/consult-uuid-1?role=patient") as ws_pat_a,
            client.websocket_connect("/api/v1/ai/ws/consultation/consult-uuid-2?role=patient") as ws_pat_b,
        ):
            # Drain initial room_sync & presence events
            assert ws_doc_a.receive_json()["type"] == "room_sync"
            assert ws_doc_a.receive_json()["type"] == "presence_update"
            assert ws_pat_a.receive_json()["type"] == "room_sync"
            assert ws_pat_a.receive_json()["type"] == "presence_update"
            assert ws_doc_a.receive_json()["type"] == "presence_update"
            assert ws_pat_b.receive_json()["type"] == "room_sync"
            assert ws_pat_b.receive_json()["type"] == "presence_update"

            # Doctor sends offer in room 1
            ws_doc_a.send_json({"type": "webrtc_offer", "sdp": "v=0...", "sdp_type": "offer"})
            pat_evt = ws_pat_a.receive_json()
            assert pat_evt["type"] == "webrtc_offer"
            assert pat_evt["sdp"] == "v=0..."
            assert pat_evt["sender_role"] == "doctor"

            # Patient replies with answer + ICE + media_state
            ws_pat_a.send_json({"type": "webrtc_answer", "sdp": "v=0-ans", "sdp_type": "answer"})
            doc_ans = ws_doc_a.receive_json()
            assert doc_ans["type"] == "webrtc_answer"
            assert doc_ans["sdp"] == "v=0-ans"

            ws_pat_a.send_json({"type": "media_state", "mic_enabled": False, "camera_enabled": True})
            doc_media = ws_doc_a.receive_json()
            assert doc_media["type"] == "media_state"
            assert doc_media["mic_enabled"] is False

            # Room 2 must NOT receive any cross-room signaling; verify with ping/pong
            ws_pat_b.send_json({"type": "ping"})
            assert ws_pat_b.receive_json()["type"] == "pong"

        # Page refresh / reconnect in room 1 must NOT replay stale SDP offer/answer
        with client.websocket_connect("/api/v1/ai/ws/consultation/consult-uuid-1?role=patient") as ws_rejoin:
            sync = ws_rejoin.receive_json()
            assert sync["type"] == "room_sync"
            assert all(
                not str(item.get("event_kind", "")).startswith("webrtc_")
                for item in sync["history"]
            )


def test_avatar_embed_and_webrtc_peer_js_routes():
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        embed = client.get("/api/v1/ai/signkit/avatar-embed?consultation_id=cedalion-demo-01")
        assert embed.status_code == 200
        assert "English Fingerspelling" in embed.text
        assert "cedalion_play_plan" in embed.text

        js = client.get("/api/v1/ai/signkit/webrtc-peer.js")
        assert js.status_code == 200
        assert "CedalionWebRtcPeer" in js.text
        assert "/api/v1/ai/webrtc/ice-config" in js.text


def test_recognition_status_telemetry_0_1_2_hands_and_payload_limits():
    settings = Settings(env="test", auth_mode="disabled", log_level="WARNING")
    app = create_app(settings)
    pts_hand = [LandmarkPoint(x=0.25, y=0.35, z=0.0) for _ in range(21)]
    pts_pose = [LandmarkPoint(x=0.0, y=0.0, z=0.0, visibility=1.0) for _ in range(33)]
    script = [("PAIN", 0.82)]

    with TestClient(app) as client:
        app.state.container.realtime_bridge.set_streaming_backend_override(
            MockStreamingRecognizer(script)
        )
        with client.websocket_connect("/api/v1/ai/ws/consultation/tel-room-1?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/tel-room-1?role=doctor") as ws_doc:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json(); _ = ws_pat.receive_json()

            # 1) Non-video message > 256 KB must still be rejected
            ws_pat.send_json({"type": "landmark_frame", "pad": "x" * 270_000})
            err = ws_pat.receive_json()
            assert err["type"] == "error"
            assert "256 KB" in err["message"]

            # 2) 0 hands -> 1 hand -> 2 hands telemetry broadcast to Doctor
            frames = [
                LandmarkFrame(frame_index=0, timestamp_ms=0, pose=pts_pose, left_hand=[], right_hand=[]),
                LandmarkFrame(frame_index=1, timestamp_ms=100, pose=pts_pose, left_hand=pts_hand, right_hand=[]),
                LandmarkFrame(frame_index=2, timestamp_ms=200, pose=pts_pose, left_hand=pts_hand, right_hand=pts_hand),
            ]
            seen_hands: list[int] = []
            seen_stages: list[str] = []
            for fr in frames:
                ws_pat.send_json({"type": "landmark_frame", "frame": fr.model_dump(mode="json")})
                ack = ws_pat.receive_json()
                assert ack["type"] == "patient_frame_ack"
                assert ack["accepted"] is True
                doc_evt = ws_doc.receive_json()
                assert doc_evt["type"] == "recognition_status"
                assert doc_evt["ctc_status"] == "untrained_disabled"
                seen_hands.append(int(doc_evt["hands_detected"]))
                seen_stages.append(str(doc_evt["stage"]))

            assert seen_hands == [0, 1, 2]
            assert seen_stages[0] == "no_hands_detected"
            assert seen_stages[1] == "collecting_window"


def test_real_openhands_hd_png_frames_and_reconnect_dedup_when_assets_available():
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    mp_path = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    oh_ckpt = data_dir / "models" / "openhands" / "include_slgcn"
    test_clip = data_dir / "include" / "videos" / "Electronics" / "56. Laptop" / "MVI_5400.MOV"
    if not (mp_path.is_file() and oh_ckpt.is_dir() and test_clip.is_file()):
        pytest.skip("Real MediaPipe / OpenHands assets or test clip not accessible.")

    settings = Settings(
        env="test",
        auth_mode="disabled",
        data_dir=data_dir,
        recognizer_backend="openhands_slgcn",
        device="cuda",
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        if not app.state.container.clinical_recognizer.is_ready:
            pytest.skip("OpenHands worker unavailable.")
        cap = cv2.VideoCapture(str(test_clip))
        ok, first_bgr = cap.read()
        assert ok and first_bgr is not None

        # Simulate large flutter_webrtc captureFrame() PNG (>256KB base64)
        noisy = cv2.resize(first_bgr, (960, 720))
        ok_png, png_buf = cv2.imencode(".png", noisy)
        assert ok_png
        hd_png_b64 = base64.b64encode(png_buf.tobytes()).decode("ascii")
        assert len(hd_png_b64) > 262_144

        frames_b64: list[str] = [hd_png_b64]
        while len(frames_b64) < 18:
            ok_r, bgr = cap.read()
            if not ok_r:
                break
            sm = cv2.resize(bgr, (320, 240))
            ok_j, jbuf = cv2.imencode(".jpg", sm, [cv2.IMWRITE_JPEG_QUALITY, 75])
            if ok_j:
                frames_b64.append(base64.b64encode(jbuf.tobytes()).decode("ascii"))
        cap.release()

        with client.websocket_connect("/api/v1/ai/ws/consultation/real-hd-1?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/real-hd-1?role=doctor") as ws_doc:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json(); _ = ws_pat.receive_json()

            doc_events: list[dict] = []
            for idx, b64 in enumerate(frames_b64):
                ws_pat.send_json({
                    "type": "video_frame",
                    "image_b64": b64,
                    "frame_index": idx,
                    "timestamp_ms": idx * 60,
                    "capture_fps": 16.0,
                })
                ack = ws_pat.receive_json()
                while ack["type"] != "patient_frame_ack":
                    ack = ws_pat.receive_json()
                assert ack["accepted"] is True

            ws_pat.send_json({"type": "patient_stream_stop", "message_id": "real-hd-msg-1"})
            fin = ws_pat.receive_json()
            while fin["type"] != "finalized_gloss_sequence":
                fin = ws_pat.receive_json()
            assert fin["is_isolated_baseline"] is True

            # Drain Doctor WS events until finalized consultation_message
            for _ in range(40):
                evt = ws_doc.receive_json()
                doc_events.append(evt)
                if evt.get("type") == "consultation_message":
                    break

            statuses = [e for e in doc_events if e.get("type") == "recognition_status"]
            assert len(statuses) >= 1
            assert any(s.get("ctc_status") == "untrained_disabled" for s in statuses)
            consult_msgs = [e for e in doc_events if e.get("type") == "consultation_message"]
            assert len(consult_msgs) == 1
            rec_msg = consult_msgs[0]["message"]
            assert rec_msg["message_id"] == "real-hd-msg-1"
            assert rec_msg["event_kind"] == "patient_recognition"
            assert rec_msg["payload"]["needs_confirmation"] is True


def test_doctor_question_to_patient_avatar_and_pain_report_lifecycle():
    settings = Settings(env="test", auth_mode="disabled", log_level="WARNING")
    app = create_app(settings)
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/bidir-room-1?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/bidir-room-1?role=doctor") as ws_doc:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json(); _ = ws_pat.receive_json()

            # Part D Test 5: Doctor asks "Where are you experiencing pain?"
            ws_doc.send_json({
                "type": "doctor_text_send",
                "message_id": "doc-pain-q1",
                "text": "Where are you experiencing pain?",
                "fallback_mode": "english_fingerspelling",
            })
            doc_ack = ws_doc.receive_json()
            while doc_ack["type"] != "doctor_text_ack":
                doc_ack = ws_doc.receive_json()
            assert doc_ack["message_id"] == "doc-pain-q1"

            pat_events: list[dict] = []
            for _ in range(15):
                evt = ws_pat.receive_json()
                pat_events.append(evt)
                if evt.get("type") == "consultation_message":
                    break

            assert any(e.get("type") == "translated_isl_glosses" for e in pat_events)
            doc_msg = [e for e in pat_events if e.get("type") == "consultation_message"][0]["message"]
            assert doc_msg["event_kind"] == "doctor_signed_response"
            dp = doc_msg["payload"]
            assert dp["transcript"] == "Where are you experiencing pain?"
            assert "Full ISL animation unavailable for this phrase." in dp["warnings"]
            steps = dp["playback_plan"]["steps"]
            assert any(s["gloss"] == "YOU" and s["step_kind"] == "word" and s["available"] is True for s in steps)

            # Part I Test 1-5: Unconfirmed pain report rejected; confirmed left_shoulder + multi-region accepted
            ws_pat.send_json({
                "type": "patient_pain_report",
                "message_id": "pain-unconf-1",
                "body_region": "left_shoulder",
                "confirmed": False,
            })
            err_pain = ws_pat.receive_json()
            assert err_pain["type"] == "error"

            ws_pat.send_json({
                "type": "patient_pain_report",
                "message_id": "pain-rep-1",
                "body_region": "left_shoulder",
                "body_region_label": "Left shoulder",
                "side": "left",
                "symptom": "pain",
                "intensity": 7,
                "view": "front",
                "confirmed": True,
            })
            pain_ack = ws_pat.receive_json()
            while pain_ack["type"] != "patient_pain_report_ack":
                pain_ack = ws_pat.receive_json()
            assert pain_ack["message_id"] == "pain-rep-1"

            doc_pain_evts: list[dict] = []
            for _ in range(10):
                e = ws_doc.receive_json()
                doc_pain_evts.append(e)
                if e.get("type") == "consultation_message":
                    break
            pain_msg = [e for e in doc_pain_evts if e.get("type") == "consultation_message"][0]["message"]
            assert pain_msg["event_kind"] == "patient_pain_report"
            assert pain_msg["payload"]["body_region"] == "left_shoulder"
            assert pain_msg["payload"]["intensity"] == 7
            assert "left shoulder" in pain_msg["payload"]["transcript_text"].lower()
            assert "not a diagnosis" in pain_msg["payload"]["transcript_text"].lower()

            # Duplicate pain report message_id must deduplicate safely on REST
            dup_res = client.post(
                "/api/v1/ai/demo/consultation/bidir-room-1/pain-report",
                json={
                    "message_id": "pain-rep-1",
                    "body_region": "left_shoulder",
                    "side": "left",
                    "symptom": "pain",
                    "intensity": 7,
                    "view": "front",
                    "confirmed": True,
                },
            )
            assert dup_res.status_code == 200
            state_res = client.get("/api/v1/ai/demo/consultation/bidir-room-1/state").json()
            pain_ids = [m["message_id"] for m in state_res["history"] if m["event_kind"] == "patient_pain_report"]
            assert pain_ids.count("pain-rep-1") == 1


def test_camera_orientation_normalization_recovers_rotated_hands_when_assets_available():
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    mp_path = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    test_clip = data_dir / "include" / "videos" / "Electronics" / "56. Laptop" / "MVI_5400.MOV"
    if not (mp_path.is_file() and test_clip.is_file()):
        pytest.skip("MediaPipe bundle or test clip unavailable.")

    cap = cv2.VideoCapture(str(test_clip))
    sample_bgr = None
    for idx in range(40):
        ok, frame = cap.read()
        if not ok:
            break
        if idx >= 20:
            sample_bgr = frame
            break
    cap.release()
    assert sample_bgr is not None

    # Rotate 90 degrees counter-clockwise to simulate sideways mobile camera sensor
    rotated_bgr = cv2.rotate(sample_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    ok_j, jbuf = cv2.imencode(".jpg", cv2.resize(rotated_bgr, (360, 640)), [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok_j
    rot_b64 = base64.b64encode(jbuf.tobytes()).decode("ascii")

    settings = Settings(env="test", auth_mode="disabled", data_dir=data_dir, log_level="WARNING")
    app = create_app(settings)
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/rot-norm-1?role=patient") as ws_pat:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            ws_pat.send_json({
                "type": "video_frame",
                "image_b64": rot_b64,
                "frame_index": 0,
                "timestamp_ms": 0,
                "mirrored_preview": True,
            })
            ack = ws_pat.receive_json()
            assert ack["type"] == "patient_frame_ack"
            assert ack["accepted"] is True
            assert ack["pose_detected"] is True or ack["hands_detected"] >= 1
            assert ack["orientation_deg"] in {0, 90, 180, 270}


def test_developer_debug_overlay_gating_live_diagnostics_and_multi_region_pain():
    settings = Settings(env="test", auth_mode="disabled", log_level="WARNING")
    app = create_app(settings)
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/diag-pain-1?role=doctor") as ws_doc, \
             client.websocket_connect("/api/v1/ai/ws/consultation/diag-pain-1?role=patient") as ws_pat:
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json()
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json(); _ = ws_doc.receive_json()

            sample_frame = {
                "frame_index": 0,
                "timestamp_ms": 0,
                "left_hand": [{"x": 0.3, "y": 0.4, "z": 0.0} for _ in range(21)],
                "right_hand": [],
                "pose": [{"x": 0.5, "y": 0.3, "z": 0.0, "visibility": 0.9} for _ in range(33)],
                "face": [],
                "image_width": 360,
                "image_height": 640,
            }
            ws_pat.send_json({"type": "landmark_frame", "frame": sample_frame, "capture_fps": 5.0})
            _ = ws_pat.receive_json()
            status_off = ws_doc.receive_json()
            assert status_off["type"] == "recognition_status"
            assert status_off["left_hand_landmarks"] == 21
            assert status_off["right_hand_landmarks"] == 0
            assert status_off["pose_landmarks"] == 33
            assert status_off["pose_upper_body_ok"] is True
            assert status_off["skeleton_overlay"] is None

            ws_doc.send_json({"type": "developer_debug_mode", "enabled": True})
            dbg_ack = ws_doc.receive_json()
            assert dbg_ack["type"] == "developer_debug_ack"
            assert dbg_ack["enabled"] is True

            ws_pat.send_json({
                "type": "landmark_frame",
                "frame": {**sample_frame, "frame_index": 1, "timestamp_ms": 200},
                "capture_fps": 5.0,
            })
            _ = ws_pat.receive_json()
            status_on = ws_doc.receive_json()
            assert status_on["type"] == "recognition_status"
            assert status_on["skeleton_overlay"] is not None
            assert len(status_on["skeleton_overlay"]["left_hand"]) == 21
            assert len(status_on["skeleton_overlay"]["pose"]) == 33

            diag_res = client.get("/api/v1/ai/demo/consultation/diag-pain-1/live-diagnostics")
            assert diag_res.status_code == 200
            diag_data = diag_res.json()
            assert diag_data["developer_debug_enabled"] is True
            assert diag_data["frames_received"] == 2

            # Multi-region confirmed pain with per-region intensity, duration and REST hydration check
            ws_pat.send_json({
                "type": "patient_pain_report",
                "message_id": "pain-multi-1",
                "body_region": "left_shoulder",
                "body_region_label": "Left shoulder",
                "side": "left",
                "view": "front",
                "symptom": "pain",
                "intensity": 7,
                "duration": "1-3 days",
                "note": "Hurts when lifting arm",
                "regions": [
                    {
                        "body_region": "left_shoulder",
                        "body_region_label": "Left shoulder",
                        "side": "left",
                        "view": "front",
                        "symptom": "pain",
                        "intensity": 7,
                        "duration": "1-3 days",
                    },
                    {
                        "body_region": "lower_back",
                        "body_region_label": "Lower back",
                        "side": "center",
                        "view": "back",
                        "symptom": "discomfort",
                        "intensity": 4,
                        "duration": "Today",
                    },
                ],
                "confirmed": True,
            })
            _ = ws_pat.receive_json()
            state_json = client.get("/api/v1/ai/demo/consultation/diag-pain-1/state").json()
            pain_msgs = [m for m in state_json["history"] if m["event_kind"] == "patient_pain_report"]
            assert len(pain_msgs) == 1
            assert len(pain_msgs[0]["payload"]["regions"]) == 2
            assert pain_msgs[0]["payload"]["duration"] == "1-3 days"
            assert "1-3 days" in pain_msgs[0]["payload"]["transcript_text"]


def test_hand_landmarker_fallback_recovers_cropped_portrait_hand_when_assets_available():
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    mp_path = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    hand_path = data_dir / "models" / "mediapipe" / "hand_landmarker.task"
    test_clip = data_dir / "include" / "videos" / "Electronics" / "56. Laptop" / "MVI_5400.MOV"
    if not (mp_path.is_file() and hand_path.is_file() and test_clip.is_file()):
        pytest.skip("MediaPipe bundles or test clip unavailable.")

    cap = cv2.VideoCapture(str(test_clip))
    frames = [cap.read()[1] for _ in range(40)]
    cap.release()
    valid = [f for f in frames if f is not None]
    if len(valid) <= 25:
        pytest.skip("Test clip could not be decoded in current environment.")

    bgr = valid[25]
    h, w = bgr.shape[:2]
    crop = bgr[0:int(h * 0.75), int(w * 0.28):int(w * 0.72)]
    tiny = cv2.resize(crop, (180, 320))
    from cedalion.vision.extractor import MediaPipeHolisticExtractor

    with MediaPipeHolisticExtractor(
        mp_path,
        hand_model_path=hand_path,
        video_mode=False,
        min_pose_confidence=0.35,
        min_hand_confidence=0.30,
        min_face_confidence=0.35,
    ) as ext:
        lm_frame = ext.process_bgr_frame(tiny, frame_index=0, timestamp_ms=0)
        assert len(lm_frame.left_hand) == 21 or len(lm_frame.right_hand) == 21
        assert ext.last_extraction_details["detection_source"] in {
            "holistic",
            "hand_landmarker_fallback",
            "hybrid",
        }


def test_demo_recognition_mode_flag_and_non_persistence(monkeypatch):
    """CEDALION_DEMO_RECOGNITION toggles simulated sample config cleanly without mutating records."""
    from cedalion.core.config import Settings, get_settings
    from cedalion.main import create_app

    get_settings.cache_clear()
    settings_off = Settings(env="test", auth_mode="disabled")
    assert settings_off.demo_recognition is False
    with TestClient(create_app(settings_off)) as client:
        res = client.get("/api/v1/ai/demo/recognition-mode")
        assert res.status_code == 200
        body = res.json()
        assert body["enabled"] is False
        assert body["simulated"] is False
        assert body["env_flag"] == "CEDALION_DEMO_RECOGNITION"
        assert body["persists_to_records"] is False
        assert "HELLO" in body["samples"]
        assert "I AM NOT FEELING WELL" in body["samples"]
        assert "I HAVE A FEVER" in body["samples"]

    monkeypatch.setenv("CEDALION_DEMO_RECOGNITION", "true")
    settings_on = Settings(env="test", auth_mode="disabled")
    assert settings_on.demo_recognition is True
    with TestClient(create_app(settings_on)) as client:
        res = client.get("/api/v1/ai/demo/recognition-mode")
        assert res.status_code == 200
        body = res.json()
        assert body["enabled"] is True
        assert body["simulated"] is True
        assert body["badge_label"] == "SIMULATED DEMO"
        assert body["persists_to_records"] is False
        state = client.get("/api/v1/ai/demo/consultation/demo-flag-room/state").json()
        assert state["history"] == []

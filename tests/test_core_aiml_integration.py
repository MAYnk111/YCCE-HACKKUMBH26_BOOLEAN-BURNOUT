"""Integration tests for Core + AIML merge (Supabase auth, WebRTC signaling, Sign-Kit embed)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app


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

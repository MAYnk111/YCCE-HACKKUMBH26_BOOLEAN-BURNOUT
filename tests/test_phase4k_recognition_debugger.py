"""Phase 4K verification tests for MediaPipe joint visualization & recognition debugging."""

from __future__ import annotations

import json
import math
from pathlib import Path

from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.ml.streaming_recognizer import MockStreamingRecognizer
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.diagnostics import (
    MEDIAPIPE_HAND_CONNECTIONS,
    MEDIAPIPE_POSE_CONNECTIONS,
    get_mediapipe_landmark_schema,
    inspect_feature_pipeline,
    inspect_landmark_frame,
)
from cedalion.vision.features import frames_to_raw_sequence


def _make_pose_points(visibility: float = 0.92, *, make_nan_nose: bool = False) -> list[LandmarkPoint]:
    pts = []
    for i in range(33):
        x = 0.5 + (0.12 if i in {11, 13, 15} else (-0.12 if i in {12, 14, 16} else 0.0))
        y = 0.4 + 0.01 * (i % 5)
        if make_nan_nose and i == 0:
            pts.append(LandmarkPoint(x=float("nan"), y=y, z=0.0, visibility=visibility))
        else:
            pts.append(LandmarkPoint(x=x, y=y, z=0.01, visibility=visibility))
    return pts


def _make_hand_points(base_x: float = 0.35, base_y: float = 0.55) -> list[LandmarkPoint]:
    return [
        LandmarkPoint(x=base_x + 0.005 * i, y=base_y - 0.004 * (i % 5), z=-0.02, visibility=None)
        for i in range(21)
    ]


def _make_frame(
    idx: int,
    ts_ms: int,
    *,
    include_lh: bool = True,
    include_rh: bool = True,
    make_nan: bool = False,
) -> LandmarkFrame:
    return LandmarkFrame(
        frame_index=idx,
        timestamp_ms=ts_ms,
        image_width=320,
        image_height=240,
        pose=_make_pose_points(make_nan_nose=make_nan),
        left_hand=_make_hand_points(0.32, 0.52) if include_lh else [],
        right_hand=_make_hand_points(0.68, 0.52) if include_rh else [],
        face=[],
    )


def _client_with_mock_stream(tmp_path: Path, script: list[tuple[str, float]]) -> TestClient:
    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))
    client = TestClient(app)
    app.state.container.realtime_bridge.set_streaming_backend_override(MockStreamingRecognizer(script))
    return client


def test_landmark_connections_and_schema_validity() -> None:
    schema = get_mediapipe_landmark_schema()
    assert schema["pose_landmark_count"] == 33
    assert schema["hand_landmark_count"] == 21
    assert schema["cedalion_ctc_feature_dim"] == 654
    assert schema["openhands_model_input_shape"] == [2, "T", 27]
    assert schema["visibility_supported"]["pose"] is True
    assert schema["visibility_supported"]["left_hand"] is False
    assert schema["presence_score_supported"] is False

    for a, b in MEDIAPIPE_POSE_CONNECTIONS:
        assert 0 <= a < 33 and 0 <= b < 33 and a != b
    for a, b in MEDIAPIPE_HAND_CONNECTIONS:
        assert 0 <= a < 21 and 0 <= b < 21 and a != b


def test_missing_hand_and_invalid_coordinate_detection_json_safe() -> None:
    fr_missing_lh = _make_frame(0, 0, include_lh=False, include_rh=True)
    diag = inspect_landmark_frame(fr_missing_lh, extraction_ms=14.2, captured_frame_index=1, processed_frame_index=1)
    assert diag["counts"]["pose_detected"] == 33
    assert diag["counts"]["left_hand_detected"] == 0
    assert diag["counts"]["right_hand_detected"] == 21
    assert diag["counts"]["missing_left_hand"] == 21
    assert diag["counts"]["completeness_pct"] == 72.0  # 54 / 75
    assert diag["tracking_status"]["left_hand"] == "missing"
    assert diag["tracking_status"]["right_hand"] == "tracked"
    assert diag["validity"]["pose_visibility_available"] is True
    assert diag["validity"]["hand_visibility_supported"] is False

    # Inject NaN inside nose landmark; must count accurately & still serialize safely without ValueError
    fr_nan = _make_frame(1, 100, include_lh=True, include_rh=True, make_nan=True)
    diag_nan = inspect_landmark_frame(fr_nan)
    assert diag_nan["validity"]["non_finite_coordinate_count"] >= 1
    encoded = json.dumps(diag_nan, allow_nan=False)
    assert '"non_finite_coordinate_count": 1' in encoded


def test_feature_pipeline_inspector_reports_real_654_and_27_shapes() -> None:
    frames = [_make_frame(i, i * 100, include_lh=(i % 3 != 0), include_rh=True) for i in range(16)]
    raw_seq = frames_to_raw_sequence(frames)
    feat = inspect_feature_pipeline(raw_seq, buffer_depth=16, window_size=16, frame_sample_index=5)

    assert feat["sequence_length"] == 16
    assert feat["temporal_window"]["window_fill_pct"] == 100.0
    assert feat["missing_modality_frames"]["missing_left_hand_frames"] == 6  # i=0,3,6,9,12,15
    assert feat["openhands_slgcn"]["model_input_shape"] == [2, 16, 27]
    assert feat["openhands_slgcn"]["has_valid_nonzero_input"] is True
    assert feat["openhands_slgcn"]["nan_count"] == 0
    assert feat["cedalion_ctc"]["tensor_shape"][1] == 654
    assert feat["cedalion_ctc"]["clipping_applied"] is False
    assert feat["cedalion_ctc"]["sampled_frame_index"] == 5
    assert len(feat["cedalion_ctc"]["sampled_frame_slices"]["validity_flags_4"]) == 4


def test_patient_html_has_debug_mode_disabled_by_default() -> None:
    html_path = Path(__file__).resolve().parents[1] / "src" / "cedalion" / "signkit" / "patient.html"
    html = html_path.read_text(encoding="utf-8")
    assert 'id="chk-debug-mode" type="checkbox"' in html
    assert 'id="chk-debug-mode" type="checkbox" checked' not in html
    assert 'id="recognition-debug-panel" style="display:none;' in html
    assert "#landmark-overlay" in html and "display: none;" in html


def test_ws_debug_flag_sync_timeline_low_confidence_and_replay_isolation(tmp_path: Path) -> None:
    # Window 1 (frame 16): FEVER (0.91), Window 2 (frame 24): FEVER (0.92 -> stable 2/2!),
    # Window 3 (frame 32): COUGH (0.31 -> low/unknown).
    script = [("FEVER", 0.91), ("FEVER", 0.92), ("COUGH", 0.31)]
    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))

    with TestClient(app) as client:
        app.state.container.realtime_bridge.set_streaming_backend_override(MockStreamingRecognizer(script))
        schema_resp = client.get("/api/v1/ai/demo/mentoring/debug/schema")
        assert schema_resp.status_code == 200
        assert schema_resp.json()["pose_landmark_count"] == 33

        cid = "debug-room-4k"
        captured_frames = []
        live_windows = []
        with client.websocket_connect(f"/api/v1/ai/ws/consultation/{cid}?role=patient") as ws_pat:
            sync = ws_pat.receive_json()
            assert sync["type"] == "room_sync"
            pres = ws_pat.receive_json()
            assert pres["type"] == "presence_update"

            # First verify debug=False stays quiet
            fr0 = _make_frame(0, 0)
            ws_pat.send_json({"type": "landmark_frame", "frame": fr0.model_dump(mode="json"), "debug": False})
            ack0 = ws_pat.receive_json()
            assert ack0["type"] == "patient_frame_ack"
            assert "debug" not in ack0

            # Stream remaining frames with debug=True
            for i in range(1, 32):
                fr = _make_frame(i, i * 100, include_lh=(i % 4 != 0), include_rh=True)
                captured_frames.append(fr.model_dump(mode="json"))
                ws_pat.send_json(
                    {
                        "type": "landmark_frame",
                        "frame": fr.model_dump(mode="json"),
                        "debug": True,
                        "capture_fps": 10.0,
                    }
                )
                # Receive ack and any partial/uncertainty events
                while True:
                    msg = ws_pat.receive_json()
                    if msg["type"] == "patient_frame_ack":
                        assert "debug" in msg
                        dbg = msg["debug"]
                        assert dbg["frame"]["processed_frame_number"] == i + 1
                        assert dbg["frame"]["capture_fps"] == 10.0
                        if dbg.get("window_evaluated_this_frame"):
                            tl = dbg["stream"]["timeline"]
                            assert len(tl) >= 1
                            live_windows.append(tl[-1])
                            assert math.isfinite(tl[-1]["confidence"])
                        break

        # Verify low-confidence transition showed up in timeline Window 3
        assert len(live_windows) >= 2
        assert live_windows[-1]["low_or_unknown"] is True

        # Replay recorded sequence with fresh identical recognizer & verify parity + zero clinical history leakage
        app.state.container.realtime_bridge.set_streaming_backend_override(MockStreamingRecognizer(script))
        replay_room = "debug-replay-clean"
        replay_resp = client.post(
            "/api/v1/ai/demo/mentoring/debug/replay",
            json={
                "session_id": replay_room,
                "frames": [_make_frame(i, i * 100).model_dump(mode="json") for i in range(32)],
                "frame_sample_index": 4,
                "live_predictions": live_windows,
            },
        )
        assert replay_resp.status_code == 200
        rdata = replay_resp.json()
        assert rdata["isolated_from_clinical_history"] is True
        assert rdata["persisted_to_disk"] is False
        assert rdata["features"]["openhands_slgcn"]["model_input_shape"] == [2, 32, 27]
        assert len(rdata["streaming_replay"]["windows"]) == 3
        assert rdata["streaming_replay"]["windows"][1]["is_stable"] is True
        assert rdata["live_vs_replay"]["exact_window_parity"] is True

        room_state = client.get(f"/api/v1/ai/demo/consultation/{replay_room}/state")
        assert room_state.status_code == 200
        assert room_state.json()["history"] == []


def test_replay_with_clinical_recognition_pipeline_dataclass_serialization(tmp_path: Path) -> None:
    from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
    from cedalion.ml.streaming_recognizer import OpenHandsIsolatedStreamingBackend

    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))
    with TestClient(app) as client:
        fake_words = ["98.sick", "87.Doctor", "3.Medicine", "88.cold", "56. Laptop"]
        clin = ClinicalRecognitionPipeline(
            app.state.container.gloss_reconstructor,
            predict_fn=lambda arr, k: {"top_indices": [0, 1, 2, 3, 4][:k], "top_probs": [0.71, 0.12, 0.08, 0.05, 0.04][:k]},
            gloss_list=fake_words,
        )
        clin._ready = True
        app.state.container.clinical_recognizer = clin
        app.state.container.realtime_bridge.set_streaming_backend_override(OpenHandsIsolatedStreamingBackend(clin))

        resp = client.post(
            "/api/v1/ai/demo/mentoring/debug/replay",
            json={
                "session_id": "clin-replay-check",
                "frames": [_make_frame(i, i * 100).model_dump(mode="json") for i in range(18)],
            },
        )
        assert resp.status_code == 200
        full = resp.json()["full_sequence_prediction"]
        assert full["recognized_sign"] == "SICK"
        assert len(full["top_predictions"]) == 5
        assert full["top_predictions"][0]["clinical_status"] == "verified_equivalent"

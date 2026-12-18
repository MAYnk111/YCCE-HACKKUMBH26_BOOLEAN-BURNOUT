"""Phase 4H Real-Time Patient <-> Doctor Bridge Integration Tests.

Tests run cleanly in isolated FastAPI TestClient instances without modifying
the running live demo at 127.0.0.1:8767 or any Phase 4G checkpoints.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.main import create_app
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.streaming_recognizer import MockStreamingRecognizer
from cedalion.schemas.sign_recognition import LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import FACE_NONMANUAL_COUNT, HAND_LANDMARKS, POSE_TOTAL_LANDMARKS

REPO_ROOT = Path(__file__).resolve().parent.parent


def _mk_landmark_dict(idx: int, ts_ms: int) -> dict:
    pose = [LandmarkPoint(x=0.5, y=0.5, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
    pose[11] = LandmarkPoint(x=0.35, y=0.40, z=0.0, visibility=0.99)
    pose[12] = LandmarkPoint(x=0.65, y=0.40, z=0.0, visibility=0.99)
    lh = [LandmarkPoint(x=0.30 + 0.002 * j, y=0.50, z=0.0) for j in range(HAND_LANDMARKS)]
    rh = [LandmarkPoint(x=0.70 + 0.002 * j, y=0.50, z=0.0) for j in range(HAND_LANDMARKS)]
    face = [LandmarkPoint(x=0.5, y=0.3, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
    return LandmarkFrame(
        frame_index=idx,
        timestamp_ms=ts_ms,
        left_hand=lh,
        right_hand=rh,
        pose=pose,
        face=face,
        image_width=320,
        image_height=240,
    ).model_dump(mode="json")


@dataclass
class _StubSTTOut:
    text: str
    confidence: float = 0.91
    is_uncertain: bool = False
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


class _FakeSTT:
    is_stt_ready = True

    def __init__(self, script: list[str]) -> None:
        self._script = script
        self._i = 0

    def transcribe_waveform(self, audio_f32: np.ndarray) -> _StubSTTOut:
        txt = self._script[min(self._i, len(self._script) - 1)]
        self._i += 1
        return _StubSTTOut(text=txt)


def test_phase4h_recognizer_selection_disables_experimental_ctc(tmp_path: Path) -> None:
    # Even if a checkpoint file exists in checkpoints_dir, openhands_slgcn must NOT load CTC weights
    ckpt_dir = tmp_path / "ckpts"
    ckpt_dir.mkdir()
    (ckpt_dir / "best.pt").write_bytes(b"not_to_be_loaded")

    settings = Settings(
        env="test",
        auth_mode="disabled",
        recognizer_backend="openhands_slgcn",
        checkpoints_dir=ckpt_dir,
        data_dir=tmp_path / "empty_data",
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        c = app.state.container
        assert c.sign_recognizer._model_loaded is False  # noqa: SLF001
        info = c.realtime_bridge.active_backend_info()
        assert info["backend_name"] == "openhands_slgcn_isolated"
        assert info["model_mode"] == "isolated"
        assert info["ctc_experimental_disabled"] is True

        pat = client.get("/api/v1/ai/demo/patient").text
        doc = client.get("/api/v1/ai/demo/doctor").text
        assert "btn-live-stream" in pat and "patient_stream_stop" in pat
        assert "btn-live-mic-start" in doc and "doctor_audio_chunk" in doc


def test_phase4h_two_way_live_ws_streaming_dedup_backpressure_and_reconnect() -> None:
    app = create_app(Settings(env="test", auth_mode="disabled", log_level="WARNING"))
    with TestClient(app) as client:
        bridge = app.state.container.realtime_bridge
        # Inject deterministic mock backend: stable FEVER then uncertain LOW_CONF
        bridge.set_streaming_backend_override(
            MockStreamingRecognizer([("FEVER", 0.90), ("FEVER", 0.91), ("PAIN", 0.42)])
        )
        # Inject fake streaming STT on existing SpeechProcessor instance
        app.state.container.speech_processor._stt_loaded = True  # noqa: SLF001
        fake_stt = _FakeSTT(["Take 500 mg", "Take 500 mg", "Do not take 500 mg at home"])
        app.state.container.speech_processor.transcribe_waveform = fake_stt.transcribe_waveform  # type: ignore[method-assign]

        with client.websocket_connect("/api/v1/ai/ws/consultation/p4h-live-1?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/p4h-live-1?role=doctor") as ws_doc:
            # Consume initial room_sync & presence events
            pat_sync = ws_pat.receive_json()
            assert pat_sync["type"] == "room_sync"
            assert pat_sync["streaming_backend"]["ctc_experimental_disabled"] is True
            _ = ws_pat.receive_json()  # patient joined
            _ = ws_doc.receive_json()  # doctor room_sync
            _ = ws_doc.receive_json()  # doctor joined
            _ = ws_pat.receive_json()  # doctor presence to patient

            # 1. Patient streams 32 continuous landmark frames (3 sliding windows: FEVER, FEVER, PAIN)
            dropped_seen = False
            for idx in range(32):
                ws_pat.send_json(
                    {
                        "type": "landmark_frame",
                        "frame": _mk_landmark_dict(idx, idx * 66),
                        "simulated_slow_ms": 600.0 if idx in (17, 18) else 0.0,
                    }
                )
                ack = ws_pat.receive_json()
                while ack["type"] != "patient_frame_ack":
                    ack = ws_pat.receive_json()
                assert ack["type"] == "patient_frame_ack"
                if ack["frames_dropped_backpressure"] >= 1:
                    dropped_seen = True
            assert dropped_seen is True

            # Finalize patient stream -> persisted in history & delivered cleanly after partials/uncertainties
            ws_pat.send_json({"type": "patient_stream_stop", "message_id": "p4h-pat-fin-1"})
            fin_ack = ws_pat.receive_json()
            while fin_ack["type"] != "finalized_gloss_sequence":
                fin_ack = ws_pat.receive_json()
            assert fin_ack["gloss_sequence"] == ["FEVER"]

            received_doc_evts = []
            doc_fin = None
            while True:
                evt = ws_doc.receive_json()
                received_doc_evts.append(evt)
                if evt.get("type") == "consultation_message" and evt.get("message", {}).get("message_id") == "p4h-pat-fin-1":
                    doc_fin = evt
                    break
            assert any(e["type"] == "partial_recognition" and e["partial_gloss"] == "FEVER" for e in received_doc_evts)
            assert any(e["type"] == "uncertainty_confirmation" and e["recognized_sign"] == "PAIN" for e in received_doc_evts)
            assert doc_fin is not None
            assert doc_fin["message"]["payload"]["recognized_sign"] == "FEVER"

            # 2. Doctor live streaming audio (2 chunks -> 2nd duplicate partial suppressed -> interrupt -> re-stream -> stop auto_send)
            pcm_half_sec = (np.ones(8000, dtype=np.int16) * 500).tobytes()
            b64_pcm = base64.b64encode(pcm_half_sec).decode("ascii")

            ws_doc.send_json({"type": "doctor_audio_chunk", "encoding": "pcm_s16le", "sample_rate_hz": 16000, "audio_b64": b64_pcm})
            ack1 = ws_doc.receive_json()
            while ack1["type"] != "doctor_audio_ack":
                ack1 = ws_doc.receive_json()
            assert ack1["emitted_partial"] is True
            assert ack1["transcript"] == "Take 500 mg"

            # Duplicate partial chunk suppressed cleanly
            ws_doc.send_json({"type": "doctor_audio_chunk", "encoding": "pcm_s16le", "sample_rate_hz": 16000, "audio_b64": b64_pcm})
            ack2 = ws_doc.receive_json()
            while ack2["type"] != "doctor_audio_ack":
                ack2 = ws_doc.receive_json()
            assert ack2["emitted_partial"] is False
            assert ack2["duplicate_partials_suppressed"] >= 1

            # Patient received partial transcript live
            pat_tr = ws_pat.receive_json()
            while pat_tr["type"] != "doctor_transcript":
                pat_tr = ws_pat.receive_json()
            assert pat_tr["transcript"] == "Take 500 mg"

            # Interruption resets buffer cleanly
            ws_doc.send_json({"type": "doctor_audio_interrupt"})
            int_ack = ws_doc.receive_json()
            while int_ack["type"] != "doctor_audio_interrupted":
                int_ack = ws_doc.receive_json()

            # New audio chunk + stop with auto_send=True -> Patient gets verified avatar plan + caption fallback
            ws_doc.send_json({"type": "doctor_audio_chunk", "encoding": "pcm_s16le", "sample_rate_hz": 16000, "audio_b64": b64_pcm})
            _ = ws_doc.receive_json()
            ws_doc.send_json({"type": "doctor_audio_stop", "auto_send": True, "avatar_id": "ybot", "message_id": "p4h-doc-fin-1"})
            stop_ack = ws_doc.receive_json()
            while stop_ack["type"] != "doctor_audio_finalized":
                stop_ack = ws_doc.receive_json()
            assert stop_ack["auto_sent"] is True
            assert stop_ack["message_id"] == "p4h-doc-fin-1"

            pat_signed = ws_pat.receive_json()
            while pat_signed["type"] != "consultation_message":
                pat_signed = ws_pat.receive_json()
            dp = pat_signed["message"]["payload"]
            assert "NOT" in dp["isl_glosses"]
            assert "500" in dp["isl_glosses"] and "MG" in dp["isl_glosses"]
            assert "HOME" in dp["isl_glosses"]
            assert "HOME" in [s["gloss"] for s in dp["playback_plan"]["steps"] if s["available"]]
            assert "MG" in dp["playback_plan"]["missing_glosses"]

            # Role guard enforcement
            ws_pat.send_json({"type": "doctor_text_send", "text": "Spoof attempt"})
            err = ws_pat.receive_json()
            while err["type"] != "error":
                err = ws_pat.receive_json()
            assert "only doctor" in err["message"].lower()

        # Reconnect Patient -> exact 2 deduplicated finalized messages synced
        with client.websocket_connect("/api/v1/ai/ws/consultation/p4h-live-1?role=patient") as ws_pat2:
            resync = ws_pat2.receive_json()
            assert [m["message_id"] for m in resync["history"]] == ["p4h-pat-fin-1", "p4h-doc-fin-1"]


def test_phase4h_real_openhands_video_frame_ws_stream_when_assets_available() -> None:
    """When real local MediaPipe + OpenHands assets exist, stream real JPEG frames over WS."""
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    mp_path = data_dir / "models" / "mediapipe" / "holistic_landmarker.task"
    oh_ckpt = data_dir / "models" / "openhands" / "include_slgcn"
    test_clip = data_dir / "include" / "videos" / "Electronics" / "56. Laptop" / "MVI_5400.MOV"
    if not (mp_path.is_file() and oh_ckpt.is_dir() and test_clip.is_file()):
        pytest.skip("Real MediaPipe / OpenHands assets or test clip not accessible in current environment.")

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
            pytest.skip("OpenHands worker inaccessible in restricted sandbox.")
        cap = cv2.VideoCapture(str(test_clip))
        frames_jpg_b64: list[str] = []
        while len(frames_jpg_b64) < 24:
            ok, bgr = cap.read()
            if not ok:
                break
            bgr_small = cv2.resize(bgr, (320, 240))
            ok_enc, buf = cv2.imencode(".jpg", bgr_small, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok_enc:
                frames_jpg_b64.append(base64.b64encode(buf.tobytes()).decode("ascii"))
        cap.release()
        assert len(frames_jpg_b64) >= 16

        with client.websocket_connect("/api/v1/ai/ws/consultation/p4h-real-oh?role=patient") as ws_pat, \
             client.websocket_connect("/api/v1/ai/ws/consultation/p4h-real-oh?role=doctor") as ws_doc:
            _ = ws_pat.receive_json(); _ = ws_pat.receive_json()
            _ = ws_doc.receive_json(); _ = ws_doc.receive_json(); _ = ws_pat.receive_json()

            eval_count = 0
            for idx, b64 in enumerate(frames_jpg_b64):
                ws_pat.send_json(
                    {
                        "type": "video_frame",
                        "image_b64": b64,
                        "frame_index": idx,
                        "timestamp_ms": idx * 40,
                    }
                )
                ack = ws_pat.receive_json()
                while ack["type"] != "patient_frame_ack":
                    ack = ws_pat.receive_json()
                eval_count = int(ack["windows_evaluated"])
            assert eval_count >= 1

            ws_pat.send_json({"type": "patient_stream_stop", "message_id": "p4h-oh-real-1"})
            fin_ack = ws_pat.receive_json()
            while fin_ack["type"] != "finalized_gloss_sequence":
                fin_ack = ws_pat.receive_json()
            # OpenHands SL-GCN guardrail: must remain marked isolated baseline requiring confirmation
            assert fin_ack["is_isolated_baseline"] is True
            assert fin_ack["needs_confirmation"] is True

"""Measure real Phase 4C.4 end-to-end latencies (without mixing post-landmark vs full-clip E2E)."""

from __future__ import annotations

import io
import json
import os
import time
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app


def _make_wav_bytes(duration_s: float = 1.5, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)
    pcm = (np.sin(2 * np.pi * 220.0 * t) * 3000).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def main() -> int:
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    settings = Settings(
        env="dev",
        auth_mode="disabled",
        recognizer_backend="openhands_slgcn",
        data_dir=data_dir,
        log_level="WARNING",
    )
    app = create_app(settings)

    sample_video = data_dir / "include" / "videos" / "Electronics" / "56. Laptop" / "MVI_5400.MOV"
    results: dict[str, object] = {
        "hardware": {
            "recognizer_backend": settings.recognizer_backend,
            "device": settings.device,
        },
        "real_video_used": str(sample_video) if sample_video.is_file() else None,
    }

    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/ai/ws/consultation/bench-room-1?role=doctor") as ws_doc, \
             client.websocket_connect("/api/v1/ai/ws/consultation/bench-room-1?role=patient") as ws_pat:
            _ = ws_doc.receive_json()  # room_sync
            _ = ws_doc.receive_json()  # presence
            _ = ws_pat.receive_json()  # room_sync
            _ = ws_pat.receive_json()  # presence

            # 1. Full Video Upload -> OpenCV + MediaPipe Holistic + OpenHands SL-GCN (cold start vs warm)
            if sample_video.is_file():
                vid_bytes = sample_video.read_bytes()
                t0 = time.perf_counter()
                r_cold = client.post(
                    "/api/v1/ai/recognize/video",
                    files={"video": (sample_video.name, vid_bytes, "video/quicktime")},
                )
                cold_e2e_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                t1 = time.perf_counter()
                r_warm = client.post(
                    "/api/v1/ai/recognize/video",
                    files={"video": (sample_video.name, vid_bytes, "video/quicktime")},
                )
                warm_e2e_ms = round((time.perf_counter() - t1) * 1000.0, 2)
                warm_body = r_warm.json()

                # Broadcast Patient -> Doctor WS delivery latency
                t2 = time.perf_counter()
                _ = client.post(
                    "/api/v1/ai/demo/consultation/bench-room-1/patient-recognition",
                    json={**warm_body, "message_id": "bench-pat-1", "is_prepared_sample": False},
                )
                _ = ws_doc.receive_json()
                _ = ws_pat.receive_json()
                pat_to_doc_ws_ms = round((time.perf_counter() - t2) * 1000.0, 2)

                results["patient_video_recognition"] = {
                    "cold_full_video_to_response_ms": cold_e2e_ms,
                    "warm_full_video_to_response_ms": warm_e2e_ms,
                    "post_landmark_sota_ms": warm_body.get("latency_ms"),
                    "frames_processed": warm_body.get("frames_processed"),
                    "recognized_sign": warm_body.get("recognized_sign"),
                    "confidence": warm_body.get("confidence"),
                    "clinical_mapping_status": warm_body.get("clinical_mapping_status"),
                    "pat_to_doc_ws_delivery_ms": pat_to_doc_ws_ms,
                }
            else:
                results["patient_video_recognition"] = {"status": "real_video_missing"}

            # 2. Doctor Audio -> Faster-Whisper /speech/transcribe + Doctor -> Patient WS delivery
            wav_bytes = _make_wav_bytes()
            t3 = time.perf_counter()
            stt_resp = client.post(
                "/api/v1/ai/speech/transcribe",
                files={"audio": ("doc.wav", wav_bytes, "audio/wav")},
                data={"encoding": "wav", "sample_rate_hz": "16000"},
            )
            stt_e2e_ms = round((time.perf_counter() - t3) * 1000.0, 2)

            t4 = time.perf_counter()
            doc_resp = client.post(
                "/api/v1/ai/demo/consultation/bench-room-1/doctor-response",
                json={"message_id": "bench-doc-1", "text": "You have time at home", "source_mode": "mic_edited"},
            )
            _ = ws_pat.receive_json()
            _ = ws_doc.receive_json()
            doc_to_pat_ws_ms = round((time.perf_counter() - t4) * 1000.0, 2)

            results["doctor_audio_and_response"] = {
                "audio_http_roundtrip_ms": stt_e2e_ms,
                "whisper_inference_ms": stt_resp.json().get("stt_inference_ms"),
                "stt_ready": stt_resp.json().get("stt_ready"),
                "doctor_isl_plus_ws_delivery_ms": doc_to_pat_ws_ms,
                "doctor_response_status": doc_resp.status_code,
            }

    out_path = Path("data/audits/phase4c4_e2e_latency.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

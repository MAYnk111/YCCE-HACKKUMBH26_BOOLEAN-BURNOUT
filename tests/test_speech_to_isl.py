"""Tests for Phase 7 audio decoding, Faster-Whisper STT, clinical Text-to-ISL, WS & UI."""

import base64
import io
import os
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.speech.audio_utils import assess_audio_signal, decode_audio_bytes
from cedalion.speech.pipeline import DoctorSpeechToISLPipeline
from cedalion.speech.speech_processor import SpeechProcessor

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNKIT_DIR = REPO_ROOT / "external" / "Sign-Kit"


def _make_wav_bytes(samples: np.ndarray, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def test_audio_decoding_and_signal_quality_checks():
    # Silence check
    silent = np.zeros(16000, dtype=np.float32)
    q_silent = assess_audio_signal(silent)
    assert q_silent.has_speech_energy is False
    assert any("silence" in w.lower() for w in q_silent.warnings)

    # Too short (<250ms) check
    short = np.full(1600, 0.2, dtype=np.float32)
    q_short = assess_audio_signal(short)
    assert q_short.too_short is True

    # Healthy 1s tone WAV roundtrip & resampling from 8kHz -> 16kHz
    t = np.linspace(0, 1.0, 8000, endpoint=False)
    tone = (0.3 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    wav_bytes = _make_wav_bytes(tone, sr=8000)
    decoded = decode_audio_bytes(wav_bytes, encoding="wav", sample_rate_hz=8000)
    assert len(decoded) == 16000
    q_ok = assess_audio_signal(decoded)
    assert q_ok.has_speech_energy is True
    assert q_ok.too_short is False


def test_clinical_text_to_isl_preserves_dosage_duration_negation_and_questions():
    conv = TextToISLConverter()

    dosage_res = conv.convert("Take 500 mg tablet for three days.")
    assert "500" in dosage_res.glosses
    assert "MG" in dosage_res.glosses
    assert "TABLET" in dosage_res.glosses
    assert "THREE" in dosage_res.glosses
    assert "DAY" in dosage_res.glosses
    assert "TAKE" in dosage_res.glosses
    assert "500 MG" in dosage_res.clinical_slots["dosages"]
    assert "THREE DAY" in dosage_res.clinical_slots["durations"]

    neg_res = conv.convert("Do not eat heavy food at night.")
    assert neg_res.glosses[-1] == "NOT"
    assert "head_shake" in neg_res.non_manual_cues
    assert neg_res.clinical_slots["negated"] is True

    wh_res = conv.convert("When did your fever start?")
    assert wh_res.glosses[-1] == "WHEN"
    assert wh_res.sentence_type == "wh_question"
    assert "brow_furrow_wh_question" in wh_res.non_manual_cues


def test_pipeline_handles_silent_and_text_with_missing_signkit_warnings():
    speech = SpeechProcessor("base.en", "cpu")
    pipeline = DoctorSpeechToISLPipeline(speech, TextToISLConverter(), SignKitAdapter(SIGNKIT_DIR))

    silent_wav = _make_wav_bytes(np.zeros(16000, dtype=np.float32))
    res_silent = pipeline.process_audio_bytes(silent_wav, encoding="wav")
    assert res_silent.transcript == ""
    assert res_silent.is_uncertain is True
    assert len(res_silent.warnings) >= 1

    res_text = pipeline.process_text("You have time at home.")
    assert res_text.playback_plan is not None
    assert res_text.playback_plan.coverage_ratio == 0.75
    assert "AT" in res_text.playback_plan.missing_glosses


def test_speech_rest_and_ws_endpoints_with_unloaded_stt(client):
    wav_bytes = _make_wav_bytes(np.zeros(16000, dtype=np.float32))
    resp = client.post(
        "/api/v1/ai/speech/transcribe-to-isl",
        files={"audio": ("doctor.wav", wav_bytes, "audio/wav")},
        data={"encoding": "wav"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["stt_ready"] is False
    assert body["is_uncertain"] is True

    with client.websocket_connect("/api/v1/ai/ws/speech?session_id=p7-ws") as ws:
        _ = ws.receive_json()
        ws.send_json({"type": "audio_config", "sample_rate_hz": 16000, "encoding": "pcm_s16le"})
        cfg_ack = ws.receive_json()
        assert cfg_ack["type"] == "session_ack"

        ws.send_json(
            {
                "type": "transcript_input",
                "text": "Do not take tablet at home",
            }
        )
        out = ws.receive_json()
        assert out["type"] == "patient_signed_output"
        assert "NOT" in out["isl_glosses"]
        assert "head_shake" in out["non_manual_cues"]
        assert "HOME" in out["isl_glosses"]
        assert out["coverage_ratio"] > 0.0
        assert len(out["missing_glosses"]) >= 1

    player_html = client.get("/api/v1/ai/signkit/player").text
    assert "btn-mic-start" in player_html
    assert "btn-mic-stop" in player_html
    assert "btn-pause" in player_html
    assert "btn-replay" in player_html


def test_end_to_end_real_whisper_audio_to_isl_when_model_cached(tmp_path):
    data_dir = Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
    whisper_dir = data_dir / "models" / "whisper"
    try:
        entries = list(whisper_dir.glob("*")) if whisper_dir.is_dir() else []
    except OSError:
        entries = []
    if not entries:
        pytest.skip("Faster-Whisper local cache not accessible in current sandbox")

    settings = Settings(
        env="test",
        auth_mode="disabled",
        whisper_model="base.en",
        whisper_download_dir=whisper_dir,
        signkit_dir=SIGNKIT_DIR,
        log_level="WARNING",
    )
    app = create_app(settings)
    with TestClient(app) as live_client:
        readiness = live_client.get("/api/v1/ai/readiness").json()
        comps = {c["name"]: c for c in readiness["components"]}
        assert comps["speech_recognition"]["status"] == "ready"

        wav_path = tmp_path / "doctor_prompt.wav"
        app.state.container.speech_processor.synthesize_wav("You have time at home.", wav_path)
        wav_bytes = wav_path.read_bytes()

        resp = live_client.post(
            "/api/v1/ai/speech/transcribe-to-isl",
            files={"audio": ("doctor_prompt.wav", wav_bytes, "audio/wav")},
            data={"encoding": "wav"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "you" in body["transcript"].lower()
        assert "home" in body["transcript"].lower()
        assert body["stt_ready"] is True
        assert body["playback_plan"] is not None
        assert body["playback_plan"]["coverage_ratio"] >= 0.75

        # Also test WebSocket PCM streaming end_of_speech
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sr = wf.getframerate()
            pcm_bytes = wf.readframes(wf.getnframes())

        with live_client.websocket_connect("/api/v1/ai/ws/speech?session_id=p7-live-ws") as ws:
            _ = ws.receive_json()
            ws.send_json({"type": "audio_config", "sample_rate_hz": sr, "encoding": "pcm_s16le"})
            _ = ws.receive_json()
            ws.send_json(
                {
                    "type": "audio_chunk",
                    "sample_rate_hz": sr,
                    "encoding": "pcm_s16le",
                    "audio_b64": base64.b64encode(pcm_bytes).decode("ascii"),
                }
            )
            _ = ws.receive_json()
            ws.send_json({"type": "end_of_speech"})
            final_evt = ws.receive_json()
            assert final_evt["type"] == "patient_signed_output"
            assert "home" in final_evt["transcript"].lower()
            assert final_evt["coverage_ratio"] >= 0.75

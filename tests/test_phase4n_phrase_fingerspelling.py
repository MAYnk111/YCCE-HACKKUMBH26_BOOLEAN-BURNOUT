"""Phase 4N tests for full-phrase Priority 1->2->3 word + A-Z fingerspelling fallback."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.signkit.adapter import SignKitAdapter

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNKIT_DIR = REPO_ROOT / "external" / "Sign-Kit"


def _step_bones(step) -> set[str]:
    bones: set[str] = set()
    for ph in (step.keyframes or []):
        for cmd in ph:
            bones.add(str(cmd[0]))
    return bones


def test_single_word_and_two_word_lowercase_resolution_and_timings() -> None:
    adapter = SignKitAdapter(SIGNKIT_DIR)

    # 1. Single unsupported word (lowercase normalized to uppercase)
    p1 = adapter.build_phrase_fingerspelling_plan("fever", speed=0.12, pause_ms=600, letter_pause_ms=250)
    assert p1.playback_mode == "english_fingerspelling_fallback"
    assert p1.mode_label == "English Fingerspelling"
    assert p1.expert_validated_animated_count == 0
    assert [s.gloss for s in p1.steps] == ["F", "E", "V", "E", "R"]
    assert all(s.available and s.step_kind == "alphabet" and s.source_word == "FEVER" for s in p1.steps)
    assert all(s.non_manual_keyframes == [] and "mixamorigNeck" not in _step_bones(s) for s in p1.steps)
    assert [s.pause_after_ms for s in p1.steps] == [250, 250, 250, 250, 600]

    # 2. Two-word phrase boundary and non-overlapping timestamps
    p2 = adapter.build_phrase_fingerspelling_plan("Hello doctor", letter_pause_ms=200, pause_ms=700)
    assert [s.source_word for s in p2.steps] == ["HELLO"] * 5 + ["DOCTOR"] * 6
    assert [s.gloss for s in p2.steps] == list("HELLODOCTOR")
    assert p2.steps[4].pause_after_ms == 700
    assert p2.steps[5].pause_after_ms == 200
    for prev_s, next_s in zip(p2.steps, p2.steps[1:]):
        assert prev_s.end_ms == next_s.start_ms


def test_complete_clinical_sentence_and_mixed_word_priority() -> None:
    adapter = SignKitAdapter(SIGNKIT_DIR)

    # 3. Complete clinical sentence from spec: DO -> YOU (word!) -> HAVE -> A -> FEVER
    p = adapter.build_phrase_fingerspelling_plan("Do you have a fever?")
    assert p.caption_text == "Do you have a fever?"
    assert [s.gloss for s in p.steps] == ["D", "O", "YOU", "H", "A", "V", "E", "A", "F", "E", "V", "E", "R"]
    you_step = p.steps[2]
    assert you_step.step_kind == "word"
    assert you_step.animation_id == "signkit:word:YOU"
    assert all(s.non_manual_keyframes == [] for s in p.steps)

    # 4. Mixed existing HOME/PERSON/TIME/YOU and A-Z spelling
    p_mix = adapter.build_phrase_fingerspelling_plan("You person have time at home")
    word_steps = [s.gloss for s in p_mix.steps if s.step_kind == "word"]
    assert word_steps == ["YOU", "PERSON", "TIME", "HOME"]
    assert [b["resolution_type"] for b in p_mix.word_breakdown] == [
        "word_animation",
        "word_animation",
        "english_fingerspelling",
        "word_animation",
        "english_fingerspelling",
        "word_animation",
    ]


def test_medicine_dosage_negation_numbers_punctuation_and_speed_scaling() -> None:
    adapter = SignKitAdapter(SIGNKIT_DIR)

    # 5 & 7. Medicine names, decimal dosage, duration, and punctuation
    med_txt = "Take Paracetamol 2.5 mg twice daily!"
    p_med = adapter.build_phrase_fingerspelling_plan(med_txt)
    assert p_med.caption_text == med_txt
    assert any(s.step_kind == "caption_only" and s.gloss == "2.5" and not s.available for s in p_med.steps)
    assert "2.5" in p_med.missing_glosses
    assert "".join(s.gloss for s in p_med.steps if s.source_word == "PARACETAMOL") == "PARACETAMOL"
    assert "".join(s.gloss for s in p_med.steps if s.source_word == "MG") == "MG"
    assert "!" not in p_med.isl_glosses

    # 6. Negation preserved & no head movement
    p_neg = adapter.build_phrase_fingerspelling_plan("Do not take 500 mg tablet.")
    assert p_neg.caption_text == "Do not take 500 mg tablet."
    assert [s.gloss for s in p_neg.steps if s.source_word == "NOT"] == ["N", "O", "T"]
    assert any(s.gloss == "500" and s.step_kind == "caption_only" for s in p_neg.steps)
    assert all(s.non_manual_keyframes == [] for s in p_neg.steps)

    # 10. Playback speed changes scale duration honestly
    p_slow = adapter.build_phrase_fingerspelling_plan("fever", speed=0.06, pause_ms=600, letter_pause_ms=250)
    p_fast = adapter.build_phrase_fingerspelling_plan("fever", speed=0.30, pause_ms=600, letter_pause_ms=250)
    assert p_slow.total_duration_ms > p_fast.total_duration_ms


def test_missing_alphabet_asset_falls_back_cleanly_without_skipping_letters(tmp_path: Path) -> None:
    sk_copy = tmp_path / "Sign-Kit"
    shutil.copytree(SIGNKIT_DIR / "client" / "src" / "Animations", sk_copy / "client" / "src" / "Animations")
    shutil.copytree(SIGNKIT_DIR / "client" / "src" / "Models", sk_copy / "client" / "src" / "Models")
    (sk_copy / "client" / "src" / "Animations" / "Alphabets" / "Z.js").unlink()

    adapter = SignKitAdapter(sk_copy)
    p = adapter.build_phrase_fingerspelling_plan("dizzy")
    assert [s.gloss for s in p.steps] == ["D", "I", "Z", "Z", "Y"]
    assert [s.available for s in p.steps] == [True, True, False, False, True]
    assert [s.step_kind for s in p.steps] == ["alphabet", "alphabet", "caption_only", "caption_only", "alphabet"]
    assert "DIZZY:Z" in p.missing_glosses
    assert p.mapped_asset_count == 3


def test_end_to_end_api_confirmation_and_ws_english_fingerspelling_delivery(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))
    with TestClient(app) as client:
        # Stateless phrase preview endpoint works cleanly without room history leakage
        prev_resp = client.post(
            "/api/v1/ai/signkit/phrase-fingerspell",
            json={"text": "Do you have a fever?", "speed": 0.15, "pause_ms": 600, "letter_pause_ms": 200},
        )
        assert prev_resp.status_code == 200
        prev = prev_resp.json()
        assert prev["playback_mode"] == "english_fingerspelling_fallback"
        assert prev["mode_label"] == "English Fingerspelling"
        assert prev["expert_validated_animated_count"] == 0
        assert [s["gloss"] for s in prev["steps"]] == ["D", "O", "YOU", "H", "A", "V", "E", "A", "F", "E", "V", "E", "R"]

        # Confirmed Doctor response delivers sequential English Fingerspelling plan to Patient WS
        with client.websocket_connect("/api/v1/ai/ws/consultation/p4n-room?role=patient") as ws_pat:
            _ = ws_pat.receive_json()
            _ = ws_pat.receive_json()

            unconfirmed = client.post(
                "/api/v1/ai/demo/consultation/p4n-room/doctor-response",
                json={
                    "text": "Do you have a fever?",
                    "doctor_confirmed": False,
                    "fallback_mode": "english_fingerspelling",
                },
            )
            assert unconfirmed.status_code == 422

            sent = client.post(
                "/api/v1/ai/demo/consultation/p4n-room/doctor-response",
                json={
                    "text": "Do you have a fever?",
                    "doctor_confirmed": True,
                    "fallback_mode": "english_fingerspelling",
                    "letter_pause_ms": 200,
                },
            )
            assert sent.status_code == 200
            pat_evt = ws_pat.receive_json()
            while pat_evt["type"] != "consultation_message":
                pat_evt = ws_pat.receive_json()
            plan = pat_evt["message"]["payload"]["playback_plan"]
            assert plan["playback_mode"] == "english_fingerspelling_fallback"
            assert plan["mode_label"] == "English Fingerspelling"
            assert plan["caption_text"] == "Do you have a fever?"
            assert [s["gloss"] for s in plan["steps"]] == ["D", "O", "YOU", "H", "A", "V", "E", "A", "F", "E", "V", "E", "R"]

    # 9. Verify UI playback controls & sequential reset hooks exist cleanly in patient/doctor/player
    root = REPO_ROOT / "src" / "cedalion" / "signkit"
    pat = (root / "patient.html").read_text(encoding="utf-8")
    doc = (root / "doctor.html").read_text(encoding="utf-8")
    ply = (root / "player.html").read_text(encoding="utf-8")
    for text in (pat, doc):
        assert "English Fingerspelling" in text
        assert 'type: "neutral_reset"' in text
        assert 'type: "pause"' in text
    assert 'id="chk-english-fingerspell"' in doc
    assert 'id="pat-current-word-char"' in pat
    assert 'id="pat-playback-mode"' in pat
    assert 'type: "neutral_reset"' in ply

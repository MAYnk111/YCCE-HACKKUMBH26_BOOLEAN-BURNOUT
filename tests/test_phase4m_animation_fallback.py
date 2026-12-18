"""Phase 4M regression tests verifying unsupported glosses never trigger generic head movement."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cedalion.core.config import Settings
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.main import create_app
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.clinical_expressions import CLINICAL_15_EXPRESSIONS

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNKIT_DIR = REPO_ROOT / "external" / "Sign-Kit"


def _step_bones(step) -> set[str]:
    bones: set[str] = set()
    for phase in (step.keyframes or []):
        for cmd in phase:
            bones.add(str(cmd[0]))
    for phase in (step.non_manual_keyframes or []):
        for cmd in phase:
            bones.add(str(cmd[0]))
    return bones


def test_working_signkit_word_animations_you_home_time_preserved() -> None:
    adapter = SignKitAdapter(SIGNKIT_DIR)
    for word in ("YOU", "HOME", "TIME"):
        plan = adapter.build_playback_plan([word], caption_text=word.lower())
        step = plan.steps[0]
        assert step.available is True
        assert step.animation_id == f"signkit:word:{word}"
        assert step.fallback_mode == "none"
        assert len(step.keyframes) >= 2
        assert step.non_manual_keyframes == []
        bones = _step_bones(step)
        assert "mixamorigNeck" not in bones
        assert any("Hand" in b or "ForeArm" in b or "Arm" in b for b in bones)


def test_all_15_expressions_unsupported_glosses_produce_zero_bone_transforms_no_head_tilt() -> None:
    converter = TextToISLConverter()
    adapter = SignKitAdapter(SIGNKIT_DIR)

    genuinely_animated_seen: set[str] = set()
    caption_only_seen: set[str] = set()

    for expr in CLINICAL_15_EXPRESSIONS:
        conv = converter.convert(expr.english_phrase)
        plan = adapter.build_playback_plan(
            conv.glosses,
            caption_text=conv.high_contrast_caption,
            non_manual_cues=conv.non_manual_cues,
        )
        for step in plan.steps:
            bones = _step_bones(step)
            if step.available:
                assert step.gloss in {"HOME", "PERSON", "TIME", "YOU"}
                assert "mixamorigNeck" not in bones
                genuinely_animated_seen.add(step.gloss)
            else:
                assert step.fallback_mode == "caption_and_clarification"
                assert step.keyframes == []
                assert step.non_manual_keyframes == []
                assert bones == set(), f"Unsupported gloss '{step.gloss}' must not emit any bone transforms: {bones}"
                caption_only_seen.add(step.gloss)

    assert genuinely_animated_seen == {"YOU"}
    assert {"HELLO", "FEVER", "PAIN", "HEADACHE", "COUGHING", "DIZZY", "BREATHING", "ALLERGIES", "MEDICINE", "WATER", "COME"} <= caption_only_seen


def test_negated_and_wh_sentences_never_tilt_or_shake_neck_on_unsupported_words() -> None:
    adapter = SignKitAdapter(SIGNKIT_DIR)
    for phrase, glosses, cues in [
        ("Where is the pain?", ["PAIN", "WHERE"], ["brow_furrow_wh_question"]),
        ("Do not take 500 mg tablet", ["500", "MG", "TABLET", "TAKE", "NOT"], ["head_shake"]),
        ("Do you have difficulty breathing?", ["YOU", "DIFFICULTY", "BREATHING"], ["eyebrow_raise_yes_no_question"]),
    ]:
        plan = adapter.build_playback_plan(glosses, caption_text=phrase, non_manual_cues=cues)
        for s in plan.steps:
            assert s.non_manual_keyframes == []
            if not s.available:
                assert _step_bones(s) == set()


def test_api_15_expressions_and_ui_show_sign_animation_unavailable_without_head_fallback(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, auth_mode="disabled"))
    with TestClient(app) as client:
        for expr in CLINICAL_15_EXPRESSIONS:
            resp = client.post(
                "/api/v1/ai/signkit/clinical-expressions/match",
                json={"text": expr.english_phrase},
            )
            assert resp.status_code == 200
            plan = resp.json()["playback_plan"]
            for s in plan["steps"]:
                assert s["non_manual_keyframes"] == []
                if not s["available"]:
                    assert s["keyframes"] == []

    root = REPO_ROOT / "src" / "cedalion" / "signkit"
    for fname in ("patient.html", "doctor.html", "player.html"):
        text = (root / fname).read_text(encoding="utf-8")
        assert "Sign animation unavailable" in text
        if fname in ("patient.html", "player.html"):
            assert "step.non_manual_keyframes" not in text

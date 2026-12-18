"""Tests for Phase 6 Sign Kit registry, adapter, playback queue, and missing-sign safety."""

from pathlib import Path

import pytest

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.registry import SignKitRegistry
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNKIT_DIR = REPO_ROOT / "external" / "Sign-Kit"


def test_signkit_registry_loads_verified_words_alphabets_and_glbs():
    reg = SignKitRegistry.load_from_repo(SIGNKIT_DIR)
    assert reg.loaded is True
    assert sorted(reg.word_animations.keys()) == ["HOME", "PERSON", "TIME", "YOU"]
    assert len(reg.alphabet_animations) == 26
    assert reg.default_pose is not None and reg.default_pose.command_count == 5
    assert set(reg.avatars.keys()) == {"xbot", "ybot"}


@pytest.mark.parametrize("gloss", ["HOME", "PERSON", "TIME", "YOU"])
def test_every_mapped_signkit_word_produces_valid_keyframes(gloss):
    adapter = SignKitAdapter(SIGNKIT_DIR)
    steps, cov = adapter.map_glosses([gloss])
    assert cov == 1.0
    assert len(steps) == 1
    step = steps[0]
    assert step.available is True
    assert step.animation_id == f"signkit:word:{gloss}"
    assert step.fallback_mode == "none"
    assert len(step.keyframes) >= 2
    for phase in step.keyframes:
        for cmd in phase:
            assert len(cmd) == 5
            assert cmd[4] in {"+", "-"}


def test_playback_plan_timing_nonmanual_and_no_silent_substitution():
    adapter = SignKitAdapter(SIGNKIT_DIR)
    plan = adapter.build_playback_plan(
        ["YOU", "CHEST", "PAIN", "NO"],
        caption_text="You do not have chest pain.",
        non_manual_cues=["head_shake"],
        avatar_id="ybot",
    )
    assert plan.signkit_ready is True
    assert plan.coverage_ratio == 0.25
    assert plan.missing_glosses == ["CHEST", "PAIN", "NO"]
    assert plan.steps[0].available is True
    assert plan.steps[0].start_ms == 0
    assert plan.steps[1].start_ms == plan.steps[0].end_ms
    assert plan.steps[3].non_manual_cue == "head_shake"
    assert len(plan.steps[3].non_manual_keyframes) > 0
    assert plan.total_duration_ms == plan.steps[-1].end_ms
    assert any("CHEST" in w for w in plan.warnings)


def test_signkit_missing_repo_path_honestly_falls_back(tmp_path):
    adapter = SignKitAdapter(tmp_path / "nonexistent_signkit")
    assert adapter.is_ready is False
    assert adapter.readiness().status.value == "not_loaded"
    plan = adapter.build_playback_plan(["YOU", "HOME"], caption_text="You are home.")
    assert plan.coverage_ratio == 0.0
    assert all(not s.available for s in plan.steps)


def test_signkit_api_endpoints_and_player_assets(client):
    vocab_resp = client.get("/api/v1/ai/signkit/vocabulary")
    assert vocab_resp.status_code == 200
    v = vocab_resp.json()
    assert v["word_count"] == 4
    assert v["alphabet_count"] == 26
    assert v["morph_targets_supported"] is False
    assert v["clinical_eval_missing_count"] == 40

    plan_resp = client.post(
        "/api/v1/ai/signkit/playback-plan",
        json={"text": "You have time at home", "avatar_id": "xbot", "speed": 0.15, "pause_ms": 400},
    )
    assert plan_resp.status_code == 200
    p = plan_resp.json()
    assert p["avatar_id"] == "xbot"
    assert p["isl_glosses"] == ["YOU", "TIME", "AT", "HOME"]
    assert p["coverage_ratio"] == 0.75
    assert p["missing_glosses"] == ["AT"]

    player_resp = client.get("/api/v1/ai/signkit/player")
    assert player_resp.status_code == 200
    assert "Cedalion Sign-Kit Player" in player_resp.text

    glb_resp = client.get("/api/v1/ai/signkit/assets/ybot.glb")
    assert glb_resp.status_code == 200
    assert len(glb_resp.content) == 2233440

    three_resp = client.get("/api/v1/ai/signkit/vendor/three.min.js")
    assert three_resp.status_code == 200
    loader_resp = client.get("/api/v1/ai/signkit/vendor/GLTFLoader.js")
    assert loader_resp.status_code == 200

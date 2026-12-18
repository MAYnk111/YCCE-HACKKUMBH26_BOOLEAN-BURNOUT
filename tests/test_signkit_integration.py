"""Tests for Phase 6 & Phase 4J.1 Sign Kit registry, metadata, playback timing, reset, and fallback."""

import json
import math
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from cedalion.core.config import Settings
from cedalion.main import create_app
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.signkit.registry import (
    DEFAULT_PAUSE_MS,
    DEFAULT_PLAYBACK_SPEED,
    NON_MANUAL_RIG_CUES,
    SIGNKIT_LICENSE_UNSPECIFIED,
    SignKitRegistry,
    normalize_playback_timing,
)
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SIGNKIT_DIR = REPO_ROOT / "external" / "Sign-Kit"
PATIENT_HTML = REPO_ROOT / "src" / "cedalion" / "signkit" / "patient.html"
PLAYER_HTML = REPO_ROOT / "src" / "cedalion" / "signkit" / "player.html"


def _load_glb_bone_names(glb_path: Path) -> list[str]:
    data = glb_path.read_bytes()
    off = 12
    while off < len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        off += 8
        if ctype == 0x4E4F534A:
            g = json.loads(data[off : off + clen].decode("utf-8"))
            return [
                str(n["name"]).replace(":", "")
                for n in g.get("nodes", [])
                if str(n.get("name", "")).startswith("mixamorig")
            ]
        off += clen
    return []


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
    # Phase 4M: unsupported glosses ('CHEST', 'PAIN', 'NO') must NOT emit generic head-shake/neck keyframes
    for miss_step in plan.steps[1:]:
        assert miss_step.available is False
        assert miss_step.keyframes == []
        assert miss_step.non_manual_keyframes == []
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


def test_registry_structured_metadata_honest_licensing_and_unvalidated_defaults():
    reg = SignKitRegistry.load_from_repo(SIGNKIT_DIR)
    assert reg.license_id == SIGNKIT_LICENSE_UNSPECIFIED

    word_records = reg.list_metadata("word")
    assert len(word_records) == 4
    for gloss in ("HOME", "PERSON", "TIME", "YOU"):
        meta = reg.get_metadata(gloss.lower())
        assert meta is not None
        assert meta.gloss == gloss
        assert meta.asset_path == f"client/src/Animations/Words/{gloss}.js"
        assert "Sign-Kit" in meta.asset_source
        assert meta.license_id == SIGNKIT_LICENSE_UNSPECIFIED
        assert meta.permission_status == "permission_required"
        assert meta.supported_rigs == ("xbot", "ybot")
        assert meta.duration_ms >= 300
        assert meta.default_speed == DEFAULT_PLAYBACK_SPEED
        assert meta.pause_ms == DEFAULT_PAUSE_MS
        assert meta.validation_status == "unverified_external"
        assert meta.isl_expert_validated is False

    alpha_records = reg.list_metadata("alphabet")
    assert len(alpha_records) == 26
    assert all(rec["isl_expert_validated"] is False for rec in alpha_records)

    assert reg.default_pose is not None and reg.default_pose.metadata is not None
    assert reg.default_pose.metadata.validation_status == "technical_only"
    assert reg.default_pose.metadata.isl_expert_validated is False

    for cue in NON_MANUAL_RIG_CUES.values():
        assert cue.metadata is not None
        assert cue.metadata.permission_status == "project_internal"
        assert cue.metadata.validation_status == "technical_only"
        assert cue.metadata.isl_expert_validated is False


def test_playback_speed_and_pause_validation_and_step_duration_scaling():
    assert normalize_playback_timing(None, None) == (DEFAULT_PLAYBACK_SPEED, DEFAULT_PAUSE_MS)
    assert normalize_playback_timing(float("nan"), -50) == (DEFAULT_PLAYBACK_SPEED, DEFAULT_PAUSE_MS)
    assert normalize_playback_timing(-0.5, 0) == (DEFAULT_PLAYBACK_SPEED, 0)
    assert normalize_playback_timing(0.01, 5000) == (0.05, 2000)
    assert normalize_playback_timing(1.5, 250) == (0.50, 250)

    adapter = SignKitAdapter(SIGNKIT_DIR)
    slow_plan = adapter.build_playback_plan(["YOU", "PAIN"], caption_text="You pain", speed=0.06, pause_ms=1000)
    fast_plan = adapter.build_playback_plan(["YOU", "PAIN"], caption_text="You pain", speed=0.30, pause_ms=100)
    clamped_plan = adapter.build_playback_plan(["YOU"], caption_text="You", speed=9.9, pause_ms=-10)

    assert slow_plan.speed == 0.06 and slow_plan.pause_ms == 1000
    assert fast_plan.speed == 0.30 and fast_plan.pause_ms == 100
    assert fast_plan.steps[0].duration_ms < slow_plan.steps[0].duration_ms
    assert fast_plan.total_duration_ms < slow_plan.total_duration_ms
    assert slow_plan.steps[0].metadata is not None
    assert slow_plan.steps[0].metadata.isl_expert_validated is False
    assert slow_plan.steps[1].available is False
    assert slow_plan.steps[1].fallback_mode == "caption_and_clarification"
    assert slow_plan.steps[1].metadata is None
    assert clamped_plan.speed == 0.50 and clamped_plan.pause_ms == DEFAULT_PAUSE_MS


def test_patient_and_player_html_playback_timing_and_full_skeleton_reset_in_node(tmp_path):
    patient_src = PATIENT_HTML.read_text(encoding="utf-8")
    player_src = PLAYER_HTML.read_text(encoding="utf-8")

    # Verify hardcoded tick timing constants are removed in patient.html
    assert "const speed = state.activeSpeed;" in patient_src
    assert "const pMs = state.activePauseMs;" in patient_src
    assert "state.pauseTimer = setTimeout(() => { if (expectedGen === state.generationId) state.waitingPause = false; }, 600);" not in patient_src
    assert "captureInitialBoneTransforms" in patient_src and "captureInitialBoneTransforms" in player_src
    assert "resolvePlaybackTiming" in patient_src and "resolvePlaybackTiming" in player_src

    node_bin = shutil.which("node") or r"C:\Program Files\nodejs\node.EXE"
    if not Path(node_bin).is_file():
        pytest.skip("Node.js binary unavailable for JS runtime verification")

    # Extract JS helper functions directly from patient.html and execute against real ybot/xbot 67-bone lists
    scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", patient_src, re.S)
    assert len(scripts) == 1
    js_body = scripts[0]

    func_names = [
        "resolvePlaybackTiming",
        "captureInitialBoneTransforms",
        "applyNeutralPoseBaseline",
        "resetAvatarToNeutral",
    ]
    extracted_funcs = []
    for fname in func_names:
        m = re.search(rf"(function {fname}\b.*?\n    \}})", js_body, re.S)
        assert m is not None, f"Missing {fname} in patient.html"
        extracted_funcs.append(m.group(1))

    ybot_bones = _load_glb_bone_names(SIGNKIT_DIR / "client" / "src" / "Models" / "ybot" / "ybot.glb")
    xbot_bones = _load_glb_bone_names(SIGNKIT_DIR / "client" / "src" / "Models" / "xbot" / "xbot.glb")
    assert len(ybot_bones) == 67 and len(xbot_bones) == 67

    harness = tmp_path / "verify_patient_js.js"
    harness.write_text(
        "\n".join(extracted_funcs)
        + "\n"
        + f"""
const assert = require('assert');
const btnPause = {{ disabled: false }};
const btnResume = {{ disabled: false }};
const highlightGloss = () => {{}};
const state = {{
  avatar: null,
  scene: {{}},
  camera: {{}},
  renderer: {{ render: () => {{}} }},
  initialBoneTransforms: new Map(),
  activeSpeed: 0.12,
  activePauseMs: 600,
  queue: [],
  paused: false,
  waitingPause: false,
  pauseTimer: null,
  running: false,
  generationId: 0,
  lastPlan: null,
  neutralPose: [
    ["mixamorigNeck", "rotation", "x", Math.PI / 12],
    ["mixamorigNeck", "rotation", "y", 0.0],
    ["mixamorigNeck", "rotation", "z", 0.0],
    ["mixamorigLeftArm", "rotation", "z", -Math.PI / 3],
    ["mixamorigLeftForeArm", "rotation", "y", -Math.PI / 1.5],
    ["mixamorigRightArm", "rotation", "z", Math.PI / 3],
    ["mixamorigRightForeArm", "rotation", "y", Math.PI / 1.5],
  ],
}};

// 1. Speed and pause validation tests
assert.deepStrictEqual(resolvePlaybackTiming({{ speed: 0.25, pause_ms: 350 }}), {{ speed: 0.25, pauseMs: 350 }});
assert.deepStrictEqual(resolvePlaybackTiming({{ speed: -1, pause_ms: 0 }}), {{ speed: 0.12, pauseMs: 0 }});
assert.deepStrictEqual(resolvePlaybackTiming({{ speed: 2.0, pause_ms: 9999 }}), {{ speed: 0.50, pauseMs: 2000 }});
assert.deepStrictEqual(resolvePlaybackTiming({{ speed: null, pause_ms: -20 }}), {{ speed: 0.12, pauseMs: 600 }});

// 2. Full-skeleton reset across both ybot & xbot (67 bones each)
function makeBone(name, qz) {{
  const rotation = {{ x: 0, y: 0, z: 0 }};
  const quaternion = {{
    x: 0,
    y: 0,
    z: qz,
    w: 1,
    set(a, b, c, d) {{
      this.x = a; this.y = b; this.z = c; this.w = d;
      rotation.x = a * 2;
      rotation.y = b * 2;
      rotation.z = c * 2;
    }},
  }};
  return {{
    name,
    isBone: true,
    position: {{ x: 0, y: 1, z: 0, set(a,b,c){{ this.x=a; this.y=b; this.z=c; }} }},
    quaternion,
    scale: {{ x: 1, y: 1, z: 1, set(a,b,c){{ this.x=a; this.y=b; this.z=c; }} }},
    rotation,
  }};
}}

for (const [rigName, boneList] of [["ybot", {json.dumps(ybot_bones)}], ["xbot", {json.dumps(xbot_bones)}]]) {{
  const byName = new Map();
  const objs = boneList.map((n, idx) => {{
    const b = makeBone(n, (idx % 5) * 0.01);
    byName.set(n, b);
    return b;
  }});
  const sceneObj = {{
    traverse(fn) {{ objs.forEach(fn); }},
    getObjectByName(name) {{ return byName.get(name) || null; }},
  }};
  state.avatar = sceneObj;
  captureInitialBoneTransforms(sceneObj);
  assert.strictEqual(state.initialBoneTransforms.size, 67, rigName + " bone count");

  // Mutate hand/fingers, shoulders, arms, neck, head, spine, hips across 2 simulated sign rounds
  for (let round = 0; round < 2; round++) {{
    for (const targetName of [
      "mixamorigRightHandIndex1", "mixamorigRightHandThumb2", "mixamorigLeftHandPinky3",
      "mixamorigLeftShoulder", "mixamorigRightShoulder", "mixamorigRightHand",
      "mixamorigNeck", "mixamorigHead", "mixamorigLeftEye",
      "mixamorigSpine", "mixamorigSpine1", "mixamorigSpine2", "mixamorigHips",
      "mixamorigRightArm", "mixamorigLeftForeArm"
    ]) {{
      const b = byName.get(targetName);
      b.quaternion.x = 0.77;
      b.quaternion.y = -0.44;
      b.rotation.x = 1.23;
      b.rotation.y = -0.88;
      b.rotation.z = 0.55;
      b.position.x = 9.9;
    }}
    resetAvatarToNeutral();

    // Hand/finger, shoulder, head, eye, torso bones must restore exact initial transforms
    for (const cleanBone of [
      "mixamorigRightHandIndex1", "mixamorigRightHandThumb2", "mixamorigLeftHandPinky3",
      "mixamorigLeftShoulder", "mixamorigRightShoulder", "mixamorigRightHand",
      "mixamorigHead", "mixamorigLeftEye", "mixamorigSpine", "mixamorigSpine1", "mixamorigSpine2", "mixamorigHips"
    ]) {{
      const b = byName.get(cleanBone);
      assert.strictEqual(b.quaternion.x, 0, rigName + " " + cleanBone + " qx");
      assert.strictEqual(b.quaternion.y, 0, rigName + " " + cleanBone + " qy");
      assert.strictEqual(b.position.x, 0, rigName + " " + cleanBone + " px");
    }}
    // Neutral pose bones must sit exactly at Sign-Kit defaultPose
    assert(Math.abs(byName.get("mixamorigNeck").rotation.x - Math.PI / 12) < 1e-9);
    assert(Math.abs(byName.get("mixamorigLeftArm").rotation.z - (-Math.PI / 3)) < 1e-9);
    assert(Math.abs(byName.get("mixamorigRightArm").rotation.z - (Math.PI / 3)) < 1e-9);
  }}
}}
console.log("JS_VERIFICATION_OK");
""",
        encoding="utf-8",
    )
    res = subprocess.run([node_bin, str(harness)], capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Node test failed: stdout={res.stdout} stderr={res.stderr}"
    assert "JS_VERIFICATION_OK" in res.stdout

"""Authoritative Sign-Kit asset inventory and JS animation keyframe parser."""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DEFAULT_PLAYBACK_SPEED = 0.12
MIN_PLAYBACK_SPEED = 0.05
MAX_PLAYBACK_SPEED = 0.50
DEFAULT_PAUSE_MS = 600
MIN_PAUSE_MS = 0
MAX_PAUSE_MS = 2000

SIGNKIT_SOURCE_LABEL = "spectre900/Sign-Kit-An-Avatar-based-ISL-Toolkit (GitHub)"
PROCEDURAL_RIG_SOURCE_LABEL = "cedalion:procedural_rig"
SIGNKIT_LICENSE_UNSPECIFIED = "UNSPECIFIED_DEFAULT_COPYRIGHT"
DEFAULT_SUPPORTED_RIGS: tuple[str, ...] = ("ybot", "xbot")

_PUSH_BLOCK_SPLIT = re.compile(r"ref\.animations\.push\(\s*animations\s*\)\s*;?")
_PUSH_CMD_RE = re.compile(r"animations\.push\(\s*\[(.*?)\]\s*\)\s*;?")

_SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_SAFE_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_math_expr(expr_str: str) -> float:
    """Safely evaluate simple JS angle expressions such as '-Math.PI/3' using AST."""
    cleaned = expr_str.strip().replace("Math.PI", str(math.pi))
    node = ast.parse(cleaned, mode="eval").body

    def _eval(n: ast.AST) -> float:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _SAFE_UNARY_OPS:
            return float(_SAFE_UNARY_OPS[type(n.op)](_eval(n.operand)))
        if isinstance(n, ast.BinOp) and type(n.op) in _SAFE_BIN_OPS:
            return float(_SAFE_BIN_OPS[type(n.op)](_eval(n.left), _eval(n.right)))
        raise ValueError(f"Unsupported angle expression in Sign-Kit animation: {expr_str}")

    return _eval(node)


def normalize_playback_timing(
    speed: float | None,
    pause_ms: int | None,
) -> tuple[float, int]:
    """Validate and clamp animation speed and pause duration to safe defaults."""
    if speed is None or isinstance(speed, bool):
        safe_speed = DEFAULT_PLAYBACK_SPEED
    else:
        try:
            fval = float(speed)
            if not math.isfinite(fval) or fval <= 0.0:
                safe_speed = DEFAULT_PLAYBACK_SPEED
            else:
                safe_speed = max(MIN_PLAYBACK_SPEED, min(MAX_PLAYBACK_SPEED, fval))
        except (TypeError, ValueError):
            safe_speed = DEFAULT_PLAYBACK_SPEED

    if pause_ms is None or isinstance(pause_ms, bool):
        safe_pause = DEFAULT_PAUSE_MS
    else:
        try:
            f_pause = float(pause_ms)
            if not math.isfinite(f_pause) or f_pause < MIN_PAUSE_MS:
                safe_pause = DEFAULT_PAUSE_MS
            else:
                safe_pause = min(MAX_PAUSE_MS, int(round(f_pause)))
        except (TypeError, ValueError):
            safe_pause = DEFAULT_PAUSE_MS

    return round(safe_speed, 4), safe_pause


@dataclass(frozen=True)
class BoneKeyframeCommand:
    """Single Sign-Kit Three.js bone interpolation command."""

    bone_name: str
    action: str  # e.g. "rotation"
    axis: str  # "x" | "y" | "z"
    limit: float
    sign: str  # "+" | "-"

    def to_list(self) -> list[object]:
        return [self.bone_name, self.action, self.axis, round(self.limit, 6), self.sign]


def estimate_asset_duration_ms(
    phases: list[list[BoneKeyframeCommand]],
    *,
    speed: float = DEFAULT_PLAYBACK_SPEED,
    pause_ms: int = DEFAULT_PAUSE_MS,
    fps: float = 60.0,
) -> int:
    """Estimate playback duration in ms from phase angular travel & inter-phase pause."""
    safe_speed, safe_pause = normalize_playback_timing(speed, pause_ms)
    if not phases:
        return 900
    total_frames = 0
    for phase in phases:
        max_angle = max((abs(cmd.limit) for cmd in phase), default=1.0)
        frames = max(12, int(round(max_angle / max(safe_speed, MIN_PLAYBACK_SPEED))))
        total_frames += frames
    anim_ms = int(round((total_frames / fps) * 1000.0))
    return max(300, anim_ms + len(phases) * safe_pause)


@dataclass(frozen=True)
class AnimationAssetMetadata:
    """Structured provenance, licensing, rig compatibility, timing, and validation metadata."""

    gloss: str
    asset_path: str
    asset_source: str
    license_id: str
    permission_status: Literal["permission_required", "project_internal", "unverified_external", "approved"]
    supported_rigs: tuple[str, ...] = DEFAULT_SUPPORTED_RIGS
    duration_ms: int = 900
    default_speed: float = DEFAULT_PLAYBACK_SPEED
    pause_ms: int = DEFAULT_PAUSE_MS
    validation_status: Literal["unverified_external", "technical_only", "expert_validated", "rejected"] = "unverified_external"
    isl_expert_validated: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "gloss": self.gloss,
            "asset_path": self.asset_path,
            "asset_source": self.asset_source,
            "license_id": self.license_id,
            "permission_status": self.permission_status,
            "supported_rigs": list(self.supported_rigs),
            "duration_ms": self.duration_ms,
            "default_speed": self.default_speed,
            "pause_ms": self.pause_ms,
            "validation_status": self.validation_status,
            "isl_expert_validated": self.isl_expert_validated,
        }


@dataclass(frozen=True)
class SignKitAnimationAsset:
    """Parsed Sign-Kit animation asset grounded in an actual JS file."""

    animation_id: str
    gloss: str
    kind: str  # "word" | "alphabet" | "pose" | "non_manual"
    source_file: str
    phases: list[list[BoneKeyframeCommand]] = field(default_factory=list)
    metadata: AnimationAssetMetadata | None = None

    @property
    def command_count(self) -> int:
        return sum(len(phase) for phase in self.phases)


def parse_signkit_js_animation(
    js_path: Path,
    *,
    animation_id: str,
    gloss: str,
    kind: str,
    signkit_dir: Path | None = None,
    license_id: str = SIGNKIT_LICENSE_UNSPECIFIED,
    permission_status: Literal["permission_required", "project_internal", "unverified_external", "approved"] = "permission_required",
    validation_status: Literal["unverified_external", "technical_only", "expert_validated", "rejected"] = "unverified_external",
    supported_rigs: tuple[str, ...] = DEFAULT_SUPPORTED_RIGS,
) -> SignKitAnimationAsset:
    """Parse an authentic Sign-Kit .js animation file into multi-phase BoneKeyframeCommands."""
    text = js_path.read_text(encoding="utf-8")
    raw_blocks = _PUSH_BLOCK_SPLIT.split(text)
    phases: list[list[BoneKeyframeCommand]] = []

    for block in raw_blocks:
        cmds: list[BoneKeyframeCommand] = []
        for match in _PUSH_CMD_RE.finditer(block):
            parts = [p.strip() for p in match.group(1).split(",")]
            if len(parts) != 5:
                continue
            bone = parts[0].strip("\"'")
            action = parts[1].strip("\"'")
            axis = parts[2].strip("\"'")
            limit = _eval_math_expr(parts[3])
            sign = parts[4].strip("\"'")
            cmds.append(BoneKeyframeCommand(bone, action, axis, limit, sign))
        if cmds:
            phases.append(cmds)

    if signkit_dir is not None:
        try:
            rel_path = js_path.resolve().relative_to(signkit_dir.resolve()).as_posix()
        except ValueError:
            rel_path = js_path.as_posix()
    else:
        rel_path = js_path.as_posix()

    meta = AnimationAssetMetadata(
        gloss=gloss,
        asset_path=rel_path,
        asset_source=SIGNKIT_SOURCE_LABEL,
        license_id=license_id,
        permission_status=permission_status,
        supported_rigs=supported_rigs,
        duration_ms=estimate_asset_duration_ms(phases),
        default_speed=DEFAULT_PLAYBACK_SPEED,
        pause_ms=DEFAULT_PAUSE_MS,
        validation_status="technical_only" if kind == "pose" else validation_status,
        isl_expert_validated=False,
    )
    return SignKitAnimationAsset(
        animation_id=animation_id,
        gloss=gloss,
        kind=kind,
        source_file=js_path.name,
        phases=phases,
        metadata=meta,
    )


def _procedural_cue_asset(
    animation_id: str,
    gloss: str,
    phases: list[list[BoneKeyframeCommand]],
) -> SignKitAnimationAsset:
    return SignKitAnimationAsset(
        animation_id=animation_id,
        gloss=gloss,
        kind="non_manual",
        source_file="rig:mixamorigNeck",
        phases=phases,
        metadata=AnimationAssetMetadata(
            gloss=gloss,
            asset_path="src/cedalion/signkit/registry.py#NON_MANUAL_RIG_CUES",
            asset_source=PROCEDURAL_RIG_SOURCE_LABEL,
            license_id="PROJECT_INTERNAL",
            permission_status="project_internal",
            supported_rigs=DEFAULT_SUPPORTED_RIGS,
            duration_ms=estimate_asset_duration_ms(phases),
            default_speed=DEFAULT_PLAYBACK_SPEED,
            pause_ms=DEFAULT_PAUSE_MS,
            validation_status="technical_only",
            isl_expert_validated=False,
        ),
    )


# Non-manual cues grounded in inspected xbot.glb / ybot.glb skeleton (`mixamorigNeck`).
# Note: xbot.glb & ybot.glb have 0 facial morph targets, so facial blendshapes are unavailable.
NON_MANUAL_RIG_CUES: dict[str, SignKitAnimationAsset] = {
    "head_shake": _procedural_cue_asset(
        "cedalion:nonmanual:head_shake",
        "NON_MANUAL_HEAD_SHAKE",
        [
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", -0.25, "-")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", 0.25, "+")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", 0.0, "-")],
        ],
    ),
    "head_nod": _procedural_cue_asset(
        "cedalion:nonmanual:head_nod",
        "NON_MANUAL_HEAD_NOD",
        [
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "x", 0.35, "+")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "x", math.pi / 12, "-")],
        ],
    ),
    "question_tilt": _procedural_cue_asset(
        "cedalion:nonmanual:question_tilt",
        "NON_MANUAL_QUESTION_TILT",
        [
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "z", 0.18, "+")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "z", 0.0, "-")],
        ],
    ),
}


@dataclass
class SignKitRegistry:
    """Loaded inventory of Sign-Kit avatars, word signs, alphabet signs, and default pose."""

    signkit_dir: Path
    loaded: bool = False
    license_id: str = SIGNKIT_LICENSE_UNSPECIFIED
    license_note: str = (
        "No LICENSE file present in Sign-Kit repo (default copyright applies); "
        "xbot.glb & ybot.glb are Mixamo rigs with 0 facial morph targets."
    )
    avatars: dict[str, Path] = field(default_factory=dict)
    default_pose: SignKitAnimationAsset | None = None
    word_animations: dict[str, SignKitAnimationAsset] = field(default_factory=dict)
    alphabet_animations: dict[str, SignKitAnimationAsset] = field(default_factory=dict)

    def get_metadata(self, gloss: str) -> AnimationAssetMetadata | None:
        """Return structured metadata for a word or alphabet gloss if registered."""
        key = gloss.strip().upper()
        asset = self.word_animations.get(key) or self.alphabet_animations.get(key)
        return asset.metadata if asset is not None else None

    def list_metadata(self, kind: Literal["word", "alphabet", "pose"] | None = None) -> list[dict[str, object]]:
        """Return serialized metadata records across loaded Sign-Kit assets."""
        items: list[SignKitAnimationAsset] = []
        if kind in (None, "word"):
            items.extend(self.word_animations.values())
        if kind in (None, "alphabet"):
            items.extend(self.alphabet_animations.values())
        if kind in (None, "pose") and self.default_pose is not None:
            items.append(self.default_pose)
        return [a.metadata.to_dict() for a in items if a.metadata is not None]

    @classmethod
    def load_from_repo(cls, signkit_dir: Path) -> "SignKitRegistry":
        reg = cls(signkit_dir=signkit_dir)
        client_src = signkit_dir / "client" / "src"
        anim_dir = client_src / "Animations"
        models_dir = client_src / "Models"

        if not anim_dir.is_dir():
            return reg

        has_root_license = any(
            p.is_file()
            for p in signkit_dir.iterdir()
            if p.name.upper().startswith("LICENSE")
        )
        reg.license_id = "REPO_LICENSE_PRESENT_UNPARSED" if has_root_license else SIGNKIT_LICENSE_UNSPECIFIED
        perm_status: Literal["permission_required", "unverified_external"] = (
            "unverified_external" if has_root_license else "permission_required"
        )

        for avatar_id in ("ybot", "xbot"):
            glb = models_dir / avatar_id / f"{avatar_id}.glb"
            if glb.is_file():
                reg.avatars[avatar_id] = glb

        rigs = tuple(sorted(reg.avatars.keys())) or DEFAULT_SUPPORTED_RIGS

        default_js = anim_dir / "defaultPose.js"
        if default_js.is_file():
            reg.default_pose = parse_signkit_js_animation(
                default_js,
                animation_id="signkit:pose:default",
                gloss="DEFAULT_POSE",
                kind="pose",
                signkit_dir=signkit_dir,
                license_id=reg.license_id,
                permission_status=perm_status,
                validation_status="technical_only",
                supported_rigs=rigs,
            )

        words_dir = anim_dir / "Words"
        if words_dir.is_dir():
            for js_file in sorted(words_dir.glob("*.js")):
                gloss = js_file.stem.upper()
                reg.word_animations[gloss] = parse_signkit_js_animation(
                    js_file,
                    animation_id=f"signkit:word:{gloss}",
                    gloss=gloss,
                    kind="word",
                    signkit_dir=signkit_dir,
                    license_id=reg.license_id,
                    permission_status=perm_status,
                    validation_status="unverified_external",
                    supported_rigs=rigs,
                )

        alpha_dir = anim_dir / "Alphabets"
        if alpha_dir.is_dir():
            for js_file in sorted(alpha_dir.glob("*.js")):
                letter = js_file.stem.upper()
                reg.alphabet_animations[letter] = parse_signkit_js_animation(
                    js_file,
                    animation_id=f"signkit:alphabet:{letter}",
                    gloss=letter,
                    kind="alphabet",
                    signkit_dir=signkit_dir,
                    license_id=reg.license_id,
                    permission_status=perm_status,
                    validation_status="unverified_external",
                    supported_rigs=rigs,
                )

        reg.loaded = len(reg.word_animations) > 0 and len(reg.avatars) > 0
        return reg

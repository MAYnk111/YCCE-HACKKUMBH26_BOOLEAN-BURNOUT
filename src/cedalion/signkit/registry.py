"""Authoritative Sign-Kit asset inventory and JS animation keyframe parser."""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass, field
from pathlib import Path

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


@dataclass(frozen=True)
class SignKitAnimationAsset:
    """Parsed Sign-Kit animation asset grounded in an actual JS file."""

    animation_id: str
    gloss: str
    kind: str  # "word" | "alphabet" | "pose" | "non_manual"
    source_file: str
    phases: list[list[BoneKeyframeCommand]] = field(default_factory=list)

    @property
    def command_count(self) -> int:
        return sum(len(phase) for phase in self.phases)


def parse_signkit_js_animation(
    js_path: Path,
    *,
    animation_id: str,
    gloss: str,
    kind: str,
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

    return SignKitAnimationAsset(
        animation_id=animation_id,
        gloss=gloss,
        kind=kind,
        source_file=js_path.name,
        phases=phases,
    )


# Non-manual cues grounded in inspected xbot.glb / ybot.glb skeleton (`mixamorigNeck`).
# Note: xbot.glb & ybot.glb have 0 facial morph targets, so facial blendshapes are unavailable.
NON_MANUAL_RIG_CUES: dict[str, SignKitAnimationAsset] = {
    "head_shake": SignKitAnimationAsset(
        animation_id="cedalion:nonmanual:head_shake",
        gloss="NON_MANUAL_HEAD_SHAKE",
        kind="non_manual",
        source_file="rig:mixamorigNeck",
        phases=[
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", -0.25, "-")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", 0.25, "+")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "y", 0.0, "-")],
        ],
    ),
    "head_nod": SignKitAnimationAsset(
        animation_id="cedalion:nonmanual:head_nod",
        gloss="NON_MANUAL_HEAD_NOD",
        kind="non_manual",
        source_file="rig:mixamorigNeck",
        phases=[
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "x", 0.35, "+")],
            [BoneKeyframeCommand("mixamorigNeck", "rotation", "x", math.pi / 12, "-")],
        ],
    ),
    "question_tilt": SignKitAnimationAsset(
        animation_id="cedalion:nonmanual:question_tilt",
        gloss="NON_MANUAL_QUESTION_TILT",
        kind="non_manual",
        source_file="rig:mixamorigNeck",
        phases=[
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
    license_note: str = (
        "No LICENSE file present in Sign-Kit repo (default copyright applies); "
        "xbot.glb & ybot.glb are Mixamo rigs with 0 facial morph targets."
    )
    avatars: dict[str, Path] = field(default_factory=dict)
    default_pose: SignKitAnimationAsset | None = None
    word_animations: dict[str, SignKitAnimationAsset] = field(default_factory=dict)
    alphabet_animations: dict[str, SignKitAnimationAsset] = field(default_factory=dict)

    @classmethod
    def load_from_repo(cls, signkit_dir: Path) -> "SignKitRegistry":
        reg = cls(signkit_dir=signkit_dir)
        client_src = signkit_dir / "client" / "src"
        anim_dir = client_src / "Animations"
        models_dir = client_src / "Models"

        if not anim_dir.is_dir():
            return reg

        for avatar_id in ("ybot", "xbot"):
            glb = models_dir / avatar_id / f"{avatar_id}.glb"
            if glb.is_file():
                reg.avatars[avatar_id] = glb

        default_js = anim_dir / "defaultPose.js"
        if default_js.is_file():
            reg.default_pose = parse_signkit_js_animation(
                default_js,
                animation_id="signkit:pose:default",
                gloss="DEFAULT_POSE",
                kind="pose",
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
                )

        reg.loaded = len(reg.word_animations) > 0 and len(reg.avatars) > 0
        return reg

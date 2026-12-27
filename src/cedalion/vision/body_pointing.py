"""Body pointing recognition from MediaPipe Holistic landmarks (Pose + Hands)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from cedalion.schemas.sign_recognition import LandmarkFrame

SENSORY_BODY_MAP: dict[str, str] = {
    "eyes": "Sight / vision",
    "ears": "Hearing",
    "nose": "Smell",
    "tongue": "Taste",
}

SENSORY_PROMPTS: dict[str, str] = {
    "eyes": "Are you having a vision problem?",
    "ears": "Are you having a hearing problem?",
    "nose": "Are you having a smell problem?",
    "tongue": "Are you having a taste problem?",
}

SUPPORTED_BODY_REGIONS: tuple[str, ...] = (
    "head",
    "eyes",
    "ears",
    "nose",
    "mouth",
    "tongue",
    "throat_neck",
    "chest",
    "abdomen_stomach",
    "back",
    "shoulders",
    "arms",
    "elbows",
    "wrists",
    "hands_fingers",
    "hips",
    "legs",
    "knees",
    "ankles",
    "feet",
)


@dataclass(frozen=True)
class BodyPointingResult:
    region: str | None
    side: Literal["left", "right", "center", "unknown"]
    confidence: float
    ambiguous: bool
    sensory_category: str | None
    sensory_prompt: str | None
    hand_used: Literal["left", "right", "none"]
    reason: str


def _valid_pt(arr: object, idx: int) -> np.ndarray | None:
    if idx >= len(arr):  # type: ignore[arg-type]
        return None
    item = arr[idx]  # type: ignore[index]
    if hasattr(item, "x") and hasattr(item, "y"):
        pt = np.array([float(item.x), float(item.y)], dtype=np.float32)
    else:
        pt = np.asarray(item, dtype=np.float32)[:2]
    if not np.all(np.isfinite(pt)) or (abs(pt[0]) < 1e-6 and abs(pt[1]) < 1e-6):
        return None
    return pt


def detect_body_pointing(frame: LandmarkFrame) -> BodyPointingResult:
    """Detect which body region a patient is pointing to using Pose + Hand geometry."""
    pose = frame.pose
    lh = frame.left_hand
    rh = frame.right_hand

    # Pick active pointing hand (index fingertip 8 + index MCP 5)
    candidates: list[tuple[Literal["left", "right"], np.ndarray, np.ndarray]] = []
    for side_name, hand_arr in (("left", lh), ("right", rh)):
        tip = _valid_pt(hand_arr, 8)
        mcp = _valid_pt(hand_arr, 5)
        if tip is not None and mcp is not None:
            candidates.append((side_name, tip, mcp))

    if not candidates:
        return BodyPointingResult(
            region=None,
            side="unknown",
            confidence=0.0,
            ambiguous=True,
            sensory_category=None,
            sensory_prompt=None,
            hand_used="none",
            reason="No valid hand landmarks detected for pointing.",
        )

    # Pose anchors
    nose = _valid_pt(pose, 0)
    l_eye = _valid_pt(pose, 2)
    r_eye = _valid_pt(pose, 5)
    l_ear = _valid_pt(pose, 7)
    r_ear = _valid_pt(pose, 8)
    mouth_l = _valid_pt(pose, 9)
    mouth_r = _valid_pt(pose, 10)
    l_sh = _valid_pt(pose, 11)
    r_sh = _valid_pt(pose, 12)
    l_elb = _valid_pt(pose, 13)
    r_elb = _valid_pt(pose, 14)
    l_wri = _valid_pt(pose, 15)
    r_wri = _valid_pt(pose, 16)
    l_hip = _valid_pt(pose, 23)
    r_hip = _valid_pt(pose, 24)
    l_knee = _valid_pt(pose, 25)
    r_knee = _valid_pt(pose, 26)
    l_ank = _valid_pt(pose, 27)
    r_ank = _valid_pt(pose, 28)

    if l_sh is None or r_sh is None:
        return BodyPointingResult(
            region=None,
            side="unknown",
            confidence=0.0,
            ambiguous=True,
            sensory_category=None,
            sensory_prompt=None,
            hand_used=candidates[0][0],
            reason="Shoulder pose anchors missing; cannot normalize body geometry.",
        )

    shoulder_width = float(np.linalg.norm(l_sh - r_sh))
    if shoulder_width < 1e-4:
        shoulder_width = 0.2
    mid_sh = 0.5 * (l_sh + r_sh)
    mid_hip = 0.5 * (l_hip + r_hip) if (l_hip is not None and r_hip is not None) else (mid_sh + np.array([0.0, shoulder_width * 1.6], dtype=np.float32))
    chest_pt = mid_sh + 0.30 * (mid_hip - mid_sh)
    stomach_pt = mid_sh + 0.70 * (mid_hip - mid_sh)
    neck_pt = 0.5 * (mid_sh + nose) if nose is not None else (mid_sh - np.array([0.0, shoulder_width * 0.35], dtype=np.float32))
    mouth_pt = 0.5 * (mouth_l + mouth_r) if (mouth_l is not None and mouth_r is not None) else None

    region_anchors: list[tuple[str, Literal["left", "right", "center"], np.ndarray]] = [
        ("chest", "center", chest_pt),
        ("abdomen_stomach", "center", stomach_pt),
        ("throat_neck", "center", neck_pt),
        ("shoulders", "left", l_sh),
        ("shoulders", "right", r_sh),
        ("hips", "left", l_hip if l_hip is not None else mid_hip),
        ("hips", "right", r_hip if r_hip is not None else mid_hip),
    ]
    if nose is not None:
        region_anchors.append(("nose", "center", nose))
        region_anchors.append(("head", "center", nose - np.array([0.0, shoulder_width * 0.28], dtype=np.float32)))
    if l_eye is not None:
        region_anchors.append(("eyes", "left", l_eye))
    if r_eye is not None:
        region_anchors.append(("eyes", "right", r_eye))
    if l_ear is not None:
        region_anchors.append(("ears", "left", l_ear))
    if r_ear is not None:
        region_anchors.append(("ears", "right", r_ear))
    if mouth_pt is not None:
        region_anchors.append(("mouth", "center", mouth_pt))
    if l_elb is not None:
        region_anchors.append(("elbows", "left", l_elb))
    if r_elb is not None:
        region_anchors.append(("elbows", "right", r_elb))
    if l_wri is not None:
        region_anchors.append(("wrists", "left", l_wri))
    if r_wri is not None:
        region_anchors.append(("wrists", "right", r_wri))
    if l_knee is not None:
        region_anchors.append(("knees", "left", l_knee))
    if r_knee is not None:
        region_anchors.append(("knees", "right", r_knee))
    if l_ank is not None:
        region_anchors.append(("ankles", "left", l_ank))
    if r_ank is not None:
        region_anchors.append(("ankles", "right", r_ank))

    # Score each (hand, anchor) by normalized distance + pointing ray alignment
    best_score = 1e9
    second_score = 1e9
    best_match: tuple[str, Literal["left", "right", "center"], Literal["left", "right"]] | None = None

    for hand_used, tip, mcp in candidates:
        ray = tip - mcp
        ray_norm = float(np.linalg.norm(ray))
        ray_dir = ray / ray_norm if ray_norm > 1e-5 else np.zeros(2, dtype=np.float32)

        for reg, side, anchor in region_anchors:
            dist = float(np.linalg.norm(tip - anchor)) / shoulder_width
            to_anchor = anchor - tip
            ta_norm = float(np.linalg.norm(to_anchor))
            align_bonus = 0.0
            if ta_norm > 1e-5 and ray_norm > 1e-5:
                cos_sim = float(np.dot(ray_dir, to_anchor / ta_norm))
                align_bonus = -0.15 * max(0.0, cos_sim)
            score = dist + align_bonus
            if score < best_score:
                second_score = best_score
                best_score = score
                best_match = (reg, side, hand_used)
            elif score < second_score:
                second_score = score

    if best_match is None or best_score > 1.25:
        return BodyPointingResult(
            region=None,
            side="unknown",
            confidence=0.0,
            ambiguous=True,
            sensory_category=None,
            sensory_prompt=None,
            hand_used=candidates[0][0],
            reason="Pointing fingertip is too far from any anatomical region.",
        )

    reg, side, hand_used = best_match
    margin = second_score - best_score
    conf = float(max(0.0, min(1.0, 1.0 - (best_score / 1.25))))
    ambiguous = margin < 0.08 or conf < 0.45

    return BodyPointingResult(
        region=reg,
        side=side,
        confidence=round(conf, 4),
        ambiguous=ambiguous,
        sensory_category=SENSORY_BODY_MAP.get(reg),
        sensory_prompt=SENSORY_PROMPTS.get(reg),
        hand_used=hand_used,
        reason="Detected via normalized Pose + Hand pointing geometry.",
    )

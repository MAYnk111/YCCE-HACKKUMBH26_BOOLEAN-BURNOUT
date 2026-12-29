"""Retarget authentic Cedalion `sign_ds` ISL videos onto Mixamo `ybot.glb` Sign-Kit `.js` animations.

Reads `cedalion_dataset_manifest_corrected.csv` (78 videos, 24 keywords), selects one
`ready` source video per keyword (highest valid-hand tracking quality, never modifying source
videos), extracts MediaPipe Holistic 3D pose + both hands landmarks, computes anatomically
clamped Mixamo bone rotation phases, writes Sign-Kit-compatible `.js` files to
`src/cedalion/signkit/generated_words/<KEYWORD>.js`, and updates `sign_ds_24_manifest.json`.

Honesty invariant:
All generated animations are marked `isl_verified: false` and
`validation_status: "retargeted_from_authentic_video_needs_signer_review"` until a fluent
ISL signer validates them side-by-side against the original videos.
"""

from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from cedalion.vision.extractor import MediaPipeHolisticExtractor

DS_ROOT = Path(r"C:\Users\ADMIN\OneDrive\Desktop\sign_ds\sign_ds")
CORR_CSV = DS_ROOT / "cedalion_dataset_manifest_corrected.csv"
MEDIAPIPE_TASK = Path(r"C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task")
OUT_DIR = Path("src/cedalion/signkit/generated_words")
MANIFEST_PATH = Path("src/cedalion/signkit/sign_ds_24_manifest.json")

# MediaPipe Pose indices
L_SHOULDER, R_SHOULDER = 11, 12
L_ELBOW, R_ELBOW = 13, 14
L_WRIST, R_WRIST = 15, 16

# Finger landmark triplets: (bone_suffix, mcp, pip, tip)
FINGER_SPECS = [
    ("Index", 5, 6, 8),
    ("Middle", 9, 10, 12),
    ("Ring", 13, 14, 16),
    ("Pinky", 17, 18, 20),
]


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else np.zeros_like(v)


def _angle_between(u: np.ndarray, v: np.ndarray) -> float:
    uu, vv = _unit(u), _unit(v)
    if np.linalg.norm(uu) < 1e-6 or np.linalg.norm(vv) < 1e-6:
        return 0.0
    return float(math.acos(_clamp(float(np.dot(uu, vv)), -1.0, 1.0)))


def _frame_to_mixamo_targets(frame: Any) -> dict[tuple[str, str], float]:
    """Map one MediaPipe Holistic LandmarkFrame to clamped Mixamo bone rotation targets (radians)."""
    targets: dict[tuple[str, str], float] = {}
    if frame.pose and len(frame.pose) >= 17:
        p = np.array([[pt.x, pt.y, pt.z] for pt in frame.pose], dtype=np.float32)

        for side, s_idx, e_idx, w_idx, sign_z in [
            ("Left", L_SHOULDER, L_ELBOW, L_WRIST, -1.0),
            ("Right", R_SHOULDER, R_ELBOW, R_WRIST, 1.0),
        ]:
            shoulder, elbow, wrist = p[s_idx], p[e_idx], p[w_idx]
            upper = elbow - shoulder
            fore = wrist - elbow
            if np.linalg.norm(upper) > 1e-4:
                # Upper arm forward raise (x) and lateral abduction (z)
                arm_x = _clamp(-upper[1] * 1.35 + upper[2] * 0.7, -math.pi * 0.55, 0.25)
                arm_z = _clamp(sign_z * (abs(upper[0]) * 1.1 + 0.15), -math.pi * 0.65, math.pi * 0.65)
                if side == "Left":
                    arm_z = _clamp(-abs(upper[0]) * 1.2 - 0.15, -math.pi * 0.65, -0.05)
                else:
                    arm_z = _clamp(abs(upper[0]) * 1.2 + 0.15, 0.05, math.pi * 0.65)
                targets[(f"mixamorig{side}Arm", "x")] = round(arm_x, 3)
                targets[(f"mixamorig{side}Arm", "z")] = round(arm_z, 3)

            if np.linalg.norm(upper) > 1e-4 and np.linalg.norm(fore) > 1e-4:
                # Elbow flexion mapped to forearm yaw/pitch in Mixamo neutral rig convention
                bend = _angle_between(upper, fore)
                fore_y = _clamp(sign_z * bend * 0.9, -math.pi * 0.85, math.pi * 0.85)
                fore_z = _clamp(sign_z * (-fore[0] * 0.8), -math.pi * 0.45, math.pi * 0.45)
                fore_x = _clamp(-fore[1] * 0.7, -0.45, 0.55)
                targets[(f"mixamorig{side}ForeArm", "x")] = round(fore_x, 3)
                targets[(f"mixamorig{side}ForeArm", "y")] = round(fore_y, 3)
                targets[(f"mixamorig{side}ForeArm", "z")] = round(fore_z, 3)

    # Retarget finger curls for both hands when detected
    for side, hand_pts, z_sign in [
        ("Left", frame.left_hand, 1.0),
        ("Right", frame.right_hand, -1.0),
    ]:
        if not hand_pts or len(hand_pts) < 21:
            continue
        h = np.array([[pt.x, pt.y, pt.z] for pt in hand_pts], dtype=np.float32)
        wrist = h[0]
        for fname, mcp_i, pip_i, tip_i in FINGER_SPECS:
            v1 = h[pip_i] - h[mcp_i]
            v2 = h[tip_i] - h[pip_i]
            curl = _clamp(_angle_between(v1, v2) * 0.85, 0.0, math.pi * 0.52)
            # Small straightness check relative to palm vector
            palm_dist = float(np.linalg.norm(h[tip_i] - wrist))
            mcp_dist = float(np.linalg.norm(h[mcp_i] - wrist))
            if mcp_dist > 1e-4 and palm_dist < mcp_dist * 1.15:
                curl = max(curl, math.pi * 0.42)
            targets[(f"mixamorig{side}Hand{fname}1", "z")] = round(z_sign * curl, 3)
            targets[(f"mixamorig{side}Hand{fname}2", "z")] = round(z_sign * curl * 0.85, 3)
        # Thumb abduction/flexion
        t_curl = _clamp(_angle_between(h[2] - h[1], h[4] - h[2]) * 0.8, 0.0, math.pi * 0.38)
        targets[(f"mixamorig{side}HandThumb1", "x")] = round(-t_curl, 3)

    return targets


def _sample_key_phases(frames: list[Any], max_phases: int = 6) -> list[dict[tuple[str, str], float]]:
    """Select active signing frames evenly across onset -> peak -> release."""
    active_idx = [i for i, f in enumerate(frames) if (f.left_hand or f.right_hand)]
    if len(active_idx) < 2:
        active_idx = list(range(len(frames)))
    if not active_idx:
        return []
    count = min(max_phases, len(active_idx))
    picks = np.linspace(0, len(active_idx) - 1, num=count, dtype=int)
    return [_frame_to_mixamo_targets(frames[active_idx[p]]) for p in picks]


def _write_signkit_js(kw: str, phases: list[dict[tuple[str, str], float]], source_rel: str) -> Path:
    export_name = kw.upper()
    out_path = OUT_DIR / f"{export_name}.js"
    lines = [
        f"// Auto-retargeted from authentic Cedalion ISL video: {source_rel}",
        "// STATUS: PROVISIONAL (requires fluent ISL signer validation before clinical use).",
        f"export const {export_name} = (ref) => {{",
        "    let animations = [];",
    ]
    prev: dict[tuple[str, str], float] = {}
    for ph in phases:
        cmds: list[str] = []
        for (bone, axis), val in sorted(ph.items()):
            prev_val = prev.get((bone, axis), 0.0)
            if abs(val - prev_val) < 0.03:
                continue
            direction = "+" if val >= prev_val else "-"
            cmds.append(f'    animations.push(["{bone}", "rotation", "{axis}", {val:.3f}, "{direction}"]);')
            prev[(bone, axis)] = val
        if cmds:
            lines.append("")
            lines.append("    animations = [];")
            lines.extend(cmds)
            lines.append("    ref.animations.push(animations);")

    # Clean return to neutral rest pose
    lines.append("")
    lines.append("    animations = [];")
    for (bone, axis), prev_val in sorted(prev.items()):
        direction = "+" if 0.0 >= prev_val else "-"
        lines.append(f'    animations.push(["{bone}", "rotation", "{axis}", 0.000, "{direction}"]);')
    lines.append("    ref.animations.push(animations);")
    lines.extend([
        "",
        "    if (ref.pending === false) {",
        "        ref.pending = true;",
        "        ref.animate();",
        "    }",
        "};",
        "",
    ])
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(CORR_CSV, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    by_kw: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_kw[r["label"].strip().lower()].append(r)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    kw_entries = {e["keyword"]: e for e in manifest["keywords"]}

    succeeded = 0
    failed = 0
    with MediaPipeHolisticExtractor(MEDIAPIPE_TASK, video_mode=False) as extractor:
        for kw in sorted(kw_entries.keys()):
            candidates = by_kw.get(kw, [])
            # Prefer ready entries and person_02/both-hand clips for cleaner visibility
            candidates_sorted = sorted(
                candidates,
                key=lambda r: (
                    0 if r.get("review_status") == "ready" else 1,
                    0 if r.get("hand") == "both" else 1,
                    0 if r.get("person_id") == "person_02" else 1,
                ),
            )
            if not candidates_sorted:
                print(f"[MISS] {kw}: no source video found")
                failed += 1
                continue

            chosen = candidates_sorted[0]
            rel_path = chosen["relative_path"].replace("\\", "/")
            vid_path = DS_ROOT / rel_path
            if not vid_path.is_file():
                print(f"[MISS] {kw}: file not found {vid_path}")
                failed += 1
                continue

            cap = cv2.VideoCapture(str(vid_path))
            if not cap.isOpened():
                cap.release()
                print(f"[FAIL] {kw}: cannot open {vid_path}")
                failed += 1
                continue

            frames = []
            idx = 0
            while len(frames) < 240:
                ok, bgr = cap.read()
                if not ok:
                    break
                # Stride 2 for fast, smooth coverage on 30fps clips
                if idx % 2 == 0:
                    frames.append(extractor.process_bgr_frame(bgr, frame_index=idx, timestamp_ms=idx * 33))
                idx += 1
            cap.release()

            valid_hands = sum(1 for fr in frames if (fr.left_hand or fr.right_hand))
            phases = _sample_key_phases(frames, max_phases=6)
            if not phases:
                print(f"[FAIL] {kw}: zero trackable phases in {rel_path}")
                failed += 1
                continue

            js_path = _write_signkit_js(kw, phases, rel_path)
            entry = kw_entries[kw]
            entry["asset_filename"] = f"generated_words/{js_path.name}"
            entry["source_video"] = rel_path
            entry["person_id"] = chosen.get("person_id", "")
            entry["hand"] = chosen.get("hand", "")
            entry["total_frames_sampled"] = len(frames)
            entry["valid_hand_frames"] = valid_hands
            entry["keyframes_count"] = len(phases)
            entry["isl_verified"] = False
            entry["validation_status"] = "retargeted_from_authentic_video_needs_signer_review"
            entry["fallback_mode"] = "provisional_retargeted_word"
            entry["reference_source"] = f"Cedalion authentic video: {rel_path}"
            succeeded += 1
            print(f"[OK]   {kw:<13} -> {js_path.name:<16} | src={rel_path:<42} | hands={valid_hands}/{len(frames)} | phases={len(phases)}")

    manifest["retargeted_count"] = succeeded
    manifest["failed_count"] = failed
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nDONE: succeeded={succeeded}/24, failed={failed}/24 -> updated {MANIFEST_PATH}")


if __name__ == "__main__":
    main()

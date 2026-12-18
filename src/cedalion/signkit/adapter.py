"""Sign Kit gloss-to-animation adapter, playback sequencer, and coverage reporter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from cedalion.language.clinical_lexicon import canonicalize_gloss
from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.translation import SignKitAnimationStep, SignKitPlaybackPlan
from cedalion.signkit.registry import (
    NON_MANUAL_RIG_CUES,
    SignKitAnimationAsset,
    SignKitRegistry,
)


def _estimate_asset_duration_ms(
    asset: SignKitAnimationAsset,
    *,
    speed: float,
    pause_ms: int,
    fps: float = 60.0,
) -> int:
    """Estimate playback duration in ms from Sign-Kit keyframe angular travel & pause."""
    if not asset.phases:
        return 900
    total_frames = 0
    for phase in asset.phases:
        max_angle = max((abs(cmd.limit) for cmd in phase), default=1.0)
        frames = max(12, int(round(max_angle / max(speed, 0.05))))
        total_frames += frames
    anim_ms = int(round((total_frames / fps) * 1000.0))
    pause_total = len(asset.phases) * pause_ms
    return max(300, anim_ms + pause_total)


class SignKitAdapter:
    """Maps Cedalion ISL glosses to verified Sign Kit animations with honest fallback.

    Never fabricates animation identifiers or silently substitutes unrelated clinical signs
    or A-Z fingerspelling for missing medical vocabulary.
    """

    def __init__(self, signkit_dir: Path) -> None:
        self._signkit_dir = signkit_dir
        self._registry = SignKitRegistry.load_from_repo(signkit_dir)

    @property
    def is_ready(self) -> bool:
        return self._registry.loaded

    @property
    def registry(self) -> SignKitRegistry:
        return self._registry

    def get_avatar_glb_path(self, avatar_id: Literal["ybot", "xbot"]) -> Path | None:
        return self._registry.avatars.get(avatar_id)

    def _resolve_non_manual_cue(
        self,
        gloss: str,
        non_manual_cues: list[str] | None,
    ) -> tuple[str | None, list[list[list[object]]]]:
        cues = {c.strip().lower() for c in (non_manual_cues or []) if c.strip()}
        if gloss in {"NO", "NOT", "NEVER", "NONE"} or ("head_shake" in cues):
            asset = NON_MANUAL_RIG_CUES["head_shake"]
            return "head_shake", [[cmd.to_list() for cmd in ph] for ph in asset.phases]
        if gloss in {"WHEN", "WHERE", "WHAT", "HOW", "WHY"} or (
            {"brow_furrow_wh_question", "eyebrow_raise_yes_no_question"} & cues
        ):
            asset = NON_MANUAL_RIG_CUES["question_tilt"]
            return "question_tilt", [[cmd.to_list() for cmd in ph] for ph in asset.phases]
        if gloss in {"GOOD", "YES"} or ("head_nod" in cues):
            asset = NON_MANUAL_RIG_CUES["head_nod"]
            return "head_nod", [[cmd.to_list() for cmd in ph] for ph in asset.phases]
        return None, []

    def map_glosses(
        self,
        glosses: list[str],
        *,
        non_manual_cues: list[str] | None = None,
        speed: float = 0.12,
        pause_ms: int = 600,
    ) -> tuple[list[SignKitAnimationStep], float]:
        steps: list[SignKitAnimationStep] = []
        mapped_count = 0
        cursor_ms = 0

        for raw_gloss in glosses:
            key = canonicalize_gloss(raw_gloss)
            if not key:
                continue
            asset = self._registry.word_animations.get(key)
            cue_name, cue_frames = self._resolve_non_manual_cue(key, non_manual_cues)

            if asset is not None:
                mapped_count += 1
                dur = _estimate_asset_duration_ms(asset, speed=speed, pause_ms=pause_ms)
                steps.append(
                    SignKitAnimationStep(
                        gloss=key,
                        animation_id=asset.animation_id,
                        available=True,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur,
                        duration_ms=dur,
                        fallback_mode="none",
                        keyframes=[[cmd.to_list() for cmd in ph] for ph in asset.phases],
                        non_manual_cue=cue_name,
                        non_manual_keyframes=cue_frames,
                    )
                )
            else:
                dur = 900
                steps.append(
                    SignKitAnimationStep(
                        gloss=key,
                        animation_id=None,
                        available=False,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur,
                        duration_ms=dur,
                        fallback_mode="caption_and_clarification",
                        keyframes=[],
                        non_manual_cue=cue_name,
                        non_manual_keyframes=cue_frames,
                    )
                )
            cursor_ms += dur

        coverage = (mapped_count / len(steps)) if steps else 0.0
        return steps, round(coverage, 4)

    def build_playback_plan(
        self,
        glosses: list[str],
        *,
        caption_text: str,
        non_manual_cues: list[str] | None = None,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = 0.12,
        pause_ms: int = 600,
    ) -> SignKitPlaybackPlan:
        steps, coverage = self.map_glosses(
            glosses,
            non_manual_cues=non_manual_cues,
            speed=speed,
            pause_ms=pause_ms,
        )
        missing = [s.gloss for s in steps if not s.available]
        warnings: list[str] = []
        if not self.is_ready:
            warnings.append(
                f"Sign-Kit repository assets not found under {self._signkit_dir}; caption fallback only."
            )
        elif missing:
            warnings.append(
                f"Unsupported Sign-Kit word sign(s): {', '.join(missing)}. "
                "Preserving high-contrast captions without substituting unrelated signs."
            )
        if non_manual_cues or any(s.non_manual_cue for s in steps):
            warnings.append(
                "Sign-Kit Mixamo rigs (xbot/ybot) have 0 facial morph targets; "
                "non-manual cues are rendered via head/neck rig motion plus captions."
            )

        default_pose_frames = (
            [[cmd.to_list() for cmd in ph] for ph in self._registry.default_pose.phases]
            if self._registry.default_pose is not None
            else []
        )
        total_ms = steps[-1].end_ms if steps else 0
        return SignKitPlaybackPlan(
            avatar_id=avatar_id,
            avatar_note=(
                f"Using existing Sign-Kit Mixamo avatar '{avatar_id}.glb' "
                "(no 3D cartoon doctor GLB exists in Sign-Kit repository)."
            ),
            caption_text=caption_text,
            isl_glosses=[s.gloss for s in steps],
            speed=speed,
            pause_ms=pause_ms,
            total_duration_ms=total_ms,
            coverage_ratio=coverage,
            signkit_ready=self.is_ready,
            missing_glosses=missing,
            default_pose=default_pose_frames,
            steps=steps,
            warnings=warnings,
        )

    def coverage_report(self, clinical_manifest_path: Path | None = None) -> dict[str, object]:
        words = sorted(self._registry.word_animations.keys())
        alphas = sorted(self._registry.alphabet_animations.keys())
        clin_overlap: list[str] = []
        clin_missing: list[str] = []

        if clinical_manifest_path and clinical_manifest_path.is_file():
            data = json.loads(clinical_manifest_path.read_text(encoding="utf-8"))
            clin_glosses = sorted(
                {g.upper() for ph in data.get("phrases", []) for g in ph.get("isl_gloss_sequence", [])}
            )
            clin_overlap = sorted(set(words) & set(clin_glosses))
            clin_missing = sorted(set(clin_glosses) - set(words))

        return {
            "signkit_ready": self.is_ready,
            "avatars": sorted(self._registry.avatars.keys()),
            "word_count": len(words),
            "words": words,
            "alphabet_count": len(alphas),
            "alphabets": alphas,
            "morph_targets_supported": False,
            "license_note": self._registry.license_note,
            "clinical_eval_word_overlap": clin_overlap,
            "clinical_eval_missing_count": len(clin_missing),
            "clinical_eval_missing_words": clin_missing,
        }

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="signkit_adapter",
            status=ComponentStatus.READY if self.is_ready else ComponentStatus.NOT_LOADED,
            phase="Phase 6",
            detail=(
                f"Sign Kit adapter ready ({len(self._registry.word_animations)} words, "
                f"{len(self._registry.alphabet_animations)} alphabets, "
                f"avatars={sorted(self._registry.avatars.keys())})."
                if self.is_ready
                else f"Sign Kit repository not found at {self._signkit_dir}; caption fallback active."
            ),
        )

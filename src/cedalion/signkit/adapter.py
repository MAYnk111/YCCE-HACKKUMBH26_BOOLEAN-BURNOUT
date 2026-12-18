"""Sign Kit gloss-to-animation adapter, playback sequencer, and coverage reporter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from cedalion.language.clinical_lexicon import canonicalize_gloss
from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.translation import (
    AnimationMetadataSchema,
    SignKitAnimationStep,
    SignKitPlaybackPlan,
)
from cedalion.signkit.registry import (
    DEFAULT_PAUSE_MS,
    DEFAULT_PLAYBACK_SPEED,
    NON_MANUAL_RIG_CUES,
    SignKitAnimationAsset,
    SignKitRegistry,
    estimate_asset_duration_ms,
    normalize_playback_timing,
)


def _estimate_asset_duration_ms(
    asset: SignKitAnimationAsset,
    *,
    speed: float,
    pause_ms: int,
    fps: float = 60.0,
) -> int:
    """Estimate playback duration in ms from Sign-Kit keyframe angular travel & pause."""
    return estimate_asset_duration_ms(asset.phases, speed=speed, pause_ms=pause_ms, fps=fps)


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
        """Identify grammatical non-manual cue labels for captions only.

        Returns empty keyframes so procedural `mixamorigNeck` rotations are never
        substituted as generic head-movement placeholders for missing sign animations
        or missing facial morph targets (Phase 4M).
        """
        cues = {c.strip().lower() for c in (non_manual_cues or []) if c.strip()}
        if gloss in {"NO", "NOT", "NEVER", "NONE"} or ("head_shake" in cues):
            return "head_shake", []
        if gloss in {"WHEN", "WHERE", "WHAT", "HOW", "WHY"} or (
            {"brow_furrow_wh_question", "eyebrow_raise_yes_no_question"} & cues
        ):
            return "question_tilt", []
        if gloss in {"GOOD", "YES"} or ("head_nod" in cues):
            return "head_nod", []
        return None, []

    def map_glosses(
        self,
        glosses: list[str],
        *,
        non_manual_cues: list[str] | None = None,
        speed: float = DEFAULT_PLAYBACK_SPEED,
        pause_ms: int = DEFAULT_PAUSE_MS,
    ) -> tuple[list[SignKitAnimationStep], float]:
        safe_speed, safe_pause = normalize_playback_timing(speed, pause_ms)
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
                dur = _estimate_asset_duration_ms(asset, speed=safe_speed, pause_ms=safe_pause)
                step_meta = (
                    AnimationMetadataSchema(
                        gloss=asset.metadata.gloss,
                        asset_path=asset.metadata.asset_path,
                        asset_source=asset.metadata.asset_source,
                        license_id=asset.metadata.license_id,
                        permission_status=asset.metadata.permission_status,
                        supported_rigs=list(asset.metadata.supported_rigs),
                        duration_ms=dur,
                        default_speed=asset.metadata.default_speed,
                        pause_ms=safe_pause,
                        validation_status=asset.metadata.validation_status,
                        isl_expert_validated=asset.metadata.isl_expert_validated,
                    )
                    if asset.metadata is not None
                    else None
                )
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
                        metadata=step_meta,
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
                        non_manual_cue=None,
                        non_manual_keyframes=[],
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
        speed: float = DEFAULT_PLAYBACK_SPEED,
        pause_ms: int = DEFAULT_PAUSE_MS,
    ) -> SignKitPlaybackPlan:
        safe_speed, safe_pause = normalize_playback_timing(speed, pause_ms)
        steps, coverage = self.map_glosses(
            glosses,
            non_manual_cues=non_manual_cues,
            speed=safe_speed,
            pause_ms=safe_pause,
        )
        missing = [s.gloss for s in steps if not s.available]
        warnings: list[str] = []
        if not self.is_ready:
            warnings.append(
                f"Sign-Kit repository assets not found under {self._signkit_dir}; caption fallback only."
            )
        elif missing:
            warnings.append(
                f"Sign animation unavailable for gloss(es): {', '.join(missing)}. "
                "Displaying captions only without generic head movement or unrelated sign substitution."
            )
        if non_manual_cues or any(s.non_manual_cue for s in steps):
            warnings.append(
                "Sign-Kit Mixamo rigs (xbot/ybot) have 0 facial morph targets; "
                "grammatical non-manual cues are indicated via captions only (no generic head motion)."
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
            speed=safe_speed,
            pause_ms=safe_pause,
            total_duration_ms=total_ms,
            coverage_ratio=coverage,
            mapped_asset_count=sum(1 for s in steps if s.available),
            expert_validated_animated_count=sum(
                1 for s in steps if s.available and s.metadata is not None and s.metadata.isl_expert_validated
            ),
            signkit_ready=self.is_ready,
            missing_glosses=missing,
            default_pose=default_pose_frames,
            steps=steps,
            warnings=warnings,
        )

    def build_fingerspelling_plan(
        self,
        text: str,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = DEFAULT_PLAYBACK_SPEED,
        pause_ms: int = DEFAULT_PAUSE_MS,
    ) -> SignKitPlaybackPlan:
        """Build an explicit opt-in A-Z fingerspelling plan (never substituted automatically for clinical glosses)."""
        safe_speed, safe_pause = normalize_playback_timing(speed, pause_ms)
        cleaned = " ".join(text.strip().split()).upper()
        steps: list[SignKitAnimationStep] = []
        cursor_ms = 0
        mapped = 0

        for ch in cleaned:
            if not ch.isalpha():
                continue
            asset = self._registry.alphabet_animations.get(ch)
            if asset is not None:
                mapped += 1
                dur = _estimate_asset_duration_ms(asset, speed=safe_speed, pause_ms=safe_pause)
                step_meta = (
                    AnimationMetadataSchema(
                        gloss=asset.metadata.gloss,
                        asset_path=asset.metadata.asset_path,
                        asset_source=asset.metadata.asset_source,
                        license_id=asset.metadata.license_id,
                        permission_status=asset.metadata.permission_status,
                        supported_rigs=list(asset.metadata.supported_rigs),
                        duration_ms=dur,
                        default_speed=asset.metadata.default_speed,
                        pause_ms=safe_pause,
                        validation_status=asset.metadata.validation_status,
                        isl_expert_validated=asset.metadata.isl_expert_validated,
                    )
                    if asset.metadata is not None
                    else None
                )
                steps.append(
                    SignKitAnimationStep(
                        gloss=ch,
                        animation_id=asset.animation_id,
                        available=True,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur,
                        duration_ms=dur,
                        fallback_mode="none",
                        keyframes=[[cmd.to_list() for cmd in ph] for ph in asset.phases],
                        metadata=step_meta,
                    )
                )
            else:
                dur = 900
                steps.append(
                    SignKitAnimationStep(
                        gloss=ch,
                        animation_id=None,
                        available=False,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur,
                        duration_ms=dur,
                        fallback_mode="caption_and_clarification",
                    )
                )
            cursor_ms += dur

        cov = round(mapped / len(steps), 4) if steps else 0.0
        default_pose_frames = (
            [[cmd.to_list() for cmd in ph] for ph in self._registry.default_pose.phases]
            if self._registry.default_pose is not None
            else []
        )
        return SignKitPlaybackPlan(
            avatar_id=avatar_id,
            avatar_note=(
                f"Using Sign-Kit Mixamo avatar '{avatar_id}.glb' for opt-in A-Z fingerspelling "
                "(26 alphabets do not count as clinical signs)."
            ),
            playback_mode="english_fingerspelling_fallback",
            mode_label="English Fingerspelling",
            caption_text=cleaned,
            isl_glosses=[s.gloss for s in steps],
            speed=safe_speed,
            pause_ms=safe_pause,
            letter_pause_ms=safe_pause,
            word_pause_ms=safe_pause,
            total_duration_ms=steps[-1].end_ms if steps else 0,
            coverage_ratio=cov,
            mapped_asset_count=mapped,
            expert_validated_animated_count=0,
            signkit_ready=self.is_ready,
            missing_glosses=[s.gloss for s in steps if not s.available],
            default_pose=default_pose_frames,
            steps=steps,
            warnings=[
                "English Fingerspelling mode: spells characters A-Z sequentially (NOT translated ISL grammar).",
                "Sign-Kit alphabet assets have isl_expert_validated=False.",
            ],
        )

    def build_phrase_fingerspelling_plan(
        self,
        text: str,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = DEFAULT_PLAYBACK_SPEED,
        pause_ms: int = DEFAULT_PAUSE_MS,
        letter_pause_ms: int = 250,
    ) -> SignKitPlaybackPlan:
        """Resolve an English phrase word-by-word: Priority 1 exact word -> Priority 2 A-Z -> Priority 3 caption.

        Never triggers generic head movements, skips letters silently, or labels spelled
        English words as ISL translations. Preserves exact captions including negation,
        dosage numbers, medicine names, frequency, and duration.
        """
        safe_speed, safe_word_pause = normalize_playback_timing(speed, pause_ms)
        _, safe_letter_pause = normalize_playback_timing(speed, letter_pause_ms)
        caption = " ".join(text.strip().split())
        raw_tokens = caption.split(" ") if caption else []

        steps: list[SignKitAnimationStep] = []
        word_breakdown: list[dict[str, object]] = []
        cursor_ms = 0
        mapped_count = 0
        missing_tokens: list[str] = []
        subtoken_re = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?|[^A-Za-z0-9\s]+")
        edge_punct_re = re.compile(r"^[^\w]+|[^\w]+$")

        word_idx = 0
        for raw_tok in raw_tokens:
            stripped_tok = edge_punct_re.sub("", raw_tok)
            if not stripped_tok:
                # Pure punctuation token: retained in caption_text, never animated
                continue
            subtokens = subtoken_re.findall(stripped_tok)
            for sub in subtokens:
                # Punctuation-only subtokens like '-' in 'follow-up' are skipped safely while preserved in caption
                if not any(ch.isalnum() for ch in sub):
                    continue
                word_upper = sub.upper()
                cur_word_index = word_idx
                word_idx += 1

                # Priority 1: Exact registered word-level animation (HOME, PERSON, TIME, YOU)
                word_asset = self._registry.word_animations.get(word_upper) if word_upper.isalpha() else None
                if word_asset is not None:
                    mapped_count += 1
                    dur = _estimate_asset_duration_ms(word_asset, speed=safe_speed, pause_ms=safe_word_pause)
                    step_meta = (
                        AnimationMetadataSchema(
                            gloss=word_asset.metadata.gloss,
                            asset_path=word_asset.metadata.asset_path,
                            asset_source=word_asset.metadata.asset_source,
                            license_id=word_asset.metadata.license_id,
                            permission_status=word_asset.metadata.permission_status,
                            supported_rigs=list(word_asset.metadata.supported_rigs),
                            duration_ms=dur,
                            default_speed=word_asset.metadata.default_speed,
                            pause_ms=safe_word_pause,
                            validation_status=word_asset.metadata.validation_status,
                            isl_expert_validated=word_asset.metadata.isl_expert_validated,
                        )
                        if word_asset.metadata is not None
                        else None
                    )
                    steps.append(
                        SignKitAnimationStep(
                            gloss=word_upper,
                            animation_id=word_asset.animation_id,
                            available=True,
                            step_kind="word",
                            source_word=word_upper,
                            word_index=cur_word_index,
                            word_length=1,
                            pause_after_ms=safe_word_pause,
                            reset_neutral_after=True,
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            duration_ms=dur,
                            fallback_mode="none",
                            keyframes=[[cmd.to_list() for cmd in ph] for ph in word_asset.phases],
                            non_manual_cue=None,
                            non_manual_keyframes=[],
                            metadata=step_meta,
                        )
                    )
                    cursor_ms += dur
                    word_breakdown.append(
                        {
                            "word_index": cur_word_index,
                            "word": word_upper,
                            "resolution_type": "word_animation",
                            "sequence": [word_upper],
                            "animated_steps": 1,
                            "missing_chars": [],
                        }
                    )
                    continue

                # Priority 3 for numeric / non-alpha tokens (e.g. '500', '2.5', '3')
                if not word_upper.isalpha():
                    dur = max(400, safe_word_pause)
                    steps.append(
                        SignKitAnimationStep(
                            gloss=word_upper,
                            animation_id=None,
                            available=False,
                            step_kind="caption_only",
                            source_word=word_upper,
                            word_index=cur_word_index,
                            word_length=len(word_upper),
                            pause_after_ms=safe_word_pause,
                            reset_neutral_after=True,
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            duration_ms=dur,
                            fallback_mode="caption_and_clarification",
                            keyframes=[],
                            non_manual_cue=None,
                            non_manual_keyframes=[],
                        )
                    )
                    cursor_ms += dur
                    missing_tokens.append(word_upper)
                    word_breakdown.append(
                        {
                            "word_index": cur_word_index,
                            "word": word_upper,
                            "resolution_type": "caption_only",
                            "sequence": [word_upper],
                            "animated_steps": 0,
                            "missing_chars": list(word_upper),
                        }
                    )
                    continue

                # Priority 2: Full sequential A-Z English fingerspelling for missing alphabetic words
                letters = list(word_upper)
                word_animated = 0
                word_missing_chars: list[str] = []
                for l_idx, ch in enumerate(letters):
                    is_last_letter = l_idx == len(letters) - 1
                    step_pause = safe_word_pause if is_last_letter else safe_letter_pause
                    alpha_asset = self._registry.alphabet_animations.get(ch)
                    if alpha_asset is not None:
                        mapped_count += 1
                        word_animated += 1
                        dur = _estimate_asset_duration_ms(alpha_asset, speed=safe_speed, pause_ms=step_pause)
                        step_meta = (
                            AnimationMetadataSchema(
                                gloss=alpha_asset.metadata.gloss,
                                asset_path=alpha_asset.metadata.asset_path,
                                asset_source=alpha_asset.metadata.asset_source,
                                license_id=alpha_asset.metadata.license_id,
                                permission_status=alpha_asset.metadata.permission_status,
                                supported_rigs=list(alpha_asset.metadata.supported_rigs),
                                duration_ms=dur,
                                default_speed=alpha_asset.metadata.default_speed,
                                pause_ms=step_pause,
                                validation_status=alpha_asset.metadata.validation_status,
                                isl_expert_validated=alpha_asset.metadata.isl_expert_validated,
                            )
                            if alpha_asset.metadata is not None
                            else None
                        )
                        steps.append(
                            SignKitAnimationStep(
                                gloss=ch,
                                animation_id=alpha_asset.animation_id,
                                available=True,
                                step_kind="alphabet",
                                source_word=word_upper,
                                letter=ch,
                                letter_index=l_idx,
                                word_length=len(letters),
                                word_index=cur_word_index,
                                pause_after_ms=step_pause,
                                reset_neutral_after=True,
                                start_ms=cursor_ms,
                                end_ms=cursor_ms + dur,
                                duration_ms=dur,
                                fallback_mode="none",
                                keyframes=[[cmd.to_list() for cmd in ph] for ph in alpha_asset.phases],
                                non_manual_cue=None,
                                non_manual_keyframes=[],
                                metadata=step_meta,
                            )
                        )
                        cursor_ms += dur
                    else:
                        dur = max(400, step_pause)
                        word_missing_chars.append(ch)
                        missing_tokens.append(f"{word_upper}:{ch}")
                        steps.append(
                            SignKitAnimationStep(
                                gloss=ch,
                                animation_id=None,
                                available=False,
                                step_kind="caption_only",
                                source_word=word_upper,
                                letter=ch,
                                letter_index=l_idx,
                                word_length=len(letters),
                                word_index=cur_word_index,
                                pause_after_ms=step_pause,
                                reset_neutral_after=True,
                                start_ms=cursor_ms,
                                end_ms=cursor_ms + dur,
                                duration_ms=dur,
                                fallback_mode="caption_and_clarification",
                                keyframes=[],
                                non_manual_cue=None,
                                non_manual_keyframes=[],
                            )
                        )
                        cursor_ms += dur

                word_breakdown.append(
                    {
                        "word_index": cur_word_index,
                        "word": word_upper,
                        "resolution_type": "english_fingerspelling" if word_animated == len(letters) else "partial_or_caption",
                        "sequence": letters,
                        "animated_steps": word_animated,
                        "missing_chars": word_missing_chars,
                    }
                )

        cov = round(mapped_count / len(steps), 4) if steps else 0.0
        default_pose_frames = (
            [[cmd.to_list() for cmd in ph] for ph in self._registry.default_pose.phases]
            if self._registry.default_pose is not None
            else []
        )
        warnings: list[str] = [
            "English Fingerspelling mode: spells missing English words A-Z sequentially; this is English fingerspelling fallback, NOT fluent ISL translation or verified clinical signs.",
        ]
        if missing_tokens:
            warnings.append(
                f"Character/numeric token(s) without Sign-Kit animation rendered via caption fallback: {', '.join(missing_tokens)}."
            )

        return SignKitPlaybackPlan(
            avatar_id=avatar_id,
            avatar_note=(
                f"Using existing Sign-Kit '{avatar_id}.glb' with English Fingerspelling fallback "
                "(existing word signs HOME/PERSON/TIME/YOU take priority; missing words spell A-Z; 0 generic head motion)."
            ),
            playback_mode="english_fingerspelling_fallback",
            mode_label="English Fingerspelling",
            caption_text=caption,
            isl_glosses=[s.gloss for s in steps],
            speed=safe_speed,
            pause_ms=safe_word_pause,
            letter_pause_ms=safe_letter_pause,
            word_pause_ms=safe_word_pause,
            total_duration_ms=steps[-1].end_ms if steps else 0,
            coverage_ratio=cov,
            mapped_asset_count=mapped_count,
            expert_validated_animated_count=0,
            signkit_ready=self.is_ready,
            missing_glosses=missing_tokens,
            word_breakdown=word_breakdown,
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
            "license_id": self._registry.license_id,
            "license_note": self._registry.license_note,
            "default_speed": DEFAULT_PLAYBACK_SPEED,
            "default_pause_ms": DEFAULT_PAUSE_MS,
            "expert_validated_word_count": sum(
                1
                for asset in self._registry.word_animations.values()
                if asset.metadata and asset.metadata.isl_expert_validated
            ),
            "word_metadata": {
                w: self._registry.word_animations[w].metadata.to_dict()
                for w in words
                if self._registry.word_animations[w].metadata is not None
            },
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

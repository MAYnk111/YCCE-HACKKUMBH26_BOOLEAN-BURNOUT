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
        include_provisional_words: bool = False,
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
                gen_phases = self._load_generated_word_phases(key) if include_provisional_words else None
                if gen_phases:
                    mapped_count += 1
                    dur = max(600, len(gen_phases) * 320) + safe_pause
                    steps.append(
                        SignKitAnimationStep(
                            gloss=key,
                            animation_id=f"generated_words/{key}.js",
                            available=True,
                            step_kind="word",
                            source_word=key,
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            duration_ms=dur,
                            pause_after_ms=safe_pause,
                            reset_neutral_after=True,
                            fallback_mode="none",
                            keyframes=gen_phases,
                            metadata=AnimationMetadataSchema(
                                gloss=key,
                                asset_path=f"src/cedalion/signkit/generated_words/{key}.js",
                                asset_source="cedalion_retargeted_sign_ds",
                                license_id="internal_project_data",
                                permission_status="project_internal",
                                supported_rigs=["ybot", "xbot"],
                                duration_ms=dur,
                                default_speed=safe_speed,
                                pause_ms=safe_pause,
                                validation_status="technical_only",
                                isl_expert_validated=False,
                            ),
                        )
                    )
                    cursor_ms += dur
                    continue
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
                gen_phases = self._load_generated_word_phases(key) if include_provisional_words else None
                if gen_phases:
                    mapped_count += 1
                    dur = max(600, len(gen_phases) * 320) + safe_pause
                    steps.append(
                        SignKitAnimationStep(
                            gloss=key,
                            animation_id=f"generated_words/{key}.js",
                            available=True,
                            step_kind="word",
                            source_word=key,
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            duration_ms=dur,
                            pause_after_ms=safe_pause,
                            reset_neutral_after=True,
                            fallback_mode="none",
                            keyframes=gen_phases,
                            metadata=AnimationMetadataSchema(
                                gloss=key,
                                asset_path=f"src/cedalion/signkit/generated_words/{key}.js",
                                asset_source="cedalion_retargeted_sign_ds",
                                license_id="internal_project_data",
                                permission_status="project_internal",
                                supported_rigs=["ybot", "xbot"],
                                duration_ms=dur,
                                default_speed=safe_speed,
                                pause_ms=safe_pause,
                                validation_status="technical_only",
                                isl_expert_validated=False,
                            ),
                        )
                    )
                    cursor_ms += dur
                    continue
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

    def _load_generated_word_phases(self, word: str) -> list[list[list[object]]] | None:
        """Load provisional retargeted `.js` word animation from `src/cedalion/signkit/generated_words/`."""
        import re

        gen_dir = Path(__file__).resolve().parent / "generated_words"
        target = word.upper()
        js_path = gen_dir / f"{target}.js"
        if not js_path.is_file() and gen_dir.is_dir():
            compact = target.replace("_", "")
            for cand in gen_dir.glob("*.js"):
                if cand.stem.upper().replace("_", "") == compact:
                    js_path = cand
                    break
        if not js_path.is_file():
            return None
        text = js_path.read_text(encoding="utf-8", errors="ignore")
        phases: list[list[list[object]]] = []
        cmd_re = re.compile(
            r'animations\.push\(\["([^"]+)",\s*"([^"]+)",\s*"([^"]+)",\s*(-?\d+(?:\.\d+)?),\s*"([+-])"\]\);'
        )
        for block in text.split("ref.animations.push(animations);")[:-1]:
            if "animations = [];" in block:
                block = block.split("animations = [];")[-1]
            cmds: list[list[object]] = []
            for m in cmd_re.finditer(block):
                cmds.append([m.group(1), m.group(2), m.group(3), float(m.group(4)), m.group(5)])
            if cmds:
                phases.append(cmds)
        return phases or None

    def build_hybrid_isl_plan(
        self,
        text: str,
        *,
        avatar_id: Literal["ybot", "xbot"] = "ybot",
        speed: float = DEFAULT_PLAYBACK_SPEED,
        word_pause_ms: int = 650,
        letter_pause_ms: int = 220,
        include_provisional_words: bool = False,
    ) -> dict[str, object]:
        """Hybrid renderer: verified/available word sign first, otherwise A-Z ISL fingerspelling.

        Splits `text` into words and letters, preserves clear word boundaries, and never
        invents missing handshapes (missing letters/symbols become honest caption-only steps).
        """
        import re

        safe_speed, safe_word_pause = normalize_playback_timing(speed, word_pause_ms)
        _, safe_letter_pause = normalize_playback_timing(speed, letter_pause_ms)
        cleaned_caption = " ".join((text or "").strip().split())
        raw_words = [w.strip("_") for w in re.findall(r"[A-Za-z_]+", cleaned_caption.upper()) if w.strip("_")]

        steps: list[SignKitAnimationStep] = []
        cursor_ms = 0
        word_anim_count = 0
        fingerspelled_word_count = 0
        fingerspelled_letter_count = 0
        unavailable_letter_count = 0
        word_summary: list[dict[str, object]] = []

        for word in raw_words:
            word_asset = self._registry.word_animations.get(word)
            if word_asset is not None:
                word_anim_count += 1
                dur = _estimate_asset_duration_ms(word_asset, speed=safe_speed, pause_ms=safe_word_pause)
                step_meta = AnimationMetadataSchema(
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
                steps.append(
                    SignKitAnimationStep(
                        gloss=word,
                        available=True,
                        step_kind="word",
                        source_word=word,
                        start_ms=cursor_ms,
                        end_ms=cursor_ms + dur,
                        pause_after_ms=safe_word_pause,
                        keyframes=[[cmd.to_list() for cmd in ph] for ph in word_asset.phases],
                        reset_neutral_after=True,
                        metadata=step_meta,
                    )
                )
                cursor_ms += dur
                word_summary.append({"word": word, "mode": "word_anim", "letters": []})
                continue

            if include_provisional_words:
                gen_phases = self._load_generated_word_phases(word)
                if gen_phases:
                    word_anim_count += 1
                    dur = max(600, len(gen_phases) * 320) + safe_word_pause
                    steps.append(
                        SignKitAnimationStep(
                            gloss=word,
                            available=True,
                            step_kind="word",
                            source_word=word,
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            pause_after_ms=safe_word_pause,
                            keyframes=gen_phases,
                            reset_neutral_after=True,
                            metadata=AnimationMetadataSchema(
                                gloss=word,
                                asset_path=f"src/cedalion/signkit/generated_words/{word}.js",
                                asset_source="cedalion_retargeted_sign_ds",
                                license_id="internal_project_data",
                                permission_status="project_internal",
                                supported_rigs=["ybot", "xbot"],
                                duration_ms=dur,
                                default_speed=safe_speed,
                                pause_ms=safe_word_pause,
                                validation_status="technical_only",
                                isl_expert_validated=False,
                            ),
                        )
                    )
                    cursor_ms += dur
                    word_summary.append({"word": word, "mode": "provisional_retargeted_word", "letters": []})
                    continue

            # Fallback: fingerspell the complete word letter-by-letter using A-Z Sign-Kit assets
            fingerspelled_word_count += 1
            letters_meta: list[dict[str, object]] = []
            for li, ch in enumerate(word):
                is_last = li == len(word) - 1
                pause_after = safe_word_pause if is_last else safe_letter_pause
                alpha_asset = self._registry.alphabet_animations.get(ch)
                if alpha_asset is not None:
                    fingerspelled_letter_count += 1
                    dur = _estimate_asset_duration_ms(alpha_asset, speed=safe_speed, pause_ms=pause_after)
                    step_meta = AnimationMetadataSchema(
                        gloss=alpha_asset.metadata.gloss,
                        asset_path=alpha_asset.metadata.asset_path,
                        asset_source=alpha_asset.metadata.asset_source,
                        license_id=alpha_asset.metadata.license_id,
                        permission_status=alpha_asset.metadata.permission_status,
                        supported_rigs=list(alpha_asset.metadata.supported_rigs),
                        duration_ms=dur,
                        default_speed=alpha_asset.metadata.default_speed,
                        pause_ms=pause_after,
                        validation_status=alpha_asset.metadata.validation_status,
                        isl_expert_validated=alpha_asset.metadata.isl_expert_validated,
                    )
                    steps.append(
                        SignKitAnimationStep(
                            gloss=ch,
                            available=True,
                            step_kind="alphabet",
                            source_word=word,
                            letter=ch,
                            letter_index=li,
                            word_length=len(word),
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            pause_after_ms=pause_after,
                            keyframes=[[cmd.to_list() for cmd in ph] for ph in alpha_asset.phases],
                            reset_neutral_after=is_last,
                            metadata=step_meta,
                        )
                    )
                    cursor_ms += dur
                    letters_meta.append({"letter": ch, "available": True})
                else:
                    unavailable_letter_count += 1
                    dur = 450
                    steps.append(
                        SignKitAnimationStep(
                            gloss=ch,
                            available=False,
                            step_kind="caption_only",
                            source_word=word,
                            letter=ch,
                            letter_index=li,
                            word_length=len(word),
                            start_ms=cursor_ms,
                            end_ms=cursor_ms + dur,
                            pause_after_ms=pause_after,
                            keyframes=[],
                            reset_neutral_after=is_last,
                        )
                    )
                    cursor_ms += dur
                    letters_meta.append({"letter": ch, "available": False})
            word_summary.append({"word": word, "mode": "fingerspell", "letters": letters_meta})

        avail_letters = sorted(self._registry.alphabet_animations.keys())
        missing_letters = [chr(c) for c in range(ord("A"), ord("Z") + 1) if chr(c) not in self._registry.alphabet_animations]
        default_pose_frames = (
            [[cmd.to_list() for cmd in ph] for ph in self._registry.default_pose.phases]
            if self._registry.default_pose is not None
            else []
        )
        total_steps = len(steps)
        animated_steps = sum(1 for s in steps if s.available)
        if word_anim_count > 0 and fingerspelled_word_count == 0:
            p_mode = "isl_word_animation"
            m_label = "Generated ISL Word Animation (PROVISIONAL — needs signer review)"
        elif word_anim_count > 0:
            p_mode = "hybrid_word_and_fingerspelling"
            m_label = "Hybrid ISL Word + A-Z Fallback (PROVISIONAL)"
        else:
            p_mode = "english_fingerspelling_fallback"
            m_label = "English A-Z Fingerspelling Fallback"
        plan = SignKitPlaybackPlan(
            avatar_id=avatar_id,
            avatar_note=f"Hybrid Sign-Kit word + A-Z fingerspelling on '{avatar_id}.glb'.",
            caption_text=cleaned_caption,
            isl_glosses=raw_words,
            playback_mode=p_mode,
            mode_label=m_label,
            speed=safe_speed,
            pause_ms=safe_word_pause,
            total_duration_ms=cursor_ms,
            coverage_ratio=round(animated_steps / total_steps, 4) if total_steps else 0.0,
            mapped_asset_count=animated_steps,
            expert_validated_animated_count=sum(
                1 for s in steps if s.available and s.metadata is not None and s.metadata.isl_expert_validated
            ),
            signkit_ready=self.is_ready,
            missing_glosses=[],
            default_pose=default_pose_frames,
            steps=steps,
            warnings=[
                "Sign-Kit word & A-Z animations are legacy unverified assets — fluent ISL signer validation is still required.",
            ],
        )
        return {
            "glosses": raw_words,
            "caption_text": cleaned_caption,
            "word_anim_count": word_anim_count,
            "fingerspelled_word_count": fingerspelled_word_count,
            "fingerspelled_letter_count": fingerspelled_letter_count,
            "unavailable_letter_count": unavailable_letter_count,
            "animated_count": animated_steps,
            "caption_only_count": total_steps - animated_steps,
            "total_steps": total_steps,
            "coverage_ratio": plan.coverage_ratio,
            "expert_validated_count": plan.expert_validated_animated_count,
            "alphabet_available_letters": avail_letters,
            "alphabet_missing_letters": missing_letters,
            "word_summary": word_summary,
            "honest_notice": (
                f"Hybrid ISL playback: {word_anim_count} word anim(s), "
                f"{fingerspelled_word_count} fingerspelled word(s) ({fingerspelled_letter_count} A-Z letters). "
                "Legacy Sign-Kit assets (unverified by a fluent ISL signer)."
            ),
            "playback_plan": plan.model_dump(mode="json"),
        }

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

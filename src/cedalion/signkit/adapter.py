"""Sign Kit gloss-to-animation adapter without fabricated animation IDs."""

from __future__ import annotations

from pathlib import Path

from cedalion.schemas.common import ComponentReadiness, ComponentStatus
from cedalion.schemas.translation import SignKitAnimationStep


class SignKitAdapter:
    """Maps Cedalion ISL glosses to verified Sign Kit animation identifiers.

    Until Sign-Kit is cloned and audited in Phase 6, the animation registry is empty
    and every gloss transparently falls back to caption + clarification mode.
    """

    def __init__(self, signkit_dir: Path) -> None:
        self._signkit_dir = signkit_dir
        self._gloss_to_animation: dict[str, str] = {}
        self._loaded = False

    @property
    def is_ready(self) -> bool:
        return self._loaded

    def map_glosses(self, glosses: list[str]) -> tuple[list[SignKitAnimationStep], float]:
        steps: list[SignKitAnimationStep] = []
        mapped_count = 0
        for gloss in glosses:
            key = gloss.strip().upper()
            anim_id = self._gloss_to_animation.get(key)
            if anim_id is not None:
                mapped_count += 1
                steps.append(
                    SignKitAnimationStep(
                        gloss=key,
                        animation_id=anim_id,
                        available=True,
                        fallback_mode="none",
                    )
                )
            else:
                steps.append(
                    SignKitAnimationStep(
                        gloss=key,
                        animation_id=None,
                        available=False,
                        fallback_mode="caption_and_clarification",
                    )
                )
        coverage = (mapped_count / len(glosses)) if glosses else 0.0
        return steps, round(coverage, 4)

    def readiness(self) -> ComponentReadiness:
        return ComponentReadiness(
            name="signkit_adapter",
            status=ComponentStatus.READY if self._loaded else ComponentStatus.NOT_LOADED,
            phase="Phase 6",
            detail=(
                f"Sign Kit manifest loaded ({len(self._gloss_to_animation)} signs)."
                if self._loaded
                else f"Sign Kit repository not yet cloned/audited at {self._signkit_dir}; fallback captions active."
            ),
        )

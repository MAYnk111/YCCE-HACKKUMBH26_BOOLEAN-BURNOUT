"""Verified avatar playback scheduler with generation cancellation, subtitle sync, and neutral reset."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from cedalion.schemas.realtime_events import AvatarPlaybackStateEvent, SubtitleUpdateEvent
from cedalion.schemas.translation import SignKitPlaybackPlan


@dataclass(frozen=True)
class QueuedAvatarStep:
    generation_id: int
    step_index: int
    gloss: str
    available: bool
    animation_id: str | None
    subtitle_event: SubtitleUpdateEvent
    playback_event: AvatarPlaybackStateEvent


class AvatarSyncController:
    """Orders Sign-Kit animations and high-contrast subtitles with safe cancellation & neutral reset."""

    def __init__(self, *, consultation_id: str = "default") -> None:
        self._consultation_id = consultation_id
        self._generation_id = 0
        self._status: str = "reset"
        self._cursor = -1
        self._queue: list[QueuedAvatarStep] = []
        self._last_plan: SignKitPlaybackPlan | None = None
        self._seq = 0
        self.last_schedule_latency_ms: float = 0.0

    @property
    def generation_id(self) -> int:
        return self._generation_id

    @property
    def status(self) -> str:
        return self._status

    @property
    def queue(self) -> list[QueuedAvatarStep]:
        return list(self._queue)

    def schedule_plan(self, plan: SignKitPlaybackPlan) -> tuple[AvatarPlaybackStateEvent, list[QueuedAvatarStep]]:
        """Cancel any stale utterance cleanly, advance generation_id, and build ordered steps."""
        t0 = time.perf_counter()
        self._generation_id += 1
        gen = self._generation_id
        self._queue.clear()
        self._last_plan = plan
        self._cursor = 0 if plan.steps else -1
        self._status = "queued"

        items: list[QueuedAvatarStep] = []
        for idx, step in enumerate(plan.steps):
            self._seq += 1
            sub_evt = SubtitleUpdateEvent(
                sequence_id=self._seq,
                consultation_id=self._consultation_id,
                caption_text=plan.caption_text,
                active_gloss=step.gloss,
                gloss_index=idx,
                supported_animation=step.available,
            )
            play_evt = AvatarPlaybackStateEvent(
                sequence_id=self._seq,
                consultation_id=self._consultation_id,
                generation_id=gen,
                status="playing",
                current_gloss=step.gloss,
                gloss_index=idx,
                subtitle_text=plan.caption_text,
                available=step.available,
            )
            items.append(
                QueuedAvatarStep(
                    generation_id=gen,
                    step_index=idx,
                    gloss=step.gloss,
                    available=step.available,
                    animation_id=step.animation_id,
                    subtitle_event=sub_evt,
                    playback_event=play_evt,
                )
            )
        self._queue = items
        sched_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        self.last_schedule_latency_ms = sched_ms
        self._seq += 1
        summary_evt = AvatarPlaybackStateEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            generation_id=gen,
            status="queued",
            current_gloss=items[0].gloss if items else None,
            gloss_index=0 if items else -1,
            subtitle_text=plan.caption_text,
            available=items[0].available if items else False,
            scheduling_latency_ms=sched_ms,
        )
        return summary_evt, items

    def pause(self) -> AvatarPlaybackStateEvent:
        self._status = "paused"
        self._seq += 1
        cur = self._queue[self._cursor] if 0 <= self._cursor < len(self._queue) else None
        return AvatarPlaybackStateEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            generation_id=self._generation_id,
            status="paused",
            current_gloss=cur.gloss if cur else None,
            gloss_index=self._cursor,
            subtitle_text=self._last_plan.caption_text if self._last_plan else "",
            available=cur.available if cur else False,
        )

    def resume(self) -> AvatarPlaybackStateEvent:
        if self._queue and self._status == "paused":
            self._status = "resumed"
        self._seq += 1
        cur = self._queue[self._cursor] if 0 <= self._cursor < len(self._queue) else None
        return AvatarPlaybackStateEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            generation_id=self._generation_id,
            status="resumed" if self._status == "resumed" else "completed",
            current_gloss=cur.gloss if cur else None,
            gloss_index=self._cursor,
            subtitle_text=self._last_plan.caption_text if self._last_plan else "",
            available=cur.available if cur else False,
        )

    def advance_step(self, expected_generation_id: int) -> QueuedAvatarStep | AvatarPlaybackStateEvent:
        """Return next step if not stale/paused/cancelled; reject stale timer ticks via generation_id."""
        if expected_generation_id != self._generation_id or self._status in {"paused", "cancelled", "reset"}:
            self._seq += 1
            return AvatarPlaybackStateEvent(
                sequence_id=self._seq,
                consultation_id=self._consultation_id,
                generation_id=self._generation_id,
                status="cancelled",
                subtitle_text="",
            )
        if 0 <= self._cursor < len(self._queue):
            step = self._queue[self._cursor]
            self._status = "playing"
            self._cursor += 1
            return step
        self._status = "completed"
        self._seq += 1
        return AvatarPlaybackStateEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            generation_id=self._generation_id,
            status="completed",
            subtitle_text=self._last_plan.caption_text if self._last_plan else "",
        )

    def replay(self) -> tuple[AvatarPlaybackStateEvent, list[QueuedAvatarStep]] | None:
        if self._last_plan is None:
            return None
        return self.schedule_plan(self._last_plan)

    def cancel_and_reset(self) -> AvatarPlaybackStateEvent:
        """Invalidate any active queue immediately and signal neutral resting posture."""
        self._generation_id += 1
        self._queue.clear()
        self._cursor = -1
        self._status = "reset"
        self._seq += 1
        return AvatarPlaybackStateEvent(
            sequence_id=self._seq,
            consultation_id=self._consultation_id,
            generation_id=self._generation_id,
            status="reset",
            current_gloss=None,
            gloss_index=-1,
            subtitle_text="",
            available=False,
        )

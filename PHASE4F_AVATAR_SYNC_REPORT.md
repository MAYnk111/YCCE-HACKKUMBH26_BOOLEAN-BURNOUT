# Phase 4F — Verified Avatar Queue & Subtitle Sync Report

**Implementation:** [`src/cedalion/signkit/sync_queue.py`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/sync_queue.py), [`src/cedalion/signkit/patient.html`](file:///c:/Users/ADMIN/OneDrive/Desktop/ycce_aiml/src/cedalion/signkit/patient.html)

---

## 1. Verified Assets Only
Playback uses strictly existing Sign-Kit assets (`HOME`, `PERSON`, `TIME`, `YOU`, plus explicit opt-in `A`–`Z` registry; `defaultPose.js` resting targets on `ybot.glb` / `xbot.glb`). Unsupported clinical words remain high-contrast caption-only pills (`available=False`, `supported_animation=False`) and never substitute unrelated word or alphabet animations.

---

## 2. Synchronized Queue & Stale Frame Prevention
- **`AvatarSyncController` (`sync_queue.py`):**
  - Increments `generation_id` on every `schedule_plan()`, `replay()`, and `cancel_and_reset()`.
  - Pairs every ordered `QueuedAvatarStep` with a synchronized `SubtitleUpdateEvent` (`active_gloss`, `gloss_index`, `supported_animation`) and `AvatarPlaybackStateEvent`.
  - `advance_step(expected_generation_id)` immediately rejects ticks belonging to an older cancelled/reset generation (`status="cancelled"`).
- **Browser Mirror (`patient.html`):**
  - `requestAnimationFrame(() => tick(expectedGen))` and the 600 ms inter-sign pause timer check `expectedGen !== state.generationId` alongside `resetAvatarToNeutral()`, ensuring stale gestures never animate after a new doctor response or `Reset Consultation`.

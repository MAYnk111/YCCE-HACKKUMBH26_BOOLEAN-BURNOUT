"""Sliding-window continuous multi-keyword recognizer for the 24-keyword `sign_ds` model.

Reuses the existing `SignDSAdapter` checkpoint and `(T, 654)` MediaPipe feature pipeline
without retraining or modifying the checkpoint.

Design goals:
- Avoid re-running MediaPipe on previous frames: each incoming frame is extracted once
  and appended to a fixed-size sliding buffer.
- Temporal smoothing via EMA over the 24-class probability vector.
- True sign-boundary detection (3-state machine: IDLE -> SIGNING -> RELEASE_WAIT -> IDLE)
  using confidence drop, hand absence/reset, OR a stable switch to a different keyword.
- Short configurable cooldown only as a secondary debounce after a boundary release,
  never as the sole boundary mechanism.
- Uncertain predictions (< threshold) are surfaced honestly and NEVER auto-added to the
  accepted keyword buffer.
- Per-stage latency profiling (mediapipe_ms, feature_ms, inference_ms, total_ms).
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from cedalion.ml.sign_ds_adapter import (
    DEFAULT_SIGN_DS_THRESHOLD,
    MIN_SIGN_DS_FRAMES,
    UNCERTAIN_MESSAGE,
    SignDSAdapter,
)
from cedalion.schemas.sign_recognition import LandmarkFrame
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence


@dataclass
class AcceptedKeywordEvent:
    keyword: str
    confidence: float
    timestamp_ms: int
    window_index: int
    trigger_reason: str  # "initial_sign" | "post_release_sign" | "keyword_switch"
    item_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    source: str = "auto"  # "auto" | "manual" | "corrected"
    original_keyword: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SignDSStreamStepResult:
    window_evaluated: bool
    state: str  # "idle" | "signing" | "release_wait"
    status: str  # "buffering" | "listening" | "recognised" | "uncertain" | "released" | "no_hands" | "error"
    top_keyword: str | None = None
    smoothed_confidence: float = 0.0
    raw_confidence: float = 0.0
    threshold: float = DEFAULT_SIGN_DS_THRESHOLD
    message: str = ""
    accepted_event: AcceptedKeywordEvent | None = None
    buffer_size: int = 0
    valid_hand_frames: int = 0
    top_predictions: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: dict[str, float] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


class SignDSContinuousRecognizer:
    """Per-session sliding-window recognizer with EMA smoothing and sign-boundary detection."""

    def __init__(
        self,
        adapter: SignDSAdapter,
        *,
        window_size: int = 24,
        stride: int = 4,
        min_eval_frames: int = 8,
        threshold: float = DEFAULT_SIGN_DS_THRESHOLD,
        release_threshold: float = 0.32,
        ema_alpha: float = 0.55,
        min_stable_windows: int = 2,
        release_no_hand_frames: int = 4,
        release_low_conf_windows: int = 2,
        cooldown_ms: int = 600,
    ) -> None:
        self.adapter = adapter
        self.window_size = max(MIN_SIGN_DS_FRAMES, int(window_size))
        self.stride = max(1, int(stride))
        self.min_eval_frames = max(MIN_SIGN_DS_FRAMES, min(int(min_eval_frames), self.window_size))
        self.threshold = float(threshold)
        self.release_threshold = min(float(release_threshold), self.threshold * 0.85)
        self.ema_alpha = max(0.05, min(1.0, float(ema_alpha)))
        self.min_stable_windows = max(1, int(min_stable_windows))
        self.release_no_hand_frames = max(1, int(release_no_hand_frames))
        self.release_low_conf_windows = max(1, int(release_low_conf_windows))
        self.cooldown_ms = max(0, int(cooldown_ms))

        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self._frames: deque[LandmarkFrame] = deque(maxlen=self.window_size)
        self._frames_since_eval: int = 0
        self._window_index: int = 0
        self._smoothed_probs: np.ndarray | None = None
        self._labels: list[str] = []
        self._recent_top_labels: deque[str] = deque(maxlen=max(4, self.min_stable_windows))
        self._state: str = "idle"  # "idle" | "signing" | "release_wait"
        self._latched_keyword: str | None = None
        self._consecutive_no_hand_frames: int = 0
        self._consecutive_low_conf_windows: int = 0
        self._last_release_ts_ms: int = -10_000_000
        self._last_eval_ts_ms: int = 0
        self._accepted_history: list[AcceptedKeywordEvent] = []
        self._undo_stack: list[tuple[str, int, AcceptedKeywordEvent | list[AcceptedKeywordEvent]]] = []
        self._suppressed_keyword: str | None = None
        self._saw_release_since_last_accept: bool = False

    def update_config(
        self,
        *,
        threshold: float | None = None,
        cooldown_ms: int | None = None,
        min_stable_windows: int | None = None,
    ) -> None:
        with self._lock:
            if threshold is not None:
                self.threshold = max(0.05, min(0.99, float(threshold)))
                self.release_threshold = min(self.release_threshold, self.threshold * 0.85)
            if cooldown_ms is not None:
                self.cooldown_ms = max(0, min(5000, int(cooldown_ms)))
            if min_stable_windows is not None:
                self.min_stable_windows = max(1, min(6, int(min_stable_windows)))
                self._recent_top_labels = deque(
                    list(self._recent_top_labels),
                    maxlen=max(4, self.min_stable_windows),
                )

    def get_state_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "latched_keyword": self._latched_keyword,
                "buffer_size": len(self._frames),
                "window_size": self.window_size,
                "stride": self.stride,
                "threshold": self.threshold,
                "release_threshold": round(self.release_threshold, 3),
                "ema_alpha": self.ema_alpha,
                "min_stable_windows": self.min_stable_windows,
                "cooldown_ms": self.cooldown_ms,
                "accepted_count": len(self._accepted_history),
                "accepted_history": [e.to_dict() for e in self._accepted_history[-30:]],
                "undo_available": len(self._undo_stack),
                "suppressed_keyword": self._suppressed_keyword,
            }

    def get_buffer(self) -> list[dict[str, Any]]:
        with self._lock:
            return [e.to_dict() for e in self._accepted_history]

    def add_manual_buffer_item(self, keyword: str) -> AcceptedKeywordEvent:
        """Append a patient-selected manual keyword into the shared session buffer."""
        cleaned = keyword.strip().lower().replace(" ", "_")
        if not cleaned:
            raise ValueError("Keyword cannot be empty.")
        with self._lock:
            ev = AcceptedKeywordEvent(
                keyword=cleaned,
                confidence=1.0,
                timestamp_ms=int(time.time() * 1000),
                window_index=self._window_index,
                trigger_reason="manual_selection",
                source="manual",
            )
            self._accepted_history.append(ev)
            return ev

    def delete_buffer_item(self, item_id: str) -> tuple[bool, AcceptedKeywordEvent | None]:
        """Remove a specific keyword by item_id without interrupting live recognition.

        If the deleted keyword is currently held/latched, keep it suppressed until the
        next natural sign boundary release or keyword switch so it is not re-added.
        """
        with self._lock:
            for idx, ev in enumerate(self._accepted_history):
                if ev.item_id == item_id:
                    removed = self._accepted_history.pop(idx)
                    self._undo_stack.append(("delete", idx, removed))
                    if self._state == "signing" and self._latched_keyword and (
                        self._latched_keyword.lower() == removed.keyword.lower()
                    ):
                        self._suppressed_keyword = self._latched_keyword
                    return True, removed
            return False, None

    def replace_buffer_item(
        self,
        item_id: str,
        new_keyword: str,
    ) -> tuple[bool, AcceptedKeywordEvent | None]:
        """Replace a specific keyword in the buffer and mark it as patient-corrected."""
        cleaned = new_keyword.strip().lower().replace(" ", "_")
        if not cleaned:
            return False, None
        with self._lock:
            for ev in self._accepted_history:
                if ev.item_id == item_id:
                    if ev.original_keyword is None:
                        ev.original_keyword = ev.keyword
                    ev.keyword = cleaned
                    ev.source = "corrected"
                    ev.confidence = 1.0
                    return True, ev
            return False, None

    def undo_last_buffer_action(self) -> bool:
        """Restore the most recently deleted keyword (or cleared list) at its original position."""
        with self._lock:
            if not self._undo_stack:
                return False
            action, idx, payload = self._undo_stack.pop()
            if action == "delete" and isinstance(payload, AcceptedKeywordEvent):
                insert_at = max(0, min(idx, len(self._accepted_history)))
                self._accepted_history.insert(insert_at, payload)
                return True
            if action == "clear" and isinstance(payload, list):
                self._accepted_history = list(payload)
                return True
            return False

    def clear_buffer(self) -> int:
        """Clear all keywords from the buffer while keeping live recognition running."""
        with self._lock:
            count = len(self._accepted_history)
            if count > 0:
                self._undo_stack.append(("clear", 0, list(self._accepted_history)))
                if self._state == "signing" and self._latched_keyword:
                    self._suppressed_keyword = self._latched_keyword
                self._accepted_history = []
            return count

    def push_frame(
        self,
        frame: LandmarkFrame,
        *,
        timestamp_ms: int | None = None,
        mediapipe_ms: float = 0.0,
        force_eval: bool = False,
    ) -> SignDSStreamStepResult:
        t_total_start = time.perf_counter()
        ts_ms = int(timestamp_ms if timestamp_ms is not None else frame.timestamp_ms)
        has_hands = bool(frame.left_hand or frame.right_hand)

        with self._lock:
            self._frames.append(frame)
            self._frames_since_eval += 1
            buf_size = len(self._frames)
            valid_hands = sum(1 for f in self._frames if (f.left_hand or f.right_hand))

            if has_hands:
                self._consecutive_no_hand_frames = 0
            else:
                self._consecutive_no_hand_frames += 1
                if self._consecutive_no_hand_frames >= self.release_no_hand_frames:
                    released = self._handle_boundary_release(ts_ms)
                    # Decay smoothed probabilities gently during empty frames
                    if self._smoothed_probs is not None:
                        self._smoothed_probs = self._smoothed_probs * 0.5
                    self._recent_top_labels.clear()
                    if released:
                        total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
                        return SignDSStreamStepResult(
                            window_evaluated=False,
                            state=self._state,
                            status="released",
                            threshold=self.threshold,
                            message="Sign boundary detected (hands lowered).",
                            buffer_size=buf_size,
                            valid_hand_frames=valid_hands,
                            latency_ms={
                                "mediapipe_ms": round(mediapipe_ms, 2),
                                "feature_ms": 0.0,
                                "inference_ms": 0.0,
                                "total_ms": total_ms,
                            },
                        )

            if buf_size < self.min_eval_frames:
                total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
                return SignDSStreamStepResult(
                    window_evaluated=False,
                    state=self._state,
                    status="buffering",
                    threshold=self.threshold,
                    message=f"Buffering frames ({buf_size}/{self.min_eval_frames})...",
                    buffer_size=buf_size,
                    valid_hand_frames=valid_hands,
                    latency_ms={
                        "mediapipe_ms": round(mediapipe_ms, 2),
                        "feature_ms": 0.0,
                        "inference_ms": 0.0,
                        "total_ms": total_ms,
                    },
                )

            if not force_eval and self._frames_since_eval < self.stride:
                total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
                return SignDSStreamStepResult(
                    window_evaluated=False,
                    state=self._state,
                    status="listening" if has_hands else "no_hands",
                    threshold=self.threshold,
                    message="Listening..." if has_hands else "No hands visible.",
                    buffer_size=buf_size,
                    valid_hand_frames=valid_hands,
                    latency_ms={
                        "mediapipe_ms": round(mediapipe_ms, 2),
                        "feature_ms": 0.0,
                        "inference_ms": 0.0,
                        "total_ms": total_ms,
                    },
                )

            self._frames_since_eval = 0
            frames_snapshot = list(self._frames)

        # Feature extraction + model inference outside lock? Keep fast lock or separate?
        # Keeping lock prevents out-of-order EMA updates on concurrent frames.
        t_feat = time.perf_counter()
        raw_seq = frames_to_raw_sequence(frames_snapshot)
        feats, _ = build_temporal_features(raw_seq, include_velocity=True)
        feature_ms = round((time.perf_counter() - t_feat) * 1000.0, 2)

        try:
            raw_probs, labels, inference_ms = self.adapter.predict_features_probs(feats)
        except Exception as exc:  # noqa: BLE001
            total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
            return SignDSStreamStepResult(
                window_evaluated=True,
                state=self._state,
                status="error",
                threshold=self.threshold,
                message=f"sign_ds inference error: {exc}",
                buffer_size=buf_size,
                valid_hand_frames=valid_hands,
                latency_ms={
                    "mediapipe_ms": round(mediapipe_ms, 2),
                    "feature_ms": feature_ms,
                    "inference_ms": 0.0,
                    "total_ms": total_ms,
                },
                error=str(exc),
            )

        res = self._process_probabilities(
            raw_probs,
            labels,
            timestamp_ms=ts_ms,
            buffer_size=buf_size,
            valid_hand_frames=valid_hands,
            mediapipe_ms=mediapipe_ms,
            feature_ms=feature_ms,
            inference_ms=inference_ms,
            t_total_start=t_total_start,
        )
        return res

    def push_probability_vector(
        self,
        raw_probs: np.ndarray,
        labels: list[str],
        *,
        timestamp_ms: int,
        has_hands: bool = True,
    ) -> SignDSStreamStepResult:
        """Direct hook for deterministic unit testing of smoothing & boundary detection."""
        t_total_start = time.perf_counter()
        with self._lock:
            if has_hands:
                self._consecutive_no_hand_frames = 0
            else:
                self._consecutive_no_hand_frames += 1
                if self._consecutive_no_hand_frames >= self.release_no_hand_frames:
                    self._handle_boundary_release(timestamp_ms)
                    if self._smoothed_probs is not None:
                        self._smoothed_probs = self._smoothed_probs * 0.5
                    self._recent_top_labels.clear()
                    return SignDSStreamStepResult(
                        window_evaluated=False,
                        state=self._state,
                        status="released",
                        threshold=self.threshold,
                        message="Sign boundary detected (hands lowered).",
                    )
        return self._process_probabilities(
            np.asarray(raw_probs, dtype=np.float32),
            list(labels),
            timestamp_ms=timestamp_ms,
            buffer_size=self.window_size,
            valid_hand_frames=self.window_size if has_hands else 0,
            mediapipe_ms=0.0,
            feature_ms=0.0,
            inference_ms=0.0,
            t_total_start=t_total_start,
        )

    def _handle_boundary_release(self, timestamp_ms: int) -> bool:
        """Transition back to IDLE when a sign ends. Caller must hold `_lock`."""
        if self._state in {"signing", "release_wait"}:
            self._state = "idle"
            self._latched_keyword = None
            self._suppressed_keyword = None
            self._last_release_ts_ms = timestamp_ms
            self._saw_release_since_last_accept = True
            self._consecutive_low_conf_windows = 0
            return True
        return False

    def _process_probabilities(
        self,
        raw_probs: np.ndarray,
        labels: list[str],
        *,
        timestamp_ms: int,
        buffer_size: int,
        valid_hand_frames: int,
        mediapipe_ms: float,
        feature_ms: float,
        inference_ms: float,
        t_total_start: float,
    ) -> SignDSStreamStepResult:
        with self._lock:
            self._window_index += 1
            self._last_eval_ts_ms = timestamp_ms
            self._labels = labels

            # 1. Exponential moving average smoothing
            if self._smoothed_probs is None or self._smoothed_probs.shape != raw_probs.shape:
                self._smoothed_probs = raw_probs.copy()
            else:
                self._smoothed_probs = (
                    self.ema_alpha * raw_probs + (1.0 - self.ema_alpha) * self._smoothed_probs
                )

            sm = self._smoothed_probs
            top_idx = int(np.argmax(sm))
            top_label = labels[top_idx]
            sm_conf = float(sm[top_idx])
            raw_conf = float(raw_probs[top_idx])

            order = np.argsort(sm)[::-1][:5]
            top_predictions = [
                {"keyword": labels[int(i)], "confidence": round(float(sm[int(i)]), 4)}
                for i in order
            ]

            self._recent_top_labels.append(top_label)
            recent = list(self._recent_top_labels)[-self.min_stable_windows :]
            is_stable = len(recent) >= self.min_stable_windows and all(lbl == top_label for lbl in recent)

            accepted_event: AcceptedKeywordEvent | None = None
            status = "listening"
            message = "Listening..."

            # 2. Check boundary release via confidence drop
            if sm_conf < self.release_threshold:
                self._consecutive_low_conf_windows += 1
                if self._state == "signing":
                    self._state = "release_wait"
                if self._consecutive_low_conf_windows >= self.release_low_conf_windows:
                    if self._handle_boundary_release(timestamp_ms):
                        status = "released"
                        message = "Sign boundary detected."
                    else:
                        status = "uncertain"
                        message = UNCERTAIN_MESSAGE
                else:
                    status = "uncertain"
                    message = UNCERTAIN_MESSAGE
            elif sm_conf < self.threshold:
                # Uncertain zone: do NOT auto-accept into patient buffer
                self._consecutive_low_conf_windows = 0
                status = "uncertain"
                message = UNCERTAIN_MESSAGE
            else:
                self._consecutive_low_conf_windows = 0
                cooldown_ok = (timestamp_ms - self._last_release_ts_ms) >= self.cooldown_ms

                if self._state in {"idle", "release_wait"}:
                    if is_stable and cooldown_ok:
                        reason = "post_release_sign" if self._saw_release_since_last_accept else "initial_sign"
                        accepted_event = AcceptedKeywordEvent(
                            keyword=top_label,
                            confidence=round(sm_conf, 4),
                            timestamp_ms=timestamp_ms,
                            window_index=self._window_index,
                            trigger_reason=reason,
                        )
                        self._accepted_history.append(accepted_event)
                        self._state = "signing"
                        self._latched_keyword = top_label
                        self._saw_release_since_last_accept = False
                        status = "recognised"
                        message = top_label
                    else:
                        status = "listening"
                        message = f"Stabilizing: {top_label}" if not is_stable else "Cooldown active..."
                elif self._state == "signing":
                    if top_label == self._latched_keyword:
                        # Sustained same sign (or recently deleted sign): stay latched, do NOT re-emit
                        status = "recognised"
                        if self._suppressed_keyword and top_label.lower() == self._suppressed_keyword.lower():
                            message = f"{top_label} (ignored — deleted)"
                        else:
                            message = f"{top_label} (held)"
                    elif is_stable:
                        # Genuinely different keyword stabilized -> transition boundary
                        self._suppressed_keyword = None
                        accepted_event = AcceptedKeywordEvent(
                            keyword=top_label,
                            confidence=round(sm_conf, 4),
                            timestamp_ms=timestamp_ms,
                            window_index=self._window_index,
                            trigger_reason="keyword_switch",
                        )
                        self._accepted_history.append(accepted_event)
                        self._latched_keyword = top_label
                        self._saw_release_since_last_accept = False
                        status = "recognised"
                        message = top_label
                    else:
                        status = "listening"
                        message = f"Transitioning: {top_label}"

            total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 2)
            return SignDSStreamStepResult(
                window_evaluated=True,
                state=self._state,
                status=status,
                top_keyword=top_label,
                smoothed_confidence=round(sm_conf, 4),
                raw_confidence=round(raw_conf, 4),
                threshold=self.threshold,
                message=message,
                accepted_event=accepted_event,
                buffer_size=buffer_size,
                valid_hand_frames=valid_hand_frames,
                top_predictions=top_predictions,
                latency_ms={
                    "mediapipe_ms": round(mediapipe_ms, 2),
                    "feature_ms": feature_ms,
                    "inference_ms": inference_ms,
                    "total_ms": total_ms,
                },
            )

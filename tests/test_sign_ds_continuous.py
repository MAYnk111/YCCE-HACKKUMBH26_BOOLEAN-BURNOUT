"""Tests for sliding-window continuous sign_ds recognition and boundary detection."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from cedalion.ml.sign_ds_adapter import DEFAULT_SIGN_DS_CHECKPOINT, SignDSAdapter
from cedalion.ml.sign_ds_stream import SignDSContinuousRecognizer

LABELS = ["cold", "cough", "fever", "head", "headache", "today", "yesterday"]


def _prob_vec(target: str, conf: float = 0.92) -> np.ndarray:
    v = np.full((len(LABELS),), (1.0 - conf) / (len(LABELS) - 1), dtype=np.float32)
    v[LABELS.index(target)] = conf
    return v


def _uniform_low() -> np.ndarray:
    return np.full((len(LABELS),), 1.0 / len(LABELS), dtype=np.float32)


def test_sustained_sign_emits_once_and_no_duplicates() -> None:
    rec = SignDSContinuousRecognizer(
        SignDSAdapter(device="cpu"),
        threshold=0.45,
        ema_alpha=0.65,
        min_stable_windows=2,
        cooldown_ms=0,
    )
    accepted: list[str] = []
    # Hold "fever" for 10 consecutive windows
    for i in range(10):
        step = rec.push_probability_vector(_prob_vec("fever", 0.95), LABELS, timestamp_ms=i * 200)
        if step.accepted_event:
            accepted.append(step.accepted_event.keyword)
    assert accepted == ["fever"]


def test_multi_keyword_sequence_preserves_order() -> None:
    rec = SignDSContinuousRecognizer(
        SignDSAdapter(device="cpu"),
        threshold=0.45,
        ema_alpha=0.70,
        min_stable_windows=2,
        cooldown_ms=0,
    )
    accepted: list[str] = []
    seq = (
        [("fever", 0.94)] * 3
        + [("headache", 0.93)] * 5
        + [("today", 0.95)] * 4
    )
    for i, (lbl, conf) in enumerate(seq):
        step = rec.push_probability_vector(_prob_vec(lbl, conf), LABELS, timestamp_ms=i * 200)
        if step.accepted_event:
            accepted.append(step.accepted_event.keyword)
    assert accepted == ["fever", "headache", "today"]


def test_repeated_identical_signs_after_boundary_release() -> None:
    rec = SignDSContinuousRecognizer(
        SignDSAdapter(device="cpu"),
        threshold=0.45,
        release_threshold=0.32,
        ema_alpha=0.70,
        min_stable_windows=2,
        release_low_conf_windows=2,
        cooldown_ms=300,
    )
    accepted: list[str] = []
    t = 0
    # First FEVER
    for _ in range(3):
        s = rec.push_probability_vector(_prob_vec("fever", 0.95), LABELS, timestamp_ms=t)
        if s.accepted_event:
            accepted.append(s.accepted_event.keyword)
        t += 200
    # Drop confidence -> boundary release
    for _ in range(3):
        s = rec.push_probability_vector(_uniform_low(), LABELS, timestamp_ms=t)
        if s.accepted_event:
            accepted.append(s.accepted_event.keyword)
        t += 200
    # Second FEVER after cooldown
    for _ in range(4):
        s = rec.push_probability_vector(_prob_vec("fever", 0.95), LABELS, timestamp_ms=t)
        if s.accepted_event:
            accepted.append(s.accepted_event.keyword)
        t += 200
    assert accepted == ["fever", "fever"]


def test_low_confidence_never_auto_accepted() -> None:
    rec = SignDSContinuousRecognizer(
        SignDSAdapter(device="cpu"),
        threshold=0.45,
        ema_alpha=0.80,
        min_stable_windows=2,
        cooldown_ms=0,
    )
    accepted: list[str] = []
    for i in range(6):
        s = rec.push_probability_vector(_prob_vec("cough", 0.38), LABELS, timestamp_ms=i * 200)
        assert s.status == "uncertain"
        if s.accepted_event:
            accepted.append(s.accepted_event.keyword)
    assert accepted == []


def test_reset_clears_boundary_state() -> None:
    rec = SignDSContinuousRecognizer(SignDSAdapter(device="cpu"), cooldown_ms=0, min_stable_windows=2)
    rec.push_probability_vector(_prob_vec("fever", 0.95), LABELS, timestamp_ms=0)
    rec.push_probability_vector(_prob_vec("fever", 0.95), LABELS, timestamp_ms=200)
    assert rec.get_state_snapshot()["accepted_count"] == 1
    rec.reset()
    snap = rec.get_state_snapshot()
    assert snap["state"] == "idle"
    assert snap["accepted_count"] == 0
    assert snap["latched_keyword"] is None


@pytest.mark.skipif(
    not (
        DEFAULT_SIGN_DS_CHECKPOINT.is_file()
        and Path(r"C:\Users\ADMIN\cedalion_data\sign_ds\features\sign_ds_000.npy").is_file()
    ),
    reason="Local sign_ds checkpoint/features not present",
)
def test_real_checkpoint_forward_latency() -> None:
    adapter = SignDSAdapter(checkpoint_path=DEFAULT_SIGN_DS_CHECKPOINT)
    feats = np.load(r"C:\Users\ADMIN\cedalion_data\sign_ds\features\sign_ds_000.npy").astype(np.float32)
    # Warmup
    probs, labels, first_ms = adapter.predict_features_probs(feats)
    assert probs.shape == (24,)
    assert len(labels) == 24
    # Steady-state forward latency
    timings = [adapter.predict_features_probs(feats)[2] for _ in range(5)]
    assert all(t >= 0.0 for t in timings)
    assert first_ms >= 0.0


def test_buffer_delete_undo_suppress_and_replace_flow() -> None:
    from cedalion.language.context_sentence_composer import compose_with_context

    labels = ["cold", "fever", "hello"]

    def pv(lbl: str, conf: float = 0.95) -> np.ndarray:
        v = np.full((len(labels),), (1.0 - conf) / (len(labels) - 1), dtype=np.float32)
        v[labels.index(lbl)] = conf
        return v

    rec = SignDSContinuousRecognizer(
        SignDSAdapter(device="cpu"),
        threshold=0.45,
        ema_alpha=0.80,
        min_stable_windows=2,
        cooldown_ms=0,
    )
    t = 0
    # 1. Recognise FEVER -> HELLO -> FEVER
    for lbl in ["fever", "fever", "hello", "hello", "fever", "fever"]:
        rec.push_probability_vector(pv(lbl), labels, timestamp_ms=t)
        t += 200
    buf = rec.get_buffer()
    assert [it["keyword"] for it in buf] == ["fever", "hello", "fever"]

    # 2. Delete HELLO
    ok, removed = rec.delete_buffer_item(buf[1]["item_id"])
    assert ok is True and removed is not None and removed.keyword == "hello"
    buf = rec.get_buffer()
    assert [it["keyword"] for it in buf] == ["fever", "fever"]

    # 3. Delete the SECOND FEVER (currently latched/held)
    second_fever_id = buf[1]["item_id"]
    ok, removed = rec.delete_buffer_item(second_fever_id)
    assert ok is True and removed is not None
    buf = rec.get_buffer()
    assert [it["keyword"] for it in buf] == ["fever"]

    # 4. Held deleted FEVER must NOT be re-added
    step_held = rec.push_probability_vector(pv("fever"), labels, timestamp_ms=t)
    assert step_held.accepted_event is None
    assert [it["keyword"] for it in rec.get_buffer()] == ["fever"]

    # 5. Sentence updates to "I have a fever."
    comp1 = compose_with_context([it["keyword"] for it in rec.get_buffer()])
    assert comp1.sentence == "I have a fever."

    # 6. Undo restores second FEVER at exact position
    assert rec.undo_last_buffer_action() is True
    assert [it["keyword"] for it in rec.get_buffer()] == ["fever", "fever"]
    # Delete it again
    rec.delete_buffer_item(second_fever_id)
    assert [it["keyword"] for it in rec.get_buffer()] == ["fever"]

    # 7. Replace remaining FEVER with COLD
    fever_id = rec.get_buffer()[0]["item_id"]
    ok, updated = rec.replace_buffer_item(fever_id, "cold")
    assert ok is True and updated is not None
    assert updated.source == "corrected"
    assert updated.original_keyword == "fever"
    assert updated.keyword == "cold"
    comp2 = compose_with_context([it["keyword"] for it in rec.get_buffer()])
    assert comp2.sentence == "I have a cold."

    # 8. Clear All + Undo restores full sequence
    assert rec.clear_buffer() == 1
    assert rec.get_buffer() == []
    assert rec.undo_last_buffer_action() is True
    assert [it["keyword"] for it in rec.get_buffer()] == ["cold"]


def test_manual_and_auto_keywords_share_unified_buffer() -> None:
    from cedalion.language.context_sentence_composer import compose_with_context

    rec = SignDSContinuousRecognizer(SignDSAdapter(device="cpu"))
    m1 = rec.add_manual_buffer_item("fever")
    m2 = rec.add_manual_buffer_item("headache")
    m3 = rec.add_manual_buffer_item("today")
    assert m1.source == "manual"
    assert m2.source == "manual"
    assert m3.source == "manual"
    buf = rec.get_buffer()
    assert [it["keyword"] for it in buf] == ["fever", "headache", "today"]
    assert compose_with_context([it["keyword"] for it in buf]).sentence == "I have a fever and a headache today."

    rec.delete_buffer_item(m2.item_id)
    assert [it["keyword"] for it in rec.get_buffer()] == ["fever", "today"]
    assert rec.undo_last_buffer_action() is True
    assert [it["keyword"] for it in rec.get_buffer()] == ["fever", "headache", "today"]

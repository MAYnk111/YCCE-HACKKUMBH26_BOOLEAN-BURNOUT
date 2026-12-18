"""Tests for Phase 4E Workstreams 1-4 improvements (OpenHands reliability, Avatar, TextToISL, CTC stability)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from cedalion.language.clinical_lexicon import canonicalize_gloss
from cedalion.language.gloss_reconstructor import GlossReconstructor
from cedalion.language.text_to_isl import TextToISLConverter
from cedalion.ml.clinical_recognition import ClinicalRecognitionPipeline
from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.models import ModelConfig, build_model
from cedalion.ml.openhands_adapter import select_and_normalize_openhands_27
from cedalion.ml.trainer import TrainConfig, train_model
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.signkit.adapter import SignKitAdapter
from cedalion.vision.features import RawLandmarkSequence

REPO_ROOT = Path(__file__).resolve().parent.parent


def _dummy_seq(n_frames: int, *, valid_hands: bool = True) -> RawLandmarkSequence:
    pose = np.zeros((n_frames, 33, 4), dtype=np.float32)
    pose[:, 11, :3] = [-0.2, 0.0, 0.0]
    pose[:, 12, :3] = [0.2, 0.0, 0.0]
    pose[:, :, 3] = 1.0
    lh = np.full((n_frames, 21, 3), 0.1 if valid_hands else 0.0, dtype=np.float32)
    rh = np.full((n_frames, 21, 3), -0.1 if valid_hands else 0.0, dtype=np.float32)
    face = np.zeros((n_frames, 40, 3), dtype=np.float32)
    valid = np.ones((n_frames, 4), dtype=bool)
    if not valid_hands:
        valid[:, 1] = False
        valid[:, 2] = False
    return RawLandmarkSequence(
        pose=pose,
        left_hand=lh,
        right_hand=rh,
        face_nonmanual=face,
        valid_mask=valid,
        timestamps_ms=np.arange(n_frames, dtype=np.int32) * 33,
    )


def test_openhands_normalization_ignores_zero_shoulder_dropouts() -> None:
    # Build 6 frames: first 4 have valid shoulders at (+/-0.2, 0), last 2 are dropped zero frames
    pose75 = np.zeros((2, 6, 75), dtype=np.float32)
    pose75[0, :4, 11] = -0.2
    pose75[0, :4, 12] = 0.2
    pose75[0, :4, 54] = 0.1
    pose75[1, :4, 54] = 0.2

    out = select_and_normalize_openhands_27(pose75, num_frames=None)
    # Shoulder distance on valid frames is 0.4, center is (0, 0), so valid shoulder x stays +/-0.5
    assert np.isclose(out[0, 0, 3], -0.5, atol=1e-4)
    assert np.isclose(out[0, 0, 4], 0.5, atol=1e-4)


def test_clinical_recognition_margin_short_clip_and_no_hands_guards() -> None:
    glosses = ["FEVER", "COUGH"]

    def fake_close(_pose27, _k):
        return {"top_indices": [0, 1], "top_probs": [0.58, 0.48]}

    pipe = ClinicalRecognitionPipeline(
        GlossReconstructor(),
        predict_fn=fake_close,
        gloss_list=glosses,
        min_top1_top2_margin=0.15,
        min_valid_frames=4,
    )

    # 1. Close Top-1/Top-2 margin (0.10 < 0.15) triggers confirmation & runner-up warning
    out_margin = pipe.recognize_raw_sequence(_dummy_seq(8, valid_hands=True))
    assert out_margin.needs_confirmation is True
    assert out_margin.clarification_prompt is not None and "FEVER" in out_margin.clarification_prompt
    assert any("margin" in w.lower() for w in out_margin.warnings)

    # 2. Too few frames (2 < 4) suppresses automatic translation
    out_short = pipe.recognize_raw_sequence(_dummy_seq(2, valid_hands=True))
    assert out_short.needs_confirmation is True
    assert out_short.clinical_english == ""
    assert any("too short" in w.lower() for w in out_short.warnings)

    # 3. Zero valid hand frames suppresses confident clinical claim even with 0.96 score
    def fake_confident(_pose27, _k):
        return {"top_indices": [0, 1], "top_probs": [0.96, 0.04]}

    pipe2 = ClinicalRecognitionPipeline(GlossReconstructor(), predict_fn=fake_confident, gloss_list=glosses)
    out_no_hands = pipe2.recognize_raw_sequence(_dummy_seq(8, valid_hands=False))
    assert out_no_hands.needs_confirmation is True
    assert any("no hands detected" in w.lower() for w in out_no_hands.warnings)


def test_avatar_vocabulary_strictly_genuine_and_patient_html_has_neutral_reset() -> None:
    adapter = SignKitAdapter(REPO_ROOT / "external" / "Sign-Kit")
    cov = adapter.coverage_report()
    assert cov["words"] == ["HOME", "PERSON", "TIME", "YOU"]
    assert cov["alphabet_count"] == 26

    # Mixed supported/unsupported phrase preserves exact sentence gloss order without fake fallback animations
    plan = adapter.build_playback_plan(
        ["YOU", "FEVER", "HOME", "NOT"],
        caption_text="You do not go home with fever.",
        non_manual_cues=["head_shake"],
    )
    assert [s.gloss for s in plan.steps] == ["YOU", "FEVER", "HOME", "NOT"]
    assert [s.available for s in plan.steps] == [True, False, True, False]
    assert all(not s.animation_id.startswith("signkit:alphabet:") for s in plan.steps if s.animation_id)
    # Phase 4M: unsupported 'FEVER' and 'NOT' must NOT receive placeholder neck/head keyframes
    assert plan.steps[1].non_manual_keyframes == []
    assert plan.steps[3].non_manual_keyframes == []
    assert len(plan.default_pose) >= 1

    html_text = (REPO_ROOT / "src" / "cedalion" / "signkit" / "patient.html").read_text(encoding="utf-8")
    assert "function resetAvatarToNeutral()" in html_text
    assert "consultation_reset" in html_text and "resetAvatarToNeutral();" in html_text


def test_text_to_isl_decimal_dosage_attached_units_and_symptom_ordering() -> None:
    conv = TextToISLConverter()

    dec = conv.convert("Take 2.5 ml syrup for 3days.")
    assert "2.5" in dec.glosses
    assert "ML" in dec.glosses
    assert "3" in dec.glosses
    assert "DAY" in dec.glosses
    assert "2.5 ML" in dec.clinical_slots["dosages"]
    assert "3 DAY" in dec.clinical_slots["durations"]

    attached = conv.convert("Do you not take 500mg for fever and cough?")
    assert "500 MG" in attached.clinical_slots["dosages"]
    assert "FEVER" in attached.clinical_slots["symptoms"]
    assert "COUGH" in attached.clinical_slots["symptoms"]
    assert "COUGH" in attached.sov_structure["object_modifiers"]
    assert "TAKE" in attached.sov_structure["verb"]
    assert attached.glosses[-1] == "NOT"

    didn = conv.convert("Patient didn't sleep at home.")
    assert didn.clinical_slots["negated"] is True
    assert didn.glosses[-1] == "NOT"
    assert "HOME" in didn.glosses


def test_recognition_models_length_clamp_and_grad_accum_engineering(tmp_path: Path) -> None:
    x = torch.randn(2, 16, 654)
    bad_lengths = torch.tensor([999, 0], dtype=torch.long)

    for arch in ("transformer", "bigru", "bilstm"):
        m = build_model(ModelConfig(arch=arch, num_classes=6, d_model=64, nhead=4, num_layers=2, dim_feedforward=128))
        out = m(x, bad_lengths)
        assert torch.isfinite(out["ctc_logits"]).all()
        assert int(out["out_lengths"][0]) == 8
        assert int(out["out_lengths"][1]) == 1

    # Synthetic gradient accumulation sanity test (engineering check only, NOT ISL training)
    p1, p2 = tmp_path / "a.npz", tmp_path / "b.npz"
    _dummy_seq(20, valid_hands=True).save_npz(p1)
    _dummy_seq(20, valid_hands=True).save_npz(p2)
    vocab = SignVocabulary(tokens=["FEVER", "PAIN"])
    ds = NPZLandmarkDataset([LandmarkSample("1", p1, ["FEVER"]), LandmarkSample("2", p2, ["PAIN"])], vocab)
    loader = DataLoader(ds, batch_size=1, shuffle=False, collate_fn=collate_sequence_batch)

    res = train_model(
        ModelConfig(arch="bigru", num_classes=vocab.num_classes, d_model=64, nhead=4, num_layers=2, dim_feedforward=128),
        TrainConfig(task="ctc", epochs=2, batch_size=1, grad_accum_steps=2, use_amp=False, device="cpu"),
        vocab,
        loader,
        loader,
        tmp_path / "ckpt_bigru",
    )
    assert res["epochs_completed"] == 2
    assert (tmp_path / "ckpt_bigru" / "best.pt").is_file()

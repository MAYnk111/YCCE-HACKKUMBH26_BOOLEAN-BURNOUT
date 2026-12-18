"""Tests for Phase 5 clinical lexicon, SOV reconstruction, fidelity checks, and 15 phrases."""

from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from cedalion.core.config import Settings
from cedalion.data.loaders import load_clinical_eval_manifest
from cedalion.language.clinical_lexicon import canonicalize_gloss, lookup_gloss
from cedalion.language.gloss_reconstructor import (
    GlossReconstructor,
    verify_clinical_fidelity,
)
from cedalion.language.pipeline import ContinuousClinicalISLPipeline
from cedalion.language.sov_parser import filter_transition_tokens, parse_sov_clinical_frame
from cedalion.ml.dataset import LandmarkSample, NPZLandmarkDataset, collate_sequence_batch
from cedalion.ml.models import ModelConfig
from cedalion.ml.sign_recognizer import SignRecognitionEngine
from cedalion.ml.trainer import TrainConfig, train_model
from cedalion.ml.vocabulary import SignVocabulary
from cedalion.safety.clinical_safety import ClinicalSafetyGuard
from cedalion.schemas.sign_recognition import GlossToken, LandmarkFrame, LandmarkPoint
from cedalion.vision.constants import FACE_NONMANUAL_COUNT, HAND_LANDMARKS, POSE_TOTAL_LANDMARKS
from cedalion.vision.features import RawLandmarkSequence

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_clinical_lexicon_aliases_and_lookup():
    assert canonicalize_gloss("biglarge") == "HIGH"
    assert canonicalize_gloss("pills") == "TABLET"
    entry = lookup_gloss("chest")
    assert entry is not None
    assert entry.role == "BODY_LOCATION"
    assert entry.clinical_critical is True
    assert lookup_gloss("UNKNOWN_TOKEN_XYZ") is None


def test_transition_filtering_removes_short_low_conf_and_merges_micro_splits():
    tokens = [
        GlossToken(gloss="CHEST", start_ms=0, end_ms=300, confidence=0.91),
        GlossToken(gloss="WAIT", start_ms=310, end_ms=350, confidence=0.25),  # 40ms low-conf artifact
        GlossToken(gloss="PAIN", start_ms=380, end_ms=520, confidence=0.82),
        GlossToken(gloss="PAIN", start_ms=560, end_ms=760, confidence=0.88),  # 40ms micro-split
    ]
    cleaned, notes = filter_transition_tokens(tokens)
    assert [t.gloss for t in cleaned] == ["CHEST", "PAIN"]
    assert cleaned[1].end_ms == 760
    assert len(notes) == 2


def test_negation_preserved_via_gloss_and_nonmanual_head_shake():
    frame = parse_sov_clinical_frame(["I", "FEVER", "HAVE"], non_manual_cues=["head_shake"])
    assert frame.negated is True

    reconstructor = GlossReconstructor(ClinicalSafetyGuard(Settings(env="test")))
    res = reconstructor.reconstruct_clinical(
        ["I", "FEVER", "HAVE"],
        non_manual_cues=["head_shake"],
        utterance_confidence=0.92,
    )
    assert "not" in res.clinical_english.lower() or "no" in res.clinical_english.lower()


def test_fidelity_guard_catches_dropped_negation_location_symptom_and_duration():
    frame = parse_sov_clinical_frame(["I", "CHEST", "PAIN", "THREE", "DAY", "NO"])
    ok_good, _ = verify_clinical_fidelity("I have not had chest pain for three days.", frame)
    assert ok_good is True

    ok_neg, issues_neg = verify_clinical_fidelity("I have chest pain for three days.", frame)
    assert ok_neg is False
    assert any("Negation" in i for i in issues_neg)

    ok_loc, issues_loc = verify_clinical_fidelity("I do not have pain for three days.", frame)
    assert ok_loc is False
    assert any("chest" in i.lower() for i in issues_loc)


def test_all_15_held_out_clinical_phrases_preserve_meaning_and_trigger_clarification():
    phrases = load_clinical_eval_manifest(REPO_ROOT / "data" / "clinical_eval" / "phrases_manifest.json")
    reconstructor = GlossReconstructor(ClinicalSafetyGuard(Settings(env="test")))

    for phrase in phrases:
        res = reconstructor.reconstruct_clinical(
            phrase.isl_gloss_sequence,
            non_manual_cues=phrase.expected_non_manual_cues,
            utterance_confidence=0.90,
        )
        frame = parse_sov_clinical_frame(
            phrase.isl_gloss_sequence,
            non_manual_cues=phrase.expected_non_manual_cues,
        )
        ok, issues = verify_clinical_fidelity(res.clinical_english, frame)
        assert ok, f"{phrase.phrase_id} fidelity failed: {issues} ({res.clinical_english})"
        assert res.needs_confirmation is False

        low_res = reconstructor.reconstruct_clinical(
            phrase.isl_gloss_sequence,
            non_manual_cues=phrase.expected_non_manual_cues,
            utterance_confidence=0.58,
        )
        assert low_res.needs_confirmation is True
        assert low_res.clarification_prompt is not None


def test_oov_gloss_forces_confirmation_and_warning():
    reconstructor = GlossReconstructor(ClinicalSafetyGuard(Settings(env="test")))
    res = reconstructor.reconstruct_clinical(["I", "MYSTERY_SIGN", "PAIN"], utterance_confidence=0.95)
    assert res.needs_confirmation is True
    assert res.clarification_prompt is not None
    assert any("MYSTERY_SIGN" in w for w in res.warnings)


def test_end_to_end_landmarks_to_clinical_english_pipeline(tmp_path):
    vocab = SignVocabulary(["CHEST", "PAIN"])
    frames = []
    for i in range(16):
        pose = [LandmarkPoint(x=0.5, y=0.5, z=0.0, visibility=0.95) for _ in range(POSE_TOTAL_LANDMARKS)]
        pose[11] = LandmarkPoint(x=0.4, y=0.4, z=0.0, visibility=0.99)
        pose[12] = LandmarkPoint(x=0.6, y=0.4, z=0.0, visibility=0.99)
        lh = [LandmarkPoint(x=0.3 + 0.004 * j, y=0.5, z=0.0) for j in range(HAND_LANDMARKS)]
        rh = [LandmarkPoint(x=0.7 + 0.004 * j, y=0.5, z=0.0) for j in range(HAND_LANDMARKS)]
        face = [LandmarkPoint(x=0.5, y=0.3, z=0.0) for _ in range(FACE_NONMANUAL_COUNT)]
        face[34] = LandmarkPoint(x=0.5, y=0.3, z=0.0)
        face[38] = LandmarkPoint(x=0.42, y=0.3, z=0.01)
        face[39] = LandmarkPoint(x=0.58, y=0.3, z=0.01)
        frames.append(LandmarkFrame(frame_index=i, timestamp_ms=i * 40, left_hand=lh, right_hand=rh, pose=pose, face=face))

    raw = RawLandmarkSequence(
        pose=np.stack([[[p.x, p.y, p.z, p.visibility] for p in f.pose] for f in frames]).astype(np.float16),
        left_hand=np.stack([[[p.x, p.y, p.z] for p in f.left_hand] for f in frames]).astype(np.float16),
        right_hand=np.stack([[[p.x, p.y, p.z] for p in f.right_hand] for f in frames]).astype(np.float16),
        face_nonmanual=np.stack([[[p.x, p.y, p.z] for p in f.face] for f in frames]).astype(np.float16),
        valid_mask=np.ones((16, 4), dtype=bool),
        timestamps_ms=np.array([f.timestamp_ms for f in frames], dtype=np.int32),
    )
    npz_path = tmp_path / "sample.npz"
    raw.save_npz(npz_path)
    ds = NPZLandmarkDataset([LandmarkSample("s1", npz_path, ["CHEST", "PAIN"])], vocab)
    loader = DataLoader(ds, batch_size=1, collate_fn=collate_sequence_batch)
    ckpt_dir = tmp_path / "ckpts"
    train_model(
        ModelConfig(arch="transformer", num_classes=vocab.num_classes, d_model=64, nhead=4, num_layers=2, dim_feedforward=128),
        TrainConfig(task="ctc", epochs=2, batch_size=1, use_amp=False, device="cpu"),
        vocab,
        loader,
        loader,
        ckpt_dir,
    )

    engine = SignRecognitionEngine(ckpt_dir, device="cpu")
    engine.load_checkpoint(ckpt_dir / "best.pt")
    pipeline = ContinuousClinicalISLPipeline(engine, GlossReconstructor(ClinicalSafetyGuard(Settings(env="test"))))
    result = pipeline.process_utterance("p5-sess", frames)
    assert isinstance(result.clinical_english, str)
    assert result.needs_confirmation in (True, False)

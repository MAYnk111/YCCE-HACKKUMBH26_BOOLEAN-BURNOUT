"""Tests for Phase 2 dataset parsing, metadata validation, splitting, and leakage detection."""

import hashlib
import json
from pathlib import Path

import pytest

from cedalion.data.audit import (
    compute_class_distribution,
    compute_vocabulary_overlap,
    verify_file_checksum,
)
from cedalion.data.loaders import (
    load_clinical_eval_manifest,
    load_include_github_splits,
    normalize_include_label,
)
from cedalion.data.schemas import DatasetSampleRecord
from cedalion.data.splitting import build_signer_independent_splits, check_leakage

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_normalize_include_label_matches_ai4bharat():
    assert normalize_include_label("51. Good Morning") == "goodmorning"
    assert normalize_include_label("Second (Number)") == "secondnumber"
    assert normalize_include_label("2. Big large") == "biglarge"


def test_clinical_eval_manifest_has_15_chained_phrases_and_no_fake_recordings():
    manifest_path = REPO_ROOT / "data" / "clinical_eval" / "phrases_manifest.json"
    phrases = load_clinical_eval_manifest(manifest_path)
    assert len(phrases) == 15
    assert len({p.phrase_id for p in phrases}) == 15
    for phrase in phrases:
        assert 3 <= len(phrase.isl_gloss_sequence) <= 5
        assert phrase.recordings_collected == 0


def test_leakage_detector_catches_duplicates_conflicts_and_split_overlap():
    records = [
        DatasetSampleRecord(
            sample_id="1",
            dataset="include",
            split="train",
            relative_path="Adjectives/2. quiet/MVI_9453.MOV",
            label="quiet",
        ),
        DatasetSampleRecord(
            sample_id="2",
            dataset="include",
            split="test",
            relative_path="Adjectives/2. quiet/MVI_9453.MOV",
            label="secondnumber",
        ),
    ]
    report = check_leakage("synthetic_hf_like", records)
    assert report.passed is False
    assert report.internal_duplicate_paths == 1
    assert report.conflicting_label_paths == 1
    assert report.train_test_path_overlap == 1


def test_leakage_detector_catches_held_out_clinical_overlap():
    records = [
        DatasetSampleRecord(
            sample_id="1",
            dataset="include",
            split="train",
            relative_path="clinical/clin_01.mp4",
            label="chestpain",
        )
    ]
    report = check_leakage("test", records, held_out_paths={"clinical/clin_01.mp4"})
    assert report.passed is False
    assert report.held_out_clinical_overlap == 1


def test_signer_independent_splitting_isolates_signers():
    records = [
        DatasetSampleRecord(
            sample_id=f"{s}-{i}",
            dataset="isl_csltr",
            split="unassigned",
            relative_path=f"s{s}/clip_{i}.mp4",
            label="hello",
            signer_id=f"signer_{s}",
        )
        for s in range(1, 8)
        for i in range(3)
    ]
    split_records = build_signer_independent_splits(records, val_ratio=0.15, test_ratio=0.20)
    report = check_leakage("isl_csltr_test", split_records)
    assert report.passed is True
    assert report.signer_metadata_available is True
    assert report.train_test_signer_overlap == 0


def test_signer_independent_split_requires_signer_ids():
    records = [
        DatasetSampleRecord(
            sample_id="1",
            dataset="include",
            split="unassigned",
            relative_path="a/b/c.mov",
            label="c",
            signer_id=None,
        )
    ]
    with pytest.raises(ValueError, match="signer_id"):
        build_signer_independent_splits(records)


def test_load_include_github_splits_from_synthetic_dir(tmp_path):
    split_dir = tmp_path / "include" / "metadata" / "github" / "train_test_paths"
    split_dir.mkdir(parents=True)
    (split_dir / "include_train.txt").write_text(
        "Places/30. Hospital/MVI_3316.MOV\nColours/50. Yellow/MVI_5194.MOV\n",
        encoding="utf-8",
    )
    (split_dir / "include_val.txt").write_text("Animals/4. Bird/MVI_4156.MOV\n", encoding="utf-8")
    (split_dir / "include_test.txt").write_text("Greetings/51. Good Morning/MVI_9992.MOV\n", encoding="utf-8")

    records = load_include_github_splits(tmp_path, subset="include")
    assert len(records) == 4
    report = check_leakage("tmp_include", records)
    assert report.passed is True
    dist = compute_class_distribution(records)
    assert dist is not None
    assert dist.num_classes == 4


def test_verify_checksum_and_vocab_overlap(tmp_path):
    sample_file = tmp_path / "sample.bin"
    payload = b"cedalion-phase2-test-bytes"
    sample_file.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    assert verify_file_checksum(sample_file, expected, algorithm="sha256") is True
    assert verify_file_checksum(sample_file, "0" * 64, algorithm="sha256") is False

    overlap = compute_vocabulary_overlap({"doctor", "pain", "fever"}, {"doctor", "bird", "fever"})
    assert overlap["shared_count"] == 2
    assert overlap["jaccard"] == 0.5


def test_generated_dataset_metadata_json_matches_audit_findings():
    meta_path = REPO_ROOT / "DATASET_METADATA.json"
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    datasets = {d["dataset"]: d for d in data["datasets"]}
    assert datasets["AI4Bharat INCLUDE"]["metadata_sample_count"] == 4292
    assert datasets["AI4Bharat INCLUDE-50"]["metadata_sample_count"] == 958
    assert datasets["Cedalion Clinical Vocabulary Evaluation Set"]["metadata_sample_count"] == 15
    assert datasets["Cedalion Clinical Vocabulary Evaluation Set"]["raw_video_count_on_disk"] == 0
    assert data["huggingface_mirror_audit"]["leakage"]["passed"] is False
    assert data["huggingface_mirror_audit"]["leakage"]["train_test_path_overlap"] == 277

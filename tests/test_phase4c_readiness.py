"""Tests for Phase 4C.1 clinical vocabulary coverage, signer split integrity, duplicate detection, and label validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cedalion.data.clinical_coverage import (
    build_clinical_vocabulary_coverage,
    validate_clinical_sample_labels,
)
from cedalion.data.schemas import DatasetSampleRecord
from cedalion.data.splitting import (
    build_signer_independent_splits,
    check_leakage,
    detect_content_duplicates,
)


def test_clinical_vocabulary_coverage_json_invariants() -> None:
    cov_path = Path("clinical_vocabulary_coverage.json")
    assert cov_path.is_file()
    cov = json.loads(cov_path.read_text(encoding="utf-8"))

    assert cov["clinical_lexicon_size"] == 89
    assert cov["held_out_clinical_phrase_count"] == 15
    assert cov["held_out_unique_gloss_count"] == 40
    assert cov["signkit_word_overlap_with_clinical_lexicon"] == ["YOU"]

    summary = cov["coverage_summary"]
    assert sum(summary.values()) == 89
    by_gloss = {e["canonical_gloss"]: e for e in cov["glossary_entries"]}
    for mismatch in ("COLD", "HARD", "HIGH", "LOW", "FAST", "SLOW"):
        assert by_gloss[mismatch]["semantic_equivalence"] == "semantic_mismatch"
    for eq in ("DOCTOR", "MEDICINE", "HOSPITAL", "SICK", "HEALTHY"):
        assert by_gloss[eq]["semantic_equivalence"] == "equivalent"
    for missing in ("PAIN", "FEVER", "NO", "NOT", "CHEST", "WHEN"):
        assert by_gloss[missing]["semantic_equivalence"] == "not_in_include"


def test_build_clinical_vocabulary_coverage_with_local_metadata() -> None:
    dd = Path(r"C:\Users\ADMIN\cedalion_data")
    train_csv = dd / "models" / "openhands" / "include_metadata" / "Train_Test_Split" / "train_include.csv"
    if not train_csv.is_file():
        pytest.skip("INCLUDE metadata CSV not present locally")
    try:
        cov = build_clinical_vocabulary_coverage(
            data_dir=dd,
            signkit_dir=Path("external/Sign-Kit"),
            phrases_manifest_path=Path("data/clinical_eval/phrases_manifest.json"),
        )
    except PermissionError:
        pytest.skip("External cedalion_data directory blocked by sandbox permissions")

    assert cov["include_total_classes"] == 263
    assert cov["disk_inventory"]["include_train_videos_on_disk"] == 0
    assert cov["disk_inventory"]["clinical_eval_own_recordings_on_disk"] == 0
    assert cov["disk_inventory"]["cedalion_trained_checkpoints_on_disk"] == 0


def test_signer_independent_split_integrity_and_missing_signer_rejection() -> None:
    no_signer = [
        DatasetSampleRecord(
            sample_id="s1",
            dataset="include",
            split="train",
            relative_path="Doctor/MVI_1.MOV",
            label="doctor",
            gloss_sequence=["DOCTOR"],
            signer_id=None,
        )
    ]
    with pytest.raises(ValueError, match="signer_id"):
        build_signer_independent_splits(no_signer)

    records = [
        DatasetSampleRecord(
            sample_id=f"c_{s}_{i}",
            dataset="clinical_eval",
            split="train",
            relative_path=f"clin/{s}/clip_{i}.mp4",
            label="pain",
            gloss_sequence=["PAIN"],
            signer_id=f"SIGNER_0{s}",
        )
        for s in range(1, 6)
        for i in range(2)
    ]
    assigned = build_signer_independent_splits(records, val_ratio=0.2, test_ratio=0.2)
    report = check_leakage("clinical_custom", assigned, held_out_paths={"clin/0/held_out.mp4"})
    assert report.passed is True
    assert report.signer_metadata_available is True
    assert report.train_test_signer_overlap == 0
    assert report.train_test_path_overlap == 0

    train_signers = {r.signer_id for r in assigned if r.split == "train"}
    val_signers = {r.signer_id for r in assigned if r.split == "val"}
    test_signers = {r.signer_id for r in assigned if r.split == "test"}
    assert len(train_signers) >= 1 and len(val_signers) >= 1 and len(test_signers) >= 1
    assert train_signers.isdisjoint(val_signers)
    assert train_signers.isdisjoint(test_signers)
    assert val_signers.isdisjoint(test_signers)


def test_detect_content_duplicates_and_label_validation(tmp_path: Path) -> None:
    f1 = tmp_path / "clip_a.bin"
    f2 = tmp_path / "clip_b_copy.bin"
    f3 = tmp_path / "clip_c_unique.bin"
    f1.write_bytes(b"identical-landmark-stream-bytes")
    f2.write_bytes(b"identical-landmark-stream-bytes")
    f3.write_bytes(b"distinct-landmark-stream-bytes")

    dups = detect_content_duplicates([f1, f2, f3])
    assert len(dups) == 1
    dup_paths = next(iter(dups.values()))
    assert str(f1) in dup_paths and str(f2) in dup_paths and str(f3) not in dup_paths

    ok_errors = validate_clinical_sample_labels(
        [
            {"sample_id": "ok_1", "gloss_sequence": ["MY", "HEAD", "ACHE", "SEVERE"]},
            {"sample_id": "ok_2", "gloss_sequence": ["I", "COUGH", "HAVE", "NO"]},
        ]
    )
    assert ok_errors == []

    bad_errors = validate_clinical_sample_labels(
        [
            {"sample_id": "bad_empty", "gloss_sequence": []},
            {"sample_id": "bad_tok", "gloss_sequence": ["I", "ALIEN_SYMPTOM"]},
        ]
    )
    assert len(bad_errors) == 2

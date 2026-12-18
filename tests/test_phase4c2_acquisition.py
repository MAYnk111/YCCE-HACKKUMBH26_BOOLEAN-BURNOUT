"""Tests for Phase 4C.2 safe archive extraction, annotation parsing, manifest validation, and leakage checks."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from cedalion.data.isl_csltr import (
    build_unified_dataset_manifest,
    generate_manifest_from_workspace,
    parse_isl_csltr_annotations,
    safe_extract_zip,
    select_clinical_train_val_paths,
)


def test_safe_extract_zip_prevents_zip_slip_and_duplicate_extraction(tmp_path: Path) -> None:
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("Signer_01/hello.mp4", b"fake-mp4-payload-01")
    sha = hashlib.sha256(good_zip.read_bytes()).hexdigest()
    sz = good_zip.stat().st_size

    out_dir = tmp_path / "extracted"
    r1 = safe_extract_zip(good_zip, out_dir, expected_sha256=sha, expected_size_bytes=sz)
    assert r1["status"] == "extracted"
    assert r1["extracted_files"] == 1
    assert (out_dir / "Signer_01" / "hello.mp4").read_bytes() == b"fake-mp4-payload-01"

    # Second run must skip duplicate re-extraction
    r2 = safe_extract_zip(good_zip, out_dir, expected_sha256=sha, expected_size_bytes=sz)
    assert r2["status"] == "skipped_already_extracted"

    # Wrong SHA-256 fails loudly
    with pytest.raises(ValueError, match="SHA-256"):
        safe_extract_zip(good_zip, tmp_path / "out_bad_sha", expected_sha256="0" * 64)

    # Zip Slip entry fails before extracting any bytes
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../outside_escape.txt", b"pwned")
    with pytest.raises(ValueError, match="Zip Slip"):
        safe_extract_zip(evil_zip, tmp_path / "out_evil")
    assert not (tmp_path / "outside_escape.txt").exists()


def test_parse_isl_csltr_annotations_without_inventing_signers(tmp_path: Path) -> None:
    raw = tmp_path / "isl_csltr_raw"
    (raw / "Signer_02").mkdir(parents=True)
    (raw / "UnknownFolder").mkdir(parents=True)
    v1 = raw / "Signer_02" / "clip_01.mp4"
    v2 = raw / "UnknownFolder" / "clip_02.mp4"
    v1.write_bytes(b"v1-bytes")
    v2.write_bytes(b"v2-bytes")

    (raw / "annotations.csv").write_text(
        "FilePath,Sentence,Gloss,Signer\n"
        "Signer_02/clip_01.mp4,I have chest pain,I CHEST PAIN,SIGNER_02\n"
        "UnknownFolder/clip_02.mp4,I have fever,I FEVER,\n",
        encoding="utf-8",
    )

    entries = parse_isl_csltr_annotations(raw)
    assert len(entries) == 2
    by_name = {Path(str(e["video_path"])).name: e for e in entries}
    assert by_name["clip_01.mp4"]["signer_id"] == "SIGNER_02"
    assert by_name["clip_01.mp4"]["canonical_annotation"] == ["I", "CHEST", "PAIN"]
    assert by_name["clip_01.mp4"]["granularity"] == "continuous"
    # Missing signer must remain None rather than being fabricated
    assert by_name["clip_02.mp4"]["signer_id"] is None
    assert by_name["clip_02.mp4"]["canonical_annotation"] == ["I", "FEVER"]


def test_unified_manifest_held_out_leakage_and_workspace_manifest(tmp_path: Path) -> None:
    f_a = tmp_path / "a.mp4"
    f_b = tmp_path / "b_dup.mp4"
    f_a.write_bytes(b"same-video-bytes")
    f_b.write_bytes(b"same-video-bytes")

    manifest = build_unified_dataset_manifest(
        [
            {
                "recording_id": "rec_1",
                "dataset_source": "include",
                "granularity": "isolated",
                "split": "train",
                "signer_id": None,
                "video_path": str(f_a),
            },
            {
                "recording_id": "rec_2",
                "dataset_source": "isl_csltr",
                "granularity": "continuous",
                "split": "test",
                "signer_id": "SIGNER_01",
                "video_path": str(f_b),
            },
        ],
        held_out_test_paths={str(f_a)},
    )
    assert manifest["summary"]["isolated_records"] == 1
    assert manifest["summary"]["continuous_records"] == 1
    assert manifest["summary"]["duplicate_content_groups"] == 1
    assert manifest["summary"]["held_out_leakage_count"] == 1

    ws_manifest = generate_manifest_from_workspace()
    assert ws_manifest["summary"]["total_records"] == 15
    assert ws_manifest["summary"]["held_out_leakage_count"] == 0
    assert Path("ISL_DATASET_MANIFEST.json").is_file()
    saved = json.loads(Path("ISL_DATASET_MANIFEST.json").read_text(encoding="utf-8"))
    assert saved["summary"]["total_records"] == 15
    assert saved["summary"]["isolated_records"] == 15
    assert saved["summary"]["continuous_records"] == 0


def test_select_clinical_train_val_excludes_test_and_mismatches(tmp_path: Path) -> None:
    paths_dir = tmp_path / "include" / "metadata" / "github" / "train_test_paths"
    paths_dir.mkdir(parents=True)
    (paths_dir / "include_train.txt").write_text(
        "Jobs/87.Doctor/MVI_0001.MOV\n"
        "Jobs/88.Patient/MVI_0002.MOV\n"
        "Adjectives/88.cold/MVI_0003.MOV\n"
        "Adjectives/23.high/MVI_0004.MOV\n",
        encoding="utf-8",
    )
    (paths_dir / "include_val.txt").write_text(
        "Places/30.Hospital/MVI_0005.MOV\n",
        encoding="utf-8",
    )
    (paths_dir / "include_test.txt").write_text(
        "Jobs/87.Doctor/MVI_9999.MOV\n"
        "Electronics/60. Radio/MVI_9120.MP4\n",
        encoding="utf-8",
    )

    cov_path = Path("clinical_vocabulary_coverage.json")
    strict_hits = select_clinical_train_val_paths(tmp_path, cov_path, include_needs_verification=False)
    strict_paths = {h["relative_path"] for h in strict_hits}
    assert strict_paths == {
        "Jobs/87.Doctor/MVI_0001.MOV",
        "Places/30.Hospital/MVI_0005.MOV",
    }

    opt_hits = select_clinical_train_val_paths(tmp_path, cov_path, include_needs_verification=True)
    opt_paths = {h["relative_path"] for h in opt_hits}
    assert "Jobs/88.Patient/MVI_0002.MOV" in opt_paths
    # Semantic mismatches and held-out test entries remain excluded always
    assert "Adjectives/88.cold/MVI_0003.MOV" not in opt_paths
    assert "Jobs/87.Doctor/MVI_9999.MOV" not in opt_paths

"""Typed schemas for dataset inventory, quality audits, splits, and Phase 3 storage."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class DatasetSampleRecord(BaseModel):
    """Unified metadata record for a single sign sample across ISL datasets."""

    sample_id: str
    dataset: Literal["include", "include50", "isl_csltr", "clinical_eval"]
    split: Literal["train", "val", "test", "unassigned", "held_out_eval"]
    relative_path: str
    label: str
    parent_category: str | None = None
    gloss_sequence: list[str] = Field(default_factory=list)
    signer_id: str | None = None
    file_exists: bool = False
    file_size_bytes: int | None = None
    duration_sec: float | None = None
    fps: float | None = None
    frame_count: int | None = None
    sha256: str | None = None


class LeakageReport(BaseModel):
    """Results of cross-split duplicate and signer-overlap checks."""

    dataset: str
    internal_duplicate_paths: int = 0
    conflicting_label_paths: int = 0
    train_val_path_overlap: int = 0
    train_test_path_overlap: int = 0
    val_test_path_overlap: int = 0
    signer_metadata_available: bool = False
    train_test_signer_overlap: int | None = None
    held_out_clinical_overlap: int = 0
    passed: bool = True
    notes: list[str] = Field(default_factory=list)


class ClassDistributionSummary(BaseModel):
    num_classes: int
    total_samples: int
    min_samples_per_class: int
    max_samples_per_class: int
    mean_samples_per_class: float
    imbalance_ratio: float
    bottom_5_classes: dict[str, int] = Field(default_factory=dict)
    top_5_classes: dict[str, int] = Field(default_factory=dict)


class DatasetAuditSummary(BaseModel):
    dataset: str
    source_url: str
    license_id: str
    metadata_present: bool
    raw_videos_present: bool
    raw_video_count_on_disk: int = 0
    metadata_sample_count: int = 0
    split_counts: dict[str, int] = Field(default_factory=dict)
    class_distribution: ClassDistributionSummary | None = None
    signer_count: int | None = None
    leakage: LeakageReport | None = None
    warnings: list[str] = Field(default_factory=list)
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClinicalPhraseSpec(BaseModel):
    """Definition of one held-out multi-sign clinical phrase for evaluation only."""

    phrase_id: str
    category: str
    clinical_english: str
    isl_gloss_sequence: list[str] = Field(min_length=3, max_length=5)
    expected_non_manual_cues: list[str] = Field(default_factory=list)
    notes: str = ""
    recordings_collected: int = 0

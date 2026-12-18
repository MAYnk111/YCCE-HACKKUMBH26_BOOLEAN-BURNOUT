"""Signer-independent splitting and cross-split leakage detection."""

from __future__ import annotations

from collections import defaultdict

from cedalion.data.schemas import DatasetSampleRecord, LeakageReport


def check_leakage(
    dataset_name: str,
    records: list[DatasetSampleRecord],
    *,
    held_out_paths: set[str] | None = None,
) -> LeakageReport:
    """Detect path duplicates, conflicting labels, split overlaps, and signer leakage."""
    split_paths: dict[str, set[str]] = defaultdict(set)
    split_signers: dict[str, set[str]] = defaultdict(set)
    path_to_labels: dict[str, set[str]] = defaultdict(set)
    path_occurrences: dict[str, int] = defaultdict(int)

    for rec in records:
        norm_path = rec.relative_path.replace("\\", "/")
        split_paths[rec.split].add(norm_path)
        path_to_labels[norm_path].add(rec.label)
        path_occurrences[norm_path] += 1
        if rec.signer_id:
            split_signers[rec.split].add(rec.signer_id)

    internal_dups = sum(1 for count in path_occurrences.values() if count > 1)
    conflicting = sum(1 for labels in path_to_labels.values() if len(labels) > 1)

    train_val = len(split_paths["train"] & split_paths["val"])
    train_test = len(split_paths["train"] & split_paths["test"])
    val_test = len(split_paths["val"] & split_paths["test"])

    signer_avail = any(len(s) > 0 for s in split_signers.values())
    signer_overlap = (
        len(split_signers["train"] & split_signers["test"])
        if signer_avail
        else None
    )

    held_out_overlap = (
        len((split_paths["train"] | split_paths["val"]) & held_out_paths)
        if held_out_paths
        else 0
    )

    notes: list[str] = []
    if internal_dups > 0:
        notes.append(f"Found {internal_dups} duplicate relative_path entries.")
    if conflicting > 0:
        notes.append(f"Found {conflicting} paths mapped to multiple conflicting labels.")
    if train_test > 0 or train_val > 0 or val_test > 0:
        notes.append(
            f"Cross-split path overlap detected (train-val={train_val}, train-test={train_test}, val-test={val_test})."
        )
    if not signer_avail:
        notes.append(
            "Signer metadata is unavailable in this dataset release; signer-independent split cannot be guaranteed from metadata alone."
        )
    elif signer_overlap and signer_overlap > 0:
        notes.append(f"Signer leakage detected: {signer_overlap} signer(s) appear in both train and test.")

    passed = (
        internal_dups == 0
        and conflicting == 0
        and train_val == 0
        and train_test == 0
        and val_test == 0
        and held_out_overlap == 0
        and (signer_overlap is None or signer_overlap == 0)
    )

    return LeakageReport(
        dataset=dataset_name,
        internal_duplicate_paths=internal_dups,
        conflicting_label_paths=conflicting,
        train_val_path_overlap=train_val,
        train_test_path_overlap=train_test,
        val_test_path_overlap=val_test,
        signer_metadata_available=signer_avail,
        train_test_signer_overlap=signer_overlap,
        held_out_clinical_overlap=held_out_overlap,
        passed=passed,
        notes=notes,
    )


def build_signer_independent_splits(
    records: list[DatasetSampleRecord],
    *,
    val_ratio: float = 0.15,
    test_ratio: float = 0.20,
) -> list[DatasetSampleRecord]:
    """Assign deterministic signer-grouped train/val/test splits when signer_id is present."""
    if not records:
        return []
    missing_signer = [r for r in records if not r.signer_id]
    if missing_signer:
        raise ValueError("All records must have signer_id for signer-independent splitting.")

    signers = sorted({r.signer_id for r in records if r.signer_id is not None})
    if len(signers) < 3:
        raise ValueError("At least 3 distinct signers are required for train/val/test splits.")

    n_test = max(1, round(len(signers) * test_ratio))
    n_val = max(1, round(len(signers) * val_ratio))
    if n_test + n_val >= len(signers):
        n_test = 1
        n_val = 1

    test_signers = set(signers[-n_test:])
    val_signers = set(signers[-(n_test + n_val) : -n_test])

    assigned: list[DatasetSampleRecord] = []
    for rec in records:
        if rec.signer_id in test_signers:
            new_split = "test"
        elif rec.signer_id in val_signers:
            new_split = "val"
        else:
            new_split = "train"
        assigned.append(rec.model_copy(update={"split": new_split}))
    return assigned


def detect_content_duplicates(file_paths: list[Path]) -> dict[str, list[str]]:
    """Detect exact byte-identical duplicate files across candidate dataset paths via SHA-256."""
    import hashlib

    by_hash: dict[str, list[str]] = defaultdict(list)
    for path in file_paths:
        if not path.is_file():
            continue
        h = hashlib.sha256()
        with path.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                h.update(chunk)
        by_hash[h.hexdigest()].append(str(path))
    return {digest: paths for digest, paths in by_hash.items() if len(paths) > 1}

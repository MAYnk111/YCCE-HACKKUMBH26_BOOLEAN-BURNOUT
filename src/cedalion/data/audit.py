"""Streaming dataset quality auditing and vocabulary comparison utilities."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

from cedalion.data.schemas import ClassDistributionSummary, DatasetSampleRecord


def compute_class_distribution(records: list[DatasetSampleRecord]) -> ClassDistributionSummary | None:
    """Compute class counts and imbalance statistics without loading raw videos."""
    if not records:
        return None
    counts = Counter(r.label for r in records)
    sorted_asc = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]))
    sorted_desc = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    min_c = sorted_asc[0][1]
    max_c = sorted_desc[0][1]
    total = len(records)
    return ClassDistributionSummary(
        num_classes=len(counts),
        total_samples=total,
        min_samples_per_class=min_c,
        max_samples_per_class=max_c,
        mean_samples_per_class=round(total / len(counts), 2),
        imbalance_ratio=round(max_c / max(min_c, 1), 2),
        bottom_5_classes=dict(sorted_asc[:5]),
        top_5_classes=dict(sorted_desc[:5]),
    )


def verify_file_checksum(file_path: Path, expected_hex: str, algorithm: str = "sha256") -> bool:
    """Stream file in 4 MB chunks to verify MD5 or SHA-256 checksum with minimal RAM."""
    h = hashlib.new(algorithm)
    with file_path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest().lower() == expected_hex.strip().lower()


def compute_vocabulary_overlap(
    vocab_a: set[str],
    vocab_b: set[str],
) -> dict[str, object]:
    """Compare normalized gloss/word vocabularies across datasets."""
    shared = sorted(vocab_a & vocab_b)
    only_a = sorted(vocab_a - vocab_b)
    only_b = sorted(vocab_b - vocab_a)
    return {
        "count_a": len(vocab_a),
        "count_b": len(vocab_b),
        "shared_count": len(shared),
        "jaccard": round(len(shared) / max(len(vocab_a | vocab_b), 1), 4),
        "shared_sample": shared[:30],
        "only_a_count": len(only_a),
        "only_b_count": len(only_b),
    }

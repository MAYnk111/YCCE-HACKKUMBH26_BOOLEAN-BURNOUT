"""Dataset loaders for INCLUDE, INCLUDE-50, ISL-CSLTR, and clinical eval manifests."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from cedalion.data.schemas import ClinicalPhraseSpec, DatasetSampleRecord


def normalize_include_label(raw_label: str) -> str:
    """Match AI4Bharat's label normalization: strip numeric prefixes/punctuation, lowercase alpha."""
    # e.g., "51. Good Morning" -> "goodmorning", "Second (Number)" -> "secondnumber"
    return "".join(ch for ch in raw_label if ch.isalpha()).lower()


def _parse_include_path(rel_path: str) -> tuple[str, str, str]:
    """Extract (parent_category, raw_label, normalized_label) from 'Category/NN. Label/MVI_XXXX.MOV'."""
    parts = rel_path.replace("\\", "/").split("/")
    parent = parts[0] if len(parts) >= 3 else "unknown"
    raw_label = parts[1] if len(parts) >= 3 else "unknown"
    return parent, raw_label, normalize_include_label(raw_label)


def load_include_github_splits(
    data_dir: Path,
    *,
    subset: str = "include",
    check_video_files: bool = False,
) -> list[DatasetSampleRecord]:
    """Load official GitHub train_test_paths for 'include' or 'include50'."""
    if subset not in {"include", "include50"}:
        raise ValueError("subset must be 'include' or 'include50'")

    paths_dir = data_dir / "include" / "metadata" / "github" / "train_test_paths"
    videos_dir = data_dir / "include" / "videos"
    records: list[DatasetSampleRecord] = []

    for split_name in ("train", "val", "test"):
        split_file = paths_dir / f"{subset}_{split_name}.txt"
        if not split_file.exists():
            continue
        with split_file.open("r", encoding="utf-8") as fh:
            for line in fh:
                rel_path = line.strip()
                if not rel_path:
                    continue
                parent, _, norm_label = _parse_include_path(rel_path)
                video_file = videos_dir / rel_path
                exists = video_file.is_file() if check_video_files else False
                size = video_file.stat().st_size if exists else None
                records.append(
                    DatasetSampleRecord(
                        sample_id=f"{subset}:{rel_path}",
                        dataset=subset,  # type: ignore[arg-type]
                        split=split_name,  # type: ignore[arg-type]
                        relative_path=rel_path,
                        label=norm_label,
                        parent_category=parent,
                        gloss_sequence=[norm_label.upper()],
                        signer_id=None,  # Official INCLUDE releases do not include signer IDs
                        file_exists=exists,
                        file_size_bytes=size,
                    )
                )
    return records


def load_include_huggingface_parquets(data_dir: Path) -> list[DatasetSampleRecord]:
    """Load Hugging Face ai4bharat/INCLUDE parquet splits for comparison/auditing."""
    hf_dir = data_dir / "include" / "metadata" / "huggingface"
    records: list[DatasetSampleRecord] = []
    for split_name in ("train", "val", "test"):
        parquet_path = hf_dir / f"{split_name}.parquet"
        if not parquet_path.exists():
            continue
        df = pd.read_parquet(parquet_path)
        for idx, row in df.iterrows():
            rel_path = str(row["video_path"])
            raw_label = str(row["label"])
            is_50 = bool(row["include_50"])
            norm_label = normalize_include_label(raw_label)
            records.append(
                DatasetSampleRecord(
                    sample_id=f"hf:{split_name}:{idx}",
                    dataset="include50" if is_50 else "include",
                    split=split_name,  # type: ignore[arg-type]
                    relative_path=rel_path,
                    label=norm_label,
                    parent_category=str(row["parent_label"]),
                    gloss_sequence=[norm_label.upper()],
                    signer_id=None,
                )
            )
    return records


def load_include_label_map(data_dir: Path, subset: str = "include") -> dict[str, int]:
    """Load official label_map_include.json or label_map_include50.json."""
    fname = "label_map_include50.json" if subset == "include50" else "label_map_include.json"
    path = data_dir / "include" / "metadata" / "github" / "label_maps" / fname
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def scan_isl_csltr_directory(data_dir: Path) -> list[DatasetSampleRecord]:
    """Scan extracted ISL-CSLTR corpus directory when manually downloaded and extracted.

    Expected layout under `data_dir/isl_csltr/raw/` contains video files and annotation CSV/XLSX.
    Returns empty list if raw corpus has not been downloaded yet.
    """
    raw_dir = data_dir / "isl_csltr" / "raw"
    if not raw_dir.exists():
        return []

    records: list[DatasetSampleRecord] = []
    video_exts = {".mp4", ".mov", ".avi", ".mkv"}
    signer_pattern = re.compile(r"(signer[_\-]?\d+|s\d+)", re.IGNORECASE)

    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in video_exts:
            continue
        rel = path.relative_to(raw_dir).as_posix()
        signer_match = signer_pattern.search(rel)
        signer_id = signer_match.group(1).lower() if signer_match else None
        sentence_label = path.parent.name
        records.append(
            DatasetSampleRecord(
                sample_id=f"isl_csltr:{rel}",
                dataset="isl_csltr",
                split="unassigned",
                relative_path=rel,
                label=sentence_label,
                gloss_sequence=[],
                signer_id=signer_id,
                file_exists=True,
                file_size_bytes=path.stat().st_size,
            )
        )
    return records


def load_clinical_eval_manifest(manifest_path: Path) -> list[ClinicalPhraseSpec]:
    """Load the held-out 15-phrase clinical vocabulary evaluation manifest."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [ClinicalPhraseSpec.model_validate(item) for item in data["phrases"]]

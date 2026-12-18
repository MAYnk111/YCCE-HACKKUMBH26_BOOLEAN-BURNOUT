"""Reproducible Phase 2 dataset audit producing DATASET_METADATA.json and CSV summaries."""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

from cedalion.data.audit import compute_class_distribution, compute_vocabulary_overlap
from cedalion.data.loaders import (
    load_clinical_eval_manifest,
    load_include_github_splits,
    load_include_huggingface_parquets,
    load_include_label_map,
    scan_isl_csltr_directory,
)
from cedalion.data.schemas import DatasetAuditSummary
from cedalion.data.splitting import check_leakage


def _write_class_csv(path: Path, counts: Counter[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["label", "sample_count"])
        for label, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            writer.writerow([label, count])


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Cedalion Phase 2 dataset quality & leakage audit.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
    )
    args = parser.parse_args()

    audits_dir = args.repo_root / "data" / "audits"
    audits_dir.mkdir(parents=True, exist_ok=True)

    # 1. INCLUDE (GitHub authoritative splits)
    inc_records = load_include_github_splits(args.data_dir, subset="include", check_video_files=True)
    inc_label_map = load_include_label_map(args.data_dir, subset="include")
    inc_leakage = check_leakage("include_github", inc_records)
    inc_dist = compute_class_distribution(inc_records)
    _write_class_csv(audits_dir / "include_class_counts.csv", Counter(r.label for r in inc_records))

    # 2. INCLUDE-50 (GitHub authoritative splits)
    inc50_records = load_include_github_splits(args.data_dir, subset="include50", check_video_files=True)
    inc50_label_map = load_include_label_map(args.data_dir, subset="include50")
    inc50_leakage = check_leakage("include50_github", inc50_records)
    inc50_dist = compute_class_distribution(inc50_records)
    _write_class_csv(audits_dir / "include50_class_counts.csv", Counter(r.label for r in inc50_records))

    # 3. Hugging Face mirror comparison (auditing known mirror issues)
    hf_records = load_include_huggingface_parquets(args.data_dir)
    hf_leakage = check_leakage("include_huggingface_mirror", hf_records)

    # 4. ISL-CSLTR
    csltr_records = scan_isl_csltr_directory(args.data_dir)
    mendeley_meta_path = args.data_dir / "isl_csltr" / "metadata" / "mendeley_dataset.json"
    mendeley_files_path = args.data_dir / "isl_csltr" / "metadata" / "mendeley_files.json"
    csltr_meta_present = mendeley_meta_path.exists() and mendeley_files_path.exists()
    csltr_zip_exists = (args.data_dir / "isl_csltr" / "zips" / "ISL_CSLRT_Corpus.zip").exists()

    # 5. Held-out clinical eval protocol
    clinical_manifest_path = args.repo_root / "data" / "clinical_eval" / "phrases_manifest.json"
    clinical_phrases = load_clinical_eval_manifest(clinical_manifest_path)
    clinical_vocab = {g.lower() for p in clinical_phrases for g in p.isl_gloss_sequence}
    inc_vocab = set(inc_label_map.keys())
    inc50_vocab = set(inc50_label_map.keys())

    summaries = [
        DatasetAuditSummary(
            dataset="AI4Bharat INCLUDE",
            source_url="https://zenodo.org/records/4010759",
            license_id="CC-BY-4.0 (code: MIT)",
            metadata_present=len(inc_records) > 0,
            raw_videos_present=any(r.file_exists for r in inc_records),
            raw_video_count_on_disk=sum(1 for r in inc_records if r.file_exists),
            metadata_sample_count=len(inc_records),
            split_counts=dict(Counter(r.split for r in inc_records)),
            class_distribution=inc_dist,
            signer_count=None,
            leakage=inc_leakage,
            warnings=[
                "Raw video zips on Zenodo total 52.85 GB across 44 zips; metadata/splits downloaded, raw videos pending full download.",
                "Official INCLUDE metadata lacks signer IDs; signer-independent splitting is not verifiable from filenames.",
            ],
        ),
        DatasetAuditSummary(
            dataset="AI4Bharat INCLUDE-50",
            source_url="https://github.com/AI4Bharat/INCLUDE",
            license_id="CC-BY-4.0 (code: MIT)",
            metadata_present=len(inc50_records) > 0,
            raw_videos_present=any(r.file_exists for r in inc50_records),
            raw_video_count_on_disk=sum(1 for r in inc50_records if r.file_exists),
            metadata_sample_count=len(inc50_records),
            split_counts=dict(Counter(r.split for r in inc50_records)),
            class_distribution=inc50_dist,
            signer_count=None,
            leakage=inc50_leakage,
            warnings=[
                "INCLUDE-50 shares underlying videos with INCLUDE; cross-dataset evaluation must not mix INCLUDE train with INCLUDE-50 test (133 train50/test_inc overlap).",
            ],
        ),
        DatasetAuditSummary(
            dataset="ISL-CSLTR",
            source_url="https://data.mendeley.com/datasets/kcmpdxky7p/1",
            license_id="CC-BY-4.0",
            metadata_present=csltr_meta_present,
            raw_videos_present=len(csltr_records) > 0,
            raw_video_count_on_disk=len(csltr_records),
            metadata_sample_count=len(csltr_records),
            split_counts=dict(Counter(r.split for r in csltr_records)),
            class_distribution=compute_class_distribution(csltr_records),
            signer_count=len({r.signer_id for r in csltr_records if r.signer_id}) if csltr_records else None,
            leakage=check_leakage("isl_csltr", csltr_records) if csltr_records else None,
            warnings=(
                []
                if csltr_zip_exists or csltr_records
                else [
                    "Mendeley direct download URL returns HTTP 403 due to Cloudflare browser challenge; manual browser download of ISL_CSLRT_Corpus.zip (8.91 GB) required."
                ]
            ),
        ),
        DatasetAuditSummary(
            dataset="Cedalion Clinical Vocabulary Evaluation Set",
            source_url="local:data/clinical_eval/phrases_manifest.json",
            license_id="Project-internal evaluation protocol",
            metadata_present=True,
            raw_videos_present=False,
            raw_video_count_on_disk=0,
            metadata_sample_count=len(clinical_phrases),
            split_counts={"held_out_eval": len(clinical_phrases)},
            signer_count=0,
            warnings=[
                "Protocol and 15 multi-sign phrase definitions created; independent signer video recordings have not been collected yet (0 recordings)."
            ],
        ),
    ]

    output = {
        "external_data_dir": str(args.data_dir),
        "datasets": [s.model_dump(mode="json") for s in summaries],
        "huggingface_mirror_audit": {
            "total_rows": len(hf_records),
            "leakage": hf_leakage.model_dump(mode="json"),
        },
        "vocabulary_overlap": {
            "clinical_vs_include": compute_vocabulary_overlap(clinical_vocab, inc_vocab),
            "clinical_vs_include50": compute_vocabulary_overlap(clinical_vocab, inc50_vocab),
            "include_vs_include50": compute_vocabulary_overlap(inc_vocab, inc50_vocab),
        },
    }

    out_path = args.repo_root / "DATASET_METADATA.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"Wrote audit metadata to {out_path} and CSVs to {audits_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

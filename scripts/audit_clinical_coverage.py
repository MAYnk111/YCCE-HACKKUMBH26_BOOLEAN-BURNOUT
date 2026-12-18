"""Generate clinical_vocabulary_coverage.json for Phase 4C.1 training readiness assessment."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cedalion.data.clinical_coverage import build_clinical_vocabulary_coverage


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit clinical vocabulary coverage across INCLUDE & Sign Kit.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    parser.add_argument("--signkit-dir", type=Path, default=Path("external/Sign-Kit"))
    parser.add_argument(
        "--phrases-manifest",
        type=Path,
        default=Path("data/clinical_eval/phrases_manifest.json"),
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=Path("clinical_vocabulary_coverage.json"),
    )
    args = parser.parse_args()

    report = build_clinical_vocabulary_coverage(
        data_dir=args.data_dir,
        signkit_dir=args.signkit_dir,
        phrases_manifest_path=args.phrases_manifest,
    )
    args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = {k: v for k, v in report.items() if k != "glossary_entries"}
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

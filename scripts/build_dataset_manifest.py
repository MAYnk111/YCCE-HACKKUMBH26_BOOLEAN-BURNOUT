"""Generate unified ISL_DATASET_MANIFEST.json from verified audits and any extracted local corpora."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cedalion.data.isl_csltr import generate_manifest_from_workspace


def main() -> int:
    parser = argparse.ArgumentParser(description="Build ISL_DATASET_MANIFEST.json from verified workspace audits.")
    parser.add_argument("--output", type=Path, default=Path("ISL_DATASET_MANIFEST.json"))
    args = parser.parse_args()

    manifest = generate_manifest_from_workspace()
    args.output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

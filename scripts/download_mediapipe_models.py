"""Download and verify MediaPipe HolisticLandmarker task bundle outside Git/OneDrive."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

HOLISTIC_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "holistic_landmarker/holistic_landmarker/float16/latest/holistic_landmarker.task"
)
HOLISTIC_MD5 = "dd9cb00e9d9933dac7988d8ce347ba7b"


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest().lower()


def main() -> int:
    parser = argparse.ArgumentParser(description="Download MediaPipe holistic_landmarker.task.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data")),
    )
    args = parser.parse_args()

    out_dir = args.data_dir / "models" / "mediapipe"
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / "holistic_landmarker.task"

    if dest.is_file() and md5_file(dest) == HOLISTIC_MD5:
        print(f"[VERIFIED] {dest} (md5={HOLISTIC_MD5})")
        return 0

    print(f"[DOWNLOAD] {HOLISTIC_URL} -> {dest}")
    subprocess.run(["curl.exe", "-L", "-o", str(dest), HOLISTIC_URL], check=True)
    actual = md5_file(dest)
    if actual != HOLISTIC_MD5:
        print(f"[ERROR] MD5 mismatch: got {actual}, expected {HOLISTIC_MD5}", file=sys.stderr)
        return 1
    print(f"[VERIFIED] {dest} (md5={actual})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

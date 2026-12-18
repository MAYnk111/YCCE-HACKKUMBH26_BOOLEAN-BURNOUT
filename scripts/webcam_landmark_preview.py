"""Webcam / video / synthetic streaming landmark extraction & feature latency smoke test."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from cedalion.vision.extractor import MediaPipeHolisticExtractor, assess_frame_quality
from cedalion.vision.pipeline import StreamingFeatureBuffer


def main() -> int:
    parser = argparse.ArgumentParser(description="Test live webcam or synthetic streaming landmark extraction.")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--video", type=Path, default=None, help="Optional video file instead of live webcam.")
    parser.add_argument("--synthetic-frames", type=int, default=0, help="Run N synthetic frames if no camera.")
    parser.add_argument("--max-frames", type=int, default=75)
    parser.add_argument(
        "--model-path",
        type=Path,
        default=Path(os.environ.get("CEDALION_DATA_DIR", r"C:\Users\ADMIN\cedalion_data"))
        / "models"
        / "mediapipe"
        / "holistic_landmarker.task",
    )
    args = parser.parse_args()

    buffer = StreamingFeatureBuffer(max_frames=300, include_velocity=True)

    if args.synthetic_frames > 0:
        with MediaPipeHolisticExtractor(args.model_path, video_mode=True) as extractor:
            t0 = time.perf_counter()
            for idx in range(args.synthetic_frames):
                frame = np.full((240, 320, 3), 120, dtype=np.uint8)
                cv2.circle(frame, (160, 80), 25, (210, 180, 160), -1)
                _ = assess_frame_quality(frame)
                lm = extractor.process_bgr_frame(frame, frame_index=idx, timestamp_ms=idx * 40)
                buffer.push(lm)
            feats, mask = buffer.build_features()
            elapsed = time.perf_counter() - t0
        print(
            f"Synthetic stream OK: frames={args.synthetic_frames}, elapsed={elapsed:.3f}s, "
            f"ms/frame={elapsed * 1000 / args.synthetic_frames:.2f}, features_shape={feats.shape}, mask_shape={mask.shape}"
        )
        return 0

    cap = cv2.VideoCapture(str(args.video) if args.video else args.camera_index)
    if not cap.isOpened():
        print("No webcam/video source available to open.", file=sys.stderr)
        return 2

    with MediaPipeHolisticExtractor(args.model_path, video_mode=True) as extractor:
        t0 = time.perf_counter()
        count = 0
        try:
            while count < args.max_frames:
                ret, frame = cap.read()
                if not ret or frame is None:
                    break
                lm = extractor.process_bgr_frame(frame, frame_index=count, timestamp_ms=count * 40)
                buffer.push(lm)
                count += 1
        finally:
            cap.release()
        feats, mask = buffer.build_features()
        elapsed = time.perf_counter() - t0
    print(
        f"Stream OK: frames={count}, elapsed={elapsed:.3f}s, "
        f"features_shape={feats.shape}, mask_shape={mask.shape}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

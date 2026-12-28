"""Manual testing CLI for the isolated-sign sign_ds CedalionCTCTransformer checkpoint.

Modes:
  dataset  -- step through all 78 videos (or --auto for full summary across all 24 keywords)
  single   -- test a single video index from cedalion_dataset_manifest_corrected.csv
  webcam   -- live webcam test using MediaPipe Holistic (SPACE to record/stop, q to quit)
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import cv2
import numpy as np
import torch

from cedalion.ml.models import CedalionCTCTransformer, ModelConfig
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence

DS_ROOT = Path(r"C:\Users\ADMIN\OneDrive\Desktop\sign_ds\sign_ds")
CORR_CSV = DS_ROOT / "cedalion_dataset_manifest_corrected.csv"
FEAT_DIR = Path(r"C:\Users\ADMIN\cedalion_data\sign_ds\features")
CKPT_PATH = Path(r"C:\Users\ADMIN\cedalion_data\sign_ds\checkpoints\sign_ds_isolated_p1_to_p2.pt")
MEDIAPIPE_TASK = Path(r"C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task")


def load_sign_ds_model(ckpt_path: Path, device: str):
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")
    ckpt = torch.load(ckpt_path, map_location=device, weights_only=False)
    cfg = ModelConfig.from_dict(ckpt["config"])
    labels: list[str] = list(ckpt["labels"])
    model = CedalionCTCTransformer(cfg).to(device).eval()
    model.load_state_dict(ckpt["model_state_dict"])
    return model, labels, cfg


@torch.no_grad()
def predict_features(
    model: CedalionCTCTransformer,
    feats: np.ndarray,
    labels: list[str],
    device: str,
    threshold: float,
) -> tuple[str, float, bool]:
    x = torch.from_numpy(feats.astype(np.float32)).unsqueeze(0).to(device)
    lens = torch.tensor([feats.shape[0]], dtype=torch.long, device=device)
    probs = torch.softmax(model(x, lens)["isolated_logits"][0], dim=-1)
    conf, pred_id = torch.max(probs, dim=-1)
    c = float(conf.item())
    lbl = labels[int(pred_id.item())]
    uncertain = c < threshold
    return (lbl, c, uncertain)


def load_manifest_rows() -> list[dict]:
    with open(CORR_CSV, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def run_dataset_mode(
    model: CedalionCTCTransformer,
    labels: list[str],
    device: str,
    threshold: float,
    auto: bool,
    single_idx: int | None = None,
) -> None:
    rows = load_manifest_rows()
    indices = [single_idx] if single_idx is not None else list(range(len(rows)))
    correct = 0
    uncertain_count = 0
    tested = 0

    for idx in indices:
        if idx < 0 or idx >= len(rows):
            print(f"Invalid index {idx} (valid 0..{len(rows) - 1})")
            continue
        r = rows[idx]
        fp = FEAT_DIR / f"sign_ds_{idx:03d}.npy"
        if not fp.is_file():
            print(f"[{idx:02d}] MISSING FEATURES: {r['filename']}")
            continue
        feats = np.load(fp).astype(np.float32)
        pred, conf, is_uncertain = predict_features(model, feats, labels, device, threshold)
        true_lbl = r["label"].strip().lower()
        is_ok = (not is_uncertain) and (pred == true_lbl)
        tested += 1
        correct += int(is_ok)
        uncertain_count += int(is_uncertain)
        display_pred = "Uncertain — please repeat" if is_uncertain else pred
        status = "CORRECT" if is_ok else ("UNCERTAIN" if is_uncertain else "INCORRECT")
        print(
            f"[{idx:02d}/{len(rows)}] {r['filename']:<24} | true={true_lbl:<13} | "
            f"pred={display_pred:<26} | conf={conf:.3f} | {status}"
        )
        if not auto and single_idx is None:
            ans = input("Press ENTER for next video (or 'q' to quit): ").strip().lower()
            if ans == "q":
                break

    acc = (correct / tested * 100.0) if tested else 0.0
    print(f"\nSummary: tested={tested}, correct={correct}, uncertain={uncertain_count}, accuracy={acc:.2f}%")


def run_webcam_mode(
    model: CedalionCTCTransformer,
    labels: list[str],
    device: str,
    threshold: float,
) -> None:
    extractor = MediaPipeHolisticExtractor(model_path=MEDIAPIPE_TASK)
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("Could not open webcam (device 0).")
    recording = False
    frames = []
    fi = 0
    print("Webcam ready. Press SPACE to start/stop recording a sign, 'q' to quit.")
    try:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            label_text = "REC: Press SPACE to stop & predict" if recording else "IDLE: Press SPACE to record sign"
            cv2.putText(bgr, label_text, (16, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 120) if recording else (255, 255, 255), 2)
            cv2.imshow("Cedalion sign_ds Manual Tester", bgr)
            if recording:
                frames.append(extractor.process_bgr_frame(bgr, timestamp_ms=fi * 40, frame_index=fi))
                fi += 1
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord(" "):
                if not recording:
                    recording = True
                    frames = []
                    fi = 0
                    print("Recording started...")
                else:
                    recording = False
                    if len(frames) >= 4:
                        raw_seq = frames_to_raw_sequence(frames)
                        feats, _ = build_temporal_features(raw_seq, include_velocity=True)
                        pred, conf, is_uncertain = predict_features(model, feats, labels, device, threshold)
                        if is_uncertain:
                            print(f"Result: Uncertain — please repeat (top={pred}, conf={conf:.3f})")
                        else:
                            print(f"Result: {pred} (conf={conf:.3f})")
                    else:
                        print("Too few frames recorded; try again.")
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["dataset", "single", "webcam"], default="dataset")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--threshold", type=float, default=0.45)
    p.add_argument("--auto", action="store_true")
    p.add_argument("--checkpoint", type=Path, default=CKPT_PATH)
    args = p.parse_args()

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    mdl, lbls, _ = load_sign_ds_model(args.checkpoint, dev)
    print(f"Loaded {args.checkpoint.name} ({len(lbls)} keywords) on {dev} | threshold={args.threshold}")

    if args.mode == "dataset":
        run_dataset_mode(mdl, lbls, dev, args.threshold, auto=args.auto)
    elif args.mode == "single":
        run_dataset_mode(mdl, lbls, dev, args.threshold, auto=True, single_idx=args.index)
    elif args.mode == "webcam":
        run_webcam_mode(mdl, lbls, dev, args.threshold)

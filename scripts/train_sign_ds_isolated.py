"""Validate sign_ds, extract MediaPipe (T,654) features, and train isolated-sign CedalionCTCTransformer."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from cedalion.ml.models import CedalionCTCTransformer, ModelConfig
from cedalion.vision.extractor import MediaPipeHolisticExtractor
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence

DS_ROOT = Path(r"C:\Users\ADMIN\OneDrive\Desktop\sign_ds\sign_ds")
ORIG_CSV = DS_ROOT / "cedalion_dataset_manifest.csv"
BAK_CSV = DS_ROOT / "cedalion_dataset_manifest_backup.csv"
CORR_CSV = DS_ROOT / "cedalion_dataset_manifest_corrected.csv"
OUT_ROOT = Path(r"C:\Users\ADMIN\cedalion_data\sign_ds")
FEAT_DIR = OUT_ROOT / "features"
CKPT_DIR = OUT_ROOT / "checkpoints"
MEDIAPIPE_TASK = Path(r"C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task")


def stage_validate() -> list[dict]:
    if not BAK_CSV.is_file():
        shutil.copy2(ORIG_CSV, BAK_CSV)
    rows: list[dict] = []
    issues: list[str] = []
    seen_paths: set[str] = set()
    missing = unreadable = dups = 0
    label_counts: dict[str, int] = {}
    person_counts: dict[str, int] = {}
    hand_counts: dict[str, int] = {}
    res_counts: dict[str, int] = {}

    with open(ORIG_CSV, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or []) + [
            "exists",
            "readable",
            "width",
            "height",
            "fps",
            "frame_count",
            "duration_sec",
        ]
        for idx, row in enumerate(reader, start=1):
            rel = row["relative_path"]
            fp = DS_ROOT / rel
            if rel in seen_paths:
                dups += 1
                issues.append(f"Row {idx}: Duplicate path {rel}")
            seen_paths.add(rel)

            exists = fp.is_file()
            readable = False
            w = h = frames = 0
            fps = dur = 0.0
            if not exists:
                missing += 1
                issues.append(f"Row {idx}: Missing file {rel}")
            else:
                cap = cv2.VideoCapture(str(fp))
                readable = cap.isOpened()
                if readable:
                    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    fps = round(float(cap.get(cv2.CAP_PROP_FPS) or 0.0), 2)
                    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    dur = round((frames / fps) if fps > 0 else 0.0, 3)
                    rk = f"{w}x{h}"
                    res_counts[rk] = res_counts.get(rk, 0) + 1
                else:
                    unreadable += 1
                    issues.append(f"Row {idx}: Unreadable video {rel}")
                cap.release()

            if row["review_status"] == "check":
                row["review_status"] = "needs_manual_review"
                note = row.get("notes", "")
                issues.append(f"Row {idx}: {rel} -> needs_manual_review ({note})")

            lbl = row["label"].strip().lower()
            pid = row["person_id"].strip()
            hnd = row["hand"].strip().lower()
            label_counts[lbl] = label_counts.get(lbl, 0) + 1
            person_counts[pid] = person_counts.get(pid, 0) + 1
            hand_counts[hnd] = hand_counts.get(hnd, 0) + 1

            row.update(
                {
                    "exists": exists,
                    "readable": readable,
                    "width": w,
                    "height": h,
                    "fps": fps,
                    "frame_count": frames,
                    "duration_sec": dur,
                }
            )
            rows.append(row)

    with open(CORR_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "total_rows": len(rows),
        "unique_labels": len(label_counts),
        "missing": missing,
        "unreadable": unreadable,
        "duplicates": dups,
        "person_counts": person_counts,
        "hand_counts": hand_counts,
        "resolutions": res_counts,
        "issues": issues,
        "underrepresented_classes_lt_4": sorted([k for k, v in label_counts.items() if v < 4]),
    }
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    (OUT_ROOT / "validation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8-sig")
    print("VALIDATION:", json.dumps(summary, indent=2))
    return rows


def stage_extract() -> None:
    FEAT_DIR.mkdir(parents=True, exist_ok=True)
    with open(CORR_CSV, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    extractor = MediaPipeHolisticExtractor(model_path=MEDIAPIPE_TASK)
    done = skipped = 0
    for idx, r in enumerate(rows):
        out_fp = FEAT_DIR / f"sign_ds_{idx:03d}.npy"
        if out_fp.is_file():
            skipped += 1
            continue
        vp = DS_ROOT / r["relative_path"]
        cap = cv2.VideoCapture(str(vp))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        frames = []
        fi = 0
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            ts_ms = int(round(fi * 1000.0 / max(1.0, fps)))
            frames.append(extractor.process_bgr_frame(bgr, timestamp_ms=ts_ms, frame_index=fi))
            fi += 1
        cap.release()
        raw_seq = frames_to_raw_sequence(frames)
        feats, _ = build_temporal_features(raw_seq, include_velocity=True)
        np.save(out_fp, feats.astype(np.float32))
        done += 1
        if done % 15 == 0 or done == len(rows) - skipped:
            print(f"[{done + skipped}/{len(rows)}] {r['filename']} -> shape={feats.shape} nan={np.isnan(feats).any()}", flush=True)
    print(f"Extraction done: newly_extracted={done}, skipped={skipped}")


class SignDSDataset(Dataset):
    def __init__(self, items: list[tuple[Path, int, dict]]) -> None:
        self.items = items

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int):
        fp, label_id, meta = self.items[idx]
        arr = np.load(fp).astype(np.float32)
        return torch.from_numpy(arr), label_id, meta


def collate_iso(batch):
    max_t = max(x[0].shape[0] for x in batch)
    bsz = len(batch)
    x_pad = torch.zeros((bsz, max_t, 654), dtype=torch.float32)
    lens = torch.zeros(bsz, dtype=torch.long)
    ys = torch.zeros(bsz, dtype=torch.long)
    metas = []
    for i, (feats, y, m) in enumerate(batch):
        t = feats.shape[0]
        x_pad[i, :t] = feats
        lens[i] = t
        ys[i] = y
        metas.append(m)
    return x_pad, lens, ys, metas


def stage_train(epochs: int = 35) -> None:
    torch.manual_seed(42)
    np.random.seed(42)
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    with open(CORR_CSV, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    labels = sorted({r["label"].strip().lower() for r in rows})
    label_to_id = {l: i for i, l in enumerate(labels)}

    # Person-aware split: train on person_01, eval on person_02
    train_items, test_items = [], []
    for idx, r in enumerate(rows):
        fp = FEAT_DIR / f"sign_ds_{idx:03d}.npy"
        if not fp.is_file():
            continue
        arr = np.load(fp)
        if arr.ndim != 2 or arr.shape[1] != 654 or arr.shape[0] < 4:
            continue
        lid = label_to_id[r["label"].strip().lower()]
        if r["person_id"].strip() == "person_01":
            train_items.append((fp, lid, r))
        else:
            test_items.append((fp, lid, r))

    print(f"Person-aware split: train(person_01)={len(train_items)}, test(person_02)={len(test_items)}, classes={len(labels)}")
    train_loader = DataLoader(SignDSDataset(train_items), batch_size=8, shuffle=True, collate_fn=collate_iso)
    test_loader = DataLoader(SignDSDataset(test_items), batch_size=1, shuffle=False, collate_fn=collate_iso)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    cfg = ModelConfig(
        arch="transformer",
        input_dim=654,
        num_classes=len(labels),
        d_model=128,
        nhead=4,
        num_layers=2,
        dim_feedforward=256,
        dropout=0.2,
        temporal_subsample=2,
    )
    model = CedalionCTCTransformer(cfg).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.CrossEntropyLoss()

    t0 = time.perf_counter()
    for ep in range(1, epochs + 1):
        model.train()
        tr_loss = 0.0
        for x, lens, y, _ in train_loader:
            x, lens, y = x.to(device), lens.to(device), y.to(device)
            opt.zero_grad()
            out = model(x, lens)
            loss = loss_fn(out["isolated_logits"], y)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tr_loss += float(loss.item())
        tr_loss /= max(1, len(train_loader))
        if ep in (1, 10, 20, epochs):
            print(f"Epoch {ep:02d}/{epochs} | train_loss={tr_loss:.4f}", flush=True)

    train_s = round(time.perf_counter() - t0, 2)
    model.eval()
    correct = 0
    examples = []
    with torch.no_grad():
        for x, lens, y, metas in test_loader:
            x, lens = x.to(device), lens.to(device)
            probs = torch.softmax(model(x, lens)["isolated_logits"][0], dim=-1)
            conf, pred_id = torch.max(probs, dim=-1)
            is_ok = int(pred_id.item()) == int(y.item())
            correct += int(is_ok)
            if len(examples) < 10:
                examples.append(
                    {
                        "filename": metas[0]["filename"],
                        "true_label": labels[int(y.item())],
                        "pred_label": labels[int(pred_id.item())],
                        "confidence": round(float(conf.item()), 4),
                        "correct": bool(is_ok),
                    }
                )

    acc = round(correct / max(1, len(test_items)), 4)
    ckpt_path = CKPT_DIR / "sign_ds_isolated_p1_to_p2.pt"
    torch.save({"model_state_dict": model.state_dict(), "config": cfg.to_dict(), "labels": labels}, ckpt_path)
    summary = {
        "split": "person_01 -> person_02 (2 signers only; signer-independent generalization NOT established)",
        "train_count": len(train_items),
        "test_count": len(test_items),
        "num_classes": len(labels),
        "train_time_sec": train_s,
        "test_accuracy": acc,
        "correct": f"{correct}/{len(test_items)}",
        "checkpoint": str(ckpt_path),
        "examples": examples,
    }
    (OUT_ROOT / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8-sig")
    print("SIGN_DS SUMMARY:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stage", choices=["validate", "extract", "train"], required=True)
    p.add_argument("--epochs", type=int, default=35)
    a = p.parse_args()
    if a.stage == "validate":
        stage_validate()
    elif a.stage == "extract":
        stage_extract()
    elif a.stage == "train":
        stage_train(epochs=a.epochs)

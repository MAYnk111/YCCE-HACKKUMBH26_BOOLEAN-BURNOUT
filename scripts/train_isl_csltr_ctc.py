"""Resumable ISL-CSLTR MediaPipe (T, 654) feature extraction, CTC training, and evaluation."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset

from cedalion.ml.decoder import decode_ctc_with_timestamps
from cedalion.ml.metrics import compute_gloss_error_rate
from cedalion.ml.models import CedalionCTCTransformer, ModelConfig
from cedalion.ml.trainer import EarlyStopping, save_checkpoint
from cedalion.ml.vocabulary import BLANK_ID, SignVocabulary
from cedalion.vision.features import build_temporal_features, frames_to_raw_sequence
from cedalion.vision.extractor import MediaPipeHolisticExtractor

ROOT = Path(r"C:\Users\ADMIN\cedalion_data\isl_csltr")
RAW_DIR = ROOT / "raw"
CORPUS_DIR = RAW_DIR / "ISL_CSLRT_Corpus"
TRAIN_DIR = ROOT / "training"
FEAT_DIR = TRAIN_DIR / "features"
CKPT_DIR = TRAIN_DIR / "checkpoints"
MEDIAPIPE_TASK = Path(r"C:\Users\ADMIN\cedalion_data\models\mediapipe\holistic_landmarker.task")


def build_manifest() -> dict:
    FEAT_DIR.mkdir(parents=True, exist_ok=True)
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = TRAIN_DIR / "manifest.json"
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    gloss_df = pd.read_csv(
        CORPUS_DIR / "corpus_csv_files" / "ISL Corpus sign glosses.csv"
    ).dropna(subset=["Sentence", "SIGN GLOSSES"])
    sent_to_gloss = {
        str(r["Sentence"]).strip().lower(): [t for t in str(r["SIGN GLOSSES"]).strip().upper().split() if t]
        for _, r in gloss_df.iterrows()
    }

    details_df = pd.read_excel(
        CORPUS_DIR / "corpus_csv_files" / "ISL_CSLRT_Corpus details.xlsx",
        sheet_name="Sheet1",
    )
    records = []
    excluded = []
    for idx, row in details_df.iterrows():
        sent = str(row["Sentences"]).strip().lower()
        rel = str(row["File location"]).strip()
        vp = RAW_DIR / rel
        if not vp.is_file():
            excluded.append({"idx": int(idx), "path": rel, "reason": "missing_file"})
            continue
        if sent not in sent_to_gloss or not sent_to_gloss[sent]:
            excluded.append({"idx": int(idx), "path": rel, "reason": "missing_gloss_annotation"})
            continue
        records.append(
            {
                "sample_id": f"isl_csltr_{idx:04d}",
                "video_path": str(vp),
                "rel_path": rel,
                "sentence": sent,
                "glosses": sent_to_gloss[sent],
                "feature_path": str(FEAT_DIR / f"isl_csltr_{idx:04d}.npy"),
            }
        )

    rng = np.random.default_rng(42)
    by_sent: dict[str, list[dict]] = {}
    for r in records:
        by_sent.setdefault(r["sentence"], []).append(r)
    for _, items in by_sent.items():
        perm = rng.permutation(len(items))
        n = len(items)
        n_test = 1 if n >= 5 else 0
        n_val = 1 if n >= 3 else 0
        for rank, i in enumerate(perm):
            if rank < n_test:
                items[i]["split"] = "test"
            elif rank < n_test + n_val:
                items[i]["split"] = "val"
            else:
                items[i]["split"] = "train"

    split_counts = {sp: sum(1 for r in records if r["split"] == sp) for sp in ("train", "val", "test")}
    manifest = {
        "total_matched": len(records),
        "excluded": len(excluded),
        "split_counts": split_counts,
        "signer_independent": False,
        "records": records,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def extract_features(manifest: dict, limit: int | None = None) -> None:
    extractor = MediaPipeHolisticExtractor(model_path=MEDIAPIPE_TASK)
    records = manifest["records"][:limit] if limit else manifest["records"]
    done = 0
    skipped = 0
    for r in records:
        fp = Path(r["feature_path"])
        if fp.is_file():
            skipped += 1
            continue
        t0 = time.perf_counter()
        cap = cv2.VideoCapture(r["video_path"])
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
        np.save(fp, feats.astype(np.float32))
        done += 1
        if limit or done % 25 == 0:
            dt = time.perf_counter() - t0
            print(
                f"[{done + skipped}/{len(records)}] {r['sample_id']}: shape={feats.shape} "
                f"nan={np.isnan(feats).any()} target_len={len(r['glosses'])} "
                f"ctc_ok={feats.shape[0] // 2 >= len(r['glosses'])} ({dt:.2f}s)",
                flush=True,
            )
    print(f"Extraction complete: newly_extracted={done}, skipped_existing={skipped}")


class FeatureCTCDataset(Dataset):
    def __init__(self, records: list[dict], vocab: SignVocabulary) -> None:
        self.items = []
        for r in records:
            fp = Path(r["feature_path"])
            if not fp.is_file():
                continue
            arr = np.load(fp)
            if arr.ndim != 2 or arr.shape[1] != 654 or arr.shape[0] < 4:
                continue
            target_ids = [vocab.token_to_id(g) for g in r["glosses"]]
            if (arr.shape[0] // 2) < len(target_ids):
                continue
            self.items.append((fp, target_ids, r))

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int):
        fp, target_ids, r = self.items[idx]
        feats = np.load(fp).astype(np.float32)
        return torch.from_numpy(feats), torch.tensor(target_ids, dtype=torch.long), r


def collate_ctc(batch):
    max_t = max(x[0].shape[0] for x in batch)
    bsz = len(batch)
    x_pad = torch.zeros((bsz, max_t, 654), dtype=torch.float32)
    x_lens = torch.zeros(bsz, dtype=torch.long)
    targets = []
    t_lens = []
    metas = []
    for i, (feats, tgt, meta) in enumerate(batch):
        t = feats.shape[0]
        x_pad[i, :t] = feats
        x_lens[i] = t
        targets.append(tgt)
        t_lens.append(len(tgt))
        metas.append(meta)
    return x_pad, x_lens, torch.cat(targets), torch.tensor(t_lens, dtype=torch.long), metas


def train_and_eval(manifest: dict, epochs: int = 25, batch_size: int = 8) -> None:
    torch.manual_seed(42)
    np.random.seed(42)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    all_glosses = sorted({g for r in manifest["records"] for g in r["glosses"]})
    vocab = SignVocabulary(all_glosses)

    train_recs = [r for r in manifest["records"] if r["split"] == "train"]
    val_recs = [r for r in manifest["records"] if r["split"] == "val"]
    test_recs = [r for r in manifest["records"] if r["split"] == "test"]

    train_ds = FeatureCTCDataset(train_recs, vocab)
    val_ds = FeatureCTCDataset(val_recs, vocab)
    test_ds = FeatureCTCDataset(test_recs, vocab)
    print(f"Dataset sizes: train={len(train_ds)}, val={len(val_ds)}, test={len(test_ds)}, vocab={vocab.num_classes}")

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, collate_fn=collate_ctc)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False, collate_fn=collate_ctc)
    test_loader = DataLoader(test_ds, batch_size=1, shuffle=False, collate_fn=collate_ctc)

    cfg = ModelConfig(
        arch="transformer",
        input_dim=654,
        num_classes=vocab.num_classes,
        d_model=256,
        nhead=4,
        num_layers=4,
        dim_feedforward=512,
        dropout=0.1,
        temporal_subsample=1,
    )
    model = CedalionCTCTransformer(cfg).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=5e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)
    ctc_loss_fn = nn.CTCLoss(blank=BLANK_ID, zero_infinity=True)
    early_stop = EarlyStopping(patience=8, min_delta=1e-4)

    best_ckpt = CKPT_DIR / "cedalion_ctc_isl_csltr_best.pt"
    history = []
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    t_start = time.perf_counter()

    for epoch in range(1, epochs + 1):
        model.train()
        tr_loss = 0.0
        for x, x_lens, targets, t_lens, _ in train_loader:
            x, x_lens = x.to(device), x_lens.to(device)
            targets, t_lens = targets.to(device), t_lens.to(device)
            optimizer.zero_grad()
            out = model(x, x_lens)
            log_probs = torch.log_softmax(out["ctc_logits"], dim=-1).transpose(0, 1)
            loss = ctc_loss_fn(log_probs, targets, out["out_lengths"], t_lens)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            tr_loss += float(loss.item())
        scheduler.step()
        tr_loss /= max(1, len(train_loader))

        model.eval()
        val_loss = 0.0
        with torch.no_grad():
            for x, x_lens, targets, t_lens, _ in val_loader:
                x, x_lens = x.to(device), x_lens.to(device)
                targets, t_lens = targets.to(device), t_lens.to(device)
                out = model(x, x_lens)
                log_probs = torch.log_softmax(out["ctc_logits"], dim=-1).transpose(0, 1)
                loss = ctc_loss_fn(log_probs, targets, out["out_lengths"], t_lens)
                val_loss += float(loss.item())
        val_loss /= max(1, len(val_loader))
        history.append({"epoch": epoch, "train_loss": round(tr_loss, 4), "val_loss": round(val_loss, 4)})
        is_best = early_stop.step(val_loss)
        if is_best:
            save_checkpoint(best_ckpt, model=model, model_config=cfg, vocab=vocab, epoch=epoch, val_loss=val_loss, metrics={"val_loss": val_loss})
        print(f"Epoch {epoch:02d}/{epochs} | train_loss={tr_loss:.4f} | val_loss={val_loss:.4f} | best={is_best}", flush=True)
        if early_stop.should_stop:
            print("Early stopping triggered.")
            break

    train_time = time.perf_counter() - t_start
    peak_vram_mb = torch.cuda.max_memory_allocated() / (1024 ** 2) if device == "cuda" else 0.0

    # Evaluate on test set
    ckpt = torch.load(best_ckpt, map_location=device, weights_only=False)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    refs, hyps, examples = [], [], []
    with torch.no_grad():
        for x, x_lens, _, _, metas in test_loader:
            x, x_lens = x.to(device), x_lens.to(device)
            out = model(x, x_lens)
            logits = out["ctc_logits"][0].cpu().numpy()
            ts = np.arange(x_lens[0].item(), dtype=np.int64) * 40
            tokens, conf = decode_ctc_with_timestamps(logits, ts, vocab, temporal_subsample=1, smooth_kernel=3, min_segment_confidence=0.05)
            pred_glosses = [t.gloss for t in tokens]
            ref_glosses = metas[0]["glosses"]
            refs.append(ref_glosses)
            hyps.append(pred_glosses)
            if len(examples) < 8:
                examples.append({
                    "sample_id": metas[0]["sample_id"],
                    "sentence": metas[0]["sentence"],
                    "ref_glosses": ref_glosses,
                    "pred_glosses": pred_glosses,
                    "confidence": round(float(conf), 4),
                })

    ger_metrics = compute_gloss_error_rate(refs, hyps)
    exact_matches = sum(1 for r, h in zip(refs, hyps) if r == h)
    summary = {
        "train_samples": len(train_ds),
        "val_samples": len(val_ds),
        "test_samples": len(test_ds),
        "vocab_size": vocab.num_classes,
        "best_checkpoint": str(best_ckpt),
        "train_time_sec": round(train_time, 2),
        "peak_vram_mb": round(peak_vram_mb, 2),
        "test_ger": ger_metrics,
        "test_exact_match": f"{exact_matches}/{len(test_ds)}",
        "history": history,
        "examples": examples,
    }
    (TRAIN_DIR / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("TRAINING SUMMARY:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["pilot", "extract", "train"], required=True)
    parser.add_argument("--epochs", type=int, default=25)
    args = parser.parse_args()
    m = build_manifest()
    if args.stage == "pilot":
        extract_features(m, limit=5)
    elif args.stage == "extract":
        extract_features(m, limit=None)
    elif args.stage == "train":
        train_and_eval(m, epochs=args.epochs)
